"""Build an EFF package bone-slot map JSON for Blender EFMI -> EFF conversion.

Unlike ``studio.pipeline.shared.bone_slots`` (pure-Python merged-skeleton range
parsing and BEM catalog slot resolution), this module inspects an unpacked
official ``*_postmodel.eff`` package's ``meshes/*_lod*.mesh`` assets, matches
each EFMI component's ``match_index_count`` against official mesh/submesh index
counts, resolves hash-matched texture sections, and writes the slot-map JSON
consumed by the Blender reconstruction, attachment, export, and audit stages.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import struct
import sys
from typing import Any, BinaryIO

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.core.effmesh_io import MAGIC_EFFMESH  # noqa: E402
from studio.paths import data_root as _data_root  # noqa: E402
from studio.pipeline.efmi.boss_palettes import boss_palette_plan, index_hash  # noqa: E402
import studio.pipeline.efmi.parser as emr  # noqa: E402
from studio.pipeline.efmi.switch_states import condition_variables, pass_through_visible  # noqa: E402
from studio.pipeline.efmi.texture_hash import resolve_texture_sections  # noqa: E402
from studio.pipeline.shared.bone_slots import parse_merged_skeleton_ranges  # noqa: E402

_LOD_TOKEN_RE = re.compile(r'_lod(\d+)', re.IGNORECASE)
_FAMILY_RE = re.compile(r'_lod\d+$', re.IGNORECASE)


def _deps_dir(fallback: Path) -> Path:
    try:
        from studio.paths import resolve_deps_dir

        return resolve_deps_dir(fallback)
    except (ImportError, OSError):
        return Path(fallback) / 'dependencies'


def _load_eiem_format() -> Any:
    """Locate and import ``eiem_format`` from the EFF_Blender add-on."""
    candidates: list[Path] = []
    for env_key in ('EFF_ADDON_DIR', 'EFF_ADDON'):
        val = os.environ.get(env_key, '').strip()
        if val:
            p = Path(val)
            candidates.extend([p, p / 'EFF_Blender', p / 'addons' / 'EFF_Blender'])
    bus = os.environ.get('BLENDER_USER_SCRIPTS', '').strip()
    if bus:
        candidates.append(Path(bus) / 'addons' / 'EFF_Blender')
    candidates.extend([
        _deps_dir(_data_root()) / 'addon-scripts' / 'addons' / 'EFF_Blender',
        ROOT / 'addon-scripts' / 'addons' / 'EFF_Blender',
        ROOT / 'reference' / 'upstream' / 'EFF-blender',
    ])
    appdata = os.environ.get('APPDATA', '').strip()
    if appdata:
        bf = Path(appdata) / 'Blender Foundation' / 'Blender'
        if bf.is_dir():
            for ver_dir in sorted(bf.iterdir(), reverse=True):
                candidates.append(ver_dir / 'scripts' / 'addons' / 'EFF_Blender')
    for cand in candidates:
        if (cand / 'eiem_format.py').is_file():
            resolved = str(cand.resolve())
            if resolved not in sys.path:
                sys.path.insert(0, resolved)
            break
    import eiem_format

    return eiem_format


def _read_varint_str(stream: BinaryIO) -> str:
    value = 0
    shift = 0
    while True:
        chunk = stream.read(1)
        if not chunk:
            raise ValueError('EOF while reading EFFMESH varint string')
        byte = chunk[0]
        value |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            break
        shift += 7
    return stream.read(value).decode('utf-8', 'replace')


def _read_mesh_slot_meta(
    path: Path,
    eiem_format: Any,
    *,
    need_indices: bool = False,
) -> dict[str, Any]:
    """Read EFFMESH slot metadata via fast file seeks without decoding floats."""
    if need_indices:
        return eiem_format.read_mesh(path)
    try:
        with path.open('rb') as stream:
            if stream.read(8) != MAGIC_EFFMESH:
                return eiem_format.read_mesh(path)
            stream.seek(4, 1)  # version
            _read_varint_str(stream)  # coordinate
            _read_varint_str(stream)  # source
            name = _read_varint_str(stream)
            vertex_count = struct.unpack('<i', stream.read(4))[0]
            # Skip 12 float arrays: vertices, normals, tangents, colors, uv0..uv7.
            for _ in range(12):
                count = struct.unpack('<i', stream.read(4))[0]
                if count > 0:
                    stream.seek(count * 4, 1)
            index_count = struct.unpack('<i', stream.read(4))[0]
            if index_count > 0:
                stream.seek(index_count * 4, 1)
            submesh_count = struct.unpack('<i', stream.read(4))[0]
            submeshes = [
                struct.unpack('<i5I', stream.read(24))
                for _ in range(max(0, submesh_count))
            ]
            skin_count = struct.unpack('<i', stream.read(4))[0]
            if skin_count > 0:
                stream.seek(skin_count * 32, 1)
            bind_count = struct.unpack('<i', stream.read(4))[0]
            if bind_count > 0:
                stream.seek(bind_count * 64, 1)
            bone_hash_count = struct.unpack('<i', stream.read(4))[0]
            if bone_hash_count > 0:
                stream.seek(bone_hash_count * 4, 1)
            bone_path_count = struct.unpack('<i', stream.read(4))[0]
            bone_paths = [
                _read_varint_str(stream) for _ in range(max(0, bone_path_count))
            ]
            bone_index_path_count = struct.unpack('<i', stream.read(4))[0]
            bone_index_paths = [
                _read_varint_str(stream)
                for _ in range(max(0, bone_index_path_count))
            ]
            return {
                'name': name,
                'vertex_count': vertex_count,
                'index_count': index_count,
                'submeshes': submeshes,
                'bone_paths': bone_paths,
                'bone_index_paths': bone_index_paths,
            }
    except (OSError, ValueError, struct.error):
        return eiem_format.read_mesh(path)


def _match_mesh(
    comp: Any,
    meshes: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, tuple[int, ...] | None, int | None]:
    """Match an EFMI component to an official mesh or submesh by index count."""
    # Mods that only ship LOD1+/LOD2+ entry points still bind against the
    # official package's per-LOD meshes; prefer lower LODs, whole-mesh matches
    # before submeshes.
    want = comp.match_index_count
    for lod in range(5):
        exact = [
            m for m in meshes if m['lod'] == lod and m['index_count'] == want
        ]
        if exact:
            slot = 0 if len(exact[0]['submeshes']) == 1 else None
            return exact[0], None, slot
    for lod in range(5):
        subs: list[tuple[dict[str, Any], tuple[int, ...], int]] = []
        for mesh in meshes:
            if mesh['lod'] != lod:
                continue
            for index, sub in enumerate(mesh['submeshes']):
                _topo, _start, count, _base, _firstv, _vcount = sub
                if count == want:
                    subs.append((mesh, sub, index))
        if subs:
            return subs[0]
    return None, None, None


def build_bone_slot_map(
    mod_root: Path,
    pkg_dir: Path,
    out_path: Path,
) -> dict[str, Any]:
    """Build and write the EFF bone-slot map JSON for ``mod_root`` and ``pkg_dir``."""
    eiem_format = _load_eiem_format()
    parsed = emr.parse_mod(mod_root)
    ranges = parse_merged_skeleton_ranges(parsed)
    boss_target = pkg_dir.name.casefold() == 'eny_0134_jsspsi_postmodel.eff'

    meshes: list[dict[str, Any]] = []
    for mesh_path in sorted((pkg_dir / 'meshes').glob('*_lod*.mesh')):
        lod_match = _LOD_TOKEN_RE.search(mesh_path.stem)
        lod = int(lod_match.group(1)) if lod_match else 0
        need_idx = boss_target and lod == 0
        meta = _read_mesh_slot_meta(mesh_path, eiem_format, need_indices=need_idx)
        meshes.append({
            'file': mesh_path.name,
            'path': mesh_path,
            'name': meta['name'],
            'lod': lod,
            'index_count': meta['index_count'],
            'index_hash': index_hash(meta['indices']) if need_idx else None,
            'vertex_count': meta['vertex_count'],
            'submeshes': meta['submeshes'],
            'bone_paths': meta['bone_paths'],
            'bone_index_paths': meta['bone_index_paths'],
        })

    result: dict[str, Any] = {
        'mod_root': str(mod_root),
        'source_package': str(pkg_dir),
        'has_merged_skeleton': bool(
            getattr(parsed, 'has_merged_skeleton', bool(ranges))
        ),
        'components': {},
        'total_slots': 0,
        'warnings': [],
    }
    result['texture_sections'], texture_warnings = resolve_texture_sections(
        parsed, pkg_dir
    )
    result['warnings'].extend(texture_warnings)

    if ranges:
        range_items: list[tuple[int, int, int | None]] = [
            (cid, ranges[cid][0], ranges[cid][1]) for cid in sorted(ranges)
        ]
        next_extra_off = max(
            (off + cnt for _, off, cnt in range_items if cnt is not None),
            default=0,
        )
        next_extra_off = ((next_extra_off // 4096) + 1) * 4096
        for cid, comp in sorted(parsed.components.items()):
            if (
                cid not in ranges
                and not comp.draws
                and not getattr(comp, 'cpu_posed', False)
            ):
                range_items.append((cid, next_extra_off, None))
                next_extra_off += 4096
    else:
        range_items = [
            (cid, comp.bone_index_offset, None)
            for cid, comp in sorted(parsed.components.items())
        ]

    boss_maps = boss_palette_plan(parsed, meshes) if boss_target else {}
    if boss_maps:
        range_items = []
        offset = 0
        for cid, (target, _) in sorted(boss_maps.items()):
            count = len(target['bone_paths'])
            range_items.append((cid, offset, count))
            offset += count
        result['boss_mesh_scale'] = parsed.defaults['$si_boss_mesh_scale']

    seen_global_slots: dict[str, int] = {}
    for cid, off, count in range_items:
        comp = parsed.components.get(cid)
        if comp is None:
            result['warnings'].append(
                f'component {cid}: merged skeleton range has no entry point'
            )
            continue
        mesh, sub, material_slot = (
            (boss_maps[cid][0], None, 0)
            if boss_maps
            else _match_mesh(comp, meshes)
        )
        if mesh is None:
            result['warnings'].append(
                f'component {cid}: no official mesh matches index count '
                f'{comp.match_index_count}'
            )
            continue
        if material_slot is None:
            result['warnings'].append(
                f'component {cid}: official mesh has multiple submeshes but no '
                f'exact submesh match'
            )
            material_slot = 0
        paths = mesh['bone_paths'] or mesh['bone_index_paths'] or []
        if count is None:
            count = len(paths)
        if len(paths) < count:
            result['warnings'].append(
                f'component {cid}: official palette {len(paths)} shorter than '
                f'merged range {count}'
            )
        palette = paths[:count]
        textures: dict[str, dict[str, str]] = {}
        for kind, resource_name in comp.texture_refs.items():
            resource = parsed.resources.get(resource_name)
            if resource and resource.normalized_filename:
                textures[kind] = {
                    'resource': resource_name,
                    'path': resource.normalized_filename,
                }
        pass_stacks = [
            list(stack)
            for stack in getattr(comp, 'pass_through_conditions', ())
        ]
        switch_vars = set(getattr(parsed, 'key_swaps', {}) or {})
        used_vars: set[str] = set()
        for draw in comp.draws:
            used_vars |= condition_variables(draw.conditions)
        for stack in pass_stacks:
            used_vars |= condition_variables(stack)
        entry: dict[str, Any] = {
            'offset': off,
            'count': count,
            'mesh': mesh['file'],
            'matched_lod': mesh['lod'],
            'official_name': mesh['name'],
            'official_vertex_count': mesh['vertex_count'],
            'official_index_count': mesh['index_count'],
            'official_submeshes': mesh.get('submeshes', []),
            'matched_submesh': sub,
            'material_slot': material_slot,
            'textures': textures,
            'cpu_posed': bool(getattr(comp, 'cpu_posed', False)),
            'pass_through_conditions': pass_stacks,
            'pass_through_visible': pass_through_visible(
                pass_stacks,
                getattr(parsed, 'defaults', {}) or {},
                switch_vars,
            ),
            'switch_variables': sorted(used_vars),
            'texture_only_passthrough': comp.texture_only_passthrough,
            'vanilla_fallback_conditions': list(
                getattr(comp, 'vanilla_fallback_conditions', ()) or []
            ),
            'palette_count': len(paths),
            'palette_matches_count': len(paths) == count,
            'slots': {},
        }
        for local, path in enumerate(palette):
            gs = str(off + local)
            if gs in seen_global_slots:
                raise RuntimeError(
                    f'bone slot collision: global slot {gs} claimed by both '
                    f'Component {seen_global_slots[gs]} and Component {cid}'
                )
            seen_global_slots[gs] = cid
            entry['slots'][gs] = {
                'local_index': local,
                'path': path,
                'leaf': path.rsplit('/', 1)[-1] or 'root',
            }
        result['components'][str(cid)] = entry

    if boss_maps:
        # Rows reference global author slots. Donors in different components may
        # use different compact palette indices for the same skeleton path.
        shared: dict[str, list[list[int | float]]] = {}
        for cid, (_, matrix) in sorted(boss_maps.items()):
            entry = result['components'][str(cid)]
            local_rows: dict[str, list[list[int | float]]] = {}
            for row in matrix:
                slots: list[list[int | float]] = [
                    [entry['offset'] + i, float(weight)]
                    for i, weight in enumerate(row[1:])
                    if weight > 0
                ]
                local_rows[str(int(row[0]))] = slots
                shared.setdefault(str(int(row[0])), slots)
            entry['boss_rows'] = local_rows
        result['boss_shared_rows'] = shared

    # A mod may override several LOD tiers of the same official mesh (e.g.
    # separate LOD1/LOD2 draw entry points). Our pipeline re-emits one object at
    # every LOD, so keeping higher-LOD duplicates would double-cover the same
    # family. Drop components that matched a higher-LOD file of the same family.
    families: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for cid_str, entry in result['components'].items():
        fam = _FAMILY_RE.sub('', Path(entry['mesh']).stem)
        families.setdefault(fam, []).append((int(cid_str), entry))
    for fam, members in families.items():
        distinct_lods = {e['matched_lod'] for _cid, e in members}
        if len(members) < 2 or len(distinct_lods) < 2:
            continue
        best = min(distinct_lods)
        for cid, entry in members:
            if entry['matched_lod'] > best:
                result['warnings'].append(
                    f"component {cid}: dropped duplicate LOD{entry['matched_lod']} "
                    f'replacement for mesh family {fam} (lod{best} tier kept)'
                )
                del result['components'][str(cid)]

    result['total_slots'] = max(
        (
            int(slot) + 1
            for entry in result['components'].values()
            for slot in entry['slots']
        ),
        default=0,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    print('wrote', out_path)
    for cid_str, entry in result['components'].items():
        print(
            cid_str,
            entry['offset'],
            entry['count'],
            entry['mesh'],
            'palette',
            entry['palette_count'],
            'match',
            entry['palette_matches_count'],
            'sub',
            entry['matched_submesh'],
        )
    for warning in result['warnings']:
        print('WARNING', warning)
    return result


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for building the merged-skeleton bone-slot map JSON."""
    args = list(sys.argv[1:] if argv is None else argv)
    if '--' in args:
        args = args[args.index('--') + 1 :]
    if len(args) >= 3:
        mod_root = Path(args[0])
        pkg_dir = Path(args[1])
        out_path = Path(args[2])
    else:
        mod_root = ROOT / 'inputs/efmi-mods/zhuangfangyi-summer-1.1'
        pkg_dir = (
            ROOT / 'inputs/eff-character-sources/chr_0030_zhuangfy_postmodel.eff'
        )
        out_path = ROOT / 'outputs/reports/merged-skeleton-bone-slot-map.json'
    build_bone_slot_map(mod_root, pkg_dir, out_path)
    return 0


if __name__ == '__main__':
    main()
