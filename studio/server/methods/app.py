"""app.* and fs.roots methods."""
from __future__ import annotations

import sys
from pathlib import Path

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

    def app_check_updates(ctx: ServerContext, params):
        """Check GitHub releases for Studio/runtime/tool updates.

        Runs the network-bound check inside the method worker; the core
        helper caches results under data_root/work so repeat calls within
        the TTL are cheap."""
        force = bool((params or {}).get('force')) if isinstance(params, dict) else False
        try:
            from studio.deps.resolver import DependencyResolver
            resolver = DependencyResolver(ctx.data_root, interactive=False, assume_yes=False, allow_download=False)
            env_info = resolver.probe_all()
        except Exception:
            env_info = {}
        from studio.core.update_checker import check_all_updates
        try:
            report = check_all_updates(ctx.data_root, env_info=env_info, force=force)
        except Exception as exc:
            return {'ok': False, 'error': str(exc)[:200]}
        settings = ctx.settings()
        ignored = settings.get('ignored_updates') or []
        report['ignored'] = ignored if isinstance(ignored, list) else []
        report['seenChangelog'] = settings.get('changelog_seen_version') or ''
        return report

    def app_launcher_state(ctx: ServerContext, params):
        """Expose how data_root was resolved so the first-run wizard can
        offer migration when the user is falling back to a fresh default."""
        import os
        from studio.paths import DATA_ROOT_ENV, is_frozen, read_launcher_config
        configured = read_launcher_config()
        source = 'unknown'
        if os.environ.get(DATA_ROOT_ENV):
            source = 'env'
        elif isinstance(configured.get('dataRoot'), str) and configured.get('dataRoot'):
            source = 'launcher-config'
        elif is_frozen():
            exe_dir = ctx.resource_root
            if (exe_dir / 'studio' / 'pipeline' / 'blender' / 'bone_slots.py').is_file() or                (exe_dir / 'tools' / 'build_bone_slot_map.py').is_file():
                source = 'portable'
            else:
                source = 'default'
        else:
            source = 'source-checkout'
        inherited = {
            'dependencies': (ctx.data_root / 'dependencies').is_dir(),
            'work': (ctx.data_root / 'work').is_dir(),
            'inputs': (ctx.data_root / 'inputs').is_dir(),
            'settings': (ctx.data_root / 'work' / 'gui-settings.json').is_file(),
        }
        return {
            'dataRoot': str(ctx.data_root),
            'source': source,
            'firstRunDone': bool(configured.get('firstRunDone')),
            'inherited': inherited,
            'frozen': is_frozen(),
        }

    def app_set_launcher_data_root(ctx: ServerContext, params):
        """Persist a user-chosen data root into the fixed launcher config.

        The running process cannot re-root itself; the frontend must tell
        the user to restart. Writing fails loudly so the UI can surface it."""
        if not isinstance(params, dict) or not params.get('dataRoot'):
            from studio.server.rpc import invalid_params
            raise invalid_params('app.setLauncherDataRoot requires "dataRoot"')
        target = Path(str(params['dataRoot'])).expanduser().resolve()
        target.mkdir(parents=True, exist_ok=True)
        if not target.is_dir():
            raise invalid_params(f'cannot create data root: {target}')
        from studio.paths import read_launcher_config, write_launcher_config
        config = read_launcher_config()
        config['dataRoot'] = str(target)
        config['firstRunDone'] = True
        write_launcher_config(config)
        return {'dataRoot': str(target), 'requiresRestart': True}

    registry['app.info'] = app_info
    registry['app.shutdown'] = app_shutdown
    registry['app.setLanguage'] = app_set_language
    registry['app.checkUpdates'] = app_check_updates
    registry['app.launcherState'] = app_launcher_state
    registry['app.setLauncherDataRoot'] = app_set_launcher_data_root
    registry['fs.roots'] = fs_roots
