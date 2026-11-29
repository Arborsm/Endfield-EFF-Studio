"""app.* and fs.roots methods."""
from __future__ import annotations

import sys

from studio.server.context import ServerContext
from studio.version import APP_NAME, APP_VERSION, PACKAGE_NAME

PROTOCOL_VERSION = 1


def register(registry: dict) -> None:

    def app_info(ctx: ServerContext, params):
        return {
            'name': APP_NAME,
            'package': PACKAGE_NAME,
            'version': APP_VERSION,
            'protocolVersion': PROTOCOL_VERSION,
            'python': sys.version.split()[0],
            'frozen': bool(getattr(sys, 'frozen', False)),
            'resourceRoot': str(ctx.resource_root),
            'dataRoot': str(ctx.data_root),
            'roots': ctx.roots.snapshot(),
        }

    def app_shutdown(ctx: ServerContext, params):
        ctx.shutdown_event.set()
        return {'ok': True}


    def fs_roots(ctx: ServerContext, params):
        return {'roots': ctx.roots.snapshot()}


    def app_set_language(ctx: ServerContext, params):
        lang = (params or {}).get('language') if isinstance(params, dict) else None
        if not lang:
            from studio.server.rpc import invalid_params
            raise invalid_params('app.setLanguage requires "language"')
        import os
        os.environ['EFMI2EFF_LANG'] = str(lang)
        from studio.i18n import set_language
        set_language(str(lang))
        return {'language': str(lang)}

    registry['app.info'] = app_info
    registry['app.shutdown'] = app_shutdown
    registry['app.setLanguage'] = app_set_language
    registry['fs.roots'] = fs_roots
