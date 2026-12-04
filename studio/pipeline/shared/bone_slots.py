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


def _scan_pool_assignments(
    lines, off_pool: str, cnt_pool: str
) -> dict[int, dict[str, int]]:
    """Scan straight-line pool writes ``$<pool>[$var] = N`` tracking int vars.

    EFMI merged-skeleton initialization is linear initialization code: a scalar
    variable holds the component id and the offsets/counts pools are written
    back to back.  Pool *names* differ per mod (``Pool003``/``Pool002`` in
    Tangtang's v1 INIs, semantic names in newer ones), so the caller resolves
    them from the ``Input_MergedSkeleton_*`` bindings first.
    """
    off_re = re.compile(
        r'^\$?' + re.escape(off_pool) + r'\[\$?(\w+)\]\s*=\s*(\d+)\s*$'
    )
    cnt_re = re.compile(
        r'^\$?' + re.escape(cnt_pool) + r'\[\$?(\w+)\]\s*=\s*(\d+)\s*$'
    )
    variables: dict[str, int] = {}
    out: dict[int, dict[str, int]] = {}

    def resolve_index(token: str) -> int | None:
        if token.isdigit():
            return int(token)
        return variables.get(token)

    for raw in lines:
        s = raw.strip()
        m = _ASSIGN_RE.match(s)
        if m:
            variables[m.group(1)] = int(m.group(2))
            continue
        m = off_re.match(s)
        if m:
            idx = resolve_index(m.group(1))
            if idx is not None:
                out.setdefault(idx, {})['offset'] = int(m.group(2))
            continue
        m = cnt_re.match(s)
        if m:
            idx = resolve_index(m.group(1))
            if idx is not None:
                out.setdefault(idx, {})['count'] = int(m.group(2))
            continue
    return out


_INPUT_OFF_RE = re.compile(
    r'^Pool\\EFMIv1\\Input_MergedSkeleton_Component_VertexGroupOffsets\s*=\s*ref\s+(\S+)'
)
_INPUT_CNT_RE = re.compile(
    r'^Pool\\EFMIv1\\Input_MergedSkeleton_Component_VertexGroupCounts\s*=\s*ref\s+(\S+)'
)


def scan_merged_skeleton_ranges(sections) -> dict[int, tuple[int, int]]:
    """Sections-level merged-skeleton range scan shared by parser/postprocess."""
    def finalize(out: dict[int, dict[str, int]]) -> dict[int, tuple[int, int]]:
        return {
            comp_id: (vals['offset'], vals['count'])
            for comp_id, vals in out.items()
            if 'offset' in vals and 'count' in vals
        }

    by_name = {}
    for section in sections:
        by_name.setdefault(section.name, section)

    sec = by_name.get('CommandListInitializeMergedSkeleton')
    if sec:
        classic = _scan_pool_assignments(
            sec.lines,
            'Pool_MergedSkeleton_Component_VertexGroupOffsets',
            'Pool_MergedSkeleton_Component_VertexGroupCounts',
        )
        if classic:
            return finalize(classic)

    off_pool = cnt_pool = None
    for section in sections:
        for raw in section.lines:
            s = raw.strip()
            if off_pool is None:
                m = _INPUT_OFF_RE.match(s)
                if m:
                    off_pool = m.group(1).lstrip('$')
            if cnt_pool is None:
                m = _INPUT_CNT_RE.match(s)
                if m:
                    cnt_pool = m.group(1).lstrip('$')
        if off_pool and cnt_pool:
            break
    if not off_pool or not cnt_pool:
        return {}
    out: dict[int, dict[str, int]] = {}
    for section in sections:
        found = _scan_pool_assignments(section.lines, off_pool, cnt_pool)
        for idx, vals in found.items():
            out.setdefault(idx, {}).update(vals)
    return finalize(out)


def parse_merged_skeleton_ranges(parsed: Any) -> dict[int, tuple[int, int]]:
    """Extract ``{efmi_component_id: (global_offset, slot_count)}`` from INI."""
    sections = list(getattr(parsed, 'all_sections', None) or getattr(parsed, 'sections', []))
    return scan_merged_skeleton_ranges(sections)


def infer_split_bone_donor_components(
    parsed: Any,
    catalog_components: Mapping[str, Mapping[str, Any]],
    matched_catalog_components: Mapping[int, Mapping[str, Any]],
) -> dict[int, dict[str, Any]]:
    """Infer bone donors for hash-unknown EFMI components split from one native mesh.

    EFMI/XXMI split replacements keep ``match_first_index``/``match_index_count``
    for each custom entry point.  When those intervals exactly tile a native
    component's original index buffer and every split part has the same merged
    palette width as that native component, their merged bone ranges are copies
    of the native palette even though the custom draw hashes cannot be matched.
    """
    ranges = parse_merged_skeleton_ranges(parsed)
    if not ranges:
        return {}
    matched_ids = {int(cid) for cid in matched_catalog_components}
    unmatched_ids = [cid for cid in sorted(ranges) if cid not in matched_ids]
    if not unmatched_ids:
        return {}

    candidates_by_native: dict[int, dict[tuple[int, int], list[int]]] = {}
    native_by_id: dict[int, Mapping[str, Any]] = {}
    for raw_nid, native in catalog_components.items():
        try:
            nid = int(raw_nid)
            total = int(native.get('original_index_count') or 0)
        except (TypeError, ValueError):
            continue
        bone_count = len(native.get('bone_names') or [])
        if total <= 0 or bone_count <= 0:
            continue
        native_by_id[nid] = native
        for efmi_cid in unmatched_ids:
            comp = parsed.components.get(efmi_cid)
            if comp is None:
                continue
            first = getattr(comp, 'match_first_index', None)
            count = getattr(comp, 'match_index_count', None)
            if first is None or count is None:
                continue
            first = int(first)
            count = int(count)
            if first < 0 or count <= 0 or first + count > total:
                continue
            if int(ranges[efmi_cid][1]) != bone_count:
                continue
            candidates_by_native.setdefault(nid, {}).setdefault((first, count), []).append(efmi_cid)

    def exact_cover(intervals: list[tuple[int, int]], total: int) -> tuple[tuple[int, int], ...] | None:
        by_start: dict[int, list[tuple[int, int]]] = {}
        for interval in intervals:
            by_start.setdefault(interval[0], []).append(interval)
        memo: dict[int, tuple[tuple[int, int], ...] | None] = {}

        def search(pos: int) -> tuple[tuple[int, int], ...] | None:
            if pos == total:
                return ()
            if pos > total or pos in memo:
                return memo.get(pos)
            result = None
            for interval in sorted(by_start.get(pos, ()), key=lambda item: item[1], reverse=True):
                rest = search(pos + interval[1])
                if rest is not None:
                    result = (interval, *rest)
                    break
            memo[pos] = result
            return result

        return search(0)

    votes: dict[int, set[int]] = {}
    for nid, by_interval in candidates_by_native.items():
        native = native_by_id[nid]
        total = int(native.get('original_index_count') or 0)
        cover = exact_cover(sorted(by_interval), total)
        if cover is None:
            continue
        for interval in cover:
            for efmi_cid in by_interval[interval]:
                votes.setdefault(efmi_cid, set()).add(nid)

    inferred: dict[int, dict[str, Any]] = {}
    for efmi_cid, native_ids in sorted(votes.items()):
        if len(native_ids) != 1:
            continue
        nid = next(iter(native_ids))
        entry = dict(native_by_id[nid])
        entry['id'] = nid
        entry['efmi_cid'] = efmi_cid
        entry['inferred_bone_donor'] = True
        inferred[efmi_cid] = entry
    return inferred


def resolve_slot_map_from_catalog(
    parsed: Any,
    matched_catalog_components: Mapping[int, Mapping[str, Any]],
    catalog_components: Mapping[str, Mapping[str, Any]] | None = None,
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

    donor_components = (
        infer_split_bone_donor_components(parsed, catalog_components, matched_catalog_components)
        if catalog_components else {}
    )
    slot_components: dict[int, Mapping[str, Any]] = {**donor_components, **matched_catalog_components}

    global_slots: dict[int, dict[str, Any]] = {}
    components_out: dict[int, dict[str, Any]] = {}
    warnings: list[str] = []

    for efmi_cid, offset, count in range_items:
        cat_comp = slot_components.get(efmi_cid)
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
        'inferred_bone_donors': {
            cid: {
                'catalog_component': int(entry['id']),
                'mesh_name': str(entry.get('mesh_name') or ''),
            }
            for cid, entry in sorted(donor_components.items())
        },
    }
