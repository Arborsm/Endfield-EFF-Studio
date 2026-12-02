"""Backward-compatible re-export shim for ``studio.viewer.warfarin_clips``."""
from __future__ import annotations

import sys

from studio.viewer import warfarin_clips as _target
from studio.viewer.warfarin_clips import (
    ACTOR_TO_WARFARIN_KEY,
    CATALOG_TTL_SECONDS,
    FALLBACK_VERSION,
    REFERER,
    UA,
    _fetch_and_cache_data_json,
    _http_get,
    _load_catalog,
    _write_cached,
    ensure_clip_downloaded,
    fetch_and_cache_data_json,
    get_character_deco_clip,
    get_character_face_rig,
    http_get,
    list_character_clips,
    load_catalog,
    motion_asset,
    motion_textures,
    resolve_character_key,
    studio_stage_asset,
    write_cached,
)

__all__ = [
    'ACTOR_TO_WARFARIN_KEY',
    'CATALOG_TTL_SECONDS',
    'FALLBACK_VERSION',
    'REFERER',
    'UA',
    'ensure_clip_downloaded',
    'fetch_and_cache_data_json',
    'get_character_deco_clip',
    'get_character_face_rig',
    'http_get',
    'list_character_clips',
    'load_catalog',
    'motion_asset',
    'motion_textures',
    'resolve_character_key',
    'studio_stage_asset',
    'write_cached',
]

sys.modules[__name__] = _target
