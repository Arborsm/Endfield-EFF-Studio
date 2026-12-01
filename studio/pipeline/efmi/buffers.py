"""EFMI binary vertex/index buffer decoders."""
from __future__ import annotations

from pathlib import Path
import re

import numpy as np

from studio.pipeline.efmi.model import ParsedMod, ResourceDef
from studio.pipeline.efmi.resources import read_structured, resource_path


def decode_positions(path: Path, stride: int) -> tuple[np.ndarray, np.ndarray]:
    rows = read_structured(path, stride)
    if stride != 16:
        raise ValueError(f'{path}: expected Position stride 16, got {stride}')
    pos = rows[:, :12].copy().view('<f4').reshape((-1, 3))
    encoded = rows[:, 12:16].copy().view('<u4').ravel()
    return pos.astype(np.float32), encoded


def decode_texcoords(path: Path, stride: int) -> tuple[np.ndarray, dict[int, np.ndarray]]:
    rows = read_structured(path, stride)
    uv = rows[:, :8].copy().view('<f4').reshape((-1, 2)).astype(np.float32)
    # EFMI Tools imports DirectX-style UVs into Blender with V flipped.
    uv[:, 1] = 1.0 - uv[:, 1]
    extra: dict[int, np.ndarray] = {}
    if stride == 12:
        # Verified against official Endfield hair meshes: the four trailing
        # bytes are signed normalized UV2 XYZW.  Most character shaders only
        # use XY; ZW are still preserved for the upstream 4-component writer.
        uv2 = rows[:, 8:12].astype(np.int8).astype(np.float32) / 127.0
        extra[2] = uv2
    return uv, extra


def decode_indices(path: Path, resource: ResourceDef | None = None) -> np.ndarray:
    """Decode an EFMI index buffer.

    XXMI/EFMI mods use either R16_UINT (reported as stride 6 for a triangle) or
    R32_UINT (stride 12). The zhuangfangyi prototype happened to use R32, but
    Liino uses R16, so the dtype must come from the resource declaration rather
    than being hardcoded.
    """
    if resource is not None:
        # Format may be written with or without the DXGI_FORMAT_ prefix
        # (newer XXMI/EFMI tools emit the short form, e.g. "R32_UINT").
        fmt = (resource.format or '').upper()
        fmt_short = fmt.removeprefix('DXGI_FORMAT_')
        # Stride is declared either per-index (2/4 bytes) or per-triangle
        # (6/12 bytes) depending on the exporting tool generation.
        if fmt_short == 'R16_UINT' or resource.stride in (2, 6):
            return np.fromfile(path, dtype='<u2')
        if fmt_short == 'R32_UINT' or resource.stride in (4, 12):
            return np.fromfile(path, dtype='<u4')
    size = path.stat().st_size
    if size % 4 == 0 and size % 6 != 0:
        return np.fromfile(path, dtype='<u4')
    if size % 6 == 0:
        return np.fromfile(path, dtype='<u2')
    return np.fromfile(path, dtype='<u4')


def decode_normals_10_10_10_2(encoded: np.ndarray) -> np.ndarray:
    encoded = encoded.astype(np.uint32, copy=False)
    x = encoded & 0x3FF
    y = (encoded >> 10) & 0x3FF

    def sign_extend(v: np.ndarray) -> np.ndarray:
        v = v.astype(np.int32)
        return np.where(v >= 512, v - 1024, v).astype(np.float32) / 511.0

    xx = sign_extend(x)
    yy = sign_extend(y)
    z = 1.0 - np.abs(xx) - np.abs(yy)
    mask = z < 0.0
    old_x = xx.copy()
    xx[mask] = (1.0 - np.abs(yy[mask])) * np.sign(old_x[mask])
    yy[mask] = (1.0 - np.abs(old_x[mask])) * np.sign(yy[mask])
    normals = np.stack([xx, yy, z], axis=1).astype(np.float32)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True).clip(1e-8)
    return normals


def decode_packed_tangents(encoded: np.ndarray, normals: np.ndarray) -> np.ndarray:
    """Decode the diamond tangent and source sign for marked packed frames."""
    words = encoded.astype(np.uint32, copy=False)
    n = normals.astype(np.float64)
    seed = np.column_stack((n[:, 1] - n[:, 2], n[:, 2] - n[:, 0], n[:, 0] - n[:, 1]))
    basis = seed - np.sum(seed * n, axis=1)[:, None] * n
    length = np.linalg.norm(basis, axis=1)
    valid = ((words & (1 << 30)) != 0) & np.isfinite(length) & (length > 1e-10)
    result = np.zeros((len(words), 4), dtype=np.float32)
    basis = basis[valid] / length[valid, None]
    bits = ((words[valid] >> 20) & 1023).astype(np.int32)
    angle = np.where(bits >= 512, bits - 1024, bits) / 511.0
    dx = 1 - 2 * np.abs(angle)
    dy = (1 - np.abs(dx)) * np.where(angle < 0, -1, 1)
    tangent = dx[:, None] * basis + dy[:, None] * np.cross(n[valid], basis)
    result[valid, :3] = tangent / np.linalg.norm(tangent, axis=1)[:, None]
    result[valid, 3] = np.where(words[valid] >> 31, 1, -1)
    return result


def sanitize_authored_tangents(normals: np.ndarray, frames: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Orthonormalize authored tangent frames against normals for packed-frame encoding."""
    n = np.asarray(normals, dtype=np.float64)
    n_len = np.linalg.norm(n, axis=1)
    good_n = np.isfinite(n_len) & (n_len > 1e-6)
    n_unit = np.zeros_like(n)
    n_unit[good_n] = n[good_n] / n_len[good_n, None]
    n_unit[~good_n] = (0.0, 0.0, 1.0)

    f = np.asarray(frames, dtype=np.float64)
    t = f[:, :3]
    sign = f[:, 3]
    t_ortho = t - np.sum(t * n_unit, axis=1, keepdims=True) * n_unit
    t_len = np.linalg.norm(t_ortho, axis=1)
    good_t = (
        np.isfinite(t_len)
        & (t_len > 1e-5)
        & np.isfinite(sign)
        & (np.abs(sign) > 1e-6)
    )
    out_frames = np.zeros((len(f), 4), dtype=np.float32)
    out_frames[good_t, :3] = (t_ortho[good_t] / t_len[good_t, None]).astype(np.float32)
    out_frames[good_t, 3] = np.where(sign[good_t] > 0.0, 1.0, -1.0).astype(np.float32)
    return n_unit.astype(np.float32), out_frames


def decode_blend(path: Path, stride: int) -> tuple[np.ndarray, np.ndarray, str]:
    rows = read_structured(path, stride)
    if stride == 24:
        weights = rows[:, :16].copy().view('<f4').reshape(-1, 4)
        indices = rows[:, 16:24].copy().view('<u2').reshape(-1, 4)
        if not np.isfinite(weights).all() or np.any(weights < 0):
            raise ValueError(f'{path}: invalid float32 skin weights')
        return weights, indices, 'float32x4+u16index4'
    if stride == 32:
        # Newer EFMI exports use four float32 weights followed by four u32
        # local bone-palette indices (ChenQianyu/NeonQos skirt and similar).
        weights = rows[:, :16].copy().view('<f4').reshape(-1, 4)
        raw_indices = rows[:, 16:32].copy().view('<u4').reshape(-1, 4)
        if not np.isfinite(weights).all() or np.any(weights < 0):
            raise ValueError(f'{path}: invalid float32 skin weights')
        if raw_indices.size and int(raw_indices.max()) > 0xFFFF:
            raise ValueError(f'{path}: bone palette index exceeds u16 range')
        return weights.astype(np.float32), raw_indices.astype(np.uint16), 'float32x4+u32index4'
    if stride == 16:
        weights = rows[:, :8].copy().view('<u2').reshape((-1, 4)).astype(np.float32) / 65535.0
        indices = rows[:, 8:].copy().view('<u2').reshape((-1, 4)).astype(np.uint16)
        return weights, indices, 'u16norm4+u16index4'
    if stride == 12:
        # Raw XXMI captures commonly use four normalized u16 weights followed
        # by four u8 local bone-palette indices.
        weights = rows[:, :8].copy().view('<u2').reshape((-1, 4)).astype(np.float32) / 65535.0
        indices = rows[:, 8:12].astype(np.uint16)
        return weights, indices, 'u16norm4+u8index4'
    if stride == 8:
        # This compact buffer occurs only on the tiny rigid accessory in this mod.
        # Its first u16 values are exactly inside that component's merged-skeleton
        # range. Treat it as single-bone rigid skinning and mark it inferred.
        indices = np.zeros((len(rows), 4), dtype=np.uint16)
        indices[:, 0] = rows[:, :2].copy().view('<u2').ravel()
        weights = np.zeros((len(rows), 4), dtype=np.float32)
        weights[:, 0] = 1.0
        return weights, indices, 'inferred-rigid-u16index'
    if stride == 4:
        # Rigid single-bone skinning used by small rigid parts (e.g. iris/eye
        # meshes in EFMIv1 captures): one little-endian u32 bone index per
        # vertex, weights omitted because they are uniformly 1.0.
        indices = np.zeros((len(rows), 4), dtype=np.uint16)
        indices[:, 0] = rows.copy().view('<u4').ravel().astype(np.uint16)
        weights = np.zeros((len(rows), 4), dtype=np.float32)
        weights[:, 0] = 1.0
        return weights, indices, 'u32index-rigid'
    raise ValueError(f'{path}: unsupported Blend stride {stride}')


def load_mesh_buffers(root: Path, parsed: ParsedMod, resource_names: dict[str, str]) -> dict[str, np.ndarray | str]:
    # Shape-keyed mods (EFMIv1 ShapeKeys system, e.g. Rossi writing) bind vb0/vb3
    # to runtime pooled RW buffers (``Pool_ShapeKeyedPositionsRW[...]``) instead of
    # the static resource. The pool is initialised from the component's base VB0,
    # which is the correct bind-pose input for a static reconstruction; the
    # runtime shape-key deformation itself is out of scope for now.
    cid_hint = None
    for name in resource_names.values():
        m = re.match(r'Resource_Component(\d+)_', str(name or ''))
        if m:
            cid_hint = m.group(1)
            break

    def lookup(name: str) -> ResourceDef | None:
        rd = parsed.resources.get(name)
        if rd is not None:
            return rd
        if '\\' in name:
            # Namespaced refs (Resource\<namespace>\<key>) refer to resources
            # declared in a namespaced ini; the resource map keys carry no
            # namespace. KatTheDev-style mangles them as 'Resource'+key, so try
            # exact suffix matches against the last segment.
            tail = name.rsplit('\\', 1)[-1]
            for candidate in (f'Resource{tail}', tail):
                rd = parsed.resources.get(candidate)
                if rd is not None:
                    return rd
            matches = [r for rn, r in parsed.resources.items() if rn.lower().endswith(tail.lower())]
            if len(matches) == 1:
                return matches[0]
        return None

    def res(key: str) -> ResourceDef:
        name = str(resource_names.get(key, '') or '')
        rd = lookup(name) if name else None
        # Runtime RW buffers (Pool_* shape-key pools, *_Morphed compute outputs)
        # are initialised from the component's base VB0, which is the correct
        # bind-pose input for a static reconstruction.
        rw_buffer = rd is not None and ('Pool_' in name or not rd.filename)
        if rd is not None and not rw_buffer:
            return rd
        if cid_hint is not None and key in ('vb0', 'vb3'):
            fallback = parsed.resources.get(f'Resource_Component{cid_hint}_{key.upper()}')
            if fallback is not None:
                return fallback
        if rd is not None:
            return rd
        raise KeyError(name or key)

    ib = decode_indices(resource_path(root, res('ib')), res('ib'))
    vb0 = res('vb0')
    position_path = resource_path(root, vb0)
    if vb0.stride == 40:
        rows = read_structured(position_path, 40).copy().view('<f4').reshape(-1, 10)
        pos, normals, tangents = rows[:, :3].copy(), rows[:, 3:6].copy(), rows[:, 6:].copy()
    elif vb0.stride == 24 and (vb0.format or '').upper().removeprefix('DXGI_FORMAT_') == 'R32G32B32_FLOAT':
        rows = read_structured(position_path, 24).copy().view('<f4').reshape(-1, 6)
        pos, normals = rows[:, :3].copy(), rows[:, 3:].copy()
        tangents = None
    else:
        pos, encoded = decode_positions(position_path, vb0.stride or 16)
        normals = decode_normals_10_10_10_2(encoded)
        tangents = decode_packed_tangents(encoded, normals)
    uv, extra_uvs = decode_texcoords(resource_path(root, res('vb1')), res('vb1').stride or 8)
    weights, blend_indices, blend_mode = decode_blend(resource_path(root, res('vb2')), res('vb2').stride or 16)

    vertex_counts = {len(pos), len(uv), len(weights), len(blend_indices)}
    if len(vertex_counts) != 1:
        raise ValueError(f'vertex stream length mismatch: {vertex_counts}')

    return {
        'ib': ib,
        'positions': pos,
        'position_path': str(position_path.resolve()),
        'normals': normals,
        **({'tangents': tangents} if tangents is not None else {}),
        'uv': uv,
        'extra_uvs': extra_uvs,
        'weights': weights,
        'blend_indices': blend_indices,
        'blend_mode': blend_mode,
    }


def compact_range(positions: np.ndarray, uv: np.ndarray, normals: np.ndarray,
                  weights: np.ndarray, blend_indices: np.ndarray,
                  ib: np.ndarray, first: int, count: int,
                  extra_uvs: dict[int, np.ndarray] | None = None):
    if first < 0 or count < 0 or first >= len(ib):
        raise ValueError(f'draw range {first}+{count} outside IB length {len(ib)}')
    if first + count > len(ib):
        # D3D11 pads out-of-bounds IB tail reads with 0 (degenerate triangles).
        # Clamp minor tail overruns to the remaining complete triangles instead of
        # dropping the entire draw range.
        clamped = ((len(ib) - first) // 3) * 3
        if clamped < 3:
            raise ValueError(f'draw range {first}+{count} outside IB length {len(ib)}')
        count = clamped
    range_indices = ib[first:first + count]
    if count % 3:
        raise ValueError(f'draw range {first}+{count} is not divisible by 3')
    if len(range_indices) == 0:
        raise ValueError('empty draw range')
    src_ids, inverse = np.unique(range_indices, return_inverse=True)
    faces = inverse.reshape((-1, 3)).astype(np.uint32)
    result = {
        'src_ids': src_ids.astype(np.uint32),
        'faces': faces,
        'positions': positions[src_ids],
        'uv': uv[src_ids],
        'normals': normals[src_ids],
        'weights': weights[src_ids],
        'blend_indices': blend_indices[src_ids],
    }
    if extra_uvs:
        result['extra_uvs'] = {
            channel: values[src_ids]
            for channel, values in extra_uvs.items()
        }
    return result
