"""EFMI compute-deformer parsing: pose palettes (t112) and sparse shape keys.

Byte layouts reverse-engineered by nahida-desktop (GPL-3.0,
internal/tools/model_viewer/efmi_armature.go, shape.go); reimplemented here
from those format facts:

- Pose buffer t112: 56 bytes per bone record — float3 scale, float3 translation,
  float4 real quaternion, float4 dual quaternion. Records are frame-major:
  ``record = frame * bone_count + bone``. All components sharing a deformer must
  agree on the frame count or the merge is abandoned.
- Shape keys: ``PoolShapeKeyBatchConfigs`` is exactly 560 bytes ((2+33)*16);
  uint32 at byte 32 is ``batchStart``; bytes 48..48+128*4 form the per-key range
  table (127 keys plus a sentinel). ``PoolShapeKeyVertexIds`` is uint32 vertex
  indices (stride 4); ``PoolShapeKeyVertexOffsets`` is float16 xyz triplets
  (6 bytes per entry, so ``len(deltas) == len(ids) / 4 * 6``). Key entries index
  both arrays at ``batchStart + table[key]`` .. ``batchStart + table[key+1]``.
- Keys are driven by ``(sin($var+offset)+1)/2`` accumulator expressions in the
  INI run sections (``$shapekeyid`` / ``$shapekeyvalue``).
"""
from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field

import numpy as np

POSE_STRIDE = 56
POSE_FLOATS = 14  # s(3) t(3) qr(4) qd(4)
SHAPE_CONFIG_BYTES = (2 + 33) * 16  # 560
SHAPE_KEY_LIMIT = 127
SHAPE_RANGE_TABLE_OFFSET = 3 * 16  # byte 48
SHAPE_BATCH_START_OFFSET = 2 * 16  # byte 32


def decode_pose_frames(data: bytes, bone_count: int) -> np.ndarray:
    """Decode a t112 pose buffer to ``(n_frames, bone_count, 14)`` float32.

    Raises ValueError when the buffer size is inconsistent with the bone count —
    nahida abandons the whole deformer merge in that case, and so do we.
    """
    if bone_count <= 0:
        raise ValueError(f'pose bone_count must be positive, got {bone_count}')
    frame_bytes = bone_count * POSE_STRIDE
    if len(data) < frame_bytes or len(data) % frame_bytes:
        raise ValueError(
            f'pose buffer {len(data)} bytes is not a whole number of {frame_bytes}-byte frames'
        )
    frames = len(data) // frame_bytes
    arr = np.frombuffer(data, dtype='<f4').reshape(frames, bone_count, POSE_FLOATS)
    return arr.copy()


def pose_frame_counts_equal(lengths: list[int], bone_counts: list[int]) -> bool:
    """Merged-palette constraint: every component pose must yield the same frame count."""
    counts = set()
    for length, bones in zip(lengths, bone_counts):
        if bones <= 0 or length % (bones * POSE_STRIDE):
            return False
        counts.add(length // (bones * POSE_STRIDE))
    return len(counts) == 1


def parse_shape_key_config(data: bytes) -> tuple[int, np.ndarray]:
    """Parse a PoolShapeKeyBatchConfigs blob. Returns (batch_start, table u32[128])."""
    if len(data) != SHAPE_CONFIG_BYTES:
        raise ValueError(f'shape key config must be {SHAPE_CONFIG_BYTES} bytes, got {len(data)}')
    batch_start = struct.unpack_from('<I', data, SHAPE_BATCH_START_OFFSET)[0]
    table = np.frombuffer(data, dtype='<u4', count=128, offset=SHAPE_RANGE_TABLE_OFFSET).copy()
    return batch_start, table


@dataclass
class ShapeKeyDelta:
    key_id: int
    vertex_ids: np.ndarray  # u32[n] indices into the component base positions
    xyz: np.ndarray  # float32[n, 3] additive offsets applied before skinning

    @property
    def count(self) -> int:
        return len(self.vertex_ids)


def extract_shape_key_delta(config_data: bytes, ids_data: bytes, deltas_data: bytes,
                            key_id: int) -> ShapeKeyDelta | None:
    """Extract one shape key's sparse deltas. Returns None for empty/invalid keys.

    Enforces nahida's validation invariants: ids stride 4, deltas stride 2 per
    component with exactly 6 bytes per id entry.
    """
    if key_id < 0 or key_id >= SHAPE_KEY_LIMIT:
        return None
    if len(ids_data) % 4 or len(deltas_data) != len(ids_data) // 4 * 6:
        return None
    try:
        batch_start, table = parse_shape_key_config(config_data)
    except ValueError:
        return None
    total_entries = len(ids_data) // 4
    start = batch_start + int(table[key_id])
    end = batch_start + int(table[key_id + 1])
    if start < 0 or end < start or end > total_entries:
        return None
    if end == start:
        return None
    ids = np.frombuffer(ids_data, dtype='<u4')[start:end].copy()
    raw = np.frombuffer(deltas_data, dtype='<f2').reshape(-1, 3)[start:end]
    xyz = raw.astype(np.float32).copy()
    return ShapeKeyDelta(key_id=key_id, vertex_ids=ids, xyz=xyz)


def apply_shape_key(positions: np.ndarray, delta: ShapeKeyDelta, weight: float = 1.0) -> np.ndarray:
    """Apply a sparse delta to base positions (the pre-skinning morph step)."""
    out = positions.copy()
    valid = delta.vertex_ids < len(out)
    ids = delta.vertex_ids[valid]
    out[ids] += delta.xyz[valid] * np.float32(weight)
    return out


_SHAPE_VALUE_RE = re.compile(
    r'\(?\s*sin\(\s*\$([A-Za-z0-9_]+)\s*(?:([+-])\s*([0-9.]+)\s*)?\)\s*\+\s*1\s*\)?\s*/\s*2'
)
_POOL_RE = re.compile(r'^(Pool\w+)\[', re.IGNORECASE)


@dataclass
class ShapeKeyPass:
    """One INI-declared shape key pass: a key of one component driven by a variable."""
    component: str
    key_id: int
    variable: str
    offset: float = 0.0
    configs_resource: str = ''
    ids_resource: str = ''
    deltas_resource: str = ''
    positions_resource: str = ''


def scan_shape_key_passes(sections) -> list[ShapeKeyPass]:
    """Scan parsed INI sections for EFMI shape key declarations.

    Mirrors nahida's collectModelViewerEFMIShapeComponents + detectModelViewerEFMIShapePasses:
    pool resources bind per ``$componentid``; run sections carrying ``$shapekeyid`` and a
    sine ``$shapekeyvalue`` define the animation passes.
    """
    # Pass 1: gather pool bindings per component across all sections first —
    # binding sections and consuming run sections may appear in any file order.
    pools: dict[str, dict[str, str]] = {}
    for section in sections:
        component = ''
        pending: list[tuple[str, str]] = []
        for raw in section.lines:
            line = raw.split(';', 1)[0].strip()
            if '=' not in line:
                continue
            left, right = (part.strip() for part in line.split('=', 1))
            if left.lstrip('$').lower() == 'componentid':
                component = right
                continue
            pm = _POOL_RE.match(left)
            if pm:
                pending.append((pm.group(1).lower(), right))
        if component:
            pools.setdefault(component, {}).update(pending)

    passes: list[ShapeKeyPass] = []
    for section in sections:
        component = ''
        key_id = -1
        value_match = None
        for raw in section.lines:
            line = raw.split(';', 1)[0].strip()
            if '=' not in line:
                continue
            left, right = (part.strip() for part in line.split('=', 1))
            lkey = left.lstrip('$').lower()
            if lkey == 'componentid':
                component = right
                continue
            if lkey == 'shapekeyid':
                try:
                    key_id = int(right)
                except ValueError:
                    pass
                continue
            if lkey == 'shapekeyvalue':
                value_match = _SHAPE_VALUE_RE.search(right.replace(' ', ''))
                continue
        if value_match and component and key_id >= 0:
            sign = -1.0 if value_match.group(2) == '-' else 1.0
            offset = sign * float(value_match.group(3)) if value_match.group(3) else 0.0
            comp_pools = pools.get(component, {})
            passes.append(ShapeKeyPass(
                component=component,
                key_id=key_id,
                variable=value_match.group(1),
                offset=offset,
                configs_resource=comp_pools.get('poolshapekeybatchconfigs', ''),
                ids_resource=comp_pools.get('poolshapekeyvertexids', ''),
                deltas_resource=comp_pools.get('poolshapekeyvertexoffsets', ''),
                positions_resource=comp_pools.get('poolvertexpositions', ''),
            ))
    return passes


# ---------------------------------------------------------------------------
# GIMI-style linear shape keys (KatTheDev/KatModular framework).
# Unlike the native EFMI sparse system, blend buffers are full VB0-isomorphic
# vertex buffers (stride 16: float3 position + packed normal) holding morph
# TARGET positions. The compute shader accumulates weighted deltas:
#   out.position = base + sum((skN - base) * WN)
# with WN = x88..x94 = $<var> [* $shapeKeyLimit]. Validated against the Fangyi
# sample (archive 2226991E, Fangyi/KatModular, AdvShapeKey.hlsl).
# ---------------------------------------------------------------------------

LINEAR_SHADER_TOKENS = ('advshapekey', 'position_shape_linear')
_BLEND_FILE_RE = re.compile(r'Component(\d+)_VB0(?:_([A-Za-z0-9]+))?\.buf$', re.IGNORECASE)
_LIMIT_RE = re.compile(r'\*\s*\$?\\?\w*\\?shapekeylimit', re.IGNORECASE)


@dataclass
class LinearShapeKey:
    """One GIMI-style linear morph target bound to a component VB0."""
    component: int | None
    part: str  # semantic name from filename (BOOBS/ASS/...) or 'base'
    variable: str  # driver variable, last segment after namespace
    exaggerated: bool  # True when weight = var * shapeKeyLimit (range beyond 1.0)
    weight_index: int  # x88..x94 -> 88..94
    blend_resource: str
    blend_filename: str
    base_resource: str
    base_filename: str
    multi_key: bool  # AdvShapeKey (multi) vs position_shape_linear (single)


def scan_linear_shape_keys(sections, resources: dict) -> list[LinearShapeKey]:
    """Scan parsed INI sections + resource defs for GIMI-style linear shape keys.

    `resources` maps resource name -> ResourceDef (needs `.filename`). Returns one
    entry per (blend target, weight slot) pair. Slots cs-t51..t57 pair with weights
    x88..x94 in order; cs-t50 identifies the base VB0 resource.
    """
    out: list[LinearShapeKey] = []
    for section in sections:
        name = getattr(section, 'name', '') or getattr(section, 'header', '') or ''
        if not name.lower().startswith('customshader'):
            continue
        lines = getattr(section, 'lines', []) or []
        cs = ''
        for raw in lines:
            line = raw.split(';', 1)[0].strip()
            if line.lower().startswith('cs') and '=' in line:
                cs = line.split('=', 1)[1].strip().lower().replace('\\', '/')
                break
        if not any(tok in cs for tok in LINEAR_SHADER_TOKENS):
            continue
        multi = 'advshapekey' in cs

        weights: dict[int, tuple[str, bool]] = {}
        binds: dict[int, str] = {}
        base_res = ''
        for raw in lines:
            line = raw.split(';', 1)[0].strip()
            if '=' not in line:
                continue
            left, right = (part.strip() for part in line.split('=', 1))
            lkey = left.lower()
            wm = re.fullmatch(r'x(8[8-9]|9[0-4])', lkey)
            if wm:
                varname = ''
                vm = re.search(r'\\([A-Za-z0-9_]+)\s*(?:\*|$)', right)
                if vm:
                    varname = vm.group(1)
                elif right.startswith('$'):
                    varname = right.lstrip('$').split()[0]
                if varname and 'shapekeylimit' not in varname.lower():
                    weights[int(wm.group(1))] = (varname, bool(_LIMIT_RE.search(right)))
                continue
            bm = re.fullmatch(r'cs-t(5[0-7])', lkey)
            if bm:
                res = re.sub(r'^(copy|ref)\s+', '', right).strip()
                # Sections end with `cs-t5x = null` cleanup lines; keep the first
                # non-null binding (the operative one at Dispatch time).
                if res.lower() == 'null':
                    continue
                slot = int(bm.group(1))
                if slot == 50:
                    base_res = base_res or res
                elif slot not in binds:
                    binds[slot] = res

        for slot, res_name in sorted(binds.items()):
            weight_index = 88 + (slot - 51)
            variable, exaggerated = weights.get(weight_index, ('', False))
            rd = resources.get(res_name)
            filename = (getattr(rd, 'filename', '') or '') if rd else ''
            fm = _BLEND_FILE_RE.search(filename.replace('\\', '/'))
            component = int(fm.group(1)) if fm else None
            part = (fm.group(2) or 'base') if fm else res_name
            base_rd = resources.get(base_res)
            out.append(LinearShapeKey(
                component=component,
                part=part,
                variable=variable,
                exaggerated=exaggerated,
                weight_index=weight_index,
                blend_resource=res_name,
                blend_filename=filename,
                base_resource=base_res,
                base_filename=(getattr(base_rd, 'filename', '') or '') if base_rd else '',
                multi_key=multi,
            ))
    return out


def extract_linear_delta(base_vb0_path, blend_path, stride: int = 16) -> np.ndarray:
    """Dense per-vertex position delta: blend - base, both stride-16 VB0 layouts.

    Raises ValueError on size mismatch — the shader indexes both buffers by the
    same thread id, so vertex counts must agree exactly.
    """
    base = np.fromfile(str(base_vb0_path), dtype=np.uint8)
    blend = np.fromfile(str(blend_path), dtype=np.uint8)
    if len(base) != len(blend):
        raise ValueError(f'blend/base size mismatch: {len(blend)} vs {len(base)}')
    if len(base) % stride:
        raise ValueError(f'vb0 size {len(base)} not divisible by stride {stride}')
    base_pos = base.reshape(-1, stride)[:, :12].copy().view('<f4').reshape(-1, 3)
    blend_pos = blend.reshape(-1, stride)[:, :12].copy().view('<f4').reshape(-1, 3)
    return (blend_pos - base_pos).astype(np.float32)
