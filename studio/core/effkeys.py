"""Qt-free EFF hotkey validation, formatting, and default-key resolution.

Historically these lived in studio/gui/keymap.py next to the Qt key-event
mapping. The RPC backend needs them without pulling PySide6, so the pure
logic lives here; the GUI module re-exports it and keeps only the Qt glue.
"""
from __future__ import annotations

import re
from typing import Any

EFF_SPECIAL_KEYS = {
    'INSERT', 'DELETE', 'HOME', 'END', 'PAGEUP', 'PAGEDOWN',
    'LEFT', 'RIGHT', 'UP', 'DOWN', 'SPACE', 'ENTER', 'ESC',
    'TAB', 'BACKSPACE', 'CAPSLOCK', 'TILDE',
    'NUMPADPLUS', 'NUMPADMINUS', 'NUMPADMULTIPLY',
    'NUMPADDIVIDE', 'NUMPADDECIMAL',
}


def validate_eff_key(raw: str) -> str | None:
    """Validate and normalize a hotkey string using EFF_Blender's exact vocabulary."""
    parts = [p.strip().upper() for p in re.split(r'[\s+]+', str(raw or '').strip()) if p.strip()]
    if not parts:
        return None
    modifiers = parts[:-1]
    if any(m not in {'CTRL', 'SHIFT', 'ALT'} for m in modifiers):
        return None
    if len(set(modifiers)) != len(modifiers):
        return None
    key = parts[-1]
    if not (
        re.fullmatch(r'[A-Z0-9]', key)
        or re.fullmatch(r'NUMPAD[0-9]', key)
        or key in EFF_SPECIAL_KEYS
        or re.fullmatch(r'F(?:[1-9]|1[0-9]|2[0-4])', key)
    ):
        return None
    ordered = [m for m in ('CTRL', 'SHIFT', 'ALT') if m in modifiers]
    return '+'.join(ordered + [key])


def format_eff_key_display(key: str) -> str:
    """Format canonical EFF key (e.g. CTRL+I -> Ctrl+I) like the in-game panel."""
    if not key:
        return ''
    nice = {'CTRL': 'Ctrl', 'SHIFT': 'Shift', 'ALT': 'Alt'}
    return '+'.join(nice.get(p, p) for p in key.split('+'))


def resolve_default_eff_keys(switches: list[dict[str, Any]]) -> None:
    """Mirror the Blender export entry's exact variable ordering and F4..F24 fallback."""
    def var_order(item: dict[str, Any]) -> int:
        m = re.search(r'(\d+)$', item['variable'])
        return int(m.group(1)) if m else 9999

    used: set[str] = set()
    for item in sorted(switches, key=var_order):
        raw = item.get('source_key', '')
        valid = validate_eff_key(raw)
        if valid and valid not in used:
            used.add(valid)
            item['default_eff_key'] = valid
            item['key_auto_mapped'] = False
            continue
        assigned = ''
        for idx in range(4, 25):
            fb = f'F{idx}'
            if fb not in used:
                used.add(fb)
                assigned = fb
                break
        item['default_eff_key'] = assigned or 'F4'
        item['key_auto_mapped'] = True
