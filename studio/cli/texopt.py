"""Texture optimization CLI wrapper so the backend can run it as a job.

Usage: python studio/cli/texopt.py --mods <json-list-file> [--max-dim N] [--no-compress] [--half-step] [--backup]
Prints [PROGRESS] lines and a final summary line for the job manager.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from studio.core.texture_optimizer import analyze_packages, optimize_eff_packages  # noqa: E402
from studio.paths import resource_root  # noqa: E402


def emit_progress(done: int, total: int, name: str) -> None:
    percent = round(done / total * 100, 1) if total else 100.0
    print(f'[PROGRESS] {json.dumps({"stage": "texopt", "step": "optimize", "name": name, "percent": percent, "done": done, "total": total}, ensure_ascii=False)}', flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--mods', required=True, help='JSON file containing a list of mod directories')
    ap.add_argument('--max-dim', type=int, default=2048)
    ap.add_argument('--no-compress', action='store_true')
    ap.add_argument('--half-step', action='store_true')
    ap.add_argument('--backup', action='store_true')
    ap.add_argument('--analyze-only', action='store_true')
    args = ap.parse_args()

    mod_dirs = [Path(p) for p in json.loads(Path(args.mods).read_text(encoding='utf-8'))]
    root = resource_root()

    if args.analyze_only:
        result = analyze_packages(mod_dirs, max_dim=args.max_dim, compress_rgba=not args.no_compress, half_step=args.half_step)
        print(f'ANALYSIS {json.dumps(result)}', flush=True)
        return 0

    def progress_cb(done: int, total: int, name: str) -> None:
        emit_progress(done, total, name)

    result = optimize_eff_packages(
        root,
        mod_dirs,
        max_dim=args.max_dim,
        compress_rgba=not args.no_compress,
        half_step=args.half_step,
        backup=args.backup,
        progress_cb=progress_cb,
    )
    print(f"RESULT optimized={result.get('optimized', 0)} skipped={result.get('skipped', 0)} "
          f"failed={result.get('failed', 0)} saved_mb={result.get('saved_mb', 0.0):.1f}", flush=True)
    print(f"[PROGRESS] {json.dumps({'stage': 'texopt', 'step': 'done', 'name': 'done', 'percent': 100}, ensure_ascii=False)}", flush=True)
    return 0 if result['failed'] == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
