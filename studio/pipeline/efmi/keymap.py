"""EFMI/3dmigoto key names -> EFF runtime key chord names.

EFF's ``KeySwitch`` parser (``author_format3._key_chord``) accepts named keys
such as ``UP``/``DOWN``/``LEFT``/``RIGHT``/``HOME``/``PAGEUP``/``F1``/``/``
and single alphanumerics. EFMI INIs usually use Windows virtual-key names
(``VK_UP``, ``VK_DOWN``, ...); without translation the exporter rejected them
and silently fell back to arbitrary ``SHIFT+n`` keys.
"""
from __future__ import annotations

import re

#: EFMI virtual-key names (and a few d3dx spellings) mapped to EFF names.
EFMI_KEY_ALIASES: dict[str, str] = {
    'VK_UP': 'UP',
    'VK_DOWN': 'DOWN',
    'VK_LEFT': 'LEFT',
    'VK_RIGHT': 'RIGHT',
    'VK_HOME': 'HOME',
    'VK_END': 'END',
    'VK_INSERT': 'INSERT',
    'VK_DELETE': 'DELETE',
    'VK_PRIOR': 'PAGEUP',
    'VK_NEXT': 'PAGEDOWN',
    'VK_SPACE': 'SPACE',
    'VK_RETURN': 'ENTER',
    'VK_ESCAPE': 'ESC',
    'VK_TAB': 'TAB',
    'VK_BACK': 'BACKSPACE',
    'VK_CAPITAL': 'CAPSLOCK',
    'VK_OEM_3': 'TILDE',
    'VK_OEM_2': 'SLASH',
    'VK_ADD': 'NUMPADPLUS',
    'VK_SUBTRACT': 'NUMPADMINUS',
    'VK_MULTIPLY': 'NUMPADMULTIPLY',
    'VK_DIVIDE': 'NUMPADDIVIDE',
    'VK_DECIMAL': 'NUMPADDECIMAL',
}
for _index in range(10):
    EFMI_KEY_ALIASES[f'VK_NUMPAD{_index}'] = f'NUMPAD{_index}'

_KEY_SPLIT_RE = re.compile(r'[\s+]+')
_MODIFIERS = ('CTRL', 'SHIFT', 'ALT')


def normalize_key_token(token: str) -> str:
    """Translate one EFMI key token into the EFF spelling."""
    upper = str(token or '').strip().upper()
    if upper in EFMI_KEY_ALIASES:
        return EFMI_KEY_ALIASES[upper]
    if upper.startswith('VK_'):
        return upper[3:]
    if upper.startswith('KEY_'):
        return upper[4:]
    return upper


def split_key_chord(raw_key: str) -> tuple[list[str], str]:
    """Split ``Ctrl + VK_Up`` into ``(['CTRL'], 'UP')``.

    Modifier order follows the source; unknown tokens are kept as the key name
    so EFF validation can reject them and the caller can pick a fallback.
    """
    parts = [part for part in _KEY_SPLIT_RE.split(str(raw_key or '').strip()) if part]
    if not parts:
        return [], ''
    modifiers: list[str] = []
    for part in parts[:-1]:
        token = part.upper()
        if token in _MODIFIERS and token not in modifiers:
            modifiers.append(token)
    key = normalize_key_token(parts[-1])
    if key in _MODIFIERS and modifiers:
        # Input like "CTRL + SHIFT" has no real key; treat the last modifier as
        # the key so validation fails cleanly instead of producing "CTRL+SHIFT".
        return modifiers, key
    return modifiers, key
