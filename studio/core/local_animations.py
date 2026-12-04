"""Backward-compatible re-export shim for ``studio.viewer.local_animations``."""
from __future__ import annotations

import sys

from studio.viewer import local_animations as _target
from studio.viewer.local_animations import (
    ensure_local_character_clip,
    get_local_character_deco_clip,
    get_local_character_face_rig,
    list_local_character_clips,
)

__all__ = [
    'ensure_local_character_clip',
    'get_local_character_deco_clip',
    'get_local_character_face_rig',
    'list_local_character_clips',
]

sys.modules[__name__] = _target
