"""Structured subprocess progress parsing and process cleanup."""
from studio.gui.common import *  # noqa: F401,F403
from studio.i18n import tr


def progress_payload_name(payload: dict[str, Any], fallback_key: str = 'deps.index.title') -> str:
    key = str(payload.get('name_key') or '')
    if key:
        params = payload.get('params') if isinstance(payload.get('params'), dict) else {}
        return tr(key, **params)
    return str(payload.get('name') or tr(fallback_key))

def parse_progress_line(line: str) -> dict[str, Any] | None:
    stripped = line.strip()
    if not stripped.startswith('[PROGRESS] '):
        return None
    try:
        return json.loads(stripped[len('[PROGRESS] '):])
    except Exception:
        return None


def format_index_progress_text(payload: dict[str, Any]) -> str:
    name = progress_payload_name(payload)
    done = int(payload.get('done') or 0)
    total = int(payload.get('total') or 0)
    pct = int(payload.get('percent', -1))
    if total > 0:
        parsed = int(payload.get('parsed') or 0)
        reused = int(payload.get('reused') or 0)
        rate = float(payload.get('rate') or 0.0)
        eta = int(payload.get('eta_sec') or 0)
        bits = [tr(
            'deps.index.progress',
            name=name,
            done=f'{done:,}',
            total=f'{total:,}',
            percent=max(0, min(100, pct)),
        )]
        bits.append(tr('deps.index.new_reused', parsed=f'{parsed:,}', reused=f'{reused:,}'))
        if rate > 0:
            bits.append(tr('deps.index.rate', rate=f'{rate:.0f}'))
        if eta > 0:
            minutes, seconds = divmod(eta, 60)
            if minutes:
                bits.append(tr('deps.index.eta_minutes', minutes=minutes, seconds=seconds))
            else:
                bits.append(tr('deps.index.eta_seconds', seconds=seconds))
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
