"""3D viewer package description, catalog, animation, and facial rig domain package."""
from __future__ import annotations

from studio.viewer.package_descriptor import (
    describe_package,
    extract_material_props,
    parse_package_ini,
    resolve_package_ini,
    resolve_toon_textures,
)

__all__ = [
    'describe_package',
    'extract_material_props',
    'parse_package_ini',
    'resolve_package_ini',
    'resolve_toon_textures',
]
