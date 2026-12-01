"""Pure-Python EFMI merged-skeleton range parsing and native bone-slot resolution.

Used by both the EFF Blender pipeline and the standalone pure-Python BEM
converter without requiring ``bpy`` or ``eiem_format``.
"""
from __future__ import annotations

import re
from typing import Any, Mapping


_ASSIGN_RE = re.compile(r'^\$(\w+)\s*=\s*(\d+)$')
_OFF_RE = re.compile(r'^\$Pool_MergedSkeleton_Component_VertexGroupOffsets\[\$?(\w+)\]\s*=\s*(\d+)')
_CNT_RE = re.compile(r'^\$Pool_MergedSkeleton_Component_VertexGroupCounts\[\$?(\w+)\]\s*=\s*(\d+)')


def parse_merged_skeleton_ranges(parsed: Any) -> dict[int, tuple[int, int]]:
    """Extract ``{efmi_component_id: (global_offset, slot_count)}`` from INI."""
    sec = parsed.section('CommandListInitializeMergedSkeleton')
    if not sec:
        return {}
    cid: int | None = None
    out: dict[int, dict[str, int]] = {}
    for raw in sec.lines:
        s = raw.strip()
        m = _ASSIGN_RE.match(s)
        if m and m.group(1) in ('component_id', 'cmp_id'):
            cid = int(m.group(2))
            continue
        m = _OFF_RE.match(s)
        if m:
            idx = int(m.group(1)) if m.group(1).isdigit() else cid
            if idx is not None:
                out.setdefault(idx, {})['offset'] = int(m.group(2))
            continue
        m = _CNT_RE.match(s)
        if m:
            idx = int(m.group(1)) if m.group(1).isdigit() else cid
            if idx is not None:
                out.setdefault(idx, {})['count'] = int(m.group(2))
            continue
    return {
        comp_id: (vals['offset'], vals['count'])
        for comp_id, vals in out.items()
        if 'offset' in vals and 'count' in vals
    }


def resolve_slot_map_from_catalog(
    parsed: Any,
    matched_catalog_components: Mapping[int, Mapping[str, Any]],
) -> dict[str, Any]:
    """Map EFMI global bone slots to native BEM catalog ``{component, index, name}``.

    ``matched_catalog_components`` maps ``efmi_cid -> catalog_component_dict``
    where each catalog component carries ``id`` (native component id),
    ``mesh_name`` and ``bone_names`` (list[str] in native palette order).
    """
    ranges = parse_merged_skeleton_ranges(parsed)
    has_merged = bool(getattr(parsed, 'has_merged_skeleton', bool(ranges)))

    if ranges:
        range_items: list[tuple[int, int, int | None]] = [
            (cid, ranges[cid][0], ranges[cid][1]) for cid in sorted(ranges)
        ]
        next_extra = max((off + cnt for _, off, cnt in range_items), default=0)
        next_extra = ((next_extra // 4096) + 1) * 4096
        for cid, comp in sorted(parsed.components.items()):
            if cid not in ranges and not comp.draws and not getattr(comp, 'cpu_posed', False):
                range_items.append((cid, next_extra, None))
                next_extra += 4096
    else:
        range_items = [
            (cid, int(getattr(comp, 'bone_index_offset', 0) or 0), None)
            for cid, comp in sorted(parsed.components.items())
        ]

    global_slots: dict[int, dict[str, Any]] = {}
    components_out: dict[int, dict[str, Any]] = {}
    warnings: list[str] = []

    for efmi_cid, offset, count in range_items:
        cat_comp = matched_catalog_components.get(efmi_cid)
        if cat_comp is None:
            warnings.append(f'efmi component {efmi_cid}: not matched to any catalog component')
            continue
        bone_names = list(cat_comp.get('bone_names') or [])
        native_cid = int(cat_comp['id'])
        if count is None:
            count = len(bone_names)
        if len(bone_names) < count:
            warnings.append(
                f'efmi component {efmi_cid} (catalog {native_cid}): '
                f'native palette ({len(bone_names)}) shorter than merged range ({count})'
            )
            count = len(bone_names)
        elif count < len(bone_names):
            warnings.append(
                f'efmi component {efmi_cid} (catalog {native_cid}): '
                f'merged range ({count}) shorter than native palette ({len(bone_names)}); using prefix slots'
            )

        comp_slots: dict[int, dict[str, Any]] = {}
        for local_idx in range(count):
            bone_name = str(bone_names[local_idx])
            gslot = offset + local_idx
            entry = {
                'efmi_component': efmi_cid,
                'component': native_cid,
                'index': local_idx,
                'name': bone_name,
            }
            if has_merged:
                if gslot in global_slots:
                    prev = global_slots[gslot]
                    raise RuntimeError(
                        f'bone slot collision: global slot {gslot} claimed by '
                        f'efmi Component {prev["efmi_component"]} and Component {efmi_cid}'
                    )
                global_slots[gslot] = entry
            comp_slots[gslot] = entry

        components_out[efmi_cid] = {
            'efmi_component': efmi_cid,
            'catalog_component': native_cid,
            'mesh_name': str(cat_comp.get('mesh_name') or ''),
            'offset': offset,
            'count': count,
            'palette_count': len(bone_names),
            'slots': comp_slots,
        }

    return {
        'has_merged_skeleton': has_merged,
        'global_slots': global_slots,
        'components': components_out,
        'warnings': warnings,
    }
