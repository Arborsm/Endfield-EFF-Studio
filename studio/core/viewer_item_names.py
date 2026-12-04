"""Backward-compatible re-export shim for ``studio.viewer.item_names``."""
from __future__ import annotations

import sys

from studio.viewer import item_names as _target
from studio.viewer.item_names import (
    enemy_names,
    npc_characters,
    weapon_names,
)

__all__ = [
    'enemy_names',
    'npc_characters',
    'weapon_names',
]

sys.modules[__name__] = _target
