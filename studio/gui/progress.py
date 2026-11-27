"""Structured subprocess progress parsing and process cleanup."""
from studio.gui.common import *  # noqa: F401,F403

def parse_progress_line(line: str) -> dict[str, Any] | None:
    stripped = line.strip()
    if not stripped.startswith('[PROGRESS] '):
        return None
    try:
        return json.loads(stripped[len('[PROGRESS] '):])
    except Exception:
        return None


def format_index_progress_text(payload: dict[str, Any]) -> str:
    name = str(payload.get('name') or '更新 Endfield 资产索引')
    done = int(payload.get('done') or 0)
    total = int(payload.get('total') or 0)
    pct = int(payload.get('percent', -1))
    if total > 0:
        parsed = int(payload.get('parsed') or 0)
        reused = int(payload.get('reused') or 0)
        rate = float(payload.get('rate') or 0.0)
        eta = int(payload.get('eta_sec') or 0)
        bits = [f'🗂 {name}：{done:,} / {total:,} ({max(0, min(100, pct))}%)']
        bits.append(f'新增 {parsed:,} · 复用 {reused:,}')
        if rate > 0:
            bits.append(f'{rate:.0f} 包/秒')
        if eta > 0:
            m, s = divmod(eta, 60)
            bits.append(f'约剩 {m}分{s:02d}秒' if m else f'约剩 {s}秒')
        return '  |  '.join(bits)
    if pct >= 0:
        return f'🗂 {name} ({pct}%)'
    return f'🗂 {name}…'


def kill_process_tree(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        if os.name == 'nt':
            subprocess.run(
                ['taskkill', '/F', '/T', '/PID', str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
        else:
            proc.terminate()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
