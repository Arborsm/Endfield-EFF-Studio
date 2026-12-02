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
        raw = str(lang).strip()
        if raw.lower() in {'system', 'auto'}:
            os.environ.pop('EFMI2EFF_LANG', None)
        from studio.i18n import set_language
        resolved = set_language(raw)
        os.environ['EFMI2EFF_LANG'] = resolved
        return {'language': resolved}

    def app_check_updates(ctx: ServerContext, params):
        """Check GitHub releases for Studio/runtime/tool updates.

        Runs the network-bound check inside the method worker; the core
        helper caches results under data_root/work so repeat calls within
        the TTL are cheap."""
        force = bool((params or {}).get('force')) if isinstance(params, dict) else False
        settings = ctx.settings()
        try:
            from studio.server.methods.env import probe_env_cached
            env_info = probe_env_cached(
                ctx,
                explicit_game=settings.get('game_dir') or None,
                explicit_blender=settings.get('blender_path') or None,
                explicit_animestudio=settings.get('animestudio_path') or None,
                explicit_addon=settings.get('eff_addon_path') or None,
                explicit_xxmi=settings.get('xxmi_launcher_path') or None,
                explicit_bem_dir=settings.get('bem_dir') or None,
                explicit_be_launcher=settings.get('be_launcher_path') or None,
                force=force,
            )
        except (OSError, ValueError, RuntimeError):
            env_info = {}
        from studio.core.update_checker import check_all_updates
        try:
            report = check_all_updates(ctx.data_root, env_info=env_info, force=force)
        except Exception as exc:  # noqa: BLE001 - Broad catch: RPC boundary returns structured update error
            return {'ok': False, 'error': str(exc)[:200]}
        ignored = settings.get('ignored_updates') or []
        report['ignored'] = ignored if isinstance(ignored, list) else []
        report['seenChangelog'] = settings.get('changelog_seen_version') or ''
        return report

    def app_launcher_state(ctx: ServerContext, params):
        """Expose how data_root was resolved so the first-run wizard can
        offer migration when the user is falling back to a fresh default."""
        import os
        from studio.paths import DATA_ROOT_ENV, is_frozen, read_launcher_config, resolve_deps_dir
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
            'dependencies': resolve_deps_dir(ctx.data_root).is_dir(),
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

    def app_pick_directory(ctx: ServerContext, params):
        """Open a native folder picker without importing Qt."""
        import subprocess
        opts = params if isinstance(params, dict) else {}
        title = str(opts.get('title') or 'Select EFF Package Folder')
        default_dir = ctx.data_root / 'outputs' / 'exports'
        if not default_dir.is_dir():
            default_dir = ctx.data_root
        initial_raw = str(opts.get('initialDir') or '').strip()
        initial = Path(initial_raw) if initial_raw and Path(initial_raw).is_dir() else default_dir
        if sys.platform != 'win32':
            from studio.server import native_shell
            from studio.server.rpc import invalid_params
            try:
                return {'path': native_shell.pick_directory_linux(title, initial)}
            except native_shell.DialogUnavailableError as exc:
                raise invalid_params(str(exc)) from exc
        title = title.replace("'", "''")
        initial_esc = str(initial).replace("'", "''")
        ps_script = (
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
            "$d.AutoUpgradeEnabled = $true; "
            "$d.UseDescriptionForTitle = $true; "
            f"$d.Description = '{title}'; "
            f"$d.SelectedPath = '{initial_esc}'; "
            "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { "
            "[Console]::Write($d.SelectedPath) }"
        )
        cp = subprocess.run(
            ['powershell.exe', '-NoProfile', '-STA', '-Command', ps_script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=180,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        picked = cp.stdout.decode('utf-8', errors='replace').strip()
        return {'path': picked}

    def app_pick_file(ctx: ServerContext, params):
        """Open a native file picker without importing Qt."""
        import subprocess
        opts = params if isinstance(params, dict) else {}
        title = str(opts.get('title') or 'Select File')
        file_filter = str(opts.get('filter') or 'All files (*.*)|*.*')
        multiple = bool(opts.get('multiple'))
        initial_raw = str(opts.get('initialDir') or '').strip()
        initial = Path(initial_raw) if initial_raw and Path(initial_raw).is_dir() else ctx.data_root
        if sys.platform != 'win32':
            from studio.server import native_shell
            from studio.server.rpc import invalid_params
            try:
                paths = native_shell.pick_file_linux(title, initial, file_filter, multiple)
            except native_shell.DialogUnavailableError as exc:
                raise invalid_params(str(exc)) from exc
            return {'path': paths[0] if paths else '', 'paths': paths}
        title = title.replace("'", "''")
        file_filter = file_filter.replace("'", "''")
        initial_esc = str(initial).replace("'", "''")
        multi_line = "$d.Multiselect = $true; " if multiple else ""
        write_block = (
            "foreach ($f in $d.FileNames) { [Console]::WriteLine($f) }"
            if multiple
            else "[Console]::WriteLine($d.FileName)"
        )
        ps_script = (
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$d = New-Object System.Windows.Forms.OpenFileDialog; "
            f"{multi_line}"
            f"$d.Title = '{title}'; "
            f"$d.Filter = '{file_filter}'; "
            f"$d.InitialDirectory = '{initial_esc}'; "
            "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { "
            f"{write_block} }}"
        )
        cp = subprocess.run(
            ['powershell.exe', '-NoProfile', '-STA', '-Command', ps_script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=180,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        raw = cp.stdout.decode('utf-8', errors='replace')
        paths = [line.strip() for line in raw.splitlines() if line.strip()]
        return {'path': paths[0] if paths else '', 'paths': paths}

    def app_pick_save_file(ctx: ServerContext, params):
        """Open a native save-file picker without importing Qt."""
        import subprocess
        opts = params if isinstance(params, dict) else {}
        title = str(opts.get('title') or 'Export File')
        file_filter = str(opts.get('filter') or 'All files (*.*)|*.*')
        default_name = str(opts.get('defaultFileName') or opts.get('fileName') or '')
        initial_raw = str(opts.get('initialDir') or '').strip()
        desktop = Path.home() / 'Desktop'
        initial = Path(initial_raw) if initial_raw and Path(initial_raw).is_dir() else (desktop if desktop.is_dir() else ctx.data_root)
        if sys.platform != 'win32':
            from studio.server import native_shell
            from studio.server.rpc import invalid_params
            try:
                picked = native_shell.pick_save_file_linux(title, initial, file_filter, default_name)
            except native_shell.DialogUnavailableError as exc:
                raise invalid_params(str(exc)) from exc
            return {'path': picked}
        title = title.replace("'", "''")
        file_filter = file_filter.replace("'", "''")
        default_name = default_name.replace("'", "''")
        initial_esc = str(initial).replace("'", "''")
        ps_script = (
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$d = New-Object System.Windows.Forms.SaveFileDialog; "
            f"$d.Title = '{title}'; "
            f"$d.Filter = '{file_filter}'; "
            f"$d.InitialDirectory = '{initial_esc}'; "
            f"$d.FileName = '{default_name}'; "
            "$d.AddExtension = $true; "
            "$d.OverwritePrompt = $true; "
            "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { "
            "[Console]::WriteLine($d.FileName) }"
        )
        cp = subprocess.run(
            ['powershell.exe', '-NoProfile', '-STA', '-Command', ps_script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=180,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        picked = cp.stdout.decode('utf-8', errors='replace').strip().splitlines()
        return {'path': picked[0].strip() if picked else ''}

    def app_open_path(ctx: ServerContext, params):
        """Open a local directory or reveal a file in the desktop file manager."""
        import os
        import subprocess
        from studio.server.rpc import invalid_params
        if not isinstance(params, dict) or not params.get('path'):
            raise invalid_params('app.openPath requires "path"')
        target = Path(str(params['path']).strip())
        if not target.exists():
            target = target.parent
        if not target.exists():
            raise invalid_params(f'path not found: {params.get("path")}')
        resolved = target.resolve()
        if sys.platform == 'win32':
            if resolved.is_file():
                subprocess.Popen(['explorer.exe', f'/select,{resolved}'])
            else:
                os.startfile(str(resolved))  # noqa: S606
        else:
            from studio.server import native_shell
            native_shell.open_target(resolved)
        return {'ok': True, 'path': str(resolved)}

    def app_cache_summary(ctx: ServerContext, params):
        from studio.core.cache_manager import cache_summary
        return cache_summary(ctx.data_root)

    def app_clear_cache(ctx: ServerContext, params):
        from studio.core.cache_manager import clear_cache_buckets
        buckets = params.get('buckets') if isinstance(params, dict) else None
        if buckets is not None and not isinstance(buckets, list):
            from studio.server.rpc import invalid_params
            raise invalid_params('app.clearCache "buckets" must be a list of bucket IDs')
        return clear_cache_buckets(ctx.data_root, [str(b) for b in buckets] if buckets else None)

    registry['app.info'] = app_info
    registry['app.shutdown'] = app_shutdown
    registry['app.setLanguage'] = app_set_language
    registry['app.checkUpdates'] = app_check_updates
    registry['app.launcherState'] = app_launcher_state
    registry['app.setLauncherDataRoot'] = app_set_launcher_data_root
    registry['app.pickDirectory'] = app_pick_directory
    registry['app.pickFile'] = app_pick_file
    registry['app.pickSaveFile'] = app_pick_save_file
    registry['app.openPath'] = app_open_path
    registry['app.cacheSummary'] = app_cache_summary
    registry['app.clearCache'] = app_clear_cache
    registry['fs.roots'] = fs_roots
