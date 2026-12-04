"""Qt-free subprocess streaming/progress utilities.

Sunk down from ``studio/gui/progress.py`` so the headless JSON-RPC backend
shares exactly the same semantics as the legacy GUI: ``[PROGRESS]`` line
parsing, output artifact prefixes and process-tree cancellation.
"""
from __future__ import annotations

import json
import os
import subprocess
from typing import Any

PROGRESS_PREFIX = '[PROGRESS] '

ARTIFACT_PREFIXES = (
    ('INSTALLED ', 'installed'),
    ('HEALTH ', 'health'),
    ('DONE ', 'out'),
    ('WORK ', 'work'),
    ('LOGS ', 'logs'),
    ('REPORTS ', 'reports'),
)


def parse_progress_line(line: str) -> dict[str, Any] | None:
    stripped = line.strip()
    if not stripped.startswith(PROGRESS_PREFIX):
        return None
    try:
        payload = json.loads(stripped[len(PROGRESS_PREFIX):])
    except (ValueError, TypeError):
        return None
    return payload if isinstance(payload, dict) else None


def parse_artifact_line(line: str) -> tuple[str, str] | None:
    """Return ``(key, path)`` for DONE/WORK/LOGS/REPORTS/INSTALLED lines."""
    stripped = line.strip()
    for prefix, key in ARTIFACT_PREFIXES:
        if stripped.startswith(prefix):
            return key, stripped[len(prefix):].strip()
    return None


def kill_process_tree(proc: subprocess.Popen | None) -> None:
    """Terminate *proc* together with its descendants.

    Jobs are started in their own process group on POSIX, so signalling the
    group also stops the Wine/Blender children a deps install spawned; killing
    only the CLI would leave the download running.
    """
    if proc is None or proc.poll() is not None:
        return
    if os.name == 'nt':
        try:
            subprocess.run(
                ['taskkill', '/F', '/T', '/PID', str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
        except (OSError, subprocess.SubprocessError):
            try:
                proc.kill()
            except OSError:
                pass
        return
    import signal
    try:
        pgid = os.getpgid(proc.pid)
    except OSError:
        pgid = None
    if pgid is not None:
        try:
            os.killpg(pgid, signal.SIGTERM)
        except OSError:
            pass
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(pgid, signal.SIGKILL)
            except OSError:
                pass
        else:
            return
        try:
            proc.wait(timeout=2)
            return
        except subprocess.TimeoutExpired:
            pass
    try:
        proc.terminate()
    except OSError:
        pass
    try:
        proc.kill()
    except OSError:
        pass


def child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Environment for pipeline child processes: forced UTF-8 stdio."""
    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    if extra:
        env.update({k: v for k, v in extra.items() if v is not None})
    return env
