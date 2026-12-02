"""Bake author-supplied SiBoss compute mappings into a native target palette."""
import re

import numpy as np

from studio.pipeline.efmi.texture_hash import crc32c_append


def boss_palette_plan(parsed, meshes):
    """Match LOD0 draw entry hashes to enemy index streams and validate map dimensions."""
    init = parsed.section('CommandListSiBossInitializeMaps')
    shader = parsed.section('CustomShaderSiBossImportMappedBones')
    if not init or not shader:
        raise ValueError('This boss target requires the mod\'s SiBoss bone import shader and mapping tables')
    source = parsed.root / shader.kv.get('cs', '')
    # These author maps encode a destination joint followed by a row of
    # coefficients in the native palette of the draw currently dispatched.
    code = re.sub(r'\s+', '', source.read_text(encoding='utf-8-sig'))
    required = ('uintmapBase=thread.x*(columns+1);', 'uintdestination=(uint)Mapping[mapBase];',
                'floatweight=Mapping[mapBase+1+bone];', 'row0+=NativeBones[src]*weight;',
                'row1+=NativeBones[src+1]*weight;', 'row2+=NativeBones[src+2]*weight;',
                'row0.xyz*=meshScale;', 'row1.xyz*=meshScale;', 'row2.xyz*=meshScale;')
    if not all(token in code for token in required):
        raise ValueError('Unrecognized SiBoss bone import kernel')
    hashes = {}
    for mesh in meshes:
        if mesh['lod'] == 0:
            hashes.setdefault(mesh['index_hash'], []).append(mesh)
    targets = {}
    for cid, component in parsed.components.items():
        ids = {component.hash}
        for section in parsed.sections:
            if section.kv.get('$si_boss_entry_lod') in ('0', '-1') and section.kv.get(r'$\EFMIv1\component_id') == str(cid):
                ids.add(section.kv.get('hash'))
        candidates = [m for h in sorted(filter(None, ids)) for m in hashes.get(h, [])]
        cols = init.kv.get(f'$PoolSiBossMapColumns[{cid} * 4 + 0]')
        if not cols:
            continue
        cols = int(cols)
        candidates = [m for m in candidates if len(m['bone_paths']) == cols]
        if len(candidates) > 1:
            # Some enemy VFX renderers share the index stream with a clothing
            # renderer. Keep their native effect and target the surface once.
            surfaces = [m for m in candidates if '_vfxpart_' not in m['name'].casefold()]
            if len(surfaces) == 1:
                candidates = surfaces
        if len(candidates) != 1:
            raise ValueError(f'Component {cid}: expected one boss LOD0 mesh matching its index hash and {cols} bones, found {len(candidates)}')
        map_key = f'PoolSiBossMaps[{cid} * 4 + 0]'
        raw_map = init.kv.get(map_key) or init.kv.get(map_key.lower())
        if not raw_map:
            continue
        name = raw_map.split()[-1]
        resource = parsed.resources[name]
        path = parsed.root / resource.normalized_filename
        rows = int(init.kv[f'$PoolSiBossMapRows[{cid} * 4 + 0]'])
        matrix = np.fromfile(path, '<f4').reshape(rows, cols + 1)
        if (not np.all(np.isfinite(matrix)) or np.any(matrix < 0)
                or not np.array_equal(matrix[:, 0], matrix[:, 0].astype(int))
                or not np.allclose(matrix[:, 1:].sum(axis=1), 1, atol=1e-5)):
            raise ValueError(f'Invalid bone map {path}')
        targets[cid] = candidates[0], matrix
    if not targets:
        raise ValueError('No file-backed boss palette could be resolved')
    return targets


def index_hash(indices):
    array = np.asarray(indices)
    dtype = '<u2' if array.max() <= 65535 else '<u4'
    return f'{crc32c_append(0, array.astype(dtype).tobytes()):08x}'


def bake_weights(weights, indices, rows):
    """Merge weights for the same native slot before keeping the four largest influences."""
    native_count = max(slot for row in rows.values() for slot, _ in row) + 1
    table = np.zeros((max(map(int, rows)) + 1, native_count), np.float32)
    for source, entries in rows.items():
        for slot, value in entries:
            table[int(source), slot] += value
    active = indices[weights > 0]
    if active.size and (active.max() >= len(table) or np.any(table[active].sum(axis=1) == 0)):
        raise ValueError('Weighted vertex references an unmapped boss joint')
    out_w = np.zeros_like(weights)
    out_i = np.zeros_like(indices)
    for start in range(0, len(weights), 512):
        group = slice(start, start + 512)
        ids = np.where(weights[group] > 0, indices[group], 0)
        combined = (table[ids] * weights[group, :, None]).sum(axis=1)
        keep = np.argsort(-combined, axis=1, kind='stable')[:, :4]
        retained = np.take_along_axis(combined, keep, axis=1)
        out_w[group, :keep.shape[1]] = retained / np.maximum(retained.sum(axis=1, keepdims=True), 1e-12)
        out_i[group, :keep.shape[1]] = keep
    return out_w, out_i
