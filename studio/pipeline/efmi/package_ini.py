"""Normalize EFF package INI line endings to plain LF bytes.

The Format-3 native writer emits CRLF.  EFF's in-game panel renders ``label=``
verbatim, so the trailing carriage return shows up as a missing-glyph box on
every switch label (the rest of the keys tolerate it).  Every known-good package
- the 1.0.11 Python writer and hand-maintained mods - is plain LF.

Rewriting as bytes (no text-mode newline translation) also removes the ``\r\r\n``
that a Windows text-mode rewrite of a CRLF file produces.
"""
from __future__ import annotations

import re
from pathlib import Path

_PACKAGE_INIS = ('mod.ini', 'mod.ini.off', 'state.ini')

__all__ = ['normalize_package_ini']


def normalize_package_ini(package: Path) -> dict:
    """Rewrite ``mod.ini``/``mod.ini.off``/``state.ini`` with LF line endings.

    Args:
        package: Exported EFF package directory.

    Returns:
        ``{'normalized': [names], 'crlf': int}`` with the files that changed.
    """
    package = Path(package)
    normalized: list[str] = []
    crlf_total = 0
    for name in _PACKAGE_INIS:
        path = package / name
        if not path.is_file():
            continue
        raw = path.read_bytes()
        crlf_total += raw.count(b'\r\n') + raw.count(b'\r\r\n')
        fixed = re.sub(rb'\r+\n', b'\n', raw)
        if fixed.endswith(b'\r'):
            fixed = fixed[:-1]
        if fixed != raw:
            path.write_bytes(fixed)
            normalized.append(name)
    return {'normalized': normalized, 'crlf': crlf_total}
