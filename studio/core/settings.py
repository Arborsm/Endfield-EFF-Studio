"""Qt-free persistent settings store shared by GUI, CLI helpers and backend.

The store is a single flat JSON object at ``<data_root>/work/gui-settings.json``
inheriting the legacy schema unchanged. Writes are atomic: same-directory
temporary file + replace, so a crash mid-write never corrupts the file.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from studio.paths import data_file


def settings_path() -> Path:
    return data_file('work', 'gui-settings.json')


def load_settings(path: Path | None = None) -> dict[str, Any]:
    path = path or settings_path()
    try:
        if path.is_file():
            data = json.loads(path.read_text(encoding='utf-8-sig'))
            return data if isinstance(data, dict) else {}
    except Exception:
        pass
    return {}


def save_settings(data: dict[str, Any], path: Path | None = None) -> Path:
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, path)
    return path


def merge_settings(patch: dict[str, Any], path: Path | None = None) -> dict[str, Any]:
    """Shallow-merge ``patch`` into the stored settings and persist.

    Values set to None are treated as deletions, giving callers a removal
    channel without a separate method.
    """
    current = load_settings(path)
    for key, value in patch.items():
        if value is None:
            current.pop(key, None)
        else:
            current[key] = value
    save_settings(current, path)
    return current
