"""Key/switch section collection for EFMI mods."""
from __future__ import annotations

import re

from studio.pipeline.efmi.model import IniSection


def _command_cycle(section: IniSection) -> tuple[str, list[int]] | None:
    """Recognize a closed if/elif/else cycle that writes one scalar."""
    lines = [line.partition(';')[0].strip() for line in section.lines]
    lines = [line for line in lines if line]
    if len(lines) < 5 or lines[-1].casefold() != 'endif':
        return None
    variable = ''
    transitions: dict[int, int] = {}
    for index in range(0, len(lines) - 2, 2):
        branch = lines[index]
        write = re.fullmatch(r'(\$[\\\w]+)\s*=\s*(-?\d+)', lines[index + 1])
        if not write:
            return None
        variable = variable or write[1]
        if write[1] != variable:
            return None
        if branch.casefold() == 'else' and index == len(lines) - 3:
            wrap = int(write[2])
            break
        keyword = 'if' if index == 0 else 'elif'
        match = re.fullmatch(keyword + r'\s+' + re.escape(variable) + r'\s*==\s*(-?\d+)', branch, re.I)
        if not match or int(match[1]) in transitions:
            return None
        transitions[int(match[1])] = int(write[2])
    else:
        return None
    values = []
    state = wrap
    while state in transitions and state not in values:
        values.append(state)
        state = transitions[state]
    if len(values) != len(transitions) or state in values or not values:
        return None
    return variable, [*values, state]


def collect_key_swaps(sections: list[IniSection]) -> dict[str, dict]:
    key_swaps: dict[str, dict] = {}
    commands: dict[str, list[IniSection]] = {}
    for section in sections:
        if section.name.casefold().startswith('commandlist'):
            commands.setdefault(section.name.casefold(), []).append(section)
    for section in sections:
        if not section.name.startswith('Key'):
            continue
        variables = [key for key in section.kv if key.startswith('$')]
        command = commands.get(section.kv.get('run', '').strip().casefold(), [])
        if not variables and len(command) == 1:
            cycle = _command_cycle(command[0])
            if cycle:
                variable, values = cycle
                key_swaps[variable] = {
                    'section': section.name, 'key': section.kv.get('key', ''),
                    'type': 'cycle', 'condition': section.kv.get('condition', ''),
                    'values': values,
                }
        for variable in variables:
            raw_values = section.kv.get(variable, '')
            values = []
            for item in raw_values.split(','):
                item = item.strip()
                if not item:
                    continue
                try:
                    values.append(int(float(item)))
                except ValueError:
                    pass
            existing = key_swaps.get(variable)
            if existing and existing['type'].casefold() == section.kv.get('type', '').casefold() == 'cycle':
                # A menu button may select a single state of a keyboard cycle.
                # Preserve the cycle's order and hotkey regardless of INI order.
                previous = existing['values']
                if len(values) <= 1 or (len(previous) > 1 and set(values) <= set(previous)):
                    existing['values'] = list(dict.fromkeys([*previous, *values]))
                    continue
                values = list(dict.fromkeys([*values, *previous]))
            key_swaps[variable] = {
                'section': section.name,
                'key': section.kv.get('key', ''),
                'type': section.kv.get('type', ''),
                'condition': section.kv.get('condition', ''),
                'values': values,
            }
    return key_swaps
