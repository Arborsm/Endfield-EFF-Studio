"""Decode EFF Format 3 control/animation/effect metadata resources to JSON."""
from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
from typing import Any

HEADER = struct.Struct('<16sIIQQ32s')
OPS: dict[int, str] = {
    0: 'number',
    1: 'variable',
    2: 'not',
    3: 'negative',
    4: 'equal',
    5: 'not_equal',
    6: 'less',
    7: 'less_equal',
    8: 'greater',
    9: 'greater_equal',
    10: 'and',
    11: 'or',
    12: 'add',
    13: 'subtract',
    14: 'multiply',
    15: 'divide',
    16: 'modulo',
}


class _Reader:
    """Sequential binary reader for EFF Format 3 metadata streams."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.offset = 0

    def i64(self) -> int:
        value = int.from_bytes(
            self.data[self.offset : self.offset + 8], 'little'
        )
        self.offset += 8
        return value

    def f64(self) -> float:
        value = struct.unpack_from('<d', self.data, self.offset)[0]
        self.offset += 8
        return float(value)

    def text(self) -> str:
        length = self.i64()
        value = self.data[self.offset : self.offset + length].decode('utf-8')
        self.offset += length
        return value

    def expr(self) -> list[Any] | None:
        if not self.i64():
            return None
        op = OPS[self.i64()]
        num = self.f64()
        var = self.text()
        left = self.expr()
        right = self.expr()
        return [op, num, var, left, right]


def decode(path: str | Path) -> dict[str, Any]:
    """Decode a Format 3 metadata ``.effres`` file into a JSON-ready dict."""
    raw = Path(path).read_bytes()
    magic, ver, kind, meta_size, _payload_size, _chk = HEADER.unpack(
        raw[: HEADER.size]
    )
    if magic != b'EFF_AUTHOR_FILE3' or ver != 3 or kind != 6:
        raise ValueError(
            f'unexpected Format 3 header: magic={magic!r} ver={ver} kind={kind}'
        )
    reader = _Reader(raw[HEADER.size : HEADER.size + meta_size])
    meta_magic = reader.text()
    if meta_magic not in (
        'EFF_AUTHOR_RESOURCE_METADATA/3',
        'EFF_AUTHOR_RESOURCE_METADATA/4',
    ):
        raise ValueError(f'unexpected metadata magic: {meta_magic}')
    if reader.i64() != 6 or reader.i64() != 1:
        raise ValueError('unexpected metadata kind/version header')

    out: dict[str, Any] = {
        'defaults': {},
        'persistent': [],
        'controls': {},
        'bindings': [],
        'parts': {},
        'animations': {},
        'materialIds': [],
        'materialTracks': {},
        'effects': {},
    }
    for _ in range(reader.i64()):
        key = reader.text()
        out['defaults'][key] = reader.f64()
    for _ in range(reader.i64()):
        out['persistent'].append(reader.text())
    for _ in range(reader.i64()):
        key = reader.text()
        out['controls'][key] = {
            'label': reader.text(),
            'min': reader.f64(),
            'max': reader.f64(),
        }
    for _ in range(reader.i64()):
        key = reader.text()
        out['bindings'].append({
            'id': key,
            'variable': reader.text(),
            'type': reader.text(),
            'vk': reader.i64(),
            'modifiers': reader.i64(),
            'speed': reader.f64(),
            'label': reader.text(),
            'values': [reader.f64() for _ in range(reader.i64())],
        })
    for _ in range(reader.i64()):
        key = reader.text()
        visible = reader.expr()
        shapes: dict[str, str] = {}
        for _ in range(reader.i64()):
            shape_key = reader.text()
            shapes[shape_key] = reader.text()
        out['parts'][key] = {'visible': visible, 'shapes': shapes}
    for _ in range(reader.i64()):
        anim_id = reader.text()
        anim: dict[str, Any] = {
            'id': anim_id,
            'label': reader.text(),
            'speedVariable': reader.text(),
            'vk': reader.i64(),
            'modifiers': reader.i64(),
            'duration': reader.f64(),
            'speed': reader.f64(),
            'loop': bool(reader.i64()),
            'autoplay': bool(reader.i64()),
            'tracks': {},
            'boneTracks': [],
        }
        for _ in range(reader.i64()):
            track_name = reader.text()
            anim['tracks'][track_name] = [
                reader.f64() for _ in range(reader.i64())
            ]
        for _ in range(reader.i64()):
            skel = reader.text()
            bone_path = reader.text()
            sample_count = reader.i64()
            anim['boneTracks'].append({
                'skeleton': skel,
                'path': bone_path,
                'sampleCount': sample_count,
            })
            reader.offset += 80 * sample_count
        out['animations'][anim_id] = anim
    for _ in range(reader.i64()):
        out['materialIds'].append(reader.text())
    for _ in range(reader.i64()):
        key = reader.text()
        out['materialTracks'][key] = {
            'material': reader.text(),
            'property': reader.text(),
            'kind': reader.text(),
            'component': reader.i64(),
        }
    for _ in range(reader.i64()):
        effect_id = reader.text()
        effect: dict[str, Any] = {
            'id': effect_id,
            'label': reader.text(),
            'part': reader.text(),
            'bone': reader.text(),
            'variable': reader.text(),
            'autoplay': bool(reader.i64()),
        }
        effect['transform'] = [reader.f64() for _ in range(10)]
        effect['target'] = [reader.text() for _ in range(4)]
        effect['targetBones'] = [reader.text() for _ in range(reader.i64())]
        effect['native'] = {
            'key': reader.text(),
            'prefab': reader.text(),
            'rootName': reader.text(),
            'root': reader.i64(),
            'particles': reader.i64(),
        }
        out['effects'][effect_id] = effect
    return out


def main(argv: list[str] | None = None) -> int:
    """Decode and print Format 3 control files passed on the command line."""
    args = sys.argv[1:] if argv is None else argv
    for path in args:
        try:
            print('===', path)
            print(json.dumps(decode(path), ensure_ascii=False, indent=2))
        except (OSError, ValueError, KeyError, struct.error) as exc:
            print('ERROR', repr(exc))
    return 0


if __name__ == '__main__':
    main()
