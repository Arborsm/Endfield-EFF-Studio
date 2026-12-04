"""Backward-compatible re-export shim for ``studio.viewer.index``."""
from __future__ import annotations

import sys

from studio.viewer import index as _target
from studio.viewer.index import (
    FACILITY_ORDER,
    MAJOR_POSTMODELS,
    OPERATOR_ORDER,
    PROP_ORDER,
    WEAPON_ORDER,
    export_package,
    is_catalog_weapon,
    is_playable_operator,
    operator_sort_order,
    package_path,
    prefab_catalog,
    weapon_sort_order,
)

__all__ = [
    'FACILITY_ORDER',
    'MAJOR_POSTMODELS',
    'OPERATOR_ORDER',
    'PROP_ORDER',
    'WEAPON_ORDER',
    'export_package',
    'is_catalog_weapon',
    'is_playable_operator',
    'operator_sort_order',
    'package_path',
    'prefab_catalog',
    'weapon_sort_order',
]

sys.modules[__name__] = _target
