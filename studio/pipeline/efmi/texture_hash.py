"""3DMigoto resource hashes for streamed, block-compressed Texture2D assets."""
from __future__ import annotations

import json
from pathlib import Path
import re
import struct
from typing import Any

from studio.pipeline.efmi.command_parser import BranchTracker
from studio.pipeline.efmi.visibility import is_runtime_scope_variable

_CRC32C_POLY = 0x82F63B78


def _table_entry(byte: int) -> int:
    for _ in range(8):
        byte = (byte >> 1) ^ (_CRC32C_POLY if byte & 1 else 0)
    return byte


_CRC32C_TABLE = tuple(map(_table_entry, range(256)))

_NP_TABLE = None
_COMBINE_CACHE: dict[int, tuple] = {}
_NP_LANES = 4096


def _gf2_mul_vec(mat: list[int], vec: int) -> int:
    res = 0
    for i in range(32):
        if vec & 1:
            res ^= mat[i]
        vec >>= 1
    return res


def _gf2_square(mat: list[int]) -> list[int]:
    return [_gf2_mul_vec(mat, row) for row in mat]


def _combine_tables_for(stripe_len: int):
    cached = _COMBINE_CACHE.get(stripe_len)
    if cached is not None:
        return cached
    import numpy as np

    odd = [_CRC32C_POLY] + [1 << i for i in range(31)]
    mat = _gf2_square(_gf2_square(_gf2_square(odd)))
    op = [1 << i for i in range(32)]
    cur = mat
    n = stripe_len
    while n > 0:
        if n & 1:
            op = [_gf2_mul_vec(cur, row) for row in op]
        cur = _gf2_square(cur)
        n >>= 1
    tabs = tuple(
        np.array(
            [_gf2_mul_vec(op, b << shift) for b in range(256)], dtype=np.uint32
        )
        for shift in (0, 8, 16, 24)
    )
    _COMBINE_CACHE[stripe_len] = tabs
    return tabs


def _crc32c_scalar(previous: int, data: bytes) -> int:
    crc = previous ^ 0xFFFFFFFF
    table = _CRC32C_TABLE
    for byte in data:
        crc = table[(crc ^ byte) & 255] ^ (crc >> 8)
    return crc ^ 0xFFFFFFFF


def crc32c_append(previous: int, data: bytes) -> int:
    """Compute Castagnoli CRC32C; uses NumPy parallel-stripe vectorization for large buffers."""
    n = len(data)
    if n < 16384:
        return _crc32c_scalar(previous, data)
    try:
        import numpy as np
    except ImportError:
        return _crc32c_scalar(previous, data)
    global _NP_TABLE
    if _NP_TABLE is None:
        _NP_TABLE = np.array(_CRC32C_TABLE, dtype=np.uint32)
    lanes = _NP_LANES
    stripe_len = n // lanes
    used = stripe_len * lanes
    arr = np.frombuffer(data, dtype=np.uint8, count=used).reshape(
        lanes, stripe_len
    )
    crcs = np.zeros(lanes, dtype=np.uint32)
    crcs[0] = np.uint32(previous ^ 0xFFFFFFFF)
    mask = np.uint32(0xFF)
    shift = np.uint32(8)
    table = _NP_TABLE
    for col in range(stripe_len):
        crcs = table[(crcs ^ arr[:, col]) & mask] ^ (crcs >> shift)
    c0, c1, c2, c3 = _combine_tables_for(stripe_len)
    acc = int(crcs[0])
    for i in range(1, lanes):
        acc = (
            int(
                c0[acc & 0xFF]
                ^ c1[(acc >> 8) & 0xFF]
                ^ c2[(acc >> 16) & 0xFF]
                ^ c3[(acc >> 24) & 0xFF]
            )
            ^ int(crcs[i])
        )
    crc = acc ^ 0xFFFFFFFF
    if used < n:
        crc = _crc32c_scalar(crc, data[used:])
    return crc


def _load_or_compute_official_texture_hashes(package: Path) -> dict[str, str]:
    """Return ``{digest: authorSection}`` for streamed official Texture2Ds."""
    root = package / 'source'
    manifest = root / 'manifest.json'
    if not manifest.is_file():
        return {}
    st = manifest.stat()
    cache_file = root / '.texture-hashes.json'
    if cache_file.is_file():
        try:
            doc = json.loads(cache_file.read_text(encoding='utf-8'))
            if (
                isinstance(doc, dict)
                and doc.get('version') == 1
                and doc.get('mtime_ns') == st.st_mtime_ns
                and doc.get('size') == st.st_size
                and isinstance(doc.get('hashes'), dict)
            ):
                return {str(k): str(v) for k, v in doc['hashes'].items()}
        except (OSError, UnicodeError, ValueError):
            pass

    by_digest: dict[str, str] = {}
    for item in json.loads(manifest.read_text(encoding='utf-8-sig')).get(
        'resources', []
    ):
        if item.get('type') != 'Texture2D' or not item.get('authorSection'):
            continue
        details = item['details']
        fmt = {('BC7', 1): 99, ('BC7', 0): 98, ('BC5', 0): 83}.get(
            (details.get('format'), details.get('colorSpace'))
        )
        stream = details.get('stream')
        if fmt is None or not stream:
            continue
        width, height = details['width'], details['height']
        size = ((width + 3) // 4) * ((height + 3) // 4) * 16
        path = root / 'streams' / (Path(stream['path']).name + '.bytes')
        if (
            not path.is_file()
            or not 0 < size <= stream['size']
            or stream['offset'] < 0
        ):
            continue
        with path.open('rb') as handle:
            handle.seek(stream['offset'])
            mip = handle.read(size)
        if len(mip) != size:
            continue
        digest = texture2d_hash(mip, width, height, details['mipCount'], fmt)
        by_digest[digest] = str(item['authorSection'])

    try:
        tmp = cache_file.with_suffix('.tmp')
        tmp.write_text(
            json.dumps({
                'version': 1,
                'mtime_ns': st.st_mtime_ns,
                'size': st.st_size,
                'hashes': by_digest,
            }),
            encoding='utf-8',
        )
        tmp.replace(cache_file)
    except OSError:
        pass
    return by_digest


def official_texture_hashes(package: Path) -> dict[str, str]:
    """Return ``{digest: authorSection}`` for streamed official Texture2Ds in ``package``."""
    return _load_or_compute_official_texture_hashes(package)


def texture2d_hash(
    mip0: bytes,
    width: int,
    height: int,
    mip_count: int,
    dxgi_format: int,
) -> str:
    """Hash the first mip and the D3D11 shader-resource texture descriptor."""
    descriptor = struct.pack(
        '<11I', width, height, mip_count, 1, dxgi_format, 1, 0, 0, 8, 0, 0
    )
    return f'{crc32c_append(crc32c_append(0, mip0), descriptor):08x}'


_THIS_BIND_RE = re.compile(
    r'^this\s*=\s*(?:(?:ref|res|reference)\s+)?(Resource[\\\w.-]+)$',
    re.IGNORECASE,
)
_META_KV_RE = re.compile(
    r'^(?:hash|match_priority|filter_index|allow_duplicate_hash)\s*=',
    re.IGNORECASE,
)


def _is_pure_runtime_guard(cond: str, switch_vars_cf: set[str]) -> bool:
    """Return True when ``cond`` only checks non-switch runtime detection/scope state."""
    if not cond or not cond.strip():
        return False
    vars_in = re.findall(r'\$[\\\w]+', cond)
    if not vars_in:
        return False
    for var in vars_in:
        low = var.casefold()
        if low in switch_vars_cf:
            return False
        if '\\' in low and ('$' + low.rsplit('\\', 1)[-1]) in switch_vars_cf:
            return False
        if not is_runtime_scope_variable(var):
            return False
    return True


def _parse_texture_override_bindings(
    section: Any,
    resources_cf: dict[str, Any],
    switch_vars_cf: set[str],
) -> tuple[str | None, list[tuple[tuple[str, ...], str, Any]], bool]:
    """Parse ``this = Resource*`` bindings and their non-runtime condition stacks."""
    if not section.name.casefold().startswith('textureoverride'):
        return None, [], False
    kv = getattr(section, 'kv', None) or {}
    digest = str(kv.get('hash', '')).strip().lower()
    if not re.fullmatch(r'[0-9a-f]{8}', digest):
        return None, [], False

    tracker = BranchTracker()
    bindings: list[tuple[tuple[str, ...], str, Any]] = []
    malformed = False
    saw_this = False
    for raw in section.lines:
        line = raw.partition(';')[0].strip()
        if not line or _META_KV_RE.match(line):
            continue
        low = line.lower()
        if low.startswith('if '):
            tracker.push_if(line[3:].strip())
            continue
        if low.startswith('elif '):
            tracker.next_elif(line[5:].strip())
            continue
        if low.startswith('else if '):
            tracker.next_elif(line[8:].strip())
            continue
        if low == 'else':
            tracker.next_else()
            continue
        if low == 'endif':
            tracker.pop_endif()
            continue
        m = _THIS_BIND_RE.match(line)
        if m:
            saw_this = True
            res_name = m.group(1)
            res_obj = resources_cf.get(res_name.casefold())
            non_runtime_conds: list[str] = []
            for cond in tracker.conditions:
                if not _is_pure_runtime_guard(cond, switch_vars_cf):
                    non_runtime_conds.append(cond)
            bindings.append((tuple(non_runtime_conds), res_name, res_obj))
            continue
        if re.match(r'^checktextureoverride\s*=', line, re.I):
            continue
        malformed = True

    if not saw_this:
        return None, [], False
    if tracker.frames:
        malformed = True
    return digest, bindings, malformed


def extract_conditional_texture_overrides(
    sections: list[Any],
    resources: dict[str, Any],
    key_swaps: dict[str, Any] | None = None,
    dynamic_variables: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Extract switch-conditioned ``[TextureOverride_*]`` hash replacements."""
    resources_cf = {
        name.casefold(): (name, res) for name, res in (resources or {}).items()
    }
    switch_vars_cf = {k.casefold() for k in (key_swaps or {})}
    dyn_cf = {k.casefold() for k in (dynamic_variables or set())}
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, tuple[str, ...], str]] = set()

    for section in sections:
        digest, bindings, _malformed = _parse_texture_override_bindings(
            section,
            {k: v[1] for k, v in resources_cf.items()},
            switch_vars_cf,
        )
        if not digest or not bindings:
            continue
        for cond_tuple, raw_res_name, res_obj in bindings:
            if not cond_tuple or res_obj is None or not res_obj.normalized_filename:
                continue
            cond_vars = [
                v.casefold()
                for c in cond_tuple
                for v in re.findall(r'\$[\\\w]+', c)
            ]
            if not cond_vars:
                continue
            if switch_vars_cf and not any(
                v in switch_vars_cf
                or ('\\' in v and ('$' + v.rsplit('\\', 1)[-1]) in switch_vars_cf)
                for v in cond_vars
            ):
                if all(v in dyn_cf for v in cond_vars):
                    continue
            canon_res_name = resources_cf[raw_res_name.casefold()][0]
            key = (digest, cond_tuple, canon_res_name)
            if key in seen:
                continue
            seen.add(key)
            out.append({
                'hash': digest,
                'section': section.name,
                'conditions': cond_tuple,
                'resource': canon_res_name,
                'path': res_obj.normalized_filename,
            })
    return out


def resolve_texture_sections(
    parsed: Any, package: Path
) -> tuple[dict[str, str], list[str]]:
    """Resolve static primary-INI replacements against streamed official textures."""
    resources_cf = {
        name.casefold(): resource for name, resource in parsed.resources.items()
    }
    key_swaps = getattr(parsed, 'key_swaps', None) or {}
    switch_vars_cf = {k.casefold() for k in key_swaps}
    targets: dict[str, set[str | None]] = {}
    warnings: list[str] = []
    scan_sections = getattr(parsed, 'all_sections', None) or parsed.sections
    for section in scan_sections:
        digest, bindings, malformed = _parse_texture_override_bindings(
            section, resources_cf, switch_vars_cf
        )
        if not digest:
            continue
        if len(bindings) != 1 or malformed:
            targets.setdefault(digest, set()).add(None)
            continue
        cond_tuple, _res_name, resource = bindings[0]
        if cond_tuple or not resource or not resource.normalized_filename:
            targets.setdefault(digest, set()).add(None)
        else:
            targets.setdefault(digest, set()).add(resource.normalized_filename)

    sections: dict[str, str] = {}
    if not targets:
        return sections, warnings
    root = package / 'source'
    manifest = root / 'manifest.json'
    if not manifest.is_file():
        return {}, ['TextureOverride hashes require source/manifest.json']
    official_hashes = _load_or_compute_official_texture_hashes(package)
    matched: set[str] = set()
    for digest, author_section in official_hashes.items():
        if digest not in targets:
            continue
        matched.add(digest)
        candidates = targets[digest]
        if len(candidates) == 1 and None not in candidates:
            only = next(iter(candidates))
            if only is not None:
                sections[author_section] = only
    for digest, candidates in sorted(targets.items()):
        if None in candidates or len(candidates) != 1:
            warnings.append(
                f'TextureOverride {digest}: conditional or conflicting replacements'
            )
        elif digest not in matched:
            warnings.append(
                f'TextureOverride {digest}: no verified official texture'
            )
    return sections, warnings
