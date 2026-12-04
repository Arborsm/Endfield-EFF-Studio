"""Offline BEM audit suite (parallel to studio/pipeline/blender/audits/).

1. ``audit_bem_package``: Header/manifest/payload integrity + vertex/index bounds +
   skin weight sum tolerance (65535 ± 655) + palette donor verification.
2. ``audit_catalog_vs_eff``: Cross-check BEM catalog ``bone_names`` order against an
   official AnimeStudio-exported ``*_postmodel.eff`` package.

CLI usage::
    python -m studio.ecosystems.bem.audits --bem <out.bem> [--eff-source <chr_postmodel.eff>]
"""
from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path
from typing import Any

from studio.ecosystems.bem.reader import read_bem_manifest, read_bem_payloads


def audit_bem_package(bem_path: Path) -> dict[str, Any]:
    p = Path(bem_path).resolve()
    version, manifest, _entries = read_bem_manifest(p)
    payloads = read_bem_payloads(p)

    target = manifest.get('target') or {}
    target_comps = {int(c['id']): c for c in (target.get('components') or [])}
    errors: list[str] = []
    mesh_reports: list[dict[str, Any]] = []

    for midx, mesh in enumerate(manifest.get('meshes') or []):
        vcount = int(mesh['vertex_count'])
        isize = int(mesh['index_size'])
        bones = list(mesh.get('bones') or [])

        if not (1 <= len(bones) <= 256):
            errors.append(f'mesh[{midx}]: invalid bone palette length {len(bones)}')

        for bidx, bone in enumerate(bones):
            comp = target_comps.get(int(bone['component']))
            if comp is None:
                errors.append(f'mesh[{midx}].bones[{bidx}]: unknown target component {bone["component"]}')
                continue
            bnames = comp.get('bone_names') or []
            ni = int(bone['index'])
            if ni < 0 or ni >= len(bnames) or bnames[ni] != bone['name']:
                errors.append(
                    f'mesh[{midx}].bones[{bidx}]: expected {bnames[ni] if 0 <= ni < len(bnames) else "OOB"} '
                    f'at comp {bone["component"]}[{ni}], got {bone["name"]}'
                )

        # Verify vertex stream lengths
        for sidx, stream in enumerate(mesh.get('streams') or []):
            raw = payloads[int(stream['payload'])]
            expected_len = vcount * int(stream['stride'])
            if len(raw) != expected_len:
                errors.append(f'mesh[{midx}].streams[{sidx}]: length {len(raw)} != {expected_len}')

        # Verify index buffer bounds (BEM 1.0 mesh-level OR BEM 1.1+ per-draw indices)
        fmt = '<H' if isize == 2 else '<I'
        if 'indices' in mesh:
            icount = int(mesh['index_count'])
            ib_raw = payloads[int(mesh['indices'])]
            if len(ib_raw) != icount * isize:
                errors.append(f'mesh[{midx}].indices: length {len(ib_raw)} != {icount * isize}')
            else:
                oob = sum(1 for (vi,) in struct.iter_unpack(fmt, ib_raw) if vi >= vcount)
                if oob:
                    errors.append(f'mesh[{midx}].indices: {oob} out-of-range vertex indices')
        else:
            icount = 0
            for didx, d in enumerate(mesh.get('draws') or []):
                dcnt = int(d['count'])
                icount += dcnt
                dib = payloads[int(d['indices'])]
                if len(dib) != dcnt * isize:
                    errors.append(f'mesh[{midx}].draws[{didx}].indices: length {len(dib)} != {dcnt * isize}')
                else:
                    oob = sum(1 for (vi,) in struct.iter_unpack(fmt, dib) if vi >= vcount)
                    if oob:
                        errors.append(f'mesh[{midx}].draws[{didx}].indices: {oob} out-of-range vertex indices')

        # Verify skin stream (stream 2) weights & bone indices
        skin = mesh['streams'][2]
        stride = int(skin['stride'])
        sbuf = payloads[int(skin['payload'])]
        bad_bone_refs = 0
        bad_weight_sums = 0
        if stride == 4:
            for pos in range(0, len(sbuf), 4):
                if sbuf[pos] >= len(bones):
                    bad_bone_refs += 1
        elif stride == 12:
            for pos in range(0, len(sbuf), 12):
                w0, w1, w2, w3, b0, b1, b2, b3 = struct.unpack_from('<4H4B', sbuf, pos)
                if abs((w0 + w1 + w2 + w3) - 65535) > 655:
                    bad_weight_sums += 1
                if max(b0, b1, b2, b3) >= len(bones):
                    bad_bone_refs += 1
        if bad_bone_refs:
            errors.append(f'mesh[{midx}].skin: {bad_bone_refs} vertices reference out-of-range palette bone')
        if bad_weight_sums:
            errors.append(f'mesh[{midx}].skin: {bad_weight_sums} vertices violate unorm16 weight sum 65535±655')

        mesh_reports.append({
            'mesh_index': midx,
            'vertices': vcount,
            'indices': icount,
            'palette_bones': len(bones),
            'skin_stride': stride,
            'draws': len(mesh.get('draws') or []),
            'bad_bone_refs': bad_bone_refs,
            'bad_weight_sums': bad_weight_sums,
        })

    return {
        'ok': len(errors) == 0,
        'path': str(p),
        'format_version': version,
        'package_id': manifest.get('package_id', ''),
        'character_id': target.get('character_id', ''),
        'meshes': mesh_reports,
        'texture_count': len(manifest.get('textures') or []),
        'error_count': len(errors),
        'errors': errors,
    }


def audit_catalog_vs_eff(bem_path: Path, eff_source_dir: Path) -> dict[str, Any]:
    """Cross-verify BEM target component ``bone_names`` against official ``*_postmodel.eff`` meshes."""
    from studio.core.effmesh_io import read_effmesh_bone_paths

    _ver, manifest, _entries = read_bem_manifest(Path(bem_path))
    target = manifest.get('target') or {}
    eff_dir = Path(eff_source_dir).resolve()
    eff_meshes_by_name: dict[str, list[str]] = {}
    for mf in sorted((eff_dir / 'meshes').glob('*.mesh')):
        try:
            mesh_name, bone_paths = read_effmesh_bone_paths(mf)
            leaves = [bp.rsplit('/', 1)[-1] for bp in bone_paths]
            eff_meshes_by_name[mf.stem.casefold()] = leaves
            if mesh_name:
                eff_meshes_by_name[mesh_name.casefold()] = leaves
        except (OSError, ValueError):
            continue

    checked = 0
    bones_checked = 0
    mismatches: list[dict[str, Any]] = []
    for comp in target.get('components') or []:
        mname = str(comp.get('mesh_name') or '')
        eff_leaves = eff_meshes_by_name.get(mname.casefold())
        if eff_leaves is None:
            continue
        checked += 1
        cat_bones = list(comp.get('bone_names') or [])
        if len(cat_bones) != len(eff_leaves):
            mismatches.append({
                'mesh_name': mname,
                'reason': 'count_mismatch',
                'catalog_count': len(cat_bones),
                'eff_count': len(eff_leaves),
            })
            continue
        for idx, (cb, eb) in enumerate(zip(cat_bones, eff_leaves)):
            bones_checked += 1
            if cb != eb:
                mismatches.append({'mesh_name': mname, 'index': idx, 'catalog': cb, 'eff': eb})
    return {
        'ok': len(mismatches) == 0,
        'components_compared': checked,
        'bones_checked': bones_checked,
        'mismatches': mismatches,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description='Audit a converted BEM package')
    ap.add_argument('--bem', required=True, help='Path to .bem file')
    ap.add_argument('--eff-source', default=None, help='Optional official *_postmodel.eff directory for bone-order cross-check')
    args = ap.parse_args(argv)

    pkg_report = audit_bem_package(Path(args.bem))
    out: dict[str, Any] = {'package_audit': pkg_report}
    ok = pkg_report['ok']
    if args.eff_source:
        cross = audit_catalog_vs_eff(Path(args.bem), Path(args.eff_source))
        out['eff_cross_check'] = cross
        ok = ok and cross['ok']
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
