"""Backward-compatible re-export shim for ``studio.viewer.local_anim_index``."""
from __future__ import annotations

import sys

from studio.viewer import local_anim_index as _target
from studio.viewer.local_anim_index import (
    _extract_preceding_name,
    default_eidx_path,
    list_local_clips_for_character,
    load_local_anim_index,
    lookup_cab_bundles,
    resolve_local_character,
)

__all__ = [
    'default_eidx_path',
    'list_local_clips_for_character',
    'load_local_anim_index',
    'lookup_cab_bundles',
    'resolve_local_character',
]

sys.modules[__name__] = _target
