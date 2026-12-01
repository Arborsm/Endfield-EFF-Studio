"""Per-draw bone-palette resolution for non-merged-skeleton EFMI mods.

Raw XXMI/CrossIB mods reuse one vertex buffer from several renderers.  Each
draw's ``vb2`` blend buffer stores indices into the palette of the *provider*
component (the IB it was authored for), not into the palette of the component
whose TextureOverride section happens to execute the draw.  Exporting a
consumer draw (`vs == 202 || vs == 203` cross-IB blocks) with the consumer's
palette silently binds e.g. leg vertices to head/arm bones: geometry looks
correct at rest but deforms wrongly in game.

The helpers here are Blender-free so the mapping can be unit-tested.
"""
from __future__ import annotations

import re

_COMPONENT_VB2_RE = re.compile(r'Component(\d+)_VB2', re.IGNORECASE)
_LOD0_HASH_RE = re.compile(r'LOD0\.([0-9a-f]{8})_', re.IGNORECASE)
_RESOURCE_HASH_RE = re.compile(r'Resource[_-]([0-9a-f]{8})[_-]', re.IGNORECASE)


def _component_offset(component) -> int:
    try:
        return int(getattr(component, 'bone_index_offset', 0) or 0)
    except (TypeError, ValueError):
        return 0


def _find_by_hash(components, wanted: str):
    wanted = wanted.lower()
    for component in (components or {}).values():
        if str(getattr(component, 'hash', '') or '').lower() == wanted:
            return component
    return None


def resolve_draw_bone_offset(component, draw, components) -> int:
    """Return the bone-palette offset that belongs to *draw*'s vertex buffer.

    ``component`` is the component whose section owns the draw (the consumer);
    ``components`` is the parsed mod's component map.  Unknown buffer names fall
    back to the consumer's own offset, matching the pre-existing behaviour.
    """
    fallback = _component_offset(component)
    resources = dict(getattr(draw, 'resources', None) or {})
    resources.update({key: value for key, value in (getattr(component, 'resources', None) or {}).items()
                      if not resources.get(key)})
    vb2_name = str(resources.get('vb2') or '')
    if not vb2_name:
        return fallback

    match = _COMPONENT_VB2_RE.search(vb2_name)
    if match:
        source = (components or {}).get(int(match.group(1)))
        return _component_offset(source) if source is not None else fallback

    match = _LOD0_HASH_RE.search(vb2_name)
    if match:
        source = _find_by_hash(components, match.group(1))
        return _component_offset(source) if source is not None else fallback

    match = _RESOURCE_HASH_RE.search(vb2_name)
    if match:
        source = _find_by_hash(components, match.group(1))
        if source is not None:
            return _component_offset(source)
    return fallback


__all__ = ['resolve_draw_bone_offset']
