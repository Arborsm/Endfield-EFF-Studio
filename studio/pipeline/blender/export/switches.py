"""EFF switch collection construction for reconstructed EFMI exports."""
from __future__ import annotations

import json
import re
from typing import Any

try:
    import bpy
except ImportError:  # pragma: no cover - imported outside Blender
    bpy = None  # type: ignore[assignment]

from studio.core.effkeys import (
    allocate_switch_key,
    allocate_switch_label,
    switch_order,
)
from studio.pipeline.efmi.switch_states import (
    intersect_switch_conditions,
    switch_states,
)


def object_switch_membership(
    obj: Any,
    switchable: dict[str, Any],
    use_colors: bool,
) -> dict[str, tuple[int, ...]] | None:
    """Intersect draw and colour switch conditions for ``obj``."""
    conditions = list(switchable.get(obj.name, ()))
    if use_colors:
        if obj.get('efmi_colour_conditions_json'):
            conditions.extend(
                json.loads(obj['efmi_colour_conditions_json']).items()
            )
        elif obj.get('efmi_colour_variable'):
            conditions.append((
                str(obj['efmi_colour_variable']),
                int(obj.get('efmi_colour_option', 0)),
            ))
    return intersect_switch_conditions(conditions)


def create_efmi_switch_collections(
    objects: list[Any],
    switchable: dict[str, Any],
    use_efmi_color_switches: bool,
    key_swaps: dict[str, Any],
    efmi_defaults: dict[str, int],
    switch_overrides: Any,
    validate_key: Any,
    output_name: str,
) -> list[dict[str, Any]]:
    """Create ``EFF Switches`` collections for all switchable EFMI objects."""
    del output_name
    by_variable: dict[str, dict[int, list[Any]]] = {}
    for obj in sorted(objects, key=lambda item: item.name):
        membership = object_switch_membership(
            obj, switchable, use_efmi_color_switches
        )
        if membership is None:
            raise ValueError(
                'unreachable object in switch collection: ' + obj.name
            )
        for variable, values in membership.items():
            for state_value in values:
                by_variable.setdefault(variable, {}).setdefault(
                    state_value, []
                ).append(obj)
    if not by_variable:
        return []

    root = next(
        (
            collection
            for collection in bpy.context.scene.collection.children
            if collection.get('eiem_switch_root')
        ),
        None,
    )
    if root is None:
        root = bpy.data.collections.new('EFF Switches')
        root['eiem_switch_root'] = True
        bpy.context.scene.collection.children.link(root)

    used_keys: set[str] = set()
    switch_info: list[dict[str, Any]] = []
    for variable in sorted(by_variable, key=switch_order):
        states_by_value = by_variable[variable]
        info = key_swaps.get(variable, {})
        values, default = switch_states(
            variable, info.get('values', []), states_by_value, efmi_defaults
        )
        override = (
            switch_overrides.get(variable, {})
            if isinstance(switch_overrides, dict)
            else {}
        )
        key = allocate_switch_key(
            override.get('key') or info.get('key', ''), used_keys, validate_key
        )
        raw_label = str(
            override.get('label') or override.get('name') or ''
        ).strip()
        raw_label = re.sub(r'[\r\n=]+', ' ', raw_label).strip()
        label = col_name = allocate_switch_label(
            variable, bpy.data.collections, raw_label
        )
        group = bpy.data.collections.new(col_name)
        group['eiem_switch_group'] = True
        group['eiem_key'] = key
        group['eiem_label'] = label
        root.children.link(group)
        states = {}
        for value in values:
            state = bpy.data.collections.new(f'value{value}')
            state['eiem_switch_state'] = True
            state['eiem_state_value'] = value
            state['eiem_default'] = value == default
            group.children.link(state)
            states[value] = state
        group['eiem_next_state'] = max(values) + 1
        for value, objs in states_by_value.items():
            if value not in states:
                continue
            for obj in objs:
                if obj.name not in group.objects:
                    group.objects.link(obj)
                if obj.name not in states[value].objects:
                    states[value].objects.link(obj)
        switch_info.append({
            'variable': variable,
            'group': group.name,
            'key': key,
            'label': label,
            'source_key': info.get('key', ''),
            'values': values,
            'default': default,
            'states': {
                str(value): [o.name for o in states[value].objects]
                for value in values
            },
        })
    return switch_info
