"""3DMigoto resource hashes for streamed, block-compressed Texture2D assets."""
import json
from pathlib import Path
import re
import struct


def _table_entry(byte: int) -> int:
    for _ in range(8):
        byte = (byte >> 1) ^ (0x82F63B78 if byte & 1 else 0)
    return byte


_CRC32C_TABLE = tuple(map(_table_entry, range(256)))


def crc32c_append(previous: int, data: bytes) -> int:
    crc = previous ^ 0xFFFFFFFF
    for byte in data:
        crc = _CRC32C_TABLE[(crc ^ byte) & 255] ^ (crc >> 8)
    return crc ^ 0xFFFFFFFF


def texture2d_hash(mip0: bytes, width: int, height: int, mip_count: int,
                   dxgi_format: int) -> str:
    """Hash the first mip and the D3D11 shader-resource texture descriptor."""
    descriptor = struct.pack('<11I', width, height, mip_count, 1, dxgi_format,
                             1, 0, 0, 8, 0, 0)
    return f'{crc32c_append(crc32c_append(0, mip0), descriptor):08x}'


def resolve_texture_sections(parsed, package: Path):
    """Resolve static primary-INI replacements against streamed official textures."""
    resources = {name.casefold(): resource for name, resource in parsed.resources.items()}
    targets = {}
    warnings = []
    for section in parsed.sections:
        if not section.name.casefold().startswith('textureoverride'):
            continue
        lines = [line.partition(';')[0].strip().lower() for line in section.lines]
        lines = [line for line in lines if line]
        bindings = [match[1] for line in lines
                    if (match := re.fullmatch(r'this\s*=\s*(?:ref\s+)?(resource\w+)', line))]
        if not bindings:
            continue
        digest = section.kv.get('hash', '').strip().lower()
        if not re.fullmatch(r'[0-9a-f]{8}', digest):
            continue
        commands = [line for line in lines if not re.match(r'(hash|match_priority)\s*=', line)]
        guarded = len(commands) == 3 and commands[0] == 'if $object_detected' and commands[-1] == 'endif'
        resource = resources.get(bindings[0])
        if len(bindings) != 1 or not (guarded or len(commands) == 1) or not resource or not resource.normalized_filename:
            targets.setdefault(digest, set()).add(None)
        else:
            targets.setdefault(digest, set()).add(resource.normalized_filename)
    sections = {}
    if not targets:
        return sections, warnings
    root = package / 'source'
    manifest = root / 'manifest.json'
    if not manifest.is_file():
        return {}, ['TextureOverride hashes require source/manifest.json']
    matched = set()
    for item in json.loads(manifest.read_text(encoding='utf-8-sig')).get('resources', []):
        if item.get('type') != 'Texture2D' or not item.get('authorSection'):
            continue
        details = item['details']
        fmt = {('BC7', 1): 99, ('BC7', 0): 98, ('BC5', 0): 83}.get(
            (details.get('format'), details.get('colorSpace')))
        stream = details.get('stream')
        if fmt is None or not stream:
            continue
        width, height = details['width'], details['height']
        size = ((width + 3) // 4) * ((height + 3) // 4) * 16
        path = root / 'streams' / (Path(stream['path']).name + '.bytes')
        if not path.is_file() or not 0 < size <= stream['size'] or stream['offset'] < 0:
            continue
        with path.open('rb') as handle:
            handle.seek(stream['offset'])
            mip = handle.read(size)
        if len(mip) != size:
            continue
        digest = texture2d_hash(mip, width, height, details['mipCount'], fmt)
        if digest not in targets:
            continue
        matched.add(digest)
        candidates = targets[digest]
        if len(candidates) == 1 and None not in candidates:
            sections[item['authorSection']] = next(iter(candidates))
    for digest, candidates in sorted(targets.items()):
        if None in candidates or len(candidates) != 1:
            warnings.append(f'TextureOverride {digest}: conditional or conflicting replacements')
        elif digest not in matched:
            warnings.append(f'TextureOverride {digest}: no verified official texture')
    return sections, warnings
