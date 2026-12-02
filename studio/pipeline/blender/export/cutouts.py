"""UV-sampled cutout mask triangle culling and disjoint mesh-state partitioning.

EFMI mods frequently keep one base body or garment draw and bind state-dependent
UV cutout masks (``ps-t61``, ``ps-t116``, ``Resource*FXMap*``, ``Cutout``) across
outfit switch combinations to discard occluded skin triangles in the pixel
shader.  This module decodes those cutout masks, samples them in DirectX UV
space at triangle vertices and centroids, partitions the switch domain using
last-write-wins semantics, coalesces states that keep identical triangle
subsets, drops 100%-masked states, and emits lossless compacted Blender mesh
variants preserving custom split normals, authored tangents, UVs, vertex group
slot metadata, and shape keys.
"""
from __future__ import annotations

from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
import json
from pathlib import Path
from typing import Any

import numpy as np

from studio.pipeline.blender.export.conditions import Box
from studio.pipeline.blender.export.conditions import FALSE
from studio.pipeline.blender.export.conditions import and_condition_boxes
from studio.pipeline.blender.export.conditions import combine_conditions
from studio.pipeline.blender.export.conditions import disjoint_condition_boxes
from studio.pipeline.blender.export.conditions import or_condition_boxes
from studio.pipeline.blender.export.conditions import subtract_condition_boxes
from studio.pipeline.blender.export.textures import _decode_rgba
from studio.pipeline.blender.export.transfer import record_normal_baseline


def extract_cutout_plane(mask_rgba: np.ndarray) -> np.ndarray:
    """Select the 2D uint8 cutout channel from a decoded ``HxWx4`` RGBA mask.

    RabbitFX ``FXMap`` / ``ps-t61`` / ``ps-t116`` cutouts store coverage in
    alpha (``255`` visible, ``0`` discarded; BC7 blocks may quantize ``0`` to
    ``1..8``).  When alpha is uniformly ``255`` and RGB carries a grayscale
    mask, fall back to the red channel.
    """
    if mask_rgba.ndim != 3 or mask_rgba.shape[2] < 4:
        raise ValueError(f'expected HxWx4 RGBA mask, got {mask_rgba.shape}')
    alpha = mask_rgba[..., 3]
    a_min = int(alpha.min())
    a_max = int(alpha.max())
    if a_min < 128 < a_max or a_max < 128:
        return alpha
    red = mask_rgba[..., 0]
    r_min = int(red.min())
    r_max = int(red.max())
    if r_min < 128 < r_max or (a_min >= 250 and r_max < 128):
        return red
    return alpha


def _wrap_dx_uv(coord: np.ndarray) -> np.ndarray:
    """Wrap UV coordinates outside ``[0, 1]`` while preserving exact ``1.0``."""
    out = np.asarray(coord, dtype=np.float32).copy()
    bad = ~np.isfinite(out)
    if bad.any():
        out[bad] = 0.0
    outside = (out < 0.0) | (out > 1.0)
    if outside.any():
        out[outside] = out[outside] - np.floor(out[outside])
    return np.clip(out, 0.0, 1.0)


def compute_kept_triangle_mask(
    tri_uv_blender: np.ndarray,
    mask_plane: np.ndarray,
    *,
    cutoff: int = 128,
) -> np.ndarray:
    """Return boolean ``(T,)`` array of triangles kept after UV cutout culling.

    Args:
        tri_uv_blender: ``(T, 3, 2)`` float32 loop UVs in Blender ``UV0`` space
            (where ``v_blender = 1.0 - v_dx``).
        mask_plane: ``(H, W)`` uint8 cutout coverage plane (``>= cutoff`` keeps).
        cutoff: Alpha-test threshold in ``[1, 255]`` (default ``128`` = ``0.5``).

    Returns:
        Boolean ``(T,)`` mask where ``True`` retains the triangle and ``False``
        culls it.
    """
    ntris = len(tri_uv_blender)
    if ntris == 0:
        return np.ones(0, dtype=bool)
    height, width = mask_plane.shape[:2]
    if height <= 0 or width <= 0:
        return np.ones(ntris, dtype=bool)

    u_bl = tri_uv_blender[:, :, 0]
    v_bl = tri_uv_blender[:, :, 1]
    uc_bl = u_bl.mean(axis=1, keepdims=True)
    vc_bl = v_bl.mean(axis=1, keepdims=True)

    all_u = _wrap_dx_uv(np.concatenate([u_bl, uc_bl], axis=1))
    all_v = _wrap_dx_uv(1.0 - np.concatenate([v_bl, vc_bl], axis=1))

    px = np.clip((all_u * width).astype(np.int32), 0, width - 1)
    py = np.clip((all_v * height).astype(np.int32), 0, height - 1)

    samples = mask_plane[py, px]  # (T, 4): v0, v1, v2, centroid
    below = samples < cutoff
    all_verts_masked = below[:, 0] & below[:, 1] & below[:, 2]
    centroid_and_two = (samples[:, 3] < max(1, cutoff // 2)) & (
        below[:, :3].sum(axis=1) >= 2
    )
    culled = all_verts_masked | centroid_and_two
    return ~culled


def partition_cutout_states(
    draw_boxes: list[Box],
    cutout_refs: Sequence[tuple[Any, str]],
    tri_uv_blender: np.ndarray,
    resolve_mask_plane: Any,
    switch_domains: Mapping[str, Sequence[int]],
    defaults: Mapping[str, int | float] | None = None,
    dynamic: Iterable[str] | None = None,
    toggle_aliases: Mapping[str, Any] | None = None,
    *,
    persist_variables: Iterable[str] | None = None,
    float_switch_domains: Mapping[str, Sequence[float]] | None = None,
) -> list[tuple[list[Box], np.ndarray | None, list[str]]]:
    """Partition ``draw_boxes`` by active cutout masks using last-write-wins.

    States whose cutout masks produce the exact same kept triangle bitmask are
    coalesced into minimal disjoint box covers.  States where 100% of triangles
    are culled are dropped completely.
    """
    ntris = len(tri_uv_blender)
    if ntris == 0 or not draw_boxes or not cutout_refs:
        return [(draw_boxes, None, [])]

    remaining = [dict(b) for b in draw_boxes]
    assigned: list[tuple[list[Box], str]] = []

    for raw_cond, res_name in reversed(list(cutout_refs)):
        if not remaining:
            break
        res_clean = str(res_name or '').strip()
        if isinstance(raw_cond, str):
            cond_text = raw_cond.strip()
        elif isinstance(raw_cond, Iterable):
            cond_text = combine_conditions([str(x) for x in raw_cond])
        else:
            cond_text = ''

        if cond_text:
            c_boxes = disjoint_condition_boxes(
                cond_text,
                switch_domains,
                defaults=defaults,
                dynamic=dynamic,
                toggle_aliases=toggle_aliases,
                persist_variables=persist_variables,
                float_switch_domains=float_switch_domains,
            )
            if c_boxes == FALSE:
                continue
            if c_boxes is None:
                c_boxes = [{}]
        else:
            c_boxes = [{}]

        hit = and_condition_boxes(remaining, c_boxes, switch_domains)
        if not hit:
            continue
        remaining = subtract_condition_boxes(remaining, hit, switch_domains)
        if res_clean and res_clean.lower() != 'null':
            assigned.append((hit, res_clean))
        else:
            assigned.append((hit, ''))

    if remaining:
        assigned.append((remaining, ''))

    # Evaluate kept triangle masks per unique resource and group by bitmask.
    plane_cache: dict[str, np.ndarray | None] = {}
    keep_by_res: dict[str, np.ndarray | None] = {'': None}
    for _boxes, res_name in assigned:
        if not res_name or res_name in keep_by_res:
            continue
        if res_name not in plane_cache:
            plane_cache[res_name] = resolve_mask_plane(res_name)
        plane = plane_cache[res_name]
        if plane is None:
            keep_by_res[res_name] = None
        else:
            keep = compute_kept_triangle_mask(tri_uv_blender, plane)
            keep_by_res[res_name] = None if bool(keep.all()) else keep

    grouped_boxes: dict[bytes, list[Box]] = {}
    grouped_mask: dict[bytes, np.ndarray | None] = {}
    grouped_res: dict[bytes, list[str]] = {}
    full_key = b'__FULL__'

    for boxes, res_name in reversed(assigned):
        keep = keep_by_res.get(res_name)
        if keep is not None and not bool(keep.any()):
            # 100% of triangles culled in these states -> emit nothing!
            continue
        sig = full_key if keep is None else keep.tobytes()
        if sig in grouped_boxes:
            grouped_boxes[sig] = or_condition_boxes(
                grouped_boxes[sig], boxes, switch_domains
            )
        else:
            grouped_boxes[sig] = [dict(b) for b in boxes]
            grouped_mask[sig] = keep
            grouped_res[sig] = []
        if res_name and res_name not in grouped_res[sig]:
            grouped_res[sig].append(res_name)

    return [
        (grouped_boxes[sig], grouped_mask[sig], grouped_res[sig])
        for sig in grouped_boxes
    ]


def build_culled_blender_object(
    bpy: Any,
    source_obj: Any,
    keep_poly_mask: np.ndarray,
    new_name: str,
) -> Any:
    """Create a compacted copy of ``source_obj`` keeping ``keep_poly_mask``."""
    src_me = source_obj.data
    n_polys = len(src_me.polygons)
    n_verts = len(src_me.vertices)
    n_loops = len(src_me.loops)
    if len(keep_poly_mask) != n_polys:
        raise ValueError(
            f'{source_obj.name}: polygon mask length {len(keep_poly_mask)} != {n_polys}'
        )

    poly_verts = np.empty(n_polys * 3, dtype=np.int32)
    src_me.polygons.foreach_get('vertices', poly_verts)
    poly_verts = poly_verts.reshape(n_polys, 3)

    loop_starts = np.empty(n_polys, dtype=np.int32)
    src_me.polygons.foreach_get('loop_start', loop_starts)
    poly_loops = (
        loop_starts[:, None] + np.arange(3, dtype=np.int32)[None, :]
    )  # (P, 3)

    mat_indices = np.empty(n_polys, dtype=np.int32)
    src_me.polygons.foreach_get('material_index', mat_indices)

    kept_poly_verts = poly_verts[keep_poly_mask]
    kept_loops = poly_loops[keep_poly_mask].ravel()
    kept_mat_indices = mat_indices[keep_poly_mask]

    used_v, inverse = np.unique(kept_poly_verts.ravel(), return_inverse=True)
    new_faces = inverse.reshape(-1, 3)
    n_new_verts = len(used_v)
    n_new_polys = len(new_faces)

    src_co = np.empty(n_verts * 3, dtype=np.float32)
    src_me.vertices.foreach_get('co', src_co)
    new_co = src_co.reshape(n_verts, 3)[used_v]

    new_me = bpy.data.meshes.new(new_name[:60])
    new_me.from_pydata(
        new_co.astype(np.float64).tolist(),
        [],
        new_faces.astype(np.uint32).tolist(),
    )
    new_me.polygons.foreach_set(
        'use_smooth', np.ones(n_new_polys, dtype=np.int8)
    )
    new_me.polygons.foreach_set('material_index', kept_mat_indices)
    new_me.validate(verbose=False)
    new_me.update()

    for slot in source_obj.material_slots:
        new_me.materials.append(slot.material)

    # Copy UV layers (`UV0`, `UV2`, etc.).
    for src_uv in src_me.uv_layers:
        uv_buf = np.empty(n_loops * 2, dtype=np.float32)
        src_uv.data.foreach_get('uv', uv_buf)
        uv_kept = uv_buf.reshape(n_loops, 2)[kept_loops].ravel()
        dst_uv = new_me.uv_layers.new(name=src_uv.name)
        dst_uv.data.foreach_set('uv', uv_kept)
        if src_uv.active:
            dst_uv.active = True
        if src_uv.active_render:
            dst_uv.active_render = True

    # Copy custom POINT attributes (`Tangent`, `TangentSign`, `SourceNormal`, `UV2_ZW`).
    for attr_name in ('Tangent', 'TangentSign', 'SourceNormal', 'UV2_ZW'):
        src_attr = src_me.attributes.get(attr_name)
        if src_attr is None or src_attr.domain != 'POINT':
            continue
        dtype = src_attr.data_type
        dst_attr = new_me.attributes.new(
            name=attr_name, type=dtype, domain='POINT'
        )
        if dtype == 'FLOAT_VECTOR':
            buf = np.empty(n_verts * 3, dtype=np.float32)
            src_attr.data.foreach_get('vector', buf)
            dst_attr.data.foreach_set(
                'vector',
                np.ascontiguousarray(buf.reshape(n_verts, 3)[used_v]).ravel(),
            )
        elif dtype == 'FLOAT2':
            buf = np.empty(n_verts * 2, dtype=np.float32)
            src_attr.data.foreach_get('vector', buf)
            dst_attr.data.foreach_set(
                'vector',
                np.ascontiguousarray(buf.reshape(n_verts, 2)[used_v]).ravel(),
            )
        elif dtype == 'FLOAT':
            buf = np.empty(n_verts, dtype=np.float32)
            src_attr.data.foreach_get('value', buf)
            dst_attr.data.foreach_set(
                'value', np.ascontiguousarray(buf[used_v]).ravel()
            )

    # Copy custom split normals per loop corner and refresh normal baseline CRC.
    try:
        cn = np.empty(n_loops * 3, dtype=np.float32)
        src_me.corner_normals.foreach_get('vector', cn)
        kept_cn = cn.reshape(n_loops, 3)[kept_loops]
        new_me.normals_split_custom_set([tuple(v) for v in kept_cn])
        new_me.update()
        if new_me.attributes.get('SourceNormal') is not None:
            record_normal_baseline(new_me)
    except Exception:
        pass

    for key in src_me.keys():
        if key in ('eiem_control_id', 'eiem_control_owner', 'eiem_normal_baseline_crc'):
            continue
        if key.startswith(('eiem_', 'author_')):
            new_me[key] = src_me[key]

    src_group_names = [g.name for g in source_obj.vertex_groups]
    new_obj = source_obj.copy()
    new_obj.data = new_me
    new_obj.name = new_name[:60]
    for stale in ('eiem_part_section', 'eiem_controls_mesh_id'):
        if stale in new_obj:
            del new_obj[stale]
    new_obj['efmi_cutout_applied'] = True

    # Copy vertex-group weights for `used_v` (preserving group order & slot JSON!).
    # In Blender 4.0+/5.2, vertex_group_names live on Mesh (`obj.data`), so
    # assigning a freshly created `new_me` leaves `new_obj.vertex_groups` empty
    # until recreated in exact index order.
    if src_group_names:
        if not new_obj.vertex_groups:
            for g_name in src_group_names:
                new_obj.vertex_groups.new(name=g_name)
        batches: dict[tuple[int, float], list[int]] = {}
        for new_vi, old_vi in enumerate(used_v.tolist()):
            for elem in src_me.vertices[old_vi].groups:
                w_val = float(elem.weight)
                if w_val > 0.0:
                    batches.setdefault((int(elem.group), w_val), []).append(new_vi)
        vgroups_by_idx = {g.index: g for g in new_obj.vertex_groups}
        for (g_idx, w_val), v_ids in sorted(batches.items()):
            grp = vgroups_by_idx.get(g_idx)
            if grp is not None:
                grp.add(v_ids, w_val, 'REPLACE')

    # Copy shape keys (`Basis` + all relative/multi-frame morph targets).
    if src_me.shape_keys and src_me.shape_keys.key_blocks:
        for block in src_me.shape_keys.key_blocks:
            dst_block = new_obj.shape_key_add(name=block.name, from_mix=False)
            b_co = np.empty(n_verts * 3, dtype=np.float32)
            block.data.foreach_get('co', b_co)
            dst_co = np.ascontiguousarray(
                b_co.reshape(n_verts, 3)[used_v], dtype=np.float32
            ).ravel()
            dst_block.data.foreach_set('co', dst_co)
            dst_block.slider_min = block.slider_min
            dst_block.slider_max = block.slider_max
            dst_block.value = block.value

    link_col = (
        source_obj.users_collection[0]
        if source_obj.users_collection
        else bpy.context.scene.collection
    )
    link_col.objects.link(new_obj)
    new_obj.hide_render = False
    try:
        new_obj.hide_set(False)
    except RuntimeError:
        pass
    return new_obj


def extract_object_triangle_uvs(obj: Any) -> np.ndarray | None:
    """Return ``(P, 3, 2)`` Blender ``UV0`` coordinates for triangle mesh ``obj``."""
    me = obj.data
    n_polys = len(me.polygons)
    n_loops = len(me.loops)
    if n_polys == 0 or n_loops != n_polys * 3:
        return None
    uv_layer = me.uv_layers.get('UV0')
    if uv_layer is None and len(me.uv_layers):
        uv_layer = me.uv_layers[0]
    if uv_layer is None:
        return None
    uv_buf = np.empty(n_loops * 2, dtype=np.float32)
    uv_layer.data.foreach_get('uv', uv_buf)
    return uv_buf.reshape(n_polys, 3, 2)


def load_cutout_plane_from_resource(
    res_name: str,
    efmi_resources: Mapping[str, Any],
    mod_root: Path,
    plane_cache: dict[str, np.ndarray | None],
) -> np.ndarray | None:
    """Resolve ``res_name`` via ``efmi_resources`` and decode its cutout plane."""
    if res_name in plane_cache:
        return plane_cache[res_name]
    info = efmi_resources.get(res_name)
    if info is None:
        for k, v in efmi_resources.items():
            if str(k).casefold() == res_name.casefold():
                info = v
                break
    rel = ''
    if isinstance(info, dict):
        rel = str(info.get('normalized_filename') or info.get('filename') or '')
    if not rel:
        plane_cache[res_name] = None
        return None
    full_path = (mod_root / rel).resolve()
    if not full_path.is_file():
        plane_cache[res_name] = None
        return None
    rgba = _decode_rgba(full_path)
    if rgba is None:
        plane_cache[res_name] = None
        return None
    plane = extract_cutout_plane(rgba)
    plane_cache[res_name] = plane
    return plane


def parse_object_cutout_refs(obj: Any) -> list[tuple[Any, str]]:
    """Read ``efmi_cutout_refs_json`` + fallback ``FXMap``/``Cutout`` texture override."""
    refs: list[tuple[Any, str]] = []
    raw_json = obj.get('efmi_cutout_refs_json', '')
    if raw_json:
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, list):
                for item in parsed:
                    if isinstance(item, (list, tuple)) and len(item) == 2:
                        refs.append((item[0], str(item[1])))
        except (TypeError, ValueError):
            pass
    if not refs:
        tex_json = obj.get('efmi_texture_overrides_json', '')
        if tex_json:
            try:
                tex_map = json.loads(tex_json)
            except (TypeError, ValueError):
                tex_map = {}
            if isinstance(tex_map, dict):
                for kind in ('FXMap', 'Cutout', 'CutoutMask'):
                    info = tex_map.get(kind)
                    if isinstance(info, dict) and info.get('resource'):
                        refs.append(([], str(info['resource'])))
    return refs
