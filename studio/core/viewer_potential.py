"""Backward-compatible re-export shim for ``studio.viewer.potential``."""
from __future__ import annotations

import sys

from studio.viewer import potential as _target
from studio.viewer.potential import (
    potential_emitters,
)

__all__ = [
    'potential_emitters',
]

sys.modules[__name__] = _target
