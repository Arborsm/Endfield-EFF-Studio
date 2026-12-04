"""Backward-compatible re-export shim for ``studio.viewer.facilities``."""
from __future__ import annotations

import sys

from studio.viewer import facilities as _target
from studio.viewer.facilities import (
    AssetReference,
    FacilityRenderer,
    building_configs,
    export_facility,
    resolve_facility_lod,
    resolve_renderer_asset,
    write_facility_package,
)

__all__ = [
    'AssetReference',
    'FacilityRenderer',
    'building_configs',
    'export_facility',
    'resolve_facility_lod',
    'resolve_renderer_asset',
    'write_facility_package',
]

sys.modules[__name__] = _target
