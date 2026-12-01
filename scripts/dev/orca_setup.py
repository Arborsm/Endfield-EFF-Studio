"""Prepare the Python environment for an Orca-created worktree."""
from __future__ import annotations

import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VENV_DIR = ROOT / '.venv'


def venv_python() -> Path:
    if sys.platform == 'win32':
        return VENV_DIR / 'Scripts' / 'python.exe'
    return VENV_DIR / 'bin' / 'python'


def run(command: list[str]) -> None:
    print('+ ' + ' '.join(command), flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


def main() -> int:
    python = venv_python()
    if not python.is_file():
        print('creating .venv', flush=True)
        venv.EnvBuilder(with_pip=True).create(VENV_DIR)
    run([
        str(python),
        '-m',
        'pip',
        'install',
        '--disable-pip-version-check',
        '-r',
        'requirements.txt',
    ])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
