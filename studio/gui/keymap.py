"""EFF hotkey validation, formatting, and Qt key mapping.

The pure validation/assignment logic lives in :mod:`studio.core.effkeys`
so the headless RPC backend can use it without PySide6; this module keeps
the Qt key-event glue and re-exports the core helpers for compatibility.
"""
from studio.gui.common import *  # noqa: F401,F403

from studio.core.effkeys import (  # noqa: F401
    EFF_SPECIAL_KEYS,
    format_eff_key_display,
    resolve_default_eff_keys,
    validate_eff_key,
)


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
