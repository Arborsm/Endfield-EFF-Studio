"""EFF hotkey validation, formatting, and Qt key mapping."""
from studio.gui.common import *  # noqa: F401,F403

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


def qt_key_event_to_eff(event: QKeyEvent) -> str | None:
    """Convert a Qt QKeyEvent into a canonical EFF hotkey string."""
    k = event.key()
    if k in (
        Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt,
        Qt.Key.Key_Meta, Qt.Key.Key_unknown,
    ):
        return None

    mods = event.modifiers()
    is_keypad = bool(mods & Qt.KeyboardModifier.KeypadModifier)
    mod_parts: list[str] = []
    if mods & Qt.KeyboardModifier.ControlModifier:
        mod_parts.append('CTRL')
    if mods & Qt.KeyboardModifier.ShiftModifier:
        mod_parts.append('SHIFT')
    if mods & Qt.KeyboardModifier.AltModifier:
        mod_parts.append('ALT')

    key_name = ''
    if Qt.Key.Key_A <= k <= Qt.Key.Key_Z:
        key_name = chr(ord('A') + (k - Qt.Key.Key_A))
    elif Qt.Key.Key_0 <= k <= Qt.Key.Key_9:
        digit = chr(ord('0') + (k - Qt.Key.Key_0))
        key_name = f'NUMPAD{digit}' if is_keypad else digit
    elif Qt.Key.Key_F1 <= k <= Qt.Key.Key_F24:
        key_name = f'F{k - Qt.Key.Key_F1 + 1}'
    else:
        special_map = {
            Qt.Key.Key_Insert: 'INSERT',
            Qt.Key.Key_Delete: 'DELETE',
            Qt.Key.Key_Home: 'HOME',
            Qt.Key.Key_End: 'END',
            Qt.Key.Key_PageUp: 'PAGEUP',
            Qt.Key.Key_PageDown: 'PAGEDOWN',
            Qt.Key.Key_Left: 'LEFT',
            Qt.Key.Key_Right: 'RIGHT',
            Qt.Key.Key_Up: 'UP',
            Qt.Key.Key_Down: 'DOWN',
            Qt.Key.Key_Space: 'SPACE',
            Qt.Key.Key_Return: 'ENTER',
            Qt.Key.Key_Enter: 'ENTER',
            Qt.Key.Key_Tab: 'TAB',
            Qt.Key.Key_Backspace: 'BACKSPACE',
            Qt.Key.Key_CapsLock: 'CAPSLOCK',
            Qt.Key.Key_QuoteLeft: 'TILDE',
            Qt.Key.Key_AsciiTilde: 'TILDE',
        }
        keypad_map = {
            Qt.Key.Key_Plus: 'NUMPADPLUS',
            Qt.Key.Key_Minus: 'NUMPADMINUS',
            Qt.Key.Key_Asterisk: 'NUMPADMULTIPLY',
            Qt.Key.Key_Slash: 'NUMPADDIVIDE',
            Qt.Key.Key_Period: 'NUMPADDECIMAL',
        }
        if is_keypad and k in keypad_map:
            key_name = keypad_map[k]
        elif k in special_map:
            key_name = special_map[k]

    if not key_name:
        return None
    return validate_eff_key('+'.join(mod_parts + [key_name]))
