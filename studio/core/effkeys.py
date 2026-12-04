"""Qt-free EFF hotkey validation, formatting, and default-key resolution."""
from __future__ import annotations

import re
from typing import Any

from studio.pipeline.efmi.keymap import split_key_chord

#: Exact special-key vocabulary accepted by ``reference/upstream/EFF/src/eiem_keys.h``
#: and ``EFF_Blender`` (``eiem_blender_controls.validate_switch_key`` /
#: ``author_format3._key_chord``).
EFF_SPECIAL_KEYS = frozenset({
    'INSERT',
    'DELETE',
    'HOME',
    'END',
    'PAGEUP',
    'PAGEDOWN',
    'LEFT',
    'RIGHT',
    'UP',
    'DOWN',
    'SPACE',
    'ENTER',
    'ESC',
    'TAB',
    'BACKSPACE',
    'CAPSLOCK',
    'TILDE',
    '/',
    'SLASH',
    'NUMPADPLUS',
    'NUMPADMINUS',
    'NUMPADMULTIPLY',
    'NUMPADDIVIDE',
    'NUMPADDECIMAL',
})

_DISPLAY_NAMES = {
    'CTRL': 'Ctrl',
    'SHIFT': 'Shift',
    'ALT': 'Alt',
    'PAGEUP': 'PageUp',
    'PAGEDOWN': 'PageDown',
    'BACKSPACE': 'Backspace',
    'CAPSLOCK': 'CapsLock',
    'INSERT': 'Insert',
    'DELETE': 'Delete',
    'HOME': 'Home',
    'END': 'End',
    'LEFT': 'Left',
    'RIGHT': 'Right',
    'UP': 'Up',
    'DOWN': 'Down',
    'SPACE': 'Space',
    'ENTER': 'Enter',
    'ESC': 'Esc',
    'TAB': 'Tab',
    'TILDE': '~',
    'NUMPADPLUS': 'Numpad+',
    'NUMPADMINUS': 'Numpad-',
    'NUMPADMULTIPLY': 'Numpad*',
    'NUMPADDIVIDE': 'Numpad/',
    'NUMPADDECIMAL': 'Numpad.',
}


def normalize_switch_chord(raw: str) -> str:
    """Normalize EFMI/d3dx spellings (``ALT LEFT``, ``no_ctrl =``, ``VK_OEM_PERIOD``) to EFF chords."""
    modifiers, key = split_key_chord(raw)
    return '+'.join(modifiers + [key]) if key else ''


def validate_eff_key(raw: str) -> str | None:
    """Validate and normalize a hotkey string using EFF & EFF_Blender's exact runtime vocabulary."""
    modifiers, key = split_key_chord(raw)
    if not key:
        return None
    if any(m not in {'CTRL', 'SHIFT', 'ALT'} for m in modifiers):
        return None
    if len(set(modifiers)) != len(modifiers):
        return None
    if not (
        re.fullmatch(r'[A-Z0-9]', key)
        or re.fullmatch(r'NUMPAD[0-9]', key)
        or key in EFF_SPECIAL_KEYS
        or re.fullmatch(r'F(?:[1-9]|1[0-9]|2[0-4])', key)
    ):
        return None
    ordered = [m for m in ('CTRL', 'SHIFT', 'ALT') if m in modifiers]
    canonical_key = '/' if key == 'SLASH' else key
    return '+'.join(ordered + [canonical_key])


def format_eff_key_display(key: str) -> str:
    """Format canonical EFF key (e.g. ``CTRL+NUMPADDECIMAL`` -> ``Ctrl+Numpad.``) like the in-game panel."""
    if not key:
        return ''
    out_parts: list[str] = []
    for p in key.split('+'):
        up = p.upper()
        if up in _DISPLAY_NAMES:
            out_parts.append(_DISPLAY_NAMES[up])
        elif re.fullmatch(r'NUMPAD[0-9]', up):
            out_parts.append('Numpad' + up[6:])
        else:
            out_parts.append(p)
    return '+'.join(out_parts)


def _clean_switch_label(variable: str) -> str:
    raw = variable.lstrip('$')
    if '\\' in raw:
        raw = raw.rsplit('\\', 1)[-1]
    raw = re.sub(r'^(?:ui_show_|zfgui_show_)', '', raw, flags=re.IGNORECASE)
    raw = re.sub(r'^draw_(?:component_|c)\d+_(?:[0-9a-f]{8}_)?', '', raw, flags=re.IGNORECASE)
    raw = re.sub(r'^swapvar_', '', raw, flags=re.IGNORECASE)
    raw = raw.strip('_ ')
    return raw or ('EFMI_' + variable.lstrip('$').replace('\\', '_'))


def allocate_switch_label(variable: str, occupied: set[str], preferred: str = '') -> str:
    """Allocate a unique UTF-8-bounded collection/switch label."""
    default_col_name = _clean_switch_label(variable)
    desired_label = preferred or default_col_name

    def fit_utf8(text: str, max_bytes: int = 58) -> str:
        if len(text.encode('utf-8')) <= max_bytes:
            return text
        out_chars: list[str] = []
        used_bytes = 0
        for ch in text:
            byte_len = len(ch.encode('utf-8'))
            if used_bytes + byte_len > max_bytes:
                break
            out_chars.append(ch)
            used_bytes += byte_len
        return ''.join(out_chars) or default_col_name

    base_col = fit_utf8(desired_label, 58)
    col_name = base_col
    suffix = 2
    while col_name in occupied:
        tag = f'_{suffix}'
        col_name = fit_utf8(desired_label, 58 - len(tag)) + tag
        suffix += 1
    return col_name


def resolve_default_eff_keys(switches: list[dict[str, Any]]) -> None:
    """Assign preview bindings in the same order as the Blender exporter."""
    switches.sort(key=lambda item: switch_order(item['variable']))
    used: set[str] = set()
    labels = {'EFF Switches'}
    for item in switches:
        item['label'] = allocate_switch_label(item['variable'], labels)
        labels.add(item['label'])
        raw = item.get('source_key', '')
        key = allocate_switch_key(raw, used, validate_eff_key)
        item['default_eff_key'] = key
        item['key_auto_mapped'] = key != validate_eff_key(raw)


def switch_order(variable: str) -> tuple[int, str, str]:
    suffix = re.search(r'(\d+)$', variable)
    return (int(suffix.group()) if suffix else 9999, variable.casefold(), variable)


RESERVED_SWITCH_KEYS = frozenset({
    'F9',
    'F10',
    'F11',
    'F12',
    'INSERT',
    'INS',
    'HOME',
    'END',
    'ESCAPE',
    'ESC',
    'PRINTSCREEN',
    'ALT+F4',
})
FALLBACK_SWITCH_KEYS = tuple(
    [f'{mod}+{i}' for mod in ('CTRL+SHIFT', 'CTRL+ALT', 'SHIFT+ALT') for i in range(1, 10)]
    + [
        f'{mod}+{letter}'
        for mod in ('CTRL+SHIFT', 'CTRL+ALT')
        for letter in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
    ]
    + [f'{mod}+F{i}' for mod in ('CTRL', 'SHIFT') for i in range(1, 9)]
    + [f'{mod}+{i}' for mod in ('ALT', 'CTRL', 'SHIFT') for i in range(1, 10)]
    + [f'F{i}' for i in (*range(4, 9), *range(13, 25))]
)


def allocate_switch_key(raw: str, used: set[str], validate: Any) -> str:
    """Allocate a non-conflicting EFF hotkey from ``raw`` or the fallback pool."""
    normalized = normalize_switch_chord(raw) or raw
    for candidate in (normalized, *FALLBACK_SWITCH_KEYS):
        if not candidate:
            continue
        try:
            key = validate(candidate)
        except (RuntimeError, ValueError):
            continue
        if key and key not in used and key.upper() not in RESERVED_SWITCH_KEYS:
            used.add(key)
            return key
    raise RuntimeError('no available EFF fallback switch key')
