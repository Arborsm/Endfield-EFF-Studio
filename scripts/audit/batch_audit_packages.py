"""Parallel batch auditor for exported EFF packages.

Spawns N parallel Blender workers (scripts/audit/blender_audit_worker.py) over a set of
package directories, retries packages lost to worker crashes serially, then
aggregates everything into a single summary report with anomaly classification.

Run (plain python, NOT inside blender):
python scripts/audit/batch_audit_packages.py <packages_root_or_list_json> <out_dir> [--workers 4] [--blender <exe>]
"""
import json
import re
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BLENDER = Path('C:/Program Files/Blender Foundation/Blender 5.2/blender.exe')

RESERVED_HOTKEYS = {'F9', 'F10'}

# Edit kinds accepted by the runtime EFFMAT parser plus its header keys.
EFFMAT_SUPPORTED_KINDS = {
    'float', 'int', 'value4', 'color', 'texture_scale', 'texture_offset',
    'keyword', 'remove', 'tag', 'texture', 'render_queue',
    'format', 'version', 'overrides', 'source', 'name', 'shader',
}


def find_packages(root: Path) -> list:
    """Top-level dirs that contain a mod.ini (possibly one level nested)."""
    if root.is_file():
        entries = json.loads(root.read_text(encoding='utf-8-sig'))
        if not isinstance(entries, list) or not all(isinstance(entry, str) for entry in entries):
            raise ValueError('Expected a JSON array of package directory paths')
        packages = sorted({(root.parent / entry).resolve() for entry in entries})
        for package in packages:
            if not (package / 'mod.ini').is_file():
                raise ValueError(f'Missing mod.ini in listed package: {package}')
        if len({p.name.casefold() for p in packages}) != len(packages):
            raise ValueError('Package directory names must be unique for per-package reports')
        return packages
    out = []
    for ent in sorted(root.iterdir()):
        if not ent.is_dir():
            continue
        if (ent / 'mod.ini').is_file():
            out.append(ent)
        else:
            for sub in sorted(ent.iterdir()):
                if sub.is_dir() and (sub / 'mod.ini').is_file():
                    out.append(ent)
                    break
    return out


def static_ini_scan(pkg: Path) -> dict:
    """Fast plain-python checks on the package files themselves."""
    ini = pkg / 'mod.ini'
    if not ini.is_file():
        for sub in pkg.iterdir():
            if sub.is_dir() and (sub / 'mod.ini').is_file():
                ini = sub / 'mod.ini'
                break
    info = {'hotkeys': [], 'reserved_hotkeys': [], 'keyswitch_count': 0,
            'mesh_files': 0, 'tex_files': 0, 'mat_files': 0, 'size_mb': 0.0}
    total = 0
    for f in pkg.rglob('*'):
        if f.is_file():
            try:
                total += f.stat().st_size
            except OSError:
                pass
            ext = f.suffix.lower()
            directory = f.relative_to(ini.parent).parts[0].casefold() if f.is_relative_to(ini.parent) else ''
            if ext == '.mesh' or (ext == '.effres' and directory == 'meshes'):
                info['mesh_files'] += 1
            elif ext == '.tex' or (ext in ('.dds', '.png', '.effres') and directory == 'textures'):
                info['tex_files'] += 1
            elif ext == '.mat' or (ext == '.effres' and directory == 'materials'):
                info['mat_files'] += 1
    info['size_mb'] = round(total / (1024 * 1024), 1)
    if ini.is_file():
        try:
            text = ini.read_text(encoding='utf-8', errors='replace')
        except OSError:
            text = ''
        keys = re.findall(r'^\s*key\s*=\s*(\S+)', text, re.M | re.I)
        info['hotkeys'] = sorted({k.upper() for k in keys})
        info['reserved_hotkeys'] = sorted(k for k in info['hotkeys'] if k in RESERVED_HOTKEYS)
        info['keyswitch_count'] = len(re.findall(r'^\s*\[KeySwitch', text, re.M | re.I))
        # The EFF runtime parses `[Skeleton*]` declarations as Format-3 kind-8
        # enveloped resources. A viewer-sidecar registration without
        # `type=skeleton` rejects the entire Mod at catalog build time
        # (`DEMAND-AUTHOR-MOD-SKIP ... missing Skeleton*.type`), while raw
        # EFFSKEL payloads fail the envelope validation even when the key is
        # present. EFMI conversions must ship skeletons unregistered.
        info['bad_skeleton_sections'] = 0
        for match in re.finditer(r'^\[(Skeleton[^\]]+)\]\s*\n((?:[^\[]*?))(?=\[|\Z)', text, re.M):
            body = match.group(2)
            if not re.search(r'^type\s*=\s*skeleton\s*$', body, re.M):
                info['bad_skeleton_sections'] += 1
    # The runtime EFFMAT parser (eiem_author_material_edits.h) only accepts a
    # fixed set of edit kinds; anything else throws `unsupported EFFMAT edit`
    # and the exception aborts the whole prefab dependency group, so the Mod
    # silently falls back to the vanilla asset in-game.
    info['bad_effmat_edits'] = {}
    for f in pkg.rglob('*'):
        if not f.is_file():
            continue
        ext = f.suffix.lower()
        directory = f.relative_to(ini.parent).parts[0].casefold() if f.is_relative_to(ini.parent) else ''
        is_mat = ext == '.mat' or (ext == '.effres' and directory == 'materials')
        if not is_mat:
            continue
        try:
            raw = f.read_bytes()
        except OSError:
            continue
        if raw.startswith(b'format=EFFMAT'):
            payload = raw
        elif raw.startswith(b'EFF_AUTHOR_FILE3') and len(raw) >= 72:
            try:
                _magic, _version, _kind, metadata_bytes, payload_bytes = struct.unpack('<16sIIQQ', raw[:40])
                payload = raw[72 + metadata_bytes:72 + metadata_bytes + payload_bytes]
            except (struct.error, IndexError):
                continue
        else:
            continue
        try:
            text_payload = payload.decode('utf-8-sig', 'strict')
        except UnicodeDecodeError:
            continue
        bad_keys = set()
        for line in text_payload.splitlines():
            line = line.strip()
            if not line or line.startswith((';', '#')) or '=' not in line:
                continue
            kind = line.split('=', 1)[0].strip().split('.', 1)[0]
            if kind not in EFFMAT_SUPPORTED_KINDS:
                bad_keys.add(line.split('=', 1)[0].strip())
        if bad_keys:
            info['bad_effmat_edits'][f.name] = sorted(bad_keys)
    return info


def classify(rep: dict, static: dict) -> list:
    """Return list of (severity, code, detail) anomalies for one package."""
    issues = []
    res = rep.get('import_result') or []
    counts = rep.get('counts', {})
    if 'EXCEPTION' in res or 'WORKER-CRASH' in res or 'CANCELLED' in res:
        issues.append(('error', 'IMPORT_FAIL', rep.get('import_error', str(res))[:200]))
        return issues
    if counts.get('meshes', 0) == 0:
        issues.append(('error', 'NO_MESHES', 'import produced zero mesh objects'))
        return issues
    if counts.get('images', 0) == 0:
        issues.append(('error', 'ZERO_TEXTURES', 'no images loaded - texture pipeline broken'))
    elif counts.get('images_with_pixels', 0) < counts.get('images', 0):
        issues.append(('warning', 'EMPTY_IMAGES',
                       f"{counts.get('images', 0) - counts.get('images_with_pixels', 0)} images have no pixels"))
    explode_objs = []
    weight_objs = []
    far_objs = []
    zero_tri = []
    dim_objs = []
    for o in rep.get('objects', []):
        if o.get('huge_edge_tris', 0) > 0 or o.get('bad_or_huge_vertices', 0) > 0:
            explode_objs.append(f"{o['name']}(edges={o.get('huge_edge_tris')},badv={o.get('bad_or_huge_vertices')},maxedge={o.get('max_edge_len')}m)")
        if o.get('bad_weight_values', 0) > 0 or o.get('bad_weight_sums', 0) > 0:
            weight_objs.append(f"{o['name']}(wval={o.get('bad_weight_values')},wsum={o.get('bad_weight_sums')})")
        if o.get('vertices_over_3m', 0) > 20:
            far_objs.append(f"{o['name']}({o.get('vertices_over_3m')}v)")
        if o.get('triangles', 1) == 0 and not o.get('hide_render'):
            zero_tri.append(o['name'])
        dims = o.get('dimensions') or [0, 0, 0]
        if max(dims) > 4.0:
            dim_objs.append(f"{o['name']}({max(dims):.1f}m)")
    if explode_objs:
        issues.append(('error', 'EXPLODING_GEOMETRY', '; '.join(explode_objs[:6])))
    if weight_objs:
        issues.append(('error', 'BAD_WEIGHTS', '; '.join(weight_objs[:6])))
    if far_objs:
        issues.append(('warning', 'FAR_VERTICES', '; '.join(far_objs[:6])))
    if dim_objs:
        issues.append(('warning', 'HUGE_DIMENSIONS', '; '.join(dim_objs[:6])))
    if zero_tri:
        issues.append(('warning', 'ZERO_TRIANGLE_MESHES', '; '.join(zero_tri[:6])))
    if static.get('reserved_hotkeys'):
        issues.append(('error', 'RESERVED_HOTKEY', f"keys {static['reserved_hotkeys']} conflict with EFF global reload"))
    if static.get('bad_skeleton_sections'):
        issues.append(('error', 'SKELETON_REGISTRATION_REJECTS_MOD',
                       f"{static['bad_skeleton_sections']} [Skeleton*] section(s) without type=skeleton; "
                       'the game rejects the whole Mod at load time (viewer sidecars must stay unregistered)'))
    if static.get('bad_effmat_edits'):
        sample = list(static['bad_effmat_edits'].items())[:3]
        detail = '; '.join(f"{name}: {', '.join(keys[:4])}" for name, keys in sample)
        issues.append(('error', 'UNSUPPORTED_EFFMAT_EDIT',
                       f"{len(static['bad_effmat_edits'])} material(s) carry edit kinds the runtime rejects "
                       f'(unsupported EFFMAT edit aborts the whole prefab group): {detail}'))
    return issues


def main():
    args = sys.argv[1:]
    if len(args) < 2:
        raise SystemExit('usage: batch_audit_packages.py <packages_root> <out_dir> [--workers N] [--blender exe]')
    root = Path(args[0])
    out_dir = Path(args[1])
    workers = 4
    blender = DEFAULT_BLENDER
    if '--workers' in args:
        workers = int(args[args.index('--workers') + 1])
    if '--blender' in args:
        blender = Path(args[args.index('--blender') + 1])

    reports_dir = out_dir / 'per-package'
    reports_dir.mkdir(parents=True, exist_ok=True)
    logs_dir = out_dir / 'logs'
    logs_dir.mkdir(parents=True, exist_ok=True)

    packages = find_packages(root)
    print(f'[BATCH] {len(packages)} packages under {root}', flush=True)
    if not packages:
        raise SystemExit('no packages found')

    # Skip packages that already have a fresh report (idempotent re-runs).
    todo = [p for p in packages if not (reports_dir / f'{p.name}.audit.json').is_file()]
    print(f'[BATCH] {len(todo)} need auditing ({len(packages) - len(todo)} cached)', flush=True)

    if todo:
        # Round-robin slices keep large packs spread across workers.
        slices = [[] for _ in range(workers)]
        for i, p in enumerate(todo):
            slices[i % workers].append(str(p))
        slices = [s for s in slices if s]

        procs = []
        for wi, slice_list in enumerate(slices):
            job_file = out_dir / f'job-worker{wi}.json'
            job_file.write_text(json.dumps({'packages': slice_list, 'out_dir': str(reports_dir)}, ensure_ascii=False), encoding='utf-8')
            log_file = open(logs_dir / f'worker{wi}.log', 'w', encoding='utf-8', errors='replace')
            cmd = [str(blender), '-b', '-noaudio', '--python', str(ROOT / 'scripts' / 'audit' / 'blender_audit_worker.py'), '--', str(job_file)]
            procs.append((subprocess.Popen(cmd, stdout=log_file, stderr=subprocess.STDOUT), wi, slice_list, log_file))
        print(f'[BATCH] spawned {len(procs)} workers', flush=True)

        t0 = time.time()
        for proc, wi, slice_list, log_file in procs:
            proc.wait()
            log_file.close()
            print(f'[BATCH] worker{wi} exit={proc.returncode} after {time.time() - t0:.0f}s', flush=True)

        # Retry any package that has no report (worker crashed mid-slice) - serially, one process each.
        missing = [p for p in todo if not (reports_dir / f'{p.name}.audit.json').is_file()]
        for p in missing:
            print(f'[BATCH] retrying crashed package serially: {p.name}', flush=True)
            job_file = out_dir / 'job-retry.json'
            job_file.write_text(json.dumps({'packages': [str(p)], 'out_dir': str(reports_dir)}, ensure_ascii=False), encoding='utf-8')
            with open(logs_dir / f'retry-{p.name}.log', 'w', encoding='utf-8', errors='replace') as lf:
                subprocess.run([str(blender), '-b', '-noaudio', '--python', str(ROOT / 'scripts' / 'audit' / 'blender_audit_worker.py'), '--', str(job_file)],
                               stdout=lf, stderr=subprocess.STDOUT, timeout=1800)
        still_missing = [p.name for p in todo if not (reports_dir / f'{p.name}.audit.json').is_file()]
        if still_missing:
            print(f'[BATCH] WARNING unrecoverable packages: {still_missing}', flush=True)

    # Aggregate.
    summary = {'root': str(root), 'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'packages': []}
    error_count = 0
    warn_count = 0
    clean_count = 0
    for p in packages:
        rep_file = reports_dir / f'{p.name}.audit.json'
        static = static_ini_scan(p)
        entry = {'name': p.name, 'static': static}
        if rep_file.is_file():
            try:
                rep = json.loads(rep_file.read_text(encoding='utf-8'))
            except (OSError, json.JSONDecodeError):
                rep = None
        else:
            rep = None
        if rep is None:
            entry['issues'] = [('error', 'NO_REPORT', 'worker crashed before writing report')]
            entry['counts'] = {}
        else:
            entry['counts'] = rep.get('counts', {})
            entry['elapsed_seconds'] = rep.get('elapsed_seconds')
            entry['objects'] = rep.get('objects', [])
            entry['issues'] = classify(rep, static)
        worst = 'clean'
        for sev, _code, _d in entry['issues']:
            if sev == 'error':
                worst = 'error'
                break
            worst = 'warning'
        entry['verdict'] = worst
        if worst == 'error':
            error_count += 1
        elif worst == 'warning':
            warn_count += 1
        else:
            clean_count += 1
        # Strip heavy per-object detail from summary; keep it in per-package files.
        entry.pop('objects', None)
        summary['packages'].append(entry)

    summary['totals'] = {'packages': len(packages), 'error': error_count, 'warning': warn_count, 'clean': clean_count}
    (out_dir / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')

    lines = ['# 批量审计汇总', '', f"包目录：`{root}`", '',
             f"共 {len(packages)} 包：**{error_count} 错误 / {warn_count} 警告 / {clean_count} 干净**", '']
    for e in sorted(summary['packages'], key=lambda x: ({'error': 0, 'warning': 1, 'clean': 2}[x['verdict']], x['name'])):
        icon = {'error': '❌', 'warning': '⚠️', 'clean': '✅'}[e['verdict']]
        c = e.get('counts', {})
        lines.append(f"## {icon} {e['name']}")
        lines.append(f"- meshes={c.get('meshes')} images={c.get('images')} materials={c.get('materials')} "
                     f"size={e['static']['size_mb']}MB keyswitches={e['static']['keyswitch_count']}")
        for sev, code, detail in e['issues']:
            lines.append(f"- **{sev}/{code}**: {detail}")
        lines.append('')
    (out_dir / 'summary.md').write_text('\n'.join(lines), encoding='utf-8')
    print(f"[BATCH] DONE errors={error_count} warnings={warn_count} clean={clean_count} -> {out_dir / 'summary.md'}", flush=True)


if __name__ == '__main__':
    main()
