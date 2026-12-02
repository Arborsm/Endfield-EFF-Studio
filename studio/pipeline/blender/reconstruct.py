"""Blender-side reconstruction runner for EFMI mods.

Run with:
blender -b --factory-startup -noaudio --python studio/pipeline/blender/reconstruct.py -- <mod_root> <output_blend> <preview_dir> <manifest_json> [diffuse_manifest]
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import time

try:
    import bpy
except ImportError:  # pragma: no cover - imported outside Blender
    bpy = None  # type: ignore[assignment]
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.pipeline.blender.export.conditions import combine_conditions  # noqa: E402
from studio.pipeline.efmi.bone_offsets import resolve_draw_bone_offset  # noqa: E402
from studio.pipeline.efmi.deformers import extract_linear_delta, scan_linear_shape_keys  # noqa: E402
from studio.pipeline.efmi.parser import (  # noqa: E402
    compact_range,
    default_condition_visible,
    load_mesh_buffers,
    parse_mod,
)


def parse_args(argv: list[str] | None = None):
    if argv is None:
        args = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []
    else:
        args = list(argv)
    if len(args) < 4:
        raise SystemExit(
            'usage: studio/pipeline/blender/reconstruct.py -- '
            '<mod_root> <output_blend> <preview_dir> <manifest_json>'
        )
    return [Path(x) for x in args[:4]] + [
        Path(args[4]) if len(args) > 4 else None
    ]


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = 1.0
    return scene


def new_collection(name: str, parent=None):
    col = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(col)
    return col


def safe_name(name: str, limit: int = 58) -> str:
    bad = '<>:"/\\|?*'
    for ch in bad:
        name = name.replace(ch, '_')
    return name[:limit]


def load_image(path: Path):
    if not path.is_file():
        return None
    try:
        img = bpy.data.images.load(str(path), check_existing=True)
        # Keep the reconstruction self-contained. Preview PNGs are intentionally small.
        try:
            img.pack()
        except RuntimeError:
            pass
        return img
    except Exception as exc:
        print(f'IMAGE_FAIL {path.name}: {exc}')
        return None


def material_for(resource_name: str | None, texture_path: Path | None):
    mat_name = safe_name(resource_name.replace('Resource-', 'M_') if resource_name else 'M_untextured')
    mat = bpy.data.materials.get(mat_name)
    if mat:
        return mat
    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    mat.diffuse_color = (0.55, 0.55, 0.60, 1.0)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get('Principled BSDF')
    if bsdf:
        bsdf.inputs['Roughness'].default_value = 0.68
        if 'Specular' in bsdf.inputs:
            bsdf.inputs['Specular'].default_value = 0.25
    if texture_path and texture_path.is_file():
        img = load_image(texture_path)
        if img:
            tex = nodes.new('ShaderNodeTexImage')
            tex.name = 'EFMI Diffuse Preview'
            tex.image = img
            if bsdf:
                links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
    return mat


def set_custom_props(obj, draw, comp, blend_mode: str, unique_vertices: int):
    obj['efmi_component'] = comp.component_id
    obj['efmi_hash'] = comp.hash or ''
    obj['efmi_mesh_name'] = draw.mesh_name
    obj['efmi_draw_first'] = draw.first
    obj['efmi_draw_count'] = draw.count
    obj['efmi_conditions'] = combine_conditions(draw.conditions)
    obj['efmi_ttl_draw'] = draw.ttl
    if draw.ttl_alpha is not None:
        obj['efmi_ttl_alpha'] = draw.ttl_alpha
    if draw.ttl_mask_channel is not None:
        obj['efmi_ttl_mask_channel'] = draw.ttl_mask_channel
    obj['efmi_color_bindings_json'] = json.dumps(draw.color_bindings, ensure_ascii=False, separators=(',', ':'))
    if draw.runtime_texture_slots:
        obj['efmi_runtime_texture_slots_json'] = json.dumps(
            draw.runtime_texture_slots, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
        )
    obj['efmi_commented_vertex_count'] = draw.commented_vertex_count or -1
    obj['efmi_unique_vertex_count'] = unique_vertices
    obj['efmi_blend_mode'] = blend_mode
    obj['reconstruction_status'] = 'geometry_uv_normals_numeric_vertex_groups'


def add_vertex_groups(obj, weights, blend_indices):
    groups = {}
    batches: dict[tuple[int, int], list[int]] = {}
    unweighted: list[tuple[int, int]] = []
    for vi, (wrow, irow) in enumerate(zip(weights, blend_indices)):
        added = False
        for weight, bone in zip(wrow, irow):
            bone = int(bone)
            if weight <= 0.0:
                continue
            # Use the original normalized integer as batch key; this avoids one
            # Blender Python call per vertex influence while preserving exact weights.
            weight_u16 = int(round(float(weight) * 65535.0))
            if weight_u16 <= 0:
                continue
            batches.setdefault((bone, weight_u16), []).append(vi)
            added = True
        if not added:
            fallback_bone = int(irow[0]) if len(irow) > 0 else 0
            unweighted.append((vi, fallback_bone))

    if unweighted:
        existing_bones = {b for b, _ in batches}
        default_bone = next(iter(sorted(existing_bones)), 0)
        for vi, fb in unweighted:
            bone = fb if (fb in existing_bones or not existing_bones) else default_bone
            batches.setdefault((bone, 65535), []).append(vi)
        obj['unweighted_verts_repaired'] = len(unweighted)

    for (bone, weight_u16), vertex_ids in sorted(batches.items()):
        group = groups.get(bone)
        if group is None:
            group = obj.vertex_groups.new(name=f'vg_{bone:03d}')
            groups[bone] = group
        group.add(vertex_ids, weight_u16 / 65535.0, 'REPLACE')

    obj['efmi_vertex_group_meaning'] = 'numeric merged-skeleton bone slots; bone names are not present in the EFMI package'
    obj['efmi_vertex_group_count'] = len(groups)


def apply_boss_palette(obj, slot_map, component):
    from mathutils import Matrix
    from studio.pipeline.efmi.boss_palettes import bake_weights

    rows = {**slot_map['boss_shared_rows'], **component['boss_rows']}
    # Prefer this component's donor when the same native path occurs in
    # multiple palettes. Combine identical paths before the four-weight limit.
    paths = {int(slot): info['path'] for entry in slot_map['components'].values()
             for slot, info in entry['slots'].items()}
    canonical = {path: slot for slot, path in paths.items()}
    canonical.update({info['path']: int(slot) for slot, info in component['slots'].items()})
    rows = {key: [(canonical[paths[slot]], w) for slot, w in row] for key, row in rows.items()}
    groups = {group.index: int(group.name[3:]) for group in obj.vertex_groups}
    weights = np.zeros((len(obj.data.vertices), 4), dtype=np.float32)
    indices = np.zeros(weights.shape, dtype=np.int32)
    for vertex in obj.data.vertices:
        for j, item in enumerate(vertex.groups):
            weights[vertex.index, j] = item.weight
            indices[vertex.index, j] = groups[item.group]
    weights, indices = bake_weights(weights, indices, rows)
    obj.vertex_groups.clear()
    add_vertex_groups(obj, weights, indices)
    obj.data.transform(Matrix.Scale(slot_map['boss_mesh_scale'], 4), shape_keys=True)


def add_linear_shape_keys(obj, positions, src_ids, shape_keys):
    """Attach GIMI-style linear morph targets as relative Blender shape keys.

    `positions` is the compacted, X-flipped vertex array exactly as written to the
    mesh; `src_ids` maps compact vertices back to the component VB0 index space the
    dense deltas live in. The upstream EFF exporter turns every user shape key into
    a blend-shape channel and sparsifies zero deltas automatically, so no metadata
    JSON is required.
    """
    added = []
    if not shape_keys:
        return added
    if obj.data.shape_keys is None:
        obj.shape_key_add(name='Basis', from_mix=False)
    frames = {}
    for part, variable, dense_delta, *weights in shape_keys:
        if len(dense_delta) <= int(src_ids.max()):
            continue
        local = dense_delta[src_ids].astype(np.float32).copy()
        # Same authoring-space X mirror as the base positions (vector mirror,
        # no translation): the exporter converts both back consistently.
        local[:, 0] *= -1.0
        if not np.any(np.abs(local) > 1e-7):
            continue
        key = obj.shape_key_add(name=str(part), from_mix=False)
        co = positions + local
        flat = np.empty(len(co) * 3, dtype=np.float32)
        flat[:] = co.reshape(-1)
        key.data.foreach_set('co', flat)
        key.slider_min = 0.0
        key.slider_max = 1.0
        key.value = 0.0
        obj[f'efmi_shapekey_{part}_variable'] = variable
        if weights:
            frames.setdefault(variable, []).append({'key': key.name, 'weight': weights[0]})
        added.append(str(part))
    if frames:
        obj.data['eiem_blend_shapes_json'] = json.dumps([
            {'name': name, 'frames': entries} for name, entries in frames.items()])
        obj['efmi_interpolated_channels'] = json.dumps(sorted(frames))
    return added


def read_diffuse_variants(path):
    return json.loads(Path(path).read_text(encoding='utf-8')) if path else {}


def build_mesh_object(draw, comp, buffers, collection, material, defaults, parsed=None, shape_keys=None, diffuse_variants=None):
    compact = compact_range(
        buffers['positions'], buffers['uv'], buffers['normals'],
        buffers['weights'], buffers['blend_indices'], buffers['ib'],
        draw.first, draw.count, buffers.get('extra_uvs'),
    )
    src_ids = compact['src_ids']
    faces_np = compact['faces']
    positions = compact['positions'].copy()
    uv = compact['uv']
    normals = compact['normals'].copy()
    # EFMI/3dmigoto positions are already in the game's left-handed mesh space.
    # Blender's officially imported EFF meshes use the mirrored authoring-space X,
    # so convert once here; the EFF exporter will convert back on write.
    positions[:, 0] *= -1.0
    normals[:, 0] *= -1.0
    # Mirroring X reverses triangle orientation. Restore the original winding so
    # exported meshes keep the same front faces as the source data.
    faces_np = faces_np[:, ::-1]

    # Drop degenerate 3D triangles (repeated vertices or zero 3D area) which are
    # invisible in-game but cause Blender/EFF_Blender tangent generation to fail.
    p0 = positions[faces_np[:, 0]]
    p1 = positions[faces_np[:, 1]]
    p2 = positions[faces_np[:, 2]]
    area2 = np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
    non_dup = (faces_np[:, 0] != faces_np[:, 1]) & (faces_np[:, 1] != faces_np[:, 2]) & (faces_np[:, 2] != faces_np[:, 0])
    valid_tri = non_dup & np.isfinite(area2) & (area2 > 1e-12)
    dropped_tris = int(len(faces_np) - np.sum(valid_tri))
    if dropped_tris > 0 and np.any(valid_tri):
        faces_np = faces_np[valid_tri]

    condition_suffix = ''
    if draw.conditions:
        condition_suffix = '__' + '_'.join(
            x.replace('$', '').replace(' ', '').replace('==', '=') for x in draw.conditions
        )
    obj_name = safe_name(f"C{comp.component_id}_{draw.mesh_name}{condition_suffix}")
    mesh = bpy.data.meshes.new(obj_name)
    obj = bpy.data.objects.new(obj_name, mesh)
    if dropped_tris > 0:
        obj['degenerate_3d_tris_dropped'] = dropped_tris

    verts = positions.astype(np.float64).tolist()
    faces = faces_np.astype(np.uint32).tolist()
    mesh.from_pydata(verts, [], faces)
    mesh.validate(verbose=False)
    mesh.update()

    # UVs are loop data. from_pydata preserves the input triangle order, so the
    # flattened compact face array is the loop-source order for a triangle-only mesh.
    face_flat = faces_np.reshape(-1)
    # positions/uv/normals returned by compact_range are already compacted,
    # so loop lookup uses compact vertex ids directly rather than original ids.
    uv_layer = mesh.uv_layers.new(name='UV0')
    uv_blender = uv.copy()
    uv_blender[:, 1] = 1.0 - uv_blender[:, 1]
    tri_uv = uv_blender[faces_np].astype(np.float32)
    tri_uv[~np.isfinite(tri_uv)] = 0.0
    du1 = tri_uv[:, 1, 0] - tri_uv[:, 0, 0]
    dv1 = tri_uv[:, 1, 1] - tri_uv[:, 0, 1]
    du2 = tri_uv[:, 2, 0] - tri_uv[:, 0, 0]
    dv2 = tri_uv[:, 2, 1] - tri_uv[:, 0, 1]
    uv_area = np.abs(du1 * dv2 - dv1 * du2)
    bad_uv = ~np.isfinite(uv_area) | (uv_area < 1e-10)
    if np.any(bad_uv):
        # Nudge collapsed/zero-area UV triangles by 1e-4 so EFF_Blender's
        # orthogonalize_missing_tangents always gets a usable finite tangent.
        tri_uv[bad_uv, 1, 0] = tri_uv[bad_uv, 0, 0] + 1e-4
        tri_uv[bad_uv, 1, 1] = tri_uv[bad_uv, 0, 1]
        tri_uv[bad_uv, 2, 0] = tri_uv[bad_uv, 0, 0]
        tri_uv[bad_uv, 2, 1] = tri_uv[bad_uv, 0, 1] + 1e-4
        obj['degenerate_uv_tris_repaired'] = int(np.sum(bad_uv))
    loop_uv = tri_uv.reshape(-1)
    uv_layer.data.foreach_set('uv', loop_uv)
    uv_layer.active = True
    uv_layer.active_render = True

    extra_uvs = compact.get('extra_uvs') or {}
    uv_slots = [{
        'channel': 0,
        'layer': 'UV0',
        'dimension': 2,
        'zw': '',
    }]
    uv_dimensions = [2, 0, 0, 0, 0, 0, 0, 0]
    uv2 = extra_uvs.get(2)
    if uv2 is not None and len(uv2) == len(positions) and uv2.shape[1] >= 4:
        uv2_layer = mesh.uv_layers.new(name='UV2')
        loop_uv2 = uv2[:, :2][face_flat].reshape(-1).astype(np.float32)
        uv2_layer.data.foreach_set('uv', loop_uv2)
        zw_attr = mesh.attributes.new(name='UV2_ZW', type='FLOAT2', domain='POINT')
        zw_attr.data.foreach_set('vector', uv2[:, 2:4].reshape(-1).astype(np.float32))
        uv_slots.append({
            'channel': 2,
            'layer': 'UV2',
            'dimension': 4,
            'zw': 'UV2_ZW',
        })
        uv_dimensions[2] = 4
    mesh['author_uv_dimensions_json'] = json.dumps(uv_dimensions, separators=(',', ':'))
    mesh['eiem_uv_dimensions_json'] = json.dumps(uv_dimensions, separators=(',', ':'))
    mesh['author_uv_slots_json'] = json.dumps(uv_slots, separators=(',', ':'))

    # Import the encoded per-vertex normals as custom split normals. Blender
    # 4.1+ (including 5.x) writes them directly from vertices; the removed
    # create_normals_split() API must not be used here.
    try:
        mesh.polygons.foreach_set('use_smooth', np.ones(len(mesh.polygons), dtype=np.int8))
        n_arr = normals.astype(np.float32).copy()
        n_len = np.linalg.norm(n_arr, axis=1)
        bad_n = ~np.isfinite(n_len) | (n_len <= 1e-6)
        if np.any(bad_n):
            geom_n = np.empty((len(mesh.vertices), 3), dtype=np.float32)
            mesh.vertices.foreach_get('normal', geom_n.ravel())
            g_len = np.linalg.norm(geom_n, axis=1)
            for idx in np.flatnonzero(bad_n):
                if np.isfinite(g_len[idx]) and g_len[idx] > 1e-6:
                    n_arr[idx] = geom_n[idx] / g_len[idx]
                else:
                    n_arr[idx] = (0.0, 0.0, 1.0)
            obj['degenerate_normals_repaired'] = int(np.sum(bad_n))
        mesh.normals_split_custom_set_from_vertices(n_arr.tolist())
        mesh.update()
        cn = np.empty((len(mesh.loops), 3), dtype=np.float32)
        mesh.corner_normals.foreach_get('vector', cn.ravel())
        cn_len = np.linalg.norm(cn, axis=1)
        bad_c = ~np.isfinite(cn_len) | (cn_len <= 1e-6)
        if np.any(bad_c):
            for idx in np.flatnonzero(bad_c):
                poly_n = mesh.polygons[idx // 3].normal
                if math.isfinite(poly_n.length) and poly_n.length > 1e-6:
                    cn[idx] = (poly_n.x, poly_n.y, poly_n.z)
                else:
                    cn[idx] = (0.0, 0.0, 1.0)
            mesh.normals_split_custom_set(cn.tolist())
            mesh.update()
            obj['degenerate_corner_normals_repaired'] = int(np.sum(bad_c))
    except Exception as exc:
        obj['normal_import_warning'] = str(exc)

    if 'tangents' in buffers:
        from studio.pipeline.efmi.buffers import sanitize_authored_tangents
        from studio.pipeline.blender.export.transfer import record_normal_baseline
        frames = buffers['tangents'][src_ids].copy()
        if np.any(frames[:, 3]):
            frames[:, 0] *= -1
            src_n = n_arr if 'n_arr' in locals() else normals
            clean_n, clean_frames = sanitize_authored_tangents(src_n, frames)
            if np.any(clean_frames[:, 3]):
                for name, kind, field, values in (
                    ('Tangent', 'FLOAT_VECTOR', 'vector', clean_frames[:, :3]),
                    ('TangentSign', 'FLOAT', 'value', clean_frames[:, 3]),
                    ('SourceNormal', 'FLOAT_VECTOR', 'vector', clean_n),
                ):
                    attr = mesh.attributes.new(name=name, type=kind, domain='POINT')
                    attr.data.foreach_set(field, np.ascontiguousarray(values).ravel())
                record_normal_baseline(mesh)

    if material:
        obj.data.materials.append(material)

    blend_indices = compact['blend_indices']
    effective_bone_offset = int(comp.bone_index_offset or 0)
    if parsed is not None and not getattr(parsed, 'has_merged_skeleton', True):
        # Cross-IB draws borrow another component's blend buffer; their weights
        # index that provider's palette, not the consumer's palette.
        effective_bone_offset = resolve_draw_bone_offset(comp, draw, parsed.components)
    if effective_bone_offset:
        blend_indices = blend_indices.astype(np.uint32) + effective_bone_offset
    add_vertex_groups(obj, compact['weights'], blend_indices)
    if shape_keys:
        added = add_linear_shape_keys(obj, positions, src_ids, shape_keys)
        if added:
            obj['efmi_shape_keys'] = ','.join(added)
    set_custom_props(obj, draw, comp, str(buffers['blend_mode']), len(src_ids))
    if diffuse_variants:
        outputs = {resource.casefold() for resource in draw.runtime_texture_slots.values()}
        matched = outputs.intersection(diffuse_variants)
        if len(matched) == 1:
            obj['efmi_baked_diffuse_variants_json'] = json.dumps(diffuse_variants[next(iter(matched))])
    collection.objects.link(obj)
    dynamic_variables = set(getattr(parsed, 'dynamic_variables', set()) or ()) if parsed is not None else set()
    if not default_condition_visible(draw.conditions, defaults, dynamic_variables):
        obj.hide_set(True)
        obj['hidden_by_default_key_state'] = True

    return obj, len(src_ids), len(faces_np)


def clone_mesh_object(template_obj, draw, comp, buffers, collection, defaults, parsed=None,
                      unique_vertices=0, triangle_count=0, diffuse_variants=None):
    """Fast-path clone for repeated draws sharing identical buffer slice & bone palette."""
    condition_suffix = ''
    if draw.conditions:
        condition_suffix = '__' + '_'.join(
            x.replace('$', '').replace(' ', '').replace('==', '=') for x in draw.conditions
        )
    obj_name = safe_name(f"C{comp.component_id}_{draw.mesh_name}{condition_suffix}")
    obj = template_obj.copy()
    obj.data = template_obj.data.copy()
    obj.name = obj_name
    obj.data.name = obj_name
    for stale_key in (
        'efmi_ttl_alpha',
        'efmi_ttl_mask_channel',
        'efmi_runtime_texture_slots_json',
        'efmi_baked_diffuse_variants_json',
        'efmi_texture_overrides_json',
        'hidden_by_default_key_state',
    ):
        if stale_key in obj:
            del obj[stale_key]
    set_custom_props(obj, draw, comp, str(buffers['blend_mode']), unique_vertices)
    if diffuse_variants:
        outputs = {resource.casefold() for resource in draw.runtime_texture_slots.values()}
        matched = outputs.intersection(diffuse_variants)
        if len(matched) == 1:
            obj['efmi_baked_diffuse_variants_json'] = json.dumps(diffuse_variants[next(iter(matched))])
    collection.objects.link(obj)
    dynamic_variables = set(getattr(parsed, 'dynamic_variables', set()) or ()) if parsed is not None else set()
    if not default_condition_visible(draw.conditions, defaults, dynamic_variables):
        obj.hide_set(True)
        obj['hidden_by_default_key_state'] = True
    else:
        obj.hide_set(False)
    return obj, unique_vertices, triangle_count


def load_draw_shape_keys(mod_root, parsed):
    by_buffer = {}
    linear_keys = scan_linear_shape_keys(getattr(parsed, 'all_sections', None) or parsed.sections, parsed.resources)
    for lk in linear_keys:
        if lk.component is None or not lk.blend_filename or not lk.base_filename:
            continue
        try:
            delta = extract_linear_delta(mod_root / lk.base_filename, mod_root / lk.blend_filename)
        except Exception as exc:
            print(f'WARNING shape key {lk.part} comp{lk.component}: {exc}')
            continue
        base = (mod_root / lk.base_filename).resolve()
        by_buffer.setdefault(base, []).append((lk.part, lk.variable, delta))

    from studio.pipeline.efmi.packed_shapes import interpolated_draw_shapes, packed_draw_shapes
    for base, shape in packed_draw_shapes(mod_root, parsed.all_sections, parsed.resources):
        by_buffer.setdefault(base, []).append(shape)
    for base, shape in interpolated_draw_shapes(mod_root, parsed.all_sections, parsed.resources):
        by_buffer.setdefault(base, []).append(shape)
    return by_buffer


def main(argv: list[str] | None = None) -> int:
    mod_root, output_blend, preview_dir, manifest_path, diffuse_manifest = parse_args(argv)
    start = time.time()
    scene = reset_scene()
    parsed = parse_mod(mod_root)
    shapes_by_buffer = load_draw_shape_keys(mod_root, parsed)
    diffuse_variants = read_diffuse_variants(diffuse_manifest)

    root_col = new_collection('Zhuangfangyi Summer Collection - reconstructed')
    manifest = {
        'source': str(mod_root),
        'output_blend': str(output_blend),
        'key_swaps': parsed.key_swaps,
        'resources': {name: {'filename': res.filename, 'normalized_filename': res.normalized_filename} for name, res in parsed.resources.items()},
        'objects': [],
        'warnings': [],
        'notes': [
            'Geometry, UV0, encoded normals and numeric merged-skeleton vertex groups were reconstructed.',
            'Bone names, original skeleton hierarchy, exact material parameters and EFMITTL translucency are not present in the EFMI package.',
            'Hidden objects are variants whose simple swapkey condition is false at default persisted key state 0.',
        ],
    }

    failed_cids: set[int] = set()
    for cid, comp in sorted(parsed.components.items()):
        if not comp.draws:
            continue
        comp_col = new_collection(f'Component{cid}_{comp.hash or "unknown"}', root_col)

        buffer_cache = {}

        def buffers_for_draw(draw):
            resource_names = dict(comp.resources)
            resource_names.update(draw.resources or {})
            cache_key = tuple((key, resource_names.get(key, '')) for key in ('ib', 'vb0', 'vb1', 'vb2'))
            if cache_key not in buffer_cache:
                buffer_cache[cache_key] = load_mesh_buffers(mod_root, parsed, resource_names)
            return buffer_cache[cache_key]

        diffuse_res = comp.texture_refs.get('Diffuse')
        diffuse_file = None
        if diffuse_res and diffuse_res in parsed.resources:
            filename = parsed.resources[diffuse_res].normalized_filename
            if filename:
                diffuse_file = preview_dir / (Path(filename).stem + '.png')
        material = material_for(diffuse_res, diffuse_file)

        any_draw_has_tex = any(bool(d.texture_refs) for d in comp.draws)
        for draw_index, draw in enumerate(comp.draws):
            try:
                buffers = buffers_for_draw(draw)
                obj, unique_vertices, triangle_count = build_mesh_object(
                    draw, comp, buffers, comp_col, material, parsed.defaults, parsed=parsed,
                    shape_keys=shapes_by_buffer.get(Path(buffers['position_path'])),
                    diffuse_variants=diffuse_variants,
                )
                texture_meta = {}
                if any_draw_has_tex:
                    src_tex = dict(comp.texture_refs or {})
                    src_tex.update(draw.texture_refs or {})
                else:
                    src_tex = comp.texture_refs
                for kind, resource_name in (src_tex or {}).items():
                    resource = parsed.resources.get(resource_name)
                    if resource and resource.normalized_filename:
                        texture_meta[kind] = {'resource': resource_name, 'path': resource.normalized_filename}
                if texture_meta or any_draw_has_tex:
                    obj['efmi_texture_overrides_json'] = json.dumps(texture_meta, ensure_ascii=False, separators=(',', ':'))
                entry = {
                    'object': obj.name,
                    'component': cid,
                    'hash': comp.hash,
                    'mesh_name': draw.mesh_name,
                    'first': draw.first,
                    'count': draw.count,
                    'conditions': draw.conditions,
                    'triangles': triangle_count,
                    'unique_vertices': unique_vertices,
                    'commented_vertex_count': draw.commented_vertex_count,
                    'hidden_by_default_key_state': bool(obj.get('hidden_by_default_key_state', False)),
                }
                if draw.commented_vertex_count and draw.commented_vertex_count != unique_vertices:
                    entry['vertex_count_mismatch'] = True
                    manifest['warnings'].append(
                        f'{obj.name}: INI comment says {draw.commented_vertex_count} vertices, actual unique range vertices {unique_vertices}'
                    )
                manifest['objects'].append(entry)
                print(f'OBJECT {obj.name}: {triangle_count} tris, {unique_vertices} verts')
            except Exception as exc:
                failed_cids.add(cid)
                warning = f'Component{cid} draw {draw_index} {draw.mesh_name}: {exc}'
                print('WARNING', warning)
                manifest['warnings'].append(warning)

    scene['efmi_reconstruction_source'] = str(mod_root)
    scene['efmi_key_swaps_json'] = json.dumps(parsed.key_swaps, ensure_ascii=False, separators=(',', ':'))
    scene['efmi_defaults_json'] = json.dumps(parsed.defaults, ensure_ascii=False, separators=(',', ':'))
    scene['efmi_dynamic_variables_json'] = json.dumps(sorted(getattr(parsed, 'dynamic_variables', set()) or ()), ensure_ascii=False, separators=(',', ':'))
    scene['efmi_resources_json'] = json.dumps(manifest['resources'], ensure_ascii=False, separators=(',', ':'))
    scene['efmi_failed_components_json'] = json.dumps(sorted(failed_cids), separators=(',', ':'))
    scene['efmi_toggle_aliases_json'] = json.dumps(getattr(parsed, 'toggle_aliases', {}) or {}, ensure_ascii=False, separators=(',', ':'))
    scene['efmi_reconstruction_notes'] = manifest['notes'][0]
    scene['efmi_missing_for_full_restore'] = 'bone names/hierarchy, Unity asset identities, original material parameters, EFMITTL render semantics'

    output_blend.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(output_blend), check_existing=False)

    manifest['elapsed_seconds'] = round(time.time() - start, 3)
    manifest['object_count'] = len(manifest['objects'])
    manifest['triangle_count'] = sum(x['triangles'] for x in manifest['objects'])
    manifest['vertex_count_sum_across_split_objects'] = sum(x['unique_vertices'] for x in manifest['objects'])
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'SAVED {output_blend}')
    print(f'MANIFEST {manifest_path}')
    print(f'ELAPSED {manifest["elapsed_seconds"]}s')
    return 0


if __name__ == '__main__':
    main()
