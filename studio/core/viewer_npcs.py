"""Backward-compatible re-export shim for ``studio.viewer.npcs``."""
from __future__ import annotations

import sys

from studio.viewer import npcs as _target
from studio.viewer.npcs import (
    export_npc,
    export_package,
    generic_npc_display_name,
    generic_npc_entries,
    npc_prefab_manifest,
)

__all__ = [
    'export_npc',
    'export_package',
    'generic_npc_display_name',
    'generic_npc_entries',
    'npc_prefab_manifest',
]

sys.modules[__name__] = _target
