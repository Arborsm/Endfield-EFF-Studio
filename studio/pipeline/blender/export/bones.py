"""Bone-source JSON metadata helpers."""
from __future__ import annotations

import json
from typing import Any


def json_prop(owner: Any, key: str, default: Any) -> Any:
    """Decode a JSON custom property on ``owner``, returning ``default`` on error."""
    try:
        value = json.loads(owner.get(key, ''))
    except (TypeError, ValueError):
        return default
    return value


def normalized_donors(values: Any, addon: Any) -> list[tuple[str, str, int]]:
    """Normalize and deduplicate 3-tuple ``(path, asset, index)`` bone donors."""
    try:
        return list(addon._unique_source_donors(values))
    except AttributeError:
        donors: list[tuple[str, str, int]] = []
        for value in values or []:
            if isinstance(value, (list, tuple)) and len(value) == 3:
                donor = (str(value[0]), str(value[1]), int(value[2]))
                if (
                    donor[0]
                    and donor[1]
                    and donor[2] >= 0
                    and donor not in donors
                ):
                    donors.append(donor)
        return donors


def official_slot_donor(
    off: Any, local_index: int, addon: Any
) -> list[tuple[str, str, int]]:
    """Return the official bone-source donor list for ``local_index`` on ``off``."""
    candidates = json_prop(off, 'eiem_bone_source_candidates_json', [])
    if isinstance(candidates, list) and 0 <= local_index < len(candidates):
        donors = normalized_donors(candidates[local_index], addon)
        if donors:
            return donors
    sources = json_prop(off, 'eiem_bone_sources_json', [])
    if isinstance(sources, list) and 0 <= local_index < len(sources):
        donors = normalized_donors([sources[local_index]], addon)
        if donors:
            return donors
    target_path = str(
        off.data.get('eiem_target_path', off.data.get('eiem_source', ''))
    )
    target_asset = str(
        off.data.get('eiem_target_asset', off.data.get('eiem_asset', off.name))
    )
    if target_path and target_asset:
        return [(target_path, target_asset, int(local_index))]
    return []


def object_bone_source_catalog(
    obj: Any,
    arm: Any,
    addon: Any,
    slot_donors: dict[str, list[tuple[str, str, int]]],
) -> dict[str, list[tuple[str, str, int]]]:
    """Bone-source donors for ``obj``, preserving EFMI merged-slot origin."""
    if arm is None:
        return {}
    try:
        catalog = dict(addon._source_candidates_for_object(obj, arm) or {})
    except (AttributeError, KeyError, RuntimeError, TypeError, ValueError):
        catalog = {}
    group_slots = json_prop(obj, 'efmi_vertex_group_bone_slots_json', {})
    group_paths = json_prop(obj, 'eiem_vertex_group_bone_paths_json', {})
    if not isinstance(group_slots, dict):
        group_slots = {}
    if not isinstance(group_paths, dict):
        group_paths = {}
    for group in obj.vertex_groups:
        slot = group_slots.get(group.name)
        path = group_paths.get(group.name)
        donors = slot_donors.get(str(slot)) if slot is not None else None
        if path and donors:
            catalog[str(path)] = donors
    return catalog
