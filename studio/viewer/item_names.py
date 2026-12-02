"""Resolve model item names through the local ItemTable and I18n dictionaries."""
from __future__ import annotations

from pathlib import Path
import struct


def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from('<I', data, offset)[0]


def _entries(data: bytes, stride: int, alignment: int = 4):
    start = _u32(data, 8)
    for bucket in range(_u32(data, start)):
        first, count = struct.unpack_from('<II', data, start + 4 + 8 * bucket)
        first = (first + alignment - 1) & -alignment
        if count and first + (count - 1) * stride + stride - (alignment - 4) > len(data):
            raise ValueError('Invalid table dictionary offsets')
        yield from range(first, first + count * stride, stride)


def _string(data: bytes, offset: int) -> str:
    return data[offset : data.index(0, offset)].decode('utf-8')


def npc_characters(table: Path) -> dict[str, str]:
    """Map NPC template ids to the character whose portrait represents them."""
    data = table.read_bytes()
    result: dict[str, str] = {}
    for entry in _entries(data, 8):
        key, row = struct.unpack_from('<II', data, entry)
        character, template = struct.unpack_from('<II', data, row)
        if template != key:
            raise ValueError('Unexpected NPC character table layout')
        result[_string(data, key)] = _string(data, character)
    return result


def weapon_names(items: Path, translations: Path) -> dict[str, str]:
    data = items.read_bytes()
    localized = translations.read_bytes()
    wanted: dict[bytes, list[str]] = {}
    for entry in _entries(data, 8):
        key, row = struct.unpack_from('<II', data, entry)
        if not data.startswith(b'wpn_', key):
            continue
        # ItemData.id and ItemData.name are the sixth and tenth serialized fields.
        if _u32(data, row + 20) != key:
            raise ValueError('Unexpected ItemData layout')
        name = _u32(data, row + 36)
        wanted.setdefault(data[name : name + 8], []).append(_string(data, key))
    return _localized_names(localized, wanted)


def enemy_names(display: Path, templates: Path, translations: Path) -> dict[str, str]:
    localized = translations.read_bytes()
    result: dict[str, str] = {}
    for table, id_field, name_field in ((templates, 7, 4), (display, 2, 3)):
        wanted: dict[bytes, list[str]] = {}
        data = table.read_bytes()
        for entry in _entries(data, 8):
            key, row = struct.unpack_from('<II', data, entry)
            if _u32(data, row + id_field * 4) != key:
                raise ValueError('Unexpected enemy display schema')
            name = _u32(data, row + name_field * 4)
            if name:
                wanted.setdefault(data[name : name + 8], []).append(_string(data, key))
        result.update({k: v for k, v in _localized_names(localized, wanted).items() if v.strip()})
    return result


def _localized_names(localized: bytes, wanted: dict[bytes, list[str]]) -> dict[str, str]:
    result: dict[str, str] = {}
    for entry in _entries(localized, 16, 8):
        ids = wanted.get(localized[entry : entry + 8])
        if ids:
            value = _string(localized, _u32(localized, entry + 8))
            result.update(dict.fromkeys(ids, value))
    return result
