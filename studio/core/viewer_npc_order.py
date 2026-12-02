"""Backward-compatible re-export shim for ``studio.viewer.npc_order``."""
from __future__ import annotations

import sys

from studio.viewer import npc_order as _target
from studio.viewer.npc_order import (
    GENERIC_NPC_ORDER,
)

__all__ = [
    'GENERIC_NPC_ORDER',
]

sys.modules[__name__] = _target
