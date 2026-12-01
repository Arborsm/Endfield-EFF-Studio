"""deps.* methods: probe results plus job-ified install actions."""
from __future__ import annotations

import sys
from pathlib import Path

from studio.deps import wine as wine_status_module
from studio.deps.resolver import DependencyResolver
from studio.server.context import ServerContext
from studio.server.rpc import invalid_params

# Component id / action name -> deps CLI action. Supports both short names and full CLI actions.
INSTALL_ACTIONS = {
    'blender': 'install-blender',
    'install-blender': 'install-blender',
    'addon': 'install-addon',
    'install-addon': 'install-addon',
    'update-addon': 'update-addon',
    'animestudio': 'install-animestudio',
    'install-animestudio': 'install-animestudio',
    'update-animestudio': 'update-animestudio',
    'shared-tools': 'install-shared-tools',
    'install-shared-tools': 'install-shared-tools',
    'index': 'download-index',
    'download-index': 'download-index',
    'update-index': 'update-index',
    'import-index': 'import-index',
    'eff-runtime': 'install-eff-runtime',
    'install-eff-runtime': 'install-eff-runtime',
    'uninstall-eff-runtime': 'uninstall-eff-runtime',
    'switcher': 'install-switcher',
    'install-switcher': 'install-switcher',
    'uninstall-switcher': 'uninstall-switcher',
}

# Sensible installation order for "install everything missing".
INSTALL_ALL_ORDER = ['blender', 'addon', 'animestudio', 'shared-tools']


def _deps_cli_command(ctx: ServerContext, action: str) -> list[str]:
    if getattr(sys, 'frozen', False):
        exe_dir = Path(sys.executable).resolve().parent
        for name in ('efmi2eff-cli.exe', 'efmi-converter-cli.exe', 'efmi2eff-cli', 'efmi-converter-cli'):
            candidate = exe_dir / name
            if candidate.is_file():
                return [str(candidate), '--deps-action', action]
    return [sys.executable, str(ctx.resource_root / 'studio' / 'cli' / 'deps.py'), '--action', action]


def register(registry: dict) -> None:

    def deps_list(ctx: ServerContext, params):
        settings = ctx.settings()
        resolver = DependencyResolver(ctx.data_root, interactive=False, assume_yes=False, allow_download=False)
        info = resolver.probe_all(
            explicit_game=settings.get('game_dir') or None,
            explicit_blender=settings.get('blender_path') or None,
            explicit_animestudio=settings.get('animestudio_path') or None,
            explicit_addon=settings.get('eff_addon_path') or None,
        )
        missing = [key for key, value in info.items() if isinstance(value, dict) and not value.get('ok', True)]
        return {'deps': info, 'missing': missing}

    def deps_install(ctx: ServerContext, params):
        if not isinstance(params, dict):
            raise invalid_params('deps.install expects an object')
        component = str(params.get('component') or '').strip()
        if component == 'all':
            # Sequential chain in one job: the shell form keeps cancellation
            # semantics identical to single installs.
            job_ids = []
            for comp in INSTALL_ALL_ORDER:
                job = _start_install(ctx, comp, params)
                job_ids.append(job.id)
            return {'jobIds': job_ids}
        job = _start_install(ctx, component, params)
        return {'jobId': job.id}

    def deps_cancel(ctx: ServerContext, params):
        job_id = str((params or {}).get('jobId') or '')
        return {'cancelled': ctx.jobs.cancel(job_id)}

    def deps_wine_status(ctx: ServerContext, params):
        """Report the effective Wine prefix and the .NET runtimes inside it."""
        prefix = None
        if isinstance(params, dict):
            prefix = params.get('prefix') or None
        settings = ctx.settings()
        status = wine_status_module.wine_status(prefix or settings.get('wine_prefix') or None)
        status['configured'] = str(settings.get('wine_prefix') or '')
        status['configuredBinary'] = str(settings.get('wine_binary') or '')
        status['summary'] = wine_status_module.describe(status)
        return {'wine': status}

    registry['deps.list'] = deps_list
    registry['deps.install'] = deps_install
    registry['deps.cancel'] = deps_cancel
    registry['deps.wineStatus'] = deps_wine_status


def running_install_job(ctx: ServerContext, action: str):
    """Return the running install job for *action*, if one exists.

    Repeated clicks used to start a second CLI that then blocked on the addon's
    ``install.lock`` behind the first download; returning the existing job keeps
    one download and one progress stream.
    """
    for summary in ctx.jobs.list_jobs():
        if summary.get('status') != 'running':
            continue
        if summary.get('kind') == 'deps' and summary.get('label') == action:
            job = ctx.jobs.get(summary.get('jobId') or '')
            if job is not None:
                return job
    return None


def _start_install(ctx: ServerContext, component: str, params: dict):
    action = INSTALL_ACTIONS.get(component)
    if action is None:
        raise invalid_params(f'unknown dependency component: {component!r}', {'known': sorted(INSTALL_ACTIONS)})
    running = running_install_job(ctx, action)
    if running is not None:
        return running
    settings = ctx.settings()
    cmd = _deps_cli_command(ctx, action)
    cmd.append('--yes')
    game = params.get('game') or settings.get('game_dir')
    blender = params.get('blender') or settings.get('blender_path')
    index_file = params.get('indexFile') or params.get('index_file')
    if game:
        cmd += ['--game', str(game)]
    if blender:
        cmd += ['--blender', str(blender)]
    animestudio = params.get('animestudio') or settings.get('animestudio_path')
    eff_addon = params.get('eff_addon') or settings.get('eff_addon_path')
    if animestudio:
        cmd += ['--animestudio', str(animestudio)]
    if eff_addon:
        cmd += ['--eff-addon', str(eff_addon)]
    if index_file:
        cmd += ['--index-file', str(index_file)]
    return ctx.jobs.start('deps', cmd, cwd=ctx.resource_root, label=action)
