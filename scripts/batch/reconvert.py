"""Batch re-conversion orchestrator for the mod_library test set.

Maps each installed ``*-eff`` package in the game's mod_library back to its input
source (hash-named 7z archives in the d3dx-Endfield download folder, or the loose
directories in inputs/efmi-mods), extracts when needed, then runs the full
studio/cli/convert.py pipeline (fast single-session Blender pipeline + post-export audit)
with install back into mod_library under the SAME package name so switcher state
survives.

Usage:
    python scripts/batch/reconvert.py --workers 4 [--only 2DD045,21336E] [--no-install]
"""
from pathlib import Path
import argparse
import concurrent.futures as cf
import json
import re
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
VENV_PY = ROOT / '.venv' / 'Scripts' / 'python.exe'
PYTHON = str(VENV_PY) if VENV_PY.is_file() else sys.executable
DOWNLOADS = Path('E:/Downloads/d3dx-Endfield')
MOD_LIBRARY = Path('E:/Games/GRYPHLINK/games/Arknights Endfield/plugin/mod_library')
EXTRACT_ROOT = ROOT / 'work' / 'reconvert-inputs'
OUT_ROOT = ROOT / 'outputs' / 'reconvert'
LOG_ROOT = ROOT / 'work' / 'reconvert' / 'logs'
WORK_ROOT = ROOT / 'work' / 'reconvert' / 'workdirs'
SUMMARY = ROOT / 'work' / 'reconvert' / 'summary.json'

HASH_RE = re.compile(r'-([0-9A-Fa-f]{6})-eff$')

# Loose-source mapping: library package name -> inputs/efmi-mods directory name.
LOOSE_SOURCES = {
    'Last_Rite_Curtain_Bikini_v2-eff': 'Last Rite Curtain Bikini v2',
    'Liino_Moonlit_Violet_Ver_Zenkashiki-eff': 'Liino Moonlit Violet Ver Zenkashiki',
    'Xaihi_Snowflower_Bikini_EFMITTL-eff': 'Xaihi Snowflower Bikini EFMITTL',
    'ember-knitnoise-1.1-eff': 'ember-knitnoise-1.1',
    'xiaoyang-campus-jk-eff': 'xiaoyang-campus-jk',
    'zhuangfangyi-summer-1.1-eff': 'zhuangfangyi-summer-1.1',
}


def find_ini_dir(base: Path) -> Path | None:
    """Locate the shallowest directory containing a primary INI.

    XXMI/EFMI mods do not standardise on ``mod.ini`` — primary files are often
    named after the character (``ember.ini``, ``chengqianyu.ini``, ``0.ini``).
    The pipeline's own ``_choose_primary_ini`` scores helper INIs away, so here
    we only need the shallowest directory holding any non-backup ``*.ini``,
    preferring an exact ``mod.ini`` when present.
    """
    if not base.is_dir():
        return None
    exact = sorted(base.rglob('mod.ini'))
    if exact:
        best = min(exact, key=lambda p: len(p.relative_to(base).parts))
        return best.parent
    candidates = [
        p for p in base.rglob('*.ini')
        if 'backup' not in p.name.lower() and not p.name.lower().startswith('disabled')
    ]
    if not candidates:
        return None
    best = min(candidates, key=lambda p: len(p.relative_to(base).parts))
    return best.parent


def resolve_source(pkg_name: str, dl_index: dict[str, str]) -> dict:
    """Return {status, mod_dir, note} for one library package."""
    if pkg_name in LOOSE_SOURCES:
        src = ROOT / 'inputs' / 'efmi-mods' / LOOSE_SOURCES[pkg_name]
        if src.is_dir() and (src / 'mod.ini').is_file():
            return {'status': 'ok', 'mod_dir': str(src), 'origin': 'loose'}
        # loose dir may wrap content one level deeper
        inner = find_ini_dir(src) if src.is_dir() else None
        if inner:
            return {'status': 'ok', 'mod_dir': str(inner), 'origin': 'loose'}
        return {'status': 'missing-source', 'note': f'loose dir not found: {src}'}

    m = HASH_RE.search(pkg_name)
    if not m:
        return {'status': 'no-hash', 'note': 'no hash suffix and no loose mapping'}
    h6 = m.group(1).upper()
    archive = dl_index.get(h6)
    if not archive:
        return {'status': 'missing-archive', 'note': f'no archive starting with {h6}'}
    dest = EXTRACT_ROOT / h6
    if not (dest / '.extracted').exists():
        dest.mkdir(parents=True, exist_ok=True)
        cp = subprocess.run(['7z', 'x', '-y', f'-o{dest}', archive],
                            capture_output=True, text=True, encoding='utf-8', errors='replace')
        if cp.returncode != 0:
            return {'status': 'extract-fail', 'note': (cp.stdout or '')[-400:]}
        (dest / '.extracted').write_text('ok', encoding='utf-8')
    ini_dir = find_ini_dir(dest)
    if not ini_dir:
        return {'status': 'no-ini', 'note': 'archive has no mod.ini (texture-only or unsupported layout)'}
    return {'status': 'ok', 'mod_dir': str(ini_dir), 'origin': f'archive:{h6}'}


def convert_one(pkg_name: str, mod_dir: str, do_install: bool) -> dict:
    t0 = time.time()
    out_dir = OUT_ROOT / pkg_name  # pkg name already ends with -eff; install uses out dir name
    work_dir = WORK_ROOT / pkg_name
    log_file = LOG_ROOT / f'{pkg_name}.log'
    for p in (out_dir.parent, work_dir.parent, log_file.parent):
        p.mkdir(parents=True, exist_ok=True)
    cmd = [
        PYTHON, str(ROOT / 'studio' / 'cli' / 'convert.py'),
        '--mod', mod_dir,
        '--out', str(out_dir),
        '--work', str(work_dir),
        '--audit',
        '--lods', '0,1,2,3',
        '--non-interactive',
    ]
    if do_install:
        cmd += ['--install', str(MOD_LIBRARY)]
    log_file.write_text('', encoding='utf-8')
    cp = None
    text = ''
    # The official unpacked .eff source has an exclusive read lock inside
    # EFF_Blender; parallel conversions of two mods for the SAME character
    # collide with "解包来源正被其他导出或 AnimeStudio 更新占用". That failure
    # is transient — retry with backoff so same-character siblings can finish.
    max_attempts = 3
    for attempt in range(1, max_attempts + 1):
        with log_file.open('w', encoding='utf-8', errors='replace') as stream:
            cp = subprocess.run(cmd, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT,
                                encoding='utf-8', errors='replace')
        text = log_file.read_text(encoding='utf-8', errors='replace') if log_file.exists() else ''
        if cp.returncode == 0 or '解包来源正被其他导出' not in text:
            break
        print(f'[batch] source-lock contention on {pkg_name}, retry {attempt}/{max_attempts} after backoff', flush=True)
        time.sleep(20 * attempt)
    installed = 'INSTALLED' in text
    audit_fail = 'Post-export Blender audit failed' in text
    audit_warns = len(re.findall(r'\[audit\] WARNING', text))
    err = None
    if cp.returncode != 0:
        tail = '\n'.join(text.splitlines()[-8:])
        err = f'exit={cp.returncode}: {tail[-500:]}'
    return {
        'package': pkg_name,
        'ok': cp.returncode == 0,
        'installed': installed,
        'audit_failed': audit_fail,
        'audit_warnings': audit_warns,
        'seconds': round(time.time() - t0, 1),
        'log': str(log_file),
        'error': err,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--workers', type=int, default=3)
    ap.add_argument('--only', help='comma separated hash6 prefixes or package substrings')
    ap.add_argument('--no-install', action='store_true')
    ap.add_argument('--sequential', action='store_true')
    args = ap.parse_args()

    dl_index = {}
    if DOWNLOADS.is_dir():
        for f in DOWNLOADS.iterdir():
            if f.is_file() and len(f.name) == 40 and re.fullmatch(r'[0-9A-Fa-f]+', f.name):
                dl_index[f.name[:6].upper()] = str(f)

    pkgs = sorted(p.name for p in MOD_LIBRARY.iterdir() if p.is_dir() and p.name.endswith('-eff'))
    if args.only:
        keys = [k.strip().upper() for k in args.only.split(',') if k.strip()]
        pkgs = [p for p in pkgs if any(k in p.upper() for k in keys)]
    print(f'[batch] {len(pkgs)} packages selected', flush=True)

    # Phase 1: resolve sources (extraction is cheap, do it serially).
    plan = []
    skipped = []
    for pkg in pkgs:
        r = resolve_source(pkg, dl_index)
        if r['status'] == 'ok':
            plan.append({'package': pkg, 'mod_dir': r['mod_dir'], 'origin': r['origin']})
        else:
            skipped.append({'package': pkg, **r})
        print(f"[batch] resolve {pkg}: {r['status']}" + (f" ({r.get('note', '')})" if r.get('note') else ''), flush=True)

    # Phase 2: convert in parallel.
    results = []
    do_install = not args.no_install

    def job(item):
        print(f"[batch] START {item['package']}", flush=True)
        res = convert_one(item['package'], item['mod_dir'], do_install)
        tag = 'OK' if res['ok'] else 'FAIL'
        print(f"[batch] {tag} {item['package']} in {res['seconds']}s (audit_warn={res['audit_warnings']})", flush=True)
        return res

    if args.sequential or args.workers <= 1:
        for item in plan:
            results.append(job(item))
    else:
        with cf.ThreadPoolExecutor(max_workers=args.workers) as pool:
            results = list(pool.map(job, plan))

    summary = {
        'total': len(pkgs),
        'converted': sum(1 for r in results if r['ok']),
        'failed': [r for r in results if not r['ok']],
        'skipped': skipped,
        'results': sorted(results, key=lambda r: r['package']),
    }
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"[batch] DONE converted={summary['converted']}/{len(plan)} skipped={len(skipped)} failed={len(summary['failed'])}", flush=True)
    print(f'[batch] summary: {SUMMARY}', flush=True)
    return 0 if not summary['failed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
