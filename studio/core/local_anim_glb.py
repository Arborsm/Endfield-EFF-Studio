"""Backward-compatible re-export shim for ``studio.viewer.local_anim_glb``."""
from __future__ import annotations

import sys

from studio.viewer import local_anim_glb as _target
from studio.viewer.local_anim_glb import (
    _build_glb,
    _get_bundle,
    clip_file_id,
    ensure_local_clip_glb,
    get_bundle,
    load_postmodel_skeleton,
    parse_ui_controller_menu,
)

__all__ = [
    'clip_file_id',
    'ensure_local_clip_glb',
    'get_bundle',
    'load_postmodel_skeleton',
    'parse_ui_controller_menu',
]

sys.modules[__name__] = _target
