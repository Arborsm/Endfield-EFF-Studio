"""Structured subprocess progress parsing and process cleanup."""
from studio.gui.common import *  # noqa: F401,F403
from studio.i18n import tr
from studio.core.procstream import kill_process_tree, parse_progress_line  # noqa: F401


def progress_payload_name(payload: dict[str, Any], fallback_key: str = 'deps.index.title') -> str:
    key = str(payload.get('name_key') or '')
    if key:
        params = payload.get('params') if isinstance(payload.get('params'), dict) else {}
        return tr(key, **params)
    return str(payload.get('name') or tr(fallback_key))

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
