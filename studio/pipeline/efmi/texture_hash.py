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


_BINDING_RE = re.compile(r'this\s*=\s*(?:ref\s+)?(resource\w+)')
_INLINE_COMMENT_RE = re.compile(r';.*$')


def _override_lines(section):
    lines = [_INLINE_COMMENT_RE.sub('', line).strip().lower() for line in section.lines]
    lines = [line for line in lines if line and not re.match(r'(hash|match_priority)\s*=', line)]
    # EFMI sections carry a bare `$active = 1` state marker before the hash.
    return [line for line in lines if not re.fullmatch(r'\$[\\\w]+\s*=\s*-?\d+', line)]


def _classify_override(section, resources):
    """Return ``('static', filename)``, ``('variant', variable, choices, else_resource)`` or None."""
    lines = _override_lines(section)
    bindings = [_BINDING_RE.fullmatch(line) for line in lines]
    if not any(bindings):
        return None
    if len([b for b in bindings if b]) == 1:
        binding = next(b for b in bindings if b)
        guarded = len(lines) == 3 and lines[0] == 'if $object_detected' and lines[-1] == 'endif'
        if guarded or len(lines) == 1:
            resource = resources.get(binding[1])
            if not resource or not resource.normalized_filename:
                return None
            return ('static', resource.normalized_filename)
    # Flat if/elif/else chain of `$variable == integer` branches, each binding one resource.
    if not lines or lines[-1] != 'endif' or not lines[0].startswith(('if ', 'if\t')):
        return None
    body = lines[:-1]
    variable = None
    choices = {}
    else_resource = None
    index = 0
    while index < len(body):
        line = body[index]
        if line.startswith('else') and not line.startswith('else if'):
            branch = None
            if else_resource is not None:
                return None
        else:
            normalized = 'if ' + line[len('else if '):] if line.startswith('else if ') else line
            match = re.fullmatch(r'(?:if|elif)\s+(\$[\\\w]+)\s*==\s*(-?\d+)', normalized)
            if not match:
                return None
            if else_resource is not None:
                return None
            branch = int(match.group(2))
            if variable is None:
                variable = match.group(1)
            elif variable != match.group(1):
                return None
        index += 1
        if index >= len(body):
            return None
        binding = _BINDING_RE.fullmatch(body[index])
        if not binding or not resources.get(binding[1]) or not resources[binding[1]].normalized_filename:
            return None
        index += 1
        if branch is None:
            else_resource = binding[1]
        else:
            if branch in choices and choices[branch] != binding[1]:
                return None
            choices[branch] = binding[1]
        if index < len(body) and not body[index].startswith(('elif ', 'else')):
            return None
    if variable is None or len(choices) < 2:
        return None
    return ('variant', variable, choices, else_resource)


def resolve_texture_sections(parsed, package: Path):
    """Resolve primary-INI texture overrides against streamed official textures.

    Returns ``(sections, variants, warnings)``: ``sections`` maps an official
    texture author-section to an unconditional mod texture; ``variants`` lists
    flat ``if/elif`` texture selectors keyed by the same author-section.
    """
    resources = {name.casefold(): resource for name, resource in parsed.resources.items()}
    targets = {}
    warnings = []
    for section in parsed.sections:
        if not section.name.casefold().startswith('textureoverride'):
            continue
        digest = section.kv.get('hash', '').strip().lower()
        if not re.fullmatch(r'[0-9a-f]{8}', digest):
            continue
        plan = _classify_override(section, resources)
        if plan is None and not any(_BINDING_RE.fullmatch(line) for line in _override_lines(section)):
            continue
        bucket = targets.setdefault(digest, [])
        if plan not in bucket:
            bucket.append(plan)
    sections = {}
    variants = []
    if not targets:
        return sections, variants, warnings
    root = package / 'source'
    manifest = root / 'manifest.json'
    if not manifest.is_file():
        return {}, [], ['TextureOverride hashes require source/manifest.json']
    key_swaps = getattr(parsed, 'key_swaps', {}) or {}
    defaults = getattr(parsed, 'defaults', {}) or {}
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
        if len(candidates) == 1 and candidates[0] is not None:
            plan = candidates[0]
            if plan[0] == 'static':
                sections[item['authorSection']] = plan[1]
            else:
                _, variable, choice_resources, else_resource = plan
                choices = {}
                for value, resource_name in sorted(choice_resources.items()):
                    resource = resources.get(resource_name)
                    if resource and resource.normalized_filename:
                        choices[value] = resource.normalized_filename
                key_info = key_swaps.get(variable) or next(
                    (value for name, value in key_swaps.items() if name.casefold() == variable.casefold()), {})
                domain = [int(value) for value in (key_info.get('values') or []) if isinstance(value, (int, float))]
                values = sorted({*domain, *choices})
                try:
                    default = int(defaults.get(variable, values[0] if values else 0))
                except (TypeError, ValueError):
                    default = values[0] if values else 0
                if default not in values and values:
                    default = values[0]
                variants.append({
                    'section': item['authorSection'], 'variable': variable,
                    'key': str(key_info.get('key') or ''), 'values': values,
                    'choices': choices, 'default': default,
                    'fallback': (resources.get(else_resource).normalized_filename
                                 if else_resource and resources.get(else_resource) else None),
                })
    for digest, candidates in sorted(targets.items()):
        if len(candidates) != 1 or candidates[0] is None:
            warnings.append(f'TextureOverride {digest}: conditional or conflicting replacements')
        elif digest not in matched:
            warnings.append(f'TextureOverride {digest}: no verified official texture')
    return sections, variants, warnings
