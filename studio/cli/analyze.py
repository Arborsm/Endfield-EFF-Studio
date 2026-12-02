"""Cross-stage conversion analyzer: EFMI source vs exported EFF package.

Independent-truth numeric checks that the self-consistent audit trio cannot cover:

- bone round-trip: per-vertex dominant bone path comparison (EFMI VB2 -> official
  palette vs EFF skin -> exported palette), joined by position (X-mirrored).
- coverage: voxel occupancy diff between source visible geometry and exported
  default-visible parts (missing arms/legs/hair class).
- inflation: vertex duplication ratio per exported mesh (lost custom normals class).
- textures: flat/dark diffuse pixel stats + source-vs-export binding drop counts.
- parser consistency: multiple entry sections per component (tier overwrite class),
  primary match_index_count vs official LOD tiers.
- mirror sanity: X-mirrored vertex pairs dominant bone L/R consistency; exported
  bone paths missing from the official skeleton.

Baselines: --write-baseline stores the report; --diff compares two reports.

Usage:
    python studio/cli/analyze.py --package <dir|library-name> [--mod <dir>]
        [--eff <dir>] [--report out.json] [--write-baseline] [--diff other.json]
    python studio/cli/analyze.py --batch [--only substr,...] [--workers 4]
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import re
import struct
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.paths import data_root as _data_root  # noqa: E402
DATA = _data_root()

MOD_LIBRARY = Path('E:/Games/GRYPHLINK/games/Arknights Endfield/plugin/mod_library')
GAME_MODS = Path('E:/Games/GRYPHLINK/games/Arknights Endfield/plugin/mods')
BASELINES = DATA / 'outputs' / 'analysis' / 'baselines'


def _load_eiem_format():
    import importlib.util
    for cand in [
        Path(r'C:\Users\26537\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons\EFF_Blender\eiem_format.py'),
        ROOT / 'reference' / 'upstream' / 'EFF-blender' / 'eiem_format.py',
    ]:
        if cand.is_file():
            spec = importlib.util.spec_from_file_location('eiem_format', cand)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise RuntimeError('eiem_format.py not found')


# ---------------------------------------------------------------------------
# INI parsing helpers (exported package side)
# ---------------------------------------------------------------------------

def parse_export_ini(path: Path) -> dict:
    sections: dict[str, dict[str, str]] = {}
    order: list[str] = []
    cur: str | None = None
    for raw in path.read_text(encoding='utf-8', errors='replace').splitlines():
        s = raw.strip()
        if not s or s.startswith(';'):
            continue
        m = re.fullmatch(r'\[(.+)\]', s)
        if m:
            cur = m.group(1)
            sections.setdefault(cur, {})
            order.append(cur)
            continue
        if cur is not None and '=' in s:
            k, v = s.split('=', 1)
            sections[cur][k.strip()] = v.strip()
    return {'sections': sections, 'order': order}


def eval_visible_expr(expr: str, variables: dict[str, int]) -> bool | None:
    """Evaluate simple EFF visibility expressions against persisted switch state.

    Supports `$var == n`, `!=`, `&&`, `||`, parentheses, unary `!`. Returns None
    when evaluation is impossible (unknown variable or unparsable).
    """
    if not expr:
        return True
    tokens = re.findall(r'\$\w+|==|!=|&&|\|\||!|\(|\)|\d+|true|false', expr)
    if not tokens:
        return None
    pos = [0]
    unknown = [False]

    def peek():
        return tokens[pos[0]] if pos[0] < len(tokens) else None

    def eat():
        t = peek()
        pos[0] += 1
        return t

    def parse_or():
        v = parse_and()
        while peek() == '||':
            eat()
            r = parse_and()
            v = None if v is None or r is None else bool(v or r)
        return v

    def parse_and():
        v = parse_cmp()
        while peek() == '&&':
            eat()
            r = parse_cmp()
            v = None if v is None or r is None else bool(v and r)
        return v

    def parse_cmp():
        if peek() == '(':
            eat()
            v = parse_or()
            if peek() == ')':
                eat()
            return v
        if peek() == '!':
            eat()
            v = parse_cmp()
            return None if v is None else not v
        tok = eat()
        if tok in ('true', 'false'):
            return tok == 'true'
        if tok and tok.startswith('$'):
            op = eat()
            val = eat()
            if op in ('==', '!=') and val and val.isdigit():
                if tok not in variables:
                    unknown[0] = True
                    return None
                res = variables[tok] == int(val)
                return res if op == '==' else not res
            unknown[0] = True
            return None
        if tok and tok.isdigit():
            return bool(int(tok))
        unknown[0] = True
        return None

    try:
        result = parse_or()
    except (IndexError, ValueError, TypeError):
        return None
    if unknown[0]:
        return None
    return result


# ---------------------------------------------------------------------------
# EFMI source side
# ---------------------------------------------------------------------------

def load_efmi_side(mod_dir: Path, eff_source: Path | None, eiem):
    """Decode source geometry positions and bone assignments independent of the
    pipeline's own slot map: match each component's primary match_index_count to
    official meshes (exact count, lowest LOD tier first) and use that palette."""
    import studio.pipeline.efmi.parser as emr
    from studio.pipeline.efmi.buffers import load_mesh_buffers

    parsed = emr.parse_mod(mod_dir)

    official: list[dict] = []
    if eff_source and (eff_source / 'meshes').is_dir():
        lod_token = re.compile(r'_lod(\d+)', re.IGNORECASE)
        for p in sorted((eff_source / 'meshes').glob('*_lod*.mesh')):
            lm = lod_token.search(p.stem)
            try:
                m = eiem.read_mesh(p)
            except (OSError, ValueError, KeyError, struct.error):
                continue
            official.append({
                'file': p.name, 'lod': int(lm.group(1)) if lm else 0,
                'index_count': m['index_count'],
                'bone_paths': m.get('bone_paths') or [],
            })

    def match_official(want: int | None):
        if not want:
            return None
        for lod in range(5):
            exact = [m for m in official if m['lod'] == lod and m['index_count'] == want]
            if exact:
                return exact[0]
        return None

    # global position-keyed bone map: key = quantized (x,y,z) with x mirrored for EFF space
    pos_bone: dict[tuple, list[tuple[str, float]]] = {}
    comp_info: dict[int, dict] = {}
    warnings: list[str] = []

    # 1mm quantization with mirrored X: Blender round-trip epsilon noise (~1e-6)
    # almost never crosses a 1mm cell boundary, and benign collisions only merge
    # adjacent vertices which share dominant bones in practice
    def quantize(arr):
        return (np.round(arr[:, 0] * -1000.0), np.round(arr[:, 1] * 1000.0), np.round(arr[:, 2] * 1000.0))

    for cid, comp in sorted(parsed.components.items()):
        if not comp.draws or getattr(comp, 'cpu_posed', False):
            continue
        official_match = match_official(comp.match_index_count)
        palette = []
        if official_match:
            palette = [p.rsplit('/', 1)[-1] for p in official_match['bone_paths']]
        comp_info[cid] = {
            'match_index_count': comp.match_index_count,
            'hash': comp.hash,
            'official_mesh': official_match['file'] if official_match else None,
            'official_lod': official_match['lod'] if official_match else None,
            'palette_size': len(palette),
            'draws': len(comp.draws),
        }
        if not palette:
            continue
        # decode once per distinct buffer set; vb2 preferred = non-LOD variant
        cache: dict[tuple, dict] = {}
        for draw in comp.draws:
            resource_names = dict(comp.resources)
            resource_names.update(draw.resources or {})
            # Prefer the non-LOD vb2 when the command list resolved to the _LOD one
            vb2 = resource_names.get('vb2') or ''
            if vb2.endswith('_LOD'):
                alt = vb2[:-4]
                if alt in parsed.resources:
                    resource_names['vb2'] = alt
            key = tuple(resource_names.get(k, '') for k in ('ib', 'vb0', 'vb2'))
            if key not in cache:
                try:
                    cache[key] = load_mesh_buffers(mod_dir, parsed, resource_names)
                except (OSError, ValueError, KeyError, struct.error) as exc:
                    warnings.append(f'C{cid}: buffer decode failed: {exc}')
                    cache[key] = None
            buffers = cache[key]
            if buffers is None:
                continue
            try:
                ib = buffers['ib']
                pos = buffers['positions']
                weights = buffers['weights']
                blend = buffers['blend_indices']
            except (KeyError, TypeError):
                continue
            first, count = int(draw.first), int(draw.count)
            if first + count > len(ib):
                count = len(ib) - first
            if count <= 0:
                continue
            tri_idx = np.asarray(ib[first:first + count], dtype=np.uint32)
            uniq = np.unique(tri_idx)
            uniq = uniq[uniq < len(pos)]
            if not len(uniq):
                continue
            p = pos[uniq]
            w = weights[uniq]
            b = blend[uniq].astype(np.uint32)
            qx, qy, qz = quantize(p)
            dom = w.argmax(axis=1)
            for row in range(len(uniq)):
                bi = int(b[row, dom[row]])
                if 0 <= bi < len(palette):
                    leaf = palette[bi]
                else:
                    leaf = f'OOB{bi}'
                wt = float(w[row, dom[row]])
                item = (leaf, wt, cid)
                k = (int(qx[row]), int(qy[row]), int(qz[row]))
                entry = pos_bone.get(k)
                if entry is None:
                    pos_bone[k] = [item]
                else:
                    entry.append(item)

    return {
        'parsed': parsed,
        'pos_bone': pos_bone,
        'comp_info': comp_info,
        'warnings': warnings,
    }


# ---------------------------------------------------------------------------
# Exported package side
# ---------------------------------------------------------------------------

def load_export_side(pkg_dir: Path, eiem):
    ini_file = pkg_dir / 'mod.ini'
    if not ini_file.is_file():
        ini_file = pkg_dir / 'mod.ini.off'  # library-disabled packages
    ini = parse_export_ini(ini_file)
    sections = ini['sections']

    persist: dict[str, int] = {}
    for sec_name, kv in sections.items():
        if sec_name.lower() == 'constants':
            for k, v in kv.items():
                m = re.fullmatch(r'persist\s+(\$\w+)', k)
                if m:
                    try:
                        persist[m.group(1)] = int(v)
                    except ValueError:
                        pass
        # some exports write `persist $switch=1` as key; handle both orders
    if 'Constants' in sections:
        for k, v in sections['Constants'].items():
            for mm in re.finditer(r'(\$\w+)', k):
                pass

    parts = []
    for name in ini['order']:
        if not name.startswith('Part'):
            continue
        kv = sections[name]
        mesh_ref = kv.get('mesh', '')
        mesh_sec = sections.get(mesh_ref, {})
        mesh_path = mesh_sec.get('path', '')
        visible_expr = kv.get('visible', '')
        parts.append({
            'part': name,
            'mesh_ref': mesh_ref,
            'mesh_path': mesh_path,
            'visible_expr': visible_expr,
            'visible_default': eval_visible_expr(visible_expr, persist),
            'material': kv.get('material', ''),
            'target': kv.get('target.asset') or kv.get('target', ''),
        })

    meshes = []
    for part in parts:
        mp = pkg_dir / part['mesh_path'] if part['mesh_path'] else None
        if mp is None or not mp.is_file():
            continue
        try:
            m = eiem.read_format3_mesh_resource(mp)
        except (OSError, ValueError, KeyError, struct.error) as exc:
            meshes.append({'part': part['part'], 'error': str(exc)})
            continue
        vtx = np.asarray(m['vertices'][: m['vertex_count'] * 3], dtype=np.float32).reshape((-1, 3))
        skin = m['skin']
        bone_paths = [p.rsplit('/', 1)[-1] for p in (m.get('bone_paths') or [])]
        dom_leaf = []
        dom_weight = []
        for rec in skin[: len(vtx)]:
            ws, idxs = rec[0], rec[1]
            k = int(np.argmax(ws))
            bi = idxs[k]
            leaf = bone_paths[bi] if 0 <= bi < len(bone_paths) else f'OOB{bi}'
            dom_leaf.append(leaf)
            dom_weight.append(float(ws[k]))
        meshes.append({
            'part': part['part'],
            'visible_default': part['visible_default'],
            'visible_expr': part['visible_expr'],
            'vertex_count': int(m['vertex_count']),
            'positions': vtx,
            'dom_leaf': dom_leaf,
            'dom_weight': dom_weight,
            'bone_paths': bone_paths,
            'bone_sources': m.get('bone_sources') or [],
            'index_count': int(m['index_count']),
            'file': part['mesh_path'],
        })

    textures = []
    for name in ini['order']:
        kv = sections[name]
        if 'dds' in kv and name.startswith('Texture'):
            textures.append({'section': name, 'dds': kv['dds'], 'source_asset': kv.get('source.asset', '')})

    return {'parts': parts, 'meshes': meshes, 'textures': textures, 'persist': persist, 'ini': ini}


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------


def mirror_leaf_name(leaf: str) -> str:
    """Unity->EFF conversion is a true X mirror: bones physically swap sides, so a
    vertex skinned to a left bone in EFMI source space must land on the mirrored
    right bone in EFF space. The correct round-trip expectation is
    export_leaf == mirror(source_leaf), not equality."""
    import re as _re
    def repl(m):
        return 'R' if m.group(0) == 'L' else 'L'
    # swap standalone L/R letters in common bone naming patterns
    out = _re.sub(r'(?<=[_\s])L(?=_|)', 'R', leaf)
    out = _re.sub(r'(?<=[_\s])R(?=_|)', 'L', out) if out == leaf else out
    if out == leaf:
        # patterns like Bip001_LCalf / LThighTwist: letter after underscore
        if '_L' in leaf:
            out = leaf.replace('_L', '_R', 1)
        elif '_R' in leaf:
            out = leaf.replace('_R', '_L', 1)
    return out


def check_bone_roundtrip(efmi, export, sample_per_mesh=3000):
    """Per-vertex dominant bone comparison joined by quantized position."""
    pos_bone = efmi['pos_bone']
    if not pos_bone:
        return {'status': 'skip', 'reason': 'no source bone data'}
    per_mesh = []
    total_cmp = total_match = total_unmatched_pos = 0
    for mesh in export['meshes']:
        if 'positions' not in mesh or not len(mesh['positions']):
            continue
        pos = mesh['positions']
        n = len(pos)
        step = max(1, n // sample_per_mesh)
        qx = np.round(pos[:, 0] * 1000.0).astype(np.int64)
        qy = np.round(pos[:, 1] * 1000.0).astype(np.int64)
        qz = np.round(pos[:, 2] * 1000.0).astype(np.int64)
        cmp_n = match = unmatched = 0
        mismatch_examples = []
        for i in range(0, n, step):
            k = (int(qx[i]), int(qy[i]), int(qz[i]))
            src = pos_bone.get(k)
            if not src:
                unmatched += 1
                continue
            # dominant source bone = highest weight entry
            src_dom = max(src, key=lambda it: it[1])[0]
            cmp_n += 1
            want = mirror_leaf_name(src_dom)
            if want == mesh['dom_leaf'][i] or src_dom == mesh['dom_leaf'][i]:
                match += 1
            elif len(mismatch_examples) < 3:
                mismatch_examples.append(f'{mesh["dom_leaf"][i]}<-{src_dom}')
        total_cmp += cmp_n
        total_match += match
        total_unmatched_pos += unmatched
        rate = (match / cmp_n) if cmp_n else None
        per_mesh.append({
            'part': mesh['part'],
            'compared': cmp_n,
            'matched': match,
            'match_rate': round(rate, 4) if rate is not None else None,
            'unmatched_positions': unmatched,
            'examples': mismatch_examples,
        })
    overall = (total_match / total_cmp) if total_cmp else None
    worst = sorted((p for p in per_mesh if p['match_rate'] is not None and p['compared'] > 20),
                   key=lambda p: p['match_rate'])[:8]
    status = 'ok'
    if overall is not None and overall < 0.9:
        status = 'fail'
    elif overall is not None and overall < 0.97:
        status = 'warn'
    return {
        'status': status,
        'overall_match_rate': round(overall, 4) if overall is not None else None,
        'compared': total_cmp,
        'unmatched_positions': total_unmatched_pos,
        'worst_meshes': worst,
    }


def check_coverage(efmi, export, voxel=0.02):
    pos_bone = efmi['pos_bone']
    if not pos_bone or not export['meshes']:
        return {'status': 'skip', 'reason': 'insufficient data'}
    # source occupancy from pos_bone keys (already EFF-space quantized at 0.1mm)
    scale = 1000.0 * voxel  # keys are 1mm units; convert to voxel units
    src_vox = set()
    for k in pos_bone.keys():
        src_vox.add((int(k[0] // scale), int(k[1] // scale), int(k[2] // scale)))
    exp_vox = set()
    visible_tris = 0
    hidden_parts = 0
    for mesh in export['meshes']:
        if mesh.get('visible_default') is False:
            hidden_parts += 1
        pos = mesh.get('positions')
        if pos is None or not len(pos):
            continue
        visible_tris += mesh.get('index_count', 0) // 3
        vx = np.floor(pos[:, 0] / voxel).astype(np.int64)
        vy = np.floor(pos[:, 1] / voxel).astype(np.int64)
        vz = np.floor(pos[:, 2] / voxel).astype(np.int64)
        for i in range(0, len(pos), max(1, len(pos) // 20000)):
            exp_vox.add((int(vx[i]), int(vy[i]), int(vz[i])))
    missing = src_vox - exp_vox
    extra = exp_vox - src_vox
    missing_ratio = len(missing) / max(1, len(src_vox))
    # where are the missing voxels? height histogram gives arms/legs/head hints
    zs = sorted(z * voxel for _, _, z in sorted(missing)) if missing else []
    zmin = round(min(zs), 2) if zs else None
    zmax = round(max(zs), 2) if zs else None
    status = 'ok'
    if missing_ratio > 0.15:
        status = 'fail'
    elif missing_ratio > 0.05:
        status = 'warn'
    return {
        'status': status,
        'source_voxels': len(src_vox),
        'export_voxels': len(exp_vox),
        'missing_voxels': len(missing),
        'missing_ratio': round(missing_ratio, 4),
        'extra_voxels': len(extra),
        'missing_z_range': [zmin, zmax],
        'hidden_parts': hidden_parts,
    }


def check_inflation(export):
    per_mesh = []
    worst_ratio = 1.0
    for mesh in export['meshes']:
        pos = mesh.get('positions')
        if pos is None or not len(pos):
            continue
        n = len(pos)
        distinct = len(np.unique(np.round(pos, 5), axis=0))
        ratio = n / max(1, distinct)
        worst_ratio = max(worst_ratio, ratio)
        if ratio > 1.15:
            per_mesh.append({'part': mesh['part'], 'vertices': n, 'distinct_positions': distinct, 'ratio': round(ratio, 3)})
    status = 'ok'
    if worst_ratio > 1.8:
        status = 'fail'
    elif worst_ratio > 1.15:
        status = 'warn'
    return {'status': status, 'worst_ratio': round(worst_ratio, 3), 'inflated_meshes': sorted(per_mesh, key=lambda x: -x['ratio'])[:8]}


def check_textures(pkg_dir: Path, export, efmi):
    from studio.pipeline.efmi.texture_heuristics import TextureKindInference
    helper = TextureKindInference(pkg_dir, {})
    flat = []
    dark = []
    missing_files = []
    sampled = 0
    for tex in export['textures']:
        p = pkg_dir / tex['dds']
        if not p.is_file():
            missing_files.append(tex['dds'])
            continue
        stats = helper.sample_dds_rgb_stats(p)
        if stats is None:
            continue
        sampled += 1
        rgb_mean_max, nonzero_ratio, alpha_mean, trans_alpha = stats
        name = tex['dds']
        if nonzero_ratio < 0.02:
            dark.append({'texture': name, 'nonzero_ratio': round(nonzero_ratio, 4), 'asset': tex['source_asset']})
        elif rgb_mean_max < 0.08 and alpha_mean > 0.9:
            dark.append({'texture': name, 'rgb_mean_max': round(rgb_mean_max, 4), 'asset': tex['source_asset']})
    # binding coverage: count of source-side declared textures vs exported
    src_count = 0
    parsed = efmi.get('parsed')
    if parsed is not None:
        seen = set()
        for res in parsed.resources.values():
            fn = getattr(res, 'normalized_filename', None) or getattr(res, 'filename', None)
            if fn and fn.lower().endswith('.dds'):
                seen.add(fn.lower())
        src_count = len(seen)
    exp_count = len(export['textures'])
    status = 'ok'
    if missing_files:
        status = 'fail'
    elif len(dark) >= 2 or (src_count and exp_count < src_count * 0.4):
        status = 'warn'
    return {
        'status': status,
        'exported_textures': exp_count,
        'source_dds_resources': src_count,
        'sampled': sampled,
        'dark_or_flat': dark[:8],
        'missing_files': missing_files[:8],
    }


def check_parser_consistency(mod_dir: Path, efmi):
    """Re-scan INI for multiple entry sections per component (tier overwrite class)
    and report matched official LOD tiers."""
    rows = []
    try:
        text_sections = {}
        for ini in sorted(mod_dir.glob('*.ini')):
            if 'backup' in ini.name.lower() or ini.name.lower().startswith('disabled'):
                continue
            cur = None
            for raw in ini.read_text(encoding='utf-8', errors='replace').splitlines():
                s = raw.strip()
                m = re.fullmatch(r'\[(.+)\]', s)
                if m:
                    cur = m.group(1)
                    text_sections.setdefault(cur, {})
                    continue
                if cur and '=' in s:
                    k, v = s.split('=', 1)
                    text_sections[cur].setdefault(k.strip(), v.strip())
    except OSError:
        pass
    per_comp: dict[int, list] = {}
    for name, kv in text_sections.items():
        m = re.fullmatch(r'TextureOverride_(?:EntryPoint_)?Component(\d+)(_LOD0)?', name)
        if not m:
            continue
        cid = int(m.group(1))
        try:
            mic = int(kv.get('match_index_count', '0'))
        except ValueError:
            mic = 0
        per_comp.setdefault(cid, []).append({'section': name, 'suffix': bool(m.group(2)), 'match_index_count': mic})
    multi = []
    for cid, lst in sorted(per_comp.items()):
        if len(lst) > 1:
            counts = sorted({x['match_index_count'] for x in lst if x['match_index_count']})
            plain = next((x for x in lst if not x['suffix']), None)
            adopted = efmi['comp_info'].get(cid, {}).get('match_index_count')
            ok = plain is not None and adopted == plain['match_index_count']
            multi.append({
                'component': cid,
                'sections': len(lst),
                'counts': counts,
                'primary_count': plain['match_index_count'] if plain else None,
                'adopted_count': adopted,
                'correct_tier': ok,
            })
    lod_mismatches = []
    for cid, info in efmi['comp_info'].items():
        if info.get('official_lod') and info['official_lod'] > 0:
            lod_mismatches.append({'component': cid, 'official_mesh': info['official_mesh'], 'lod': info['official_lod']})
    status = 'ok'
    if any(not x['correct_tier'] for x in multi) or lod_mismatches:
        status = 'fail'
    return {'status': status, 'multi_entry_components': multi, 'reduced_lod_matches': lod_mismatches}


def check_mirror_sanity(export, max_pairs=4000):
    """X-mirrored vertex pairs should have mirrored L/R dominant bones."""
    def mirror_of(leaf):
        if '_L_' in leaf or leaf.startswith('L_') or 'Left' in leaf or '_L' in leaf[-3:]:
            return leaf.replace('_L_', '_R_').replace('Left', 'Right'), True
        if '_R_' in leaf or leaf.startswith('R_') or 'Right' in leaf or '_R' in leaf[-3:]:
            return leaf.replace('_R_', '_L_').replace('Right', 'Left'), True
        return None, False

    total_pairs = consistent = 0
    worst = []
    for mesh in export['meshes']:
        pos = mesh.get('positions')
        dom_leaf = mesh.get('dom_leaf') or []
        if pos is None or len(pos) < 100 or len(dom_leaf) < len(pos):
            continue
        idx_by_key = {}
        qx = np.round(pos[:, 0] * 10000.0).astype(np.int64)
        qy = np.round(pos[:, 1] * 10000.0).astype(np.int64)
        qz = np.round(pos[:, 2] * 10000.0).astype(np.int64)
        for i in range(len(pos)):
            idx_by_key.setdefault((int(qx[i]), int(qy[i]), int(qz[i])), i)
        pairs = 0
        good = 0
        examples = []
        for i in range(0, len(pos), max(1, len(pos) // max_pairs)):
            if pos[i, 0] == 0:
                continue
            k = (-int(qx[i]), int(qy[i]), int(qz[i]))
            j = idx_by_key.get(k)
            if j is None:
                continue
            leaf_a = mesh['dom_leaf'][i]
            leaf_b = mesh['dom_leaf'][j]
            mir, is_lr = mirror_of(leaf_a)
            if not is_lr:
                continue
            pairs += 1
            if mir == leaf_b or leaf_a == leaf_b:
                good += 1
            elif len(examples) < 3:
                examples.append(f'{leaf_a}!~{leaf_b}')
        total_pairs += pairs
        consistent += good
        if pairs > 30:
            rate = good / pairs
            if rate < 0.7:
                worst.append({'part': mesh['part'], 'pairs': pairs, 'consistency': round(rate, 3), 'examples': examples})
    rate = (consistent / total_pairs) if total_pairs else None
    status = 'ok'
    if rate is not None and rate < 0.6:
        status = 'fail'
    elif rate is not None and rate < 0.8:
        status = 'warn'
    return {'status': status, 'pairs': total_pairs, 'consistency': round(rate, 4) if rate is not None else None, 'worst_meshes': sorted(worst, key=lambda x: x['consistency'])[:6]}


def check_unresolved_bones(export, eff_source: Path | None, eiem):
    if not eff_source or not (eff_source / 'meshes').is_dir():
        return {'status': 'skip', 'reason': 'no official source'}
    official_bones = set()
    for p in (eff_source / 'meshes').glob('*_lod0*.mesh'):
        try:
            m = eiem.read_mesh(p)
        except (OSError, ValueError, KeyError, struct.error):
            continue
        for bp in (m.get('bone_paths') or []):
            official_bones.add(bp.rsplit('/', 1)[-1])
    missing: dict[str, list] = {}
    for mesh in export['meshes']:
        for leaf in mesh.get('bone_paths') or []:
            if leaf not in official_bones:
                missing.setdefault(leaf, []).append(mesh['part'])
    status = 'fail' if missing else 'ok'
    return {'status': status, 'missing_bones': [{'bone': k, 'parts': sorted(set(v))[:4]} for k, v in sorted(missing.items())][:12]}


# ---------------------------------------------------------------------------
# Report / baseline
# ---------------------------------------------------------------------------

def analyze_one(pkg_dir: Path, mod_dir: Path | None, eff_source: Path | None, eiem) -> dict:
    t0 = time.time()
    report = {'package': pkg_dir.name, 'checks': {}, 'errors': []}
    export = load_export_side(pkg_dir, eiem)
    report['export_summary'] = {
        'parts': len(export['parts']),
        'meshes_decoded': sum(1 for m in export['meshes'] if 'positions' in m),
        'mesh_errors': [m for m in export['meshes'] if 'error' in m][:4],
        'textures': len(export['textures']),
    }
    efmi = {'pos_bone': {}, 'comp_info': {}, 'warnings': [], 'parsed': None}
    if mod_dir and mod_dir.is_dir():
        try:
            efmi = load_efmi_side(mod_dir, eff_source, eiem)
        except Exception as exc:  # noqa: BLE001 - Broad catch: report EFMI parse failure without aborting package checks
            report['errors'].append(f'efmi parse failed: {exc}')
    else:
        report['errors'].append('no efmi source resolved; source-dependent checks skipped')

    report['checks']['bone_roundtrip'] = check_bone_roundtrip(efmi, export) if efmi['pos_bone'] else {'status': 'skip', 'reason': 'no efmi source'}
    report['checks']['coverage'] = check_coverage(efmi, export) if efmi['pos_bone'] else {'status': 'skip', 'reason': 'no efmi source'}
    report['checks']['inflation'] = check_inflation(export)
    report['checks']['textures'] = check_textures(pkg_dir, export, efmi)
    if mod_dir and mod_dir.is_dir():
        report['checks']['parser_consistency'] = check_parser_consistency(mod_dir, efmi)
    report['checks']['mirror_sanity'] = check_mirror_sanity(export)
    report['checks']['unresolved_bones'] = check_unresolved_bones(export, eff_source, eiem)
    if efmi['warnings']:
        report['errors'].extend(efmi['warnings'][:6])
    report['seconds'] = round(time.time() - t0, 1)

    worst = 'ok'
    for c in report['checks'].values():
        if c.get('status') == 'fail':
            worst = 'fail'
        elif c.get('status') == 'warn' and worst == 'ok':
            worst = 'warn'
    report['verdict'] = worst
    return report


def print_report(report: dict, verbose=False):
    print(f"== {report['package']}  verdict={report['verdict']}  ({report['seconds']}s)")
    es = report.get('export_summary', {})
    print(f"   export: parts={es.get('parts')} meshes={es.get('meshes_decoded')} textures={es.get('textures')}")
    for name, c in report['checks'].items():
        status = c.get('status')
        line = f"   [{status:4s}] {name}"
        details = []
        if name == 'bone_roundtrip' and c.get('overall_match_rate') is not None:
            details.append(f"match={c['overall_match_rate']:.1%} compared={c['compared']} unmatched_pos={c['unmatched_positions']}")
            for w in (c.get('worst_meshes') or [])[:3]:
                details.append(f"  worst {w['part']}: {w['match_rate']:.0%} ex={w['examples']}")
        if name == 'coverage':
            mr = c.get("missing_ratio")
            details.append(f"missing_ratio={mr:.1%} ({c.get('missing_voxels')}/{c.get('source_voxels')}) z={c.get('missing_z_range')} hidden_parts={c.get('hidden_parts')}" if mr is not None else f"skip: {c.get('reason','')}")
        if name == 'inflation':
            details.append(f"worst_ratio={c.get('worst_ratio')}")
            for im in (c.get('inflated_meshes') or [])[:3]:
                details.append(f"  {im['part']}: {im['vertices']}v/{im['distinct_positions']}p = {im['ratio']}")
        if name == 'textures':
            details.append(f"exp={c.get('exported_textures')} src={c.get('source_dds_resources')} dark={len(c.get('dark_or_flat') or [])} missing={len(c.get('missing_files') or [])}")
            for d in (c.get('dark_or_flat') or [])[:3]:
                details.append(f"  dark {d}")
        if name == 'parser_consistency':
            for x in (c.get('multi_entry_components') or [])[:4]:
                details.append(f"  C{x['component']}: sections={x['sections']} primary={x['primary_count']} adopted={x['adopted_count']} correct={x['correct_tier']}")
            for x in (c.get('reduced_lod_matches') or [])[:4]:
                details.append(f"  C{x['component']} matched lod{x['lod']} {x['official_mesh']}")
        if name == 'mirror_sanity' and c.get('consistency') is not None:
            details.append(f"consistency={c['consistency']:.1%} pairs={c['pairs']}")
            for w in (c.get('worst_meshes') or [])[:3]:
                details.append(f"  worst {w['part']}: {w['consistency']:.0%} ex={w['examples']}")
        if name == 'unresolved_bones' and c.get('missing_bones'):
            for b in c['missing_bones'][:4]:
                details.append(f"  missing {b['bone']} in {b['parts']}")
        print(line + (('  ' + details[0]) if details else ''))
        for extra in details[1:]:
            print('     ' + extra)
    for err in report.get('errors', [])[:5]:
        print(f"   [err ] {err}")


def diff_reports(old: dict, new: dict) -> list[str]:
    lines = []
    for name in sorted(set(old.get('checks', {})) | set(new.get('checks', {}))):
        oc, nc = old['checks'].get(name, {}), new['checks'].get(name, {})
        if oc.get('status') != nc.get('status'):
            lines.append(f'{name}: {oc.get("status")} -> {nc.get("status")}')
        for key in ('overall_match_rate', 'missing_ratio', 'worst_ratio', 'consistency'):
            ov, nv = oc.get(key), nc.get(key)
            if isinstance(ov, (int, float)) and isinstance(nv, (int, float)) and abs(ov - nv) > 0.02:
                lines.append(f'{name}.{key}: {ov} -> {nv}')
    return lines


def resolve_mod_source(pkg_name: str) -> tuple[Path | None, str]:
    """Reuse the batch reconvert source resolution."""
    import importlib.util as iu
    spec = iu.spec_from_file_location('reconvert_batch', ROOT / 'scripts' / 'batch' / 'reconvert.py')
    mod = iu.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except SystemExit:
        pass
    except Exception:  # noqa: BLE001 - Broad catch: optional batch reconvert script import boundary
        return None, 'reconvert import failed'
    dl_index = {}
    if mod.DOWNLOADS.is_dir():
        for f in mod.DOWNLOADS.iterdir():
            if f.is_file() and len(f.stem) == 40 and re.fullmatch(r'[0-9A-Fa-f]+', f.stem):
                dl_index[f.stem[:6].upper()] = str(f)
    res = mod.resolve_source(pkg_name, dl_index)
    if res.get('status') == 'ok':
        return Path(res['mod_dir']), res.get('origin', '')
    return None, res.get('note', res.get('status', 'unresolved'))


def resolve_eff_source(pkg_dir: Path) -> Path | None:
    """Character source package from the export's target.path entries."""
    ini_path = pkg_dir / 'mod.ini'
    if not ini_path.is_file():
        ini_path = pkg_dir / 'mod.ini.off'
    if not ini_path.is_file():
        return None
    m = None
    for line in ini_path.read_text(encoding='utf-8', errors='replace').splitlines():
        mm = re.match(r'target\.path=.*?/actor/([^/]+/[^/]+)/', line.strip())
        if mm:
            m = mm.group(1)
            break
    if not m:
        return None
    char = m.split('/')[-1]
    src_root = DATA / 'inputs' / 'eff-character-sources'
    for cand in sorted(src_root.glob(f'chr_*{char}*postmodel.eff')):
        return cand
    for cand in sorted(src_root.glob(f'*{char}*')):
        if (cand / 'meshes').is_dir():
            return cand
    return None


def find_package(name_or_path: str) -> Path | None:
    p = Path(name_or_path)
    if p.is_dir():
        return p
    for base in (MOD_LIBRARY, GAME_MODS):
        cand = base / name_or_path
        if cand.is_dir():
            return cand
    matches = [d for base in (MOD_LIBRARY, GAME_MODS) if base.is_dir() for d in base.iterdir() if d.is_dir() and name_or_path.lower() in d.name.lower()]
    return matches[0] if matches else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--package', help='package dir or library name substring')
    ap.add_argument('--mod', help='EFMI source dir (auto-resolved when omitted)')
    ap.add_argument('--eff', help='official character .eff source dir')
    ap.add_argument('--report', help='write JSON report here')
    ap.add_argument('--write-baseline', action='store_true')
    ap.add_argument('--diff', help='compare report against this baseline JSON')
    ap.add_argument('--batch', action='store_true', help='analyze all library packages')
    ap.add_argument('--only', help='comma separated substrings for batch selection')
    ap.add_argument('--workers', type=int, default=3)
    args = ap.parse_args()

    eiem = _load_eiem_format()

    def run_one(pkg_dir: Path) -> dict:
        mod_dir = Path(args.mod) if args.mod else None
        note = ''
        if mod_dir is None:
            mod_dir, note = resolve_mod_source(pkg_dir.name)
        eff_source = Path(args.eff) if args.eff else resolve_eff_source(pkg_dir)
        rep = analyze_one(pkg_dir, mod_dir, eff_source, eiem)
        if note and not mod_dir:
            rep['errors'].append(f'source: {note}')
        rep['mod_source'] = str(mod_dir) if mod_dir else None
        return rep

    if args.batch:
        pkgs = sorted(p for p in MOD_LIBRARY.iterdir() if p.is_dir() and p.name.endswith('-eff'))
        if args.only:
            keys = [k.strip().lower() for k in args.only.split(',') if k.strip()]
            pkgs = [p for p in pkgs if any(k in p.name.lower() for k in keys)]
        # active mods folder packages may be missing from library
        if args.only and GAME_MODS.is_dir():
            have = {p.name for p in pkgs}
            for d in GAME_MODS.iterdir():
                if d.is_dir() and any(k in d.name.lower() for k in keys) and d.name not in have:
                    pkgs.append(d)
        print(f'[analyze] {len(pkgs)} packages')
        reports = []
        with cf.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = {pool.submit(run_one, p): p for p in pkgs}
            for fut in cf.as_completed(futs):
                rep = fut.result()
                reports.append(rep)
                print_report(rep)
                sys.stdout.flush()
        out = DATA / 'outputs' / 'analysis'
        out.mkdir(parents=True, exist_ok=True)
        (out / 'batch-report.json').write_text(json.dumps(reports, ensure_ascii=False, indent=1), encoding='utf-8')
        fails = [r['package'] for r in reports if r['verdict'] == 'fail']
        warns = [r['package'] for r in reports if r['verdict'] == 'warn']
        print(f'[analyze] done: {len(reports)} packages, fail={len(fails)} warn={len(warns)}')
        if fails:
            print('FAIL:', *fails, sep='\n  ')
        if warns:
            print('WARN:', *warns, sep='\n  ')
        return

    pkg_dir = find_package(args.package) if args.package else None
    if pkg_dir is None:
        print(f'package not found: {args.package}')
        sys.exit(2)
    rep = run_one(pkg_dir)
    print_report(rep, verbose=True)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding='utf-8')
    if args.write_baseline:
        BASELINES.mkdir(parents=True, exist_ok=True)
        (BASELINES / f'{pkg_dir.name}.json').write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding='utf-8')
        print(f'baseline written: {BASELINES / (pkg_dir.name + ".json")}')
    if args.diff:
        old = json.loads(Path(args.diff).read_text(encoding='utf-8'))
        lines = diff_reports(old, rep)
        print('diff:')
        for line in lines or ['  (no significant change)']:
            print('  ' + line)


if __name__ == '__main__':
    main()
