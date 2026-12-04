"""Backward-compatible re-export shim for ``studio.viewer.local_face_rig``."""
from __future__ import annotations

import sys

from studio.viewer import local_face_rig as _target
from studio.viewer.local_face_rig import (
    _lz4_decompress,
    _sample_hermite_curve,
    build_local_face_rig,
)

__all__ = [
    'build_local_face_rig',
]

sys.modules[__name__] = _target
