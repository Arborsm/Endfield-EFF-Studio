"""Key/switch section collection for EFMI mods."""
from __future__ import annotations

from studio.pipeline.efmi.model import IniSection


def collect_key_swaps(sections: list[IniSection]) -> dict[str, dict]:
    key_swaps: dict[str, dict] = {}
    for section in sections:
        if not section.name.startswith('Key'):
            continue
        variables = [key for key in section.kv if key.startswith('$')]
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
            key_swaps[variable] = {
                'section': section.name,
                'key': section.kv.get('key', ''),
                'type': section.kv.get('type', ''),
                'condition': section.kv.get('condition', ''),
                'values': values,
            }
    return key_swaps
