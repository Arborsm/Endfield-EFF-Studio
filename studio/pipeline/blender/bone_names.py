"""Rename numeric EFMI merged-skeleton vertex groups to real bone leaf names.

Writes a new .blend; does not overwrite the geometry-only reconstruction.
Run:
blender -b input.blend --python studio/pipeline/blender/bone_names.py -- bone-map.json output.blend
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any


def main(argv: list[str] | None = None) -> int:
    """Map ``vg_<slot>`` vertex groups onto official EFF bone leaf names."""
    import bpy

    if argv is None:
        args = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []
    else:
        args = list(argv)
    if len(args) < 2:
        raise SystemExit(
            'usage: studio/pipeline/blender/bone_names.py -- '
            '<bone_map_json> <output_blend>'
        )
    map_path = Path(args[0])
    out_path = Path(args[1])
    slot_map = json.loads(map_path.read_text(encoding='utf-8'))
    components = {int(k): v for k, v in slot_map['components'].items()}
    renamed_objects = 0
    renamed_groups = 0
    warnings: list[str] = []

    for obj in bpy.data.objects:
        if obj.type != 'MESH' or 'efmi_component' not in obj:
            continue
        cid = int(obj['efmi_component'])
        comp = components.get(cid)
        if not comp:
            warnings.append(f'{obj.name}: no component mapping for {cid}')
            continue
        if 'boss_rows' in comp:
            from studio.pipeline.blender.reconstruct import apply_boss_palette

            apply_boss_palette(obj, slot_map, comp)
        off = int(comp['offset'])
        count = int(comp['count'])
        slots = comp['slots']
        group_paths: dict[str, str] = {}
        used_paths: set[str] = set()
        bad: list[str] = []
        # Build the complete source compact palette in local slot order for
        # future EFF binding.
        palette = [''] * count
        for _global_slot, info in slots.items():
            local = int(info['local_index'])
            if 0 <= local < count:
                palette[local] = info['path']
        # Merged Skeleton slots are global: a component may reference bones from
        # another component's palette segment (e.g. cloth using body bones).
        global_slots: dict[str, Any] = {}
        slot_component: dict[str, int] = {}
        slot_collisions: list[tuple[str, int, int]] = []
        for component_id, ce in sorted(components.items()):
            for global_slot, sinfo in ce['slots'].items():
                gs = str(global_slot)
                if gs in global_slots:
                    slot_collisions.append(
                        (gs, slot_component[gs], component_id)
                    )
                global_slots[gs] = sinfo
                slot_component[gs] = component_id
        if slot_collisions:
            raise RuntimeError(
                f'slot_map has {len(slot_collisions)} colliding global bone '
                f'slots (first 5: {slot_collisions[:5]})'
            )
        group_slots: dict[str, int] = {}
        group_components: dict[str, int] = {}
        entries: list[dict[str, Any]] = []
        for group in list(obj.vertex_groups):
            if not group.name.startswith('vg_'):
                continue
            try:
                slot = int(group.name[3:])
            except ValueError:
                continue
            info = global_slots.get(str(slot))
            if not info:
                bad.append(group.name)
                continue
            entries.append({
                'group': group,
                'slot': slot,
                'info': info,
                'component': slot_component.get(str(slot), cid),
            })

        # Several component palettes can contain the exact same skeleton bone.
        # A draw may reference more than one of those duplicate merged-skeleton
        # slots. Blender cannot represent them as two groups with the same name,
        # and EFF skinning does not benefit from duplicate bone entries, so
        # merge weights by exact bone path. Distinct paths that merely share a
        # leaf still receive a deterministic suffix.
        path_names: dict[str, str] = {}
        assigned_names: set[str] = set()
        for entry in entries:
            path = entry['info']['path']
            if path in path_names:
                entry['target_name'] = path_names[path]
                continue
            leaf = entry['info']['leaf']
            name = leaf
            num = 2
            while name in assigned_names:
                name = f'{leaf}.{num:03d}'
                num += 1
            path_names[path] = name
            assigned_names.add(name)
            entry['target_name'] = name

        entries_by_name: dict[str, list[dict[str, Any]]] = {}
        for entry in entries:
            entries_by_name.setdefault(entry['target_name'], []).append(entry)

        for target_name, group_entries in entries_by_name.items():
            ordered = sorted(
                group_entries,
                key=lambda item: 0 if item['component'] == cid else 1,
            )
            canonical = ordered[0]
            if len(group_entries) == 1:
                group = group_entries[0]['group']
                group.name = target_name
            else:
                group_indices = {
                    item['group'].index for item in group_entries
                }
                weights_by_vertex: dict[int, float] = {}
                for vertex in obj.data.vertices:
                    total = 0.0
                    for element in vertex.groups:
                        if element.group in group_indices:
                            total += element.weight
                    if total > 0.0:
                        weights_by_vertex[vertex.index] = min(total, 1.0)
                for item in group_entries:
                    obj.vertex_groups.remove(item['group'])
                group = obj.vertex_groups.new(name=target_name)
                batches: dict[int, list[int]] = {}
                for vertex_index, weight in weights_by_vertex.items():
                    weight_u16 = max(
                        0, min(65535, int(round(weight * 65535.0)))
                    )
                    if weight_u16:
                        batches.setdefault(weight_u16, []).append(vertex_index)
                for weight_u16, vertex_ids in sorted(batches.items()):
                    group.add(vertex_ids, weight_u16 / 65535.0, 'REPLACE')

            actual_name = group.name
            path = canonical['info']['path']
            group_paths[actual_name] = path
            group_slots[actual_name] = canonical['slot']
            group_components[actual_name] = canonical['component']
            used_paths.add(path)
            renamed_groups += 1
        if bad:
            warnings.append(
                f'{obj.name}: slots outside component range: {bad}'
            )
        obj['efmi_merged_skeleton_offset'] = off
        obj['efmi_merged_skeleton_count'] = count
        obj['eiem_bone_paths_json'] = json.dumps(
            palette, separators=(',', ':')
        )
        obj['eiem_vertex_group_bone_paths_json'] = json.dumps(
            group_paths, separators=(',', ':')
        )
        obj['efmi_vertex_group_bone_slots_json'] = json.dumps(
            group_slots, separators=(',', ':')
        )
        obj['efmi_vertex_group_bone_components_json'] = json.dumps(
            group_components, separators=(',', ':')
        )
        obj['reconstruction_status'] = (
            'geometry_uv_normals_named_vertex_groups_no_armature'
        )
        renamed_objects += 1

    bpy.context.scene['efmi_bone_slot_map'] = str(map_path)
    bpy.context.scene['reconstruction_bone_mapping'] = (
        'numeric merged slots mapped to official EFF bone paths; '
        'armature not created yet'
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(
        filepath=str(out_path), check_existing=False
    )
    print(
        f'RENAMED objects={renamed_objects} groups={renamed_groups} '
        f'output={out_path}'
    )
    for warning in warnings:
        print('WARNING', warning)
    return 0


if __name__ == '__main__':
    main()
