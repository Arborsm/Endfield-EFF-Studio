"""Runtime installation-layout helpers shared by source and frozen builds."""
from __future__ import annotations

import sys
from pathlib import Path


def _source_root() -> Path:
    return Path(__file__).resolve().parents[1]


def app_root() -> Path:
    """Return the repository/release root containing runtime scripts and assets."""
    if getattr(sys, 'frozen', False):
        exe_dir = Path(sys.executable).resolve().parent
        for candidate in (exe_dir, exe_dir / '_internal'):
            if (candidate / 'studio' / 'pipeline' / 'blender' / 'bone_slots.py').is_file():
                return candidate
            # Transitional compatibility with pre-restructure release layouts.
            if (candidate / 'tools' / 'build_bone_slot_map.py').is_file():
                return candidate
        return exe_dir
    return _source_root()


def runtime_file(*parts: str) -> Path:
    """Return a file inside the runtime tree for the current layout."""
    return app_root().joinpath(*parts)
