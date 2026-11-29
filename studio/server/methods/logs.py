"""logs.* methods: enumerate/read conversion logs under the data root."""
from __future__ import annotations

from pathlib import Path

from studio.server.context import ServerContext
from studio.server.rpc import invalid_params

_MAX_READ_BYTES = 2 * 1024 * 1024


def _logs_root(ctx: ServerContext) -> Path:
    return ctx.data_root / 'work' / 'convert'


def register(registry: dict) -> None:

    def logs_list(ctx: ServerContext, params):
        root = _logs_root(ctx)
        entries = []
        if root.is_dir():
            for child in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True):
                if not child.is_dir():
                    continue
                log_dir = child / 'logs'
                files = []
                if log_dir.is_dir():
                    files = [
                        {'name': f.name, 'size': f.stat().st_size, 'mtime': f.stat().st_mtime}
                        for f in sorted(log_dir.glob('*.log'))
                        if f.is_file()
                    ][:40]
                ref = ctx.roots.ref('data', 'work', 'convert', child.name)
                entries.append({'name': child.name, 'path': str(child), 'logs': files, 'ref': ref})
                if len(entries) >= 30:
                    break
        return {'entries': entries}

    def logs_read(ctx: ServerContext, params):
        if not isinstance(params, dict):
            raise invalid_params('logs.read expects an object')
        rel = params.get('relativePath')
        if not rel:
            raise invalid_params('logs.read requires "relativePath" under work/convert')
        base = _logs_root(ctx).resolve()
        candidate = (base / str(rel)).resolve()
        try:
            candidate.relative_to(base)
        except ValueError:
            raise invalid_params('path escapes the conversion logs root')
        if not candidate.is_file():
            raise invalid_params(f'log file not found: {rel}')
        size = candidate.stat().st_size
        with candidate.open('rb') as stream:
            if size > _MAX_READ_BYTES:
                stream.seek(size - _MAX_READ_BYTES)
                data = stream.read()
                truncated = True
            else:
                data = stream.read()
                truncated = False
        return {
            'path': str(candidate),
            'size': size,
            'truncated': truncated,
            'text': data.decode('utf-8', 'replace'),
        }

    registry['logs.list'] = logs_list
    registry['logs.read'] = logs_read
