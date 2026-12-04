"""Backward-compatible re-export shim for ``studio.viewer.motion``."""
from __future__ import annotations

import sys

from studio.viewer import motion as _target
from studio.viewer.motion import (
    featured_motion,
)

__all__ = [
    'featured_motion',
]

sys.modules[__name__] = _target
