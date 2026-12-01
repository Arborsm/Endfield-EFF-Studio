"""Game launch helpers for vanilla Endfield and XXMI/EFMI injection."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from studio.ecosystems.base import resolve_game_dir
from studio.ecosystems.efmi.runtime import detect_xxmi_launcher


def build_launch_command(ctx: Any, mode: str = 'efmi') -> tuple[list[str], Path]:
    """Return ``(argv, cwd)`` for launching vanilla Endfield or via XXMI EFMI."""
    mode_norm = str(mode or 'efmi').strip().lower()
    if mode_norm == 'vanilla':
        game_dir = resolve_game_dir(ctx)
        if game_dir is None:
            raise ValueError('game directory is not configured')
        exe = game_dir / 'Endfield.exe'
        if not exe.is_file():
            raise FileNotFoundError(f'Endfield.exe not found in {game_dir}')
        return [str(exe)], game_dir

    if mode_norm == 'efmi':
        launcher = detect_xxmi_launcher(ctx)
        if launcher is None or not launcher.is_file():
            raise FileNotFoundError('XXMI Launcher.exe not found; configure xxmi_launcher_path in settings')
        return [str(launcher), '--nogui', '--xxmi', 'EFMI'], launcher.parent

    raise ValueError(f'unsupported launch mode for efmi launcher: {mode}')


def launch_game(ctx: Any, mode: str = 'efmi', *, dry_run: bool = False) -> dict[str, Any]:
    cmd, cwd = build_launch_command(ctx, mode=mode)
    if dry_run:
        return {'ok': True, 'mode': mode, 'command': cmd, 'cwd': str(cwd), 'dryRun': True}
    proc = subprocess.Popen(cmd, cwd=str(cwd))
    return {'ok': True, 'mode': mode, 'pid': proc.pid, 'command': cmd, 'cwd': str(cwd)}
