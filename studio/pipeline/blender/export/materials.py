"""Material slot and author-channel transfer helpers."""
from __future__ import annotations

from typing import Any


def material_slot_for_object(obj: Any, entry: dict[str, Any]) -> int:
    """Renderer/material slot represented by this one-draw reconstructed object."""
    # Expanded renderer passes are the same EFMI draw, but must select the
    # original renderer's later material slot rather than the primary submesh
    # slot.  The expansion stage owns this explicit override; all downstream
    # material-variant logic can then treat the pass as an ordinary object.
    try:
        explicit = int(obj.get('efmi_effective_material_slot', -1))
    except (TypeError, ValueError):
        explicit = -1
    if explicit >= 0:
        return explicit

    submeshes = entry.get('official_submeshes') or []
    first = int(obj.get('efmi_draw_first', -1))
    count = int(obj.get('efmi_draw_count', -1))
    if len(submeshes) > 1:
        for slot, sub in enumerate(submeshes):
            try:
                if int(sub[1]) == first and int(sub[2]) == count:
                    return slot
            except (TypeError, ValueError, IndexError):
                pass
    try:
        return int(entry.get('material_slot', 0))
    except (TypeError, ValueError):
        return 0


def renderer_material_pass_slots(
    submesh_count: int,
    renderer_material_count: int,
    primary_slot: int,
) -> list[int]:
    """Return renderer material slots that draw ``primary_slot``'s submesh.

    Unity renders submesh ``i`` with material ``i``.  When a renderer has more
    materials than the mesh has submeshes, every extra material repeats the
    *last* submesh.  EFF Format 3 cannot express that multi-material array in
    one replacement renderer, so the converter must emit one Part for each of
    these slots.  Slots belonging to earlier submeshes never repeat.
    """
    if primary_slot < 0 or primary_slot >= renderer_material_count:
        return []
    if submesh_count <= 0 or renderer_material_count <= submesh_count:
        return [primary_slot]
    last_submesh = submesh_count - 1
    if primary_slot != last_submesh:
        return [primary_slot]
    return list(range(last_submesh, renderer_material_count))


def should_neutralize_inherited_hair_brow_mask(
    material: Any,
    texture_overrides: dict[str, str],
    uv_layout_matches_official: bool,
) -> bool:
    """Whether an inherited official ``_HairBrowMask`` is unsafe on this mesh.

    The mask is a shader visibility control authored in the source hair
    mesh's UV space, not a reusable surface detail.  A mod-supplied mask is
    authoritative; exact/high-coverage UV matches may also legitimately reuse
    the official mask.  Otherwise thresholding must be neutralized rather
    than changing `_DrawUnderBrow`, which would alter the renderer's stencil
    lane instead of fixing the incompatible UV lookup.
    """
    if uv_layout_matches_official or '_HairBrowMask' in texture_overrides:
        return False
    if material is None:
        return False
    return (
        'eiem_texture._HairBrowMask' in material
        and 'eiem_float._HairBrowMaskThreshold' in material
    )


def transfer_author_channels(ef: Any, off: Any) -> dict[str, Any] | None:
    """Transfer lossless official Tangent/TangentSign/SourceNormal on exact UV+pos matches."""
    import numpy as np

    n_ef = len(ef.data.vertices)
    n_off = len(off.data.vertices)
    if n_ef == 0 or n_off == 0:
        return None
    ef_uv = ef.data.uv_layers.get('UV0')
    off_uv = off.data.uv_layers.get('UV0')
    if ef_uv is None or off_uv is None:
        return None

    def first_uvs_np(mesh: Any, layer: Any, n_verts: int) -> Any:
        out = np.zeros((n_verts, 2), dtype=np.float32)
        n_loops = len(mesh.loops)
        if n_loops == 0:
            return out
        vidx = np.empty(n_loops, dtype=np.int32)
        mesh.loops.foreach_get('vertex_index', vidx)
        uvs = np.empty(n_loops * 2, dtype=np.float32)
        layer.data.foreach_get('uv', uvs)
        uvs = uvs.reshape(-1, 2)
        out[vidx[::-1]] = uvs[::-1]
        return out

    off_co = np.empty(n_off * 3, dtype=np.float32)
    off.data.vertices.foreach_get('co', off_co)
    off_co_q = np.rint(off_co.reshape(-1, 3).astype(np.float64) * 100000.0).astype(
        np.int64
    )
    off_uv_q = np.rint(
        first_uvs_np(off.data, off_uv, n_off).astype(np.float64) * 100000.0
    ).astype(np.int64)

    ef_co = np.empty(n_ef * 3, dtype=np.float32)
    ef.data.vertices.foreach_get('co', ef_co)
    ef_co_q = np.rint(ef_co.reshape(-1, 3).astype(np.float64) * 100000.0).astype(
        np.int64
    )
    ef_uv_q = np.rint(
        first_uvs_np(ef.data, ef_uv, n_ef).astype(np.float64) * 100000.0
    ).astype(np.int64)

    exact: dict[tuple[int, int, int, int, int], int] = {}
    exact_dup: set[tuple[int, int, int, int, int]] = set()
    positional: dict[tuple[int, int, int], int] = {}
    off_co_list = off_co_q.tolist()
    off_uv_list = off_uv_q.tolist()
    for index in range(n_off):
        px, py, pz = off_co_list[index]
        ux, uy = off_uv_list[index]
        pos_key = (px, py, pz)
        if pos_key not in positional:
            positional[pos_key] = index
        key = (px, py, pz, ux, uy)
        if key in exact:
            exact_dup.add(key)
        else:
            exact[key] = index
    for key in exact_dup:
        del exact[key]

    matches = np.full(n_ef, -1, dtype=np.int32)
    exact_count = 0
    ef_co_list = ef_co_q.tolist()
    ef_uv_list = ef_uv_q.tolist()
    for index in range(n_ef):
        px, py, pz = ef_co_list[index]
        ux, uy = ef_uv_list[index]
        chosen = exact.get((px, py, pz, ux, uy))
        if chosen is not None:
            exact_count += 1
            matches[index] = chosen
        else:
            chosen = positional.get((px, py, pz))
            if chosen is not None:
                matches[index] = chosen

    coverage = exact_count / n_ef
    if coverage < 0.8:
        return {'coverage': coverage, 'applied': False}

    def point_values_np(
        mesh: Any, name: str, data_type: str, count: int
    ) -> Any:
        attribute = mesh.attributes.get(name)
        if (
            attribute is None
            or attribute.domain != 'POINT'
            or attribute.data_type != data_type
        ):
            return None
        if data_type == 'FLOAT_VECTOR':
            buf = np.empty(count * 3, dtype=np.float32)
            attribute.data.foreach_get('vector', buf)
            return buf.reshape(-1, 3)
        buf = np.empty(count, dtype=np.float32)
        attribute.data.foreach_get('value', buf)
        return buf

    def write_points_np(mesh: Any, name: str, data_type: str, arr: Any) -> None:
        attribute = mesh.attributes.get(name)
        if attribute is not None and (
            attribute.domain != 'POINT' or attribute.data_type != data_type
        ):
            mesh.attributes.remove(attribute)
            attribute = None
        if attribute is None:
            attribute = mesh.attributes.new(
                name=name, type=data_type, domain='POINT'
            )
        flat = np.ascontiguousarray(arr, dtype=np.float32).ravel()
        if data_type == 'FLOAT_VECTOR':
            attribute.data.foreach_set('vector', flat)
        else:
            attribute.data.foreach_set('value', flat)

    matched_mask = matches >= 0
    matched_src = matches[matched_mask]
    ef_normals_fallback = None
    if not matched_mask.all():
        ef_normals_fallback = np.empty(n_ef * 3, dtype=np.float32)
        ef.data.vertices.foreach_get('normal', ef_normals_fallback)
        ef_normals_fallback = ef_normals_fallback.reshape(-1, 3)

    transferred: list[str] = []
    source_normals_cached = None
    ef_source_normals = point_values_np(
        ef.data, 'SourceNormal', 'FLOAT_VECTOR', n_ef
    )

    def usable_normal(values: Any) -> bool:
        return bool(
            np.isfinite(values).all()
            and float(np.dot(values, values)) > 1e-12
        )

    def fallback_normal(index: int) -> Any:
        for values in (ef_source_normals, ef_normals_fallback):
            if values is not None and index < len(values):
                candidate = np.asarray(values[index], dtype=np.float32)
                if usable_normal(candidate):
                    return candidate
        return np.asarray((0.0, 0.0, 1.0), dtype=np.float32)
    for name, data_type in (
        ('Tangent', 'FLOAT_VECTOR'),
        ('TangentSign', 'FLOAT'),
        ('SourceNormal', 'FLOAT_VECTOR'),
    ):
        source_values = point_values_np(off.data, name, data_type, n_off)
        if source_values is None:
            continue
        if name == 'SourceNormal':
            source_normals_cached = source_values
        if data_type == 'FLOAT_VECTOR':
            if name == 'SourceNormal' and ef_normals_fallback is not None:
                out_arr = ef_normals_fallback.copy()
            else:
                out_arr = np.zeros((n_ef, 3), dtype=np.float32)
            out_arr[matched_mask] = source_values[matched_src]
        else:
            out_arr = np.ones(n_ef, dtype=np.float32)
            out_arr[matched_mask] = source_values[matched_src]
        if name == 'SourceNormal':
            lengths = np.linalg.norm(out_arr, axis=1)
            bad_rows = np.flatnonzero(
                (~np.isfinite(lengths)) | (lengths <= 1e-6)
            )
            for index in bad_rows:
                out_arr[index] = fallback_normal(int(index))
            lengths = np.linalg.norm(out_arr, axis=1)
            nonzero = lengths > 1e-6
            out_arr[nonzero] = out_arr[nonzero] / lengths[nonzero][:, None]
        write_points_np(ef.data, name, data_type, out_arr)
        transferred.append(name)

    if source_normals_cached is not None:
        from studio.pipeline.blender.export.transfer import (
            record_normal_baseline,
        )

        if ef_normals_fallback is not None:
            norm_arr = ef_normals_fallback.copy()
        else:
            norm_arr = np.zeros((n_ef, 3), dtype=np.float32)
        norm_arr[matched_mask] = source_normals_cached[matched_src]
        lengths = np.linalg.norm(norm_arr, axis=1)
        bad_normals = np.flatnonzero(
            (~np.isfinite(lengths)) | (lengths <= 1e-6)
        )
        for index in bad_normals:
            norm_arr[index] = fallback_normal(int(index))
        lengths = np.linalg.norm(norm_arr, axis=1)
        nonzero = lengths > 1e-6
        norm_arr[nonzero] = norm_arr[nonzero] / lengths[nonzero][:, None]
        ef.data.normals_split_custom_set_from_vertices(norm_arr)
        ef.data.update()
        record_normal_baseline(ef.data)
    return {
        'coverage': coverage,
        'applied': bool(transferred),
        'attributes': transferred,
    }
