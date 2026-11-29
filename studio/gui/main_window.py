"""Main Studio fluent window and page orchestration."""
from studio.gui.common import *  # noqa: F401,F403
from studio.gui.constants import DARK_BG, LIGHT_BG
from studio.gui.media import load_avatar
from studio.gui.pages.deps import DepsPage
from studio.gui.pages.home import ChangelogDialog, HomePage, UpdateNoticeDialog
from studio.gui.pages.logs import LogPage
from studio.gui.pages.mod_library.page import ModLibraryPage
from studio.gui.pages.queue import QueuePage
from studio.gui.pages.workspace import WorkspacePage
from studio.gui.settings import load_settings, save_settings
from studio.gui.ui_helpers import set_path_text
from studio.gui.workers import EnvProbeWorker, ModInspectWorker, ProcessStreamWorker, UpdateCheckWorker
from studio.i18n import tr

class ConverterStudioWindow(FluentWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = load_settings()
        self.characters = list_characters(ROOT)
        self._last_env_info: dict[str, dict[str, Any]] = {}

        self._closing = False
        self._startup_timers: list[QTimer] = []
        self._inspect_worker: ModInspectWorker | None = None
        self._env_worker: EnvProbeWorker | None = None
        self._update_worker: UpdateCheckWorker | None = None
        self._convert_worker: ProcessStreamWorker | None = None
        self._dep_worker: ProcessStreamWorker | None = None
        self._dep_queue: list[str] = []
        self._prompted_update_sig: str = ''
        self._recheck_updates_after_probe = False

        self._batch_jobs: list[dict[str, Any]] = []
        self._batch_index = -1
        self._batch_ok = 0
        self._batch_fail = 0

        self.setMicaEffectEnabled(False)
        self.setCustomBackgroundColor(LIGHT_BG, DARK_BG)
        self.setWindowTitle(f'{APP_NAME} v{APP_VERSION}')
        icon_file = ROOT / 'assets' / 'app_icon.svg'
        if not icon_file.is_file():
            icon_file = ROOT / 'assets' / 'app_icon.ico'
        if icon_file.is_file():
            self.setWindowIcon(QIcon(str(icon_file)))
        self.resize(1160, 780)
        self.setMinimumSize(980, 680)
        self.setAcceptDrops(True)

        self.home_page = HomePage(self)
        self.workspace_page = WorkspacePage(self.characters, self.settings, self)
        self.queue_page = QueuePage(self.characters, self)
        self.library_page = ModLibraryPage(ROOT, self.settings, self)
        self.deps_page = DepsPage(self.settings, self)
        self.log_page = LogPage(self)
        self._startup_mods_prompted = False

        self.addSubInterface(self.home_page, FIF.HOME, tr('app.navigation.home'))
        self.addSubInterface(self.workspace_page, FIF.SYNC, tr('app.navigation.workspace'))
        self.addSubInterface(self.queue_page, FIF.ALIGNMENT, tr('app.navigation.queue'))
        self.addSubInterface(self.library_page, FIF.TILES, tr('app.navigation.library'))
        self.addSubInterface(self.deps_page, FIF.UPDATE, tr('app.navigation.deps'))
        self.addSubInterface(self.log_page, FIF.CODE, tr('app.navigation.logs'))

        self.navigationInterface.addItem(
            routeKey='toggle_theme',
            icon=FIF.CONSTRACT,
            text=tr('app.navigation_interface.text'),
            onClick=self._toggle_theme,
            selectable=False,
            position=NavigationItemPosition.BOTTOM,
        )

        # Wire Home
        self.home_page.navigate_requested.connect(self._navigate_to_key)
        self.home_page.open_efmi_import_requested.connect(self._open_library_efmi_bar)
        self.home_page.check_updates_requested.connect(self._start_update_check)
        self.home_page.install_missing_deps_requested.connect(self._start_install_all_missing)
        self.home_page.dep_action_requested.connect(self._on_home_dep_action)

        # Wire Workspace
        self.workspace_page.mod_selected.connect(self._start_mod_inspect)
        self.workspace_page.add_to_queue_requested.connect(self._on_add_to_queue)
        self.workspace_page.open_profile_requested.connect(lambda: self.switchTo(self.library_page))
        self.workspace_page.open_log_requested.connect(lambda: self.switchTo(self.log_page))
        self.workspace_page.open_deps_requested.connect(lambda: self.switchTo(self.deps_page))
        self.workspace_page.detect_install_requested.connect(self._detect_install_async)
        self.workspace_page.convert_requested.connect(self._start_single_convert)
        self.workspace_page.cancel_requested.connect(self._cancel_convert)

        # Wire Queue
        self.queue_page.batch_start_requested.connect(self._start_batch_convert)
        self.queue_page.batch_cancel_requested.connect(self._cancel_batch)

        # Wire Mod Library
        self.library_page.convert_efmi_mods_requested.connect(self._on_convert_efmi_to_library)
        self.library_page.efmi_dir_changed.connect(self._on_efmi_dir_changed)
        self.library_page.efmi_pending_changed.connect(self.home_page.update_efmi_pending)
        self.library_page.view_mode_changed.connect(self._on_library_view_mode_changed)
        self.library_page.paths_dropped.connect(self._handle_dropped_paths)

        # Wire Deps
        self.deps_page.reprobe_requested.connect(self._start_env_probe)
        self.deps_page.install_dep_requested.connect(self._start_dep_install)
        self.deps_page.install_all_missing_requested.connect(self._start_install_all_missing)
        self.deps_page.cancel_dep_requested.connect(self._cancel_dep_install)
        self.deps_page.custom_path_changed.connect(self._on_dep_custom_path)
        self.deps_page.theme_changed.connect(self._apply_theme)
        self.deps_page.language_changed.connect(self._apply_language)

        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y() + (geo.height() - self.height()) // 2)

        self._schedule_startup(60, self._start_env_probe)
        if self.workspace_page.mod_edit.text().strip() and Path(self.workspace_page.mod_edit.text().strip()).is_dir():
            self._schedule_startup(140, self._rescan_current_mod)

        # Periodic background update polling every 60 minutes (plus initial check after env probe)
        self._update_timer = QTimer(self)
        self._update_timer.setInterval(60 * 60 * 1000)
        self._update_timer.timeout.connect(lambda: self._start_update_check(False))
        self._update_timer.start()
        self._initial_update_checked = False
        self._schedule_startup(650, self._show_version_changelog_if_needed)

    def _schedule_startup(self, delay_ms: int, callback) -> None:
        if self._closing:
            return
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(callback)
        timer.start(delay_ms)
        self._startup_timers.append(timer)

    def switchTo(self, interface: QWidget) -> None:
        """Instant zero-lag page switching with navigation indicator sync."""
        super().switchTo(interface)
        try:
            self.navigationInterface.setCurrentItem(interface.objectName())
        except Exception:
            pass

    def addSubInterface(self, interface: QWidget, icon, text: str, position=NavigationItemPosition.TOP, parent=None, isTransparent=False):
        item = super().addSubInterface(interface, icon, text, position=position, parent=parent, isTransparent=isTransparent)
        try:
            view = self.stackedWidget.view
            if hasattr(view, 'aniInfos') and view.aniInfos:
                view.aniInfos[-1].ani.setDuration(0)
        except Exception:
            pass
        return item

    # ---- Theme ----
    def _apply_theme(self, mode: str) -> None:
        self.settings['theme'] = mode
        save_settings(self.settings)
        if mode == 'light':
            setTheme(Theme.LIGHT)
        elif mode == 'auto':
            setTheme(Theme.AUTO)
        else:
            setTheme(Theme.DARK)
        # Apply background immediately without slow fade animation
        self.setBackgroundColor(DARK_BG if isDarkTheme() else LIGHT_BG)
        self.home_page.refresh_theme()
        self.workspace_page.refresh_theme()
        self.queue_page.refresh_theme()
        self.library_page.refresh_theme()
        self.deps_page.refresh_theme()
        self.log_page.refresh_theme()
        self.repaint()

    def _apply_language(self, language: str) -> None:
        self.settings['language'] = language
        save_settings(self.settings)
        InfoBar.info(
            tr('prefs.language.changed.title'),
            tr('prefs.language.changed.restart'),
            duration=4200,
            position=InfoBarPosition.TOP_RIGHT,
            parent=self,
        )

    def _toggle_theme(self) -> None:
        next_mode = 'light' if isDarkTheme() else 'dark'
        self.deps_page.theme_combo.blockSignals(True)
        self.deps_page.theme_combo.setCurrentIndex(1 if next_mode == 'light' else 0)
        self.deps_page.theme_combo.blockSignals(False)
        self._apply_theme(next_mode)

    # ---- Env Probe & Dependency Downloads ----
    def _preferred_install_dir(self, info: dict[str, dict[str, Any]]) -> str:
        """Default to plugin/mod_library so converted mods integrate seamlessly with F9 switcher."""
        ginfo = info.get('game_dir') or {}
        lib_dir = str(ginfo.get('library_dir') or '')
        mods_dir = str(ginfo.get('mods_dir') or '')
        if lib_dir:
            return lib_dir
        return mods_dir

    def _detect_install_async(self) -> None:
        target_dir = self._preferred_install_dir(self._last_env_info)
        if target_dir and Path(target_dir).parent.is_dir():
            set_path_text(self.workspace_page.install_edit, target_dir)
            self.workspace_page.btn_open_install.setEnabled(True)
            InfoBar.success(tr('app.detect_install_async.title_6eba47'), target_dir, duration=2800, position=InfoBarPosition.TOP_RIGHT, parent=self)
            return
        self._start_env_probe()
        InfoBar.info(tr('app.detect_install_async.title'), tr('app.detect_install_async.content'), duration=2000, position=InfoBarPosition.TOP_RIGHT, parent=self)

    def _start_env_probe(self) -> None:
        if self._closing or (self._env_worker and self._env_worker.isRunning()):
            return
        self._env_worker = EnvProbeWorker(
            explicit_game=self.settings.get('game_dir', ''),
            explicit_blender=self.settings.get('blender_path', ''),
            parent=self,
        )
        self._env_worker.finished_probe.connect(self._on_env_probed)
        self._env_worker.start()

    def _on_env_probed(self, info: dict[str, dict[str, Any]]) -> None:
        self._last_env_info = info
        self.log_page.env_info = dict(info)
        self.deps_page.update_all(info)
        self.workspace_page.update_env_summary(info)
        game_dir = str((info.get('game_dir') or {}).get('path') or '')
        # Default install dir to plugin/mod_library when empty
        if game_dir and not self.workspace_page.install_edit.text().strip():
            pref = self._preferred_install_dir(info)
            if pref:
                set_path_text(self.workspace_page.install_edit, pref)
                self.workspace_page.btn_open_install.setEnabled(True)
        scan = self.library_page.set_game_dir(game_dir)
        self.home_page.update_environment(info, scan)
        if not self._initial_update_checked:
            self._initial_update_checked = True
            self._schedule_startup(800, lambda: self._start_update_check(False, False))
        elif self._recheck_updates_after_probe:
            self._recheck_updates_after_probe = False
            self._start_update_check(False, True)
        # Startup prompt only when plugin/mods/ contains UNMANAGED folders or conflicts
        if not self._startup_mods_prompted and scan and (int(scan.get('unmanaged_in_mods_count') or 0) > 0 or int(scan.get('conflict_count') or 0) > 0):
            self._startup_mods_prompted = True
            cnt = int(scan.get('unmanaged_in_mods_count') or scan.get('in_mods_count') or 0)
            conflicts = int(scan.get('conflict_count') or 0)
            bar = InfoBar.warning(
                title=tr('app.startup_mods.unmanaged_title', count=cnt) if not conflicts else tr('app.startup_mods.conflict_title', count=conflicts),
                content=tr('app.bar.content'),
                duration=9000,
                position=InfoBarPosition.TOP_RIGHT,
                parent=self,
            )
            btn_go = PushButton(tr('app.btn_go.text'), bar)
            btn_go.clicked.connect(lambda: (self.switchTo(self.library_page), bar.close()))
            bar.addWidget(btn_go)

    def _navigate_to_key(self, key: str) -> None:
        pages = {
            'home': self.home_page,
            'workspace': self.workspace_page,
            'queue': self.queue_page,
            'library': self.library_page,
            'deps': self.deps_page,
            'log': self.log_page,
        }
        target = pages.get(key)
        if target is not None:
            self.switchTo(target)

    def _open_library_efmi_bar(self) -> None:
        self.switchTo(self.library_page)
        self.library_page._show_efmi_bar()

    def _on_home_dep_action(self, dep_key: str, action: str) -> None:
        self.switchTo(self.deps_page)
        self._start_dep_install(dep_key, action, '')

    def _start_update_check(self, force: bool = False, silent: bool = False) -> None:
        if self._closing or (self._update_worker and self._update_worker.isRunning()):
            return
        self.home_page.set_checking_updates(True)
        self._update_worker = UpdateCheckWorker(self._last_env_info, force=force, silent=silent, parent=self)
        self._update_worker.finished_check.connect(self._on_update_checked)
        self._update_worker.start()

    def _on_update_checked(self, report: dict[str, Any], is_manual: bool, silent: bool = False) -> None:
        self.home_page.set_checking_updates(False)
        self.home_page.update_version_report(report)
        if silent:
            return
        updates = list(report.get('updates') or [])
        ignored = dict(self.settings.get('ignored_updates') or {})
        visible_updates = [
            m for m in updates
            if is_manual or ignored.get(m['key']) != m.get('remote_version')
        ]
        if visible_updates:
            sig = '|'.join(f"{m['key']}={m['remote_version']}" for m in visible_updates)
            if is_manual or sig != self._prompted_update_sig:
                self._prompted_update_sig = sig
                dlg = UpdateNoticeDialog(visible_updates, self)
                dlg.install_module_requested.connect(self._on_home_dep_action)
                dlg.skip_versions_requested.connect(self._on_skip_updates)
                dlg.exec()
        elif is_manual:
            InfoBar.success(tr('app.update_checked.title'), tr('app.update_checked.content'), duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self)

    def _show_version_changelog_if_needed(self) -> None:
        seen_version = str(self.settings.get('changelog_seen_version') or '').strip()
        if seen_version == APP_VERSION:
            return
        try:
            notes = extract_upgrade_notes(load_changelog_text(ROOT), APP_VERSION, seen_version)
        except Exception:
            return
        if notes:
            ChangelogDialog(APP_VERSION, notes, self).exec()
        self.settings['changelog_seen_version'] = APP_VERSION
        save_settings(self.settings)

    def _on_skip_updates(self, skipped: dict[str, str]) -> None:
        ignored = dict(self.settings.get('ignored_updates') or {})
        ignored.update(skipped)
        self.settings['ignored_updates'] = ignored
        save_settings(self.settings)

    def _on_efmi_dir_changed(self, path: str) -> None:
        self.settings['efmi_mods_dir'] = path
        save_settings(self.settings)

    def _on_library_view_mode_changed(self, mode: str) -> None:
        self.settings['library_view_mode'] = mode
        save_settings(self.settings)

    def _on_convert_efmi_to_library(self, mod_dirs: list[str], library_dir: str) -> None:
        if not mod_dirs:
            return
        set_path_text(self.workspace_page.install_edit, library_dir)
        self.workspace_page.btn_open_install.setEnabled(True)
        self._persist_settings()
        self.switchTo(self.queue_page)
        self.queue_page._clear_all()
        for d in mod_dirs:
            self.queue_page.add_mod(d, '')
        InfoBar.info(tr('app.convert_efmi_to_library.title'), tr('app.convert_efmi_to_library.content', p0=(len(mod_dirs))), duration=4000, position=InfoBarPosition.TOP_RIGHT, parent=self)
        self.queue_page._on_run_clicked()

    def _on_dep_custom_path(self, key: str, path: str) -> None:
        if key == 'blender':
            self.settings['blender_path'] = path
        elif key == 'game_dir':
            self.settings['game_dir'] = path
            lib = Path(path) / 'plugin' / 'mod_library'
            if lib.parent.is_dir():
                set_path_text(self.workspace_page.install_edit, str(lib))
        save_settings(self.settings)
        self._start_env_probe()

    def _dep_action_for(self, key: str) -> str | None:
        return {
            'blender': 'install-blender',
            'eff_addon': 'install-addon',
            'shared_tools': 'install-shared-tools',
            'animestudio': 'install-animestudio',
            'eff_index': 'update-index',
            'eff_runtime': 'install-eff-runtime',
            'eff_switcher': 'install-switcher',
        }.get(key)

    def _start_install_all_missing(self) -> None:
        order = ['blender', 'eff_addon', 'shared_tools', 'animestudio']
        missing = [k for k in order if not self._last_env_info.get(k, {}).get('ok')]
        if not missing:
            InfoBar.success(tr('app.start_install_all_missing.title'), tr('app.start_install_all_missing.content'), duration=2600, position=InfoBarPosition.TOP_RIGHT, parent=self)
            return
        self._dep_queue = missing[1:]
        self._start_dep_install(missing[0], '', '')

    def _start_dep_install(self, dep_key: str, action_override: str = '', extra_arg: str = '') -> None:
        if self._dep_worker and self._dep_worker.isRunning():
            InfoBar.warning(tr('app.start_dep_install.title'), tr('app.start_dep_install.content'), duration=2400, position=InfoBarPosition.TOP_RIGHT, parent=self)
            return
        action = action_override or self._dep_action_for(dep_key)
        if not action:
            return
        if getattr(sys, 'frozen', False):
            cli_dir = Path(sys.executable).resolve().parent
            cli = cli_dir / 'efmi2eff-cli.exe'
            if not cli.is_file():
                cli = cli_dir / 'efmi-converter-cli.exe'
            cmd = [str(cli), '--deps-action', action, '--yes']
        else:
            cmd = [sys.executable, str(ROOT / 'studio' / 'cli' / 'deps.py'), '--action', action, '--yes']
        if extra_arg and action == 'import-index':
            cmd += ['--index-file', extra_arg]
        if self.settings.get('game_dir'):
            cmd += ['--game', self.settings['game_dir']]
        if self.settings.get('blender_path'):
            cmd += ['--blender', self.settings['blender_path']]

        self.deps_page.set_active_dep(dep_key)
        self.log_page.append_line(f'\n$ {" ".join(cmd)}\n')
        self._dep_worker = ProcessStreamWorker(cmd, ROOT, self)
        self._dep_worker.line_received.connect(self.log_page.append_line)
        self._dep_worker.progress_received.connect(self.deps_page.handle_progress)
        self._dep_worker.finished_process.connect(lambda code, sec, k=dep_key: self._on_dep_finished(k, code, sec))
        self._dep_worker.start()

    def _cancel_dep_install(self) -> None:
        self._dep_queue.clear()
        if self._dep_worker and self._dep_worker.isRunning():
            self._dep_worker.cancel()

    def _on_dep_finished(self, dep_key: str, code: int, elapsed: float) -> None:
        self.deps_page.set_active_dep(None)
        if code == 0:
            self._recheck_updates_after_probe = True
        self._start_env_probe()
        if code == 0:
            InfoBar.success(tr('app.dep_finished.title'), tr('app.dep_finished.content', p0=(dep_key), p1=(elapsed)), duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self)
            if self._dep_queue:
                nxt = self._dep_queue.pop(0)
                QTimer.singleShot(250, lambda: self._start_dep_install(nxt, '', ''))
        elif code == -1:
            InfoBar.warning(tr('app.dep_finished.title_a5ffdc'), tr('app.dep_finished.content_e1be01'), duration=2600, position=InfoBarPosition.TOP_RIGHT, parent=self)
        else:
            self._dep_queue.clear()
            InfoBar.error(tr('app.dep_finished.title_50b1db'), tr('app.dep_finished.content_0e465a', p0=(dep_key), p1=(code)), duration=5000, position=InfoBarPosition.TOP_RIGHT, parent=self)

    # ---- Mod Inspection ----
    def _rescan_current_mod(self) -> None:
        path = self.workspace_page.mod_edit.text().strip()
        if path and Path(path).is_dir():
            self._start_mod_inspect(path)

    def _start_mod_inspect(self, mod_dir: str) -> None:
        self._inspect_worker = ModInspectWorker(mod_dir, self)
        self._inspect_worker.finished_inspect.connect(self._on_mod_inspected)
        self._inspect_worker.start()

    def _on_mod_inspected(self, mod_dir: str, result: dict[str, Any]) -> None:
        if mod_dir != self.workspace_page.mod_edit.text().strip():
            return
        self.workspace_page.update_mod_inspect(result)
        if result.get('ok'):
            sw_cnt = len(result.get('switches') or [])
            self.workspace_page.update_profile_summary(sw_cnt, 0, False, 0)

    def _on_add_to_queue(self, mod_dir: str, char_id: str) -> None:
        self.queue_page.add_mod(mod_dir, char_id)
        InfoBar.success(tr('app.add_to_queue.title'), Path(mod_dir).name, duration=2000, position=InfoBarPosition.TOP_RIGHT, parent=self)

    # ---- Conversion Command Builder ----
    def _build_convert_cmd(self, mod_dir: str, char_id: str, custom_out: str = '', custom_eff: str = '', profile_path: Path | None = None) -> list[str]:
        if getattr(sys, 'frozen', False):
            cli_dir = Path(sys.executable).resolve().parent
            cli = cli_dir / 'efmi2eff-cli.exe'
            if not cli.is_file():
                cli = cli_dir / 'efmi-converter-cli.exe'
            cmd = [str(cli)]
        else:
            cmd = [sys.executable, str(ROOT / 'studio' / 'cli' / 'convert.py')]

        cmd += ['--mod', mod_dir, '--lods', self.workspace_page.get_lods_string(), '--yes', '--non-interactive']
        if char_id:
            cmd += ['--character', char_id]
        if custom_eff:
            cmd += ['--eff', custom_eff]
        if custom_out:
            cmd += ['--out', custom_out]
        install_dir = self.workspace_page.install_edit.text().strip()
        if install_dir:
            cmd += ['--install', install_dir]
        if self.settings.get('blender_path'):
            cmd += ['--blender', self.settings['blender_path']]
        if self.settings.get('game_dir'):
            cmd += ['--game', self.settings['game_dir']]
        if not self.workspace_page.sw_switches.isChecked():
            cmd.append('--no-switches')
        if not self.workspace_page.sw_colors.isChecked():
            cmd.append('--no-colors')
        if not self.workspace_page.sw_ttl.isChecked():
            cmd.append('--no-ttl')
        if self.workspace_page.sw_physics.isChecked():
            cmd += ['--physics', 'inherit']
        if self.workspace_page.sw_audit.isChecked():
            cmd.append('--audit')
        max_tex = (0, 4096, -1, 2048, 1024)[self.workspace_page.tex_cap_combo.currentIndex()]
        if max_tex != 0:
            cmd += ['--max-texture-size', str(max_tex)]
        if not self.deps_page.sw_auto_dl.isChecked():
            cmd.append('--no-download')
        if profile_path:
            cmd += ['--profile', str(profile_path)]
        return cmd

    def _persist_settings(self) -> None:
        self.settings.update({
            'mod_dir': self.workspace_page.mod_edit.text().strip(),
            'character': self.workspace_page.selected_char_id,
            'install_dir': self.workspace_page.install_edit.text().strip(),
            'out_dir': self.workspace_page.out_edit.text().strip(),
            'lods': self.workspace_page.get_lods_string(),
            'switches': self.workspace_page.sw_switches.isChecked(),
            'colors': self.workspace_page.sw_colors.isChecked(),
            'ttl': self.workspace_page.sw_ttl.isChecked(),
            'physics': self.workspace_page.sw_physics.isChecked(),
            'audit': self.workspace_page.sw_audit.isChecked(),
            'max_texture_size': (0, 4096, -1, 2048, 1024)[self.workspace_page.tex_cap_combo.currentIndex()],
            'allow_download': self.deps_page.sw_auto_dl.isChecked(),
        })
        save_settings(self.settings)

    # ---- Single Conversion ----
    def _start_single_convert(self) -> None:
        if self._convert_worker and self._convert_worker.isRunning():
            return
        mod_dir = self.workspace_page.mod_edit.text().strip()
        if not mod_dir or not Path(mod_dir).is_dir():
            InfoBar.error(tr('app.start_single_convert.title'), tr('app.start_single_convert.content'), duration=3000, position=InfoBarPosition.TOP_RIGHT, parent=self)
            return
        self._persist_settings()
        cmd = self._build_convert_cmd(
            mod_dir=mod_dir,
            char_id=self.workspace_page.selected_char_id,
            custom_out=self.workspace_page.out_edit.text().strip(),
            custom_eff=self.workspace_page.eff_edit.text().strip(),
            profile_path=None,
        )
        self._batch_jobs = []
        self._batch_index = -1
        self._single_warnings: list[str] = []
        self.workspace_page.set_running(True)
        header = '$ ' + ' '.join(cmd) + '\n'
        self.workspace_page.append_mini_log(header)
        self.log_page.append_line('\n' + '=' * 72 + '\n' + header)

        self._convert_worker = ProcessStreamWorker(cmd, ROOT, self)
        self._convert_worker.line_received.connect(self._on_single_log)
        self._convert_worker.progress_received.connect(self.workspace_page.handle_progress_event)
        self._convert_worker.paths_detected.connect(self._on_paths_detected)
        self._convert_worker.finished_process.connect(self._on_single_finished)
        self._convert_worker.start()

    def _cancel_convert(self) -> None:
        if self._convert_worker and self._convert_worker.isRunning():
            self._convert_worker.cancel()

    def _on_single_log(self, line: str) -> None:
        self.workspace_page.append_mini_log(line)
        self.log_page.append_line(line)
        st = line.strip()
        if st and _log_line_level(st) == 'warning':
            if st not in self._single_warnings:
                self._single_warnings.append(st)

    def _on_paths_detected(self, paths: dict[str, str]) -> None:
        self.workspace_page.last_paths = dict(paths)
        self.log_page.last_paths = dict(paths)

    def _on_single_finished(self, code: int, elapsed: float) -> None:
        warns = list(getattr(self, '_single_warnings', []) or [])
        self.workspace_page.mark_finished(code, elapsed, warns)
        self.log_page.append_line(tr('app.log.single_finished_line', code=code, elapsed=elapsed, warnings=len(warns)))
        if code == 0:
            self.library_page.refresh_library()
            target = self.workspace_page.last_paths.get('installed') or self.workspace_page.last_paths.get('out') or ''
            if warns:
                InfoBar.warning(
                    tr('app.single_finished.title', p0=(len(warns))),
                    warns[0],
                    duration=8000,
                    position=InfoBarPosition.TOP_RIGHT,
                    parent=self,
                )
            else:
                InfoBar.success(tr('app.single_finished.title_e43ef3'), tr('app.single_finished.content', p0=(elapsed), p1=(target)), duration=5000, position=InfoBarPosition.TOP_RIGHT, parent=self)
        elif code == -1:
            InfoBar.warning(tr('app.single_finished.title_75dddf'), tr('app.single_finished.content_e985c2'), duration=2800, position=InfoBarPosition.TOP_RIGHT, parent=self)
        else:
            InfoBar.error(tr('app.single_finished.title_0821d8'), tr('app.single_finished.content_ce29e5', p0=(code)), duration=6000, position=InfoBarPosition.TOP_RIGHT, parent=self)

    # ---- Batch Conversion ----
    def _start_batch_convert(self, jobs: list[dict[str, Any]]) -> None:
        if self._convert_worker and self._convert_worker.isRunning():
            InfoBar.warning(tr('app.start_batch_convert.title'), tr('app.start_batch_convert.content'), duration=2600, position=InfoBarPosition.TOP_RIGHT, parent=self)
            return
        self._persist_settings()
        self._batch_jobs = list(jobs)
        self._batch_index = -1
        self._batch_ok = 0
        self._batch_fail = 0
        self.queue_page.set_running(True)
        self.queue_page.set_batch_progress(0, len(jobs), 0, 0)
        self._run_next_batch_job()

    def _run_next_batch_job(self) -> None:
        self._batch_index += 1
        if self._batch_index >= len(self._batch_jobs):
            self.queue_page.set_running(False)
            self.library_page.refresh_library()
            InfoBar.success(
                tr('app.run_next_batch_job.title'),
                tr('app.run_next_batch_job.content', p0=(len(self._batch_jobs)), p1=(self._batch_ok), p2=(self._batch_fail)),
                duration=5500,
                position=InfoBarPosition.TOP_RIGHT,
                parent=self,
            )
            return
        job = self._batch_jobs[self._batch_index]
        row = job['row']
        self.queue_page.set_row_status(row, tr('app.batch.status.converting', percent=0))
        cmd = self._build_convert_cmd(mod_dir=job['mod_dir'], char_id=job['char_id'])
        self.log_page.append_line(f'\n===== [BATCH {self._batch_index + 1}/{len(self._batch_jobs)}] {Path(job["mod_dir"]).name} =====\n$ {" ".join(cmd)}\n')

        self._convert_worker = ProcessStreamWorker(cmd, ROOT, self)
        self._convert_worker.line_received.connect(self.log_page.append_line)
        self._convert_worker.progress_received.connect(lambda p, r=row: self._on_batch_progress(r, p))
        self._convert_worker.finished_process.connect(lambda code, sec, r=row: self._on_batch_item_done(r, code, sec))
        self._convert_worker.start()

    def _on_batch_progress(self, row: int, payload: dict[str, Any]) -> None:
        stage = payload.get('stage', '')
        pct = int(payload.get('percent', -1))
        name = payload.get('name', '')
        if stage == 'download':
            self.queue_page.set_row_status(row, tr('app.batch.status.downloading_percent', percent=pct) if pct >= 0 else tr('app.batch.status.downloading'))
        elif pct >= 0:
            self.queue_page.set_row_status(row, f'{name[:8]} {pct}%')

    def _on_batch_item_done(self, row: int, code: int, elapsed: float) -> None:
        if code == -1:
            self.queue_page.set_row_status(row, tr('app.batch.status.cancelled'))
            self.queue_page.set_running(False)
            self._batch_jobs = []
            return
        if code == 0:
            self._batch_ok += 1
            self.queue_page.set_row_status(row, tr('app.batch.status.finished', elapsed=elapsed))
        else:
            self._batch_fail += 1
            self.queue_page.set_row_status(row, tr('app.batch.status.failed', code=code))
        self.queue_page.set_batch_progress(self._batch_index + 1, len(self._batch_jobs), self._batch_ok, self._batch_fail)
        self._run_next_batch_job()

    def _cancel_batch(self) -> None:
        if self._convert_worker and self._convert_worker.isRunning():
            self._convert_worker.cancel()

    # ---- Drag & Drop + Close ----
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self._handle_dropped_paths(paths)

    def _missing_convert_deps(self) -> list[str]:
        """Return list of human-readable missing dependencies required to convert & install."""
        env = self._last_env_info or {}
        if not env:
            env = DependencyResolver(ROOT, interactive=False, allow_download=False).probe_all(
                explicit_game=self.settings.get('game_dir') or None,
                explicit_blender=self.settings.get('blender_path') or None,
            )
            self._last_env_info = env
        missing: list[str] = []
        checks = (
            ('game_dir', tr('deps.name.game_dir')),
            ('blender', 'Blender 5.2'),
            ('eff_addon', tr('deps.name.eff_addon')),
            ('shared_tools', tr('deps.name.shared_tools')),
        )
        for key, label in checks:
            if not (env.get(key) or {}).get('ok'):
                missing.append(label)
        return missing

    def _handle_dropped_paths(self, paths: list[Path]) -> None:
        import studio.core.mod_library.manager as mlm

        eff_items: list[Path] = []
        efmi_dirs: list[Path] = []
        unknown: list[str] = []
        staging = ROOT / 'work' / 'dropped-efmi'

        for p in paths:
            try:
                kind, resolved = mlm.classify_and_prepare_drop(p, staging)
            except Exception as exc:
                unknown.append(f'{p.name} ({exc})')
                continue
            if kind == 'eff':
                eff_items.extend(resolved)
            elif kind == 'efmi':
                efmi_dirs.extend(resolved)
            else:
                unknown.append(p.name)

        if eff_items:
            self.switchTo(self.library_page)
            self.library_page.import_paths(eff_items)

        if efmi_dirs:
            missing = self._missing_convert_deps()
            # Preload dropped EFMI mod(s) so user never has to re-drop even if deps are missing
            if len(efmi_dirs) == 1:
                self.workspace_page.set_mod_dir(str(efmi_dirs[0]))
            else:
                for d in efmi_dirs:
                    self.queue_page.add_mod(str(d), '')

            if missing:
                self.switchTo(self.deps_page)
                InfoBar.warning(
                    tr('app.handle_dropped_paths.title_7cdf8e'),
                    tr('app.dropped_deps_missing.content', missing='、'.join(missing)),
                    duration=7500,
                    position=InfoBarPosition.TOP_RIGHT,
                    parent=self,
                )
            else:
                # Environment is ready: default install target to mod_library and start immediately!
                pref_lib = self._preferred_install_dir(self._last_env_info)
                if pref_lib:
                    set_path_text(self.workspace_page.install_edit, pref_lib)
                    self.workspace_page.btn_open_install.setEnabled(True)
                if self._convert_worker and self._convert_worker.isRunning():
                    self.switchTo(self.queue_page)
                    for d in efmi_dirs:
                        self.queue_page.add_mod(str(d), '')
                    InfoBar.info(tr('app.handle_dropped_paths.title_3aa17a'), tr('app.handle_dropped_paths.content', p0=(len(efmi_dirs))), duration=3500, position=InfoBarPosition.TOP_RIGHT, parent=self)
                elif len(efmi_dirs) == 1:
                    self.switchTo(self.workspace_page)
                    self.workspace_page.selected_char_id = ''
                    InfoBar.success(tr('app.handle_dropped_paths.title_6fa44b'), efmi_dirs[0].name, duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self)
                    QTimer.singleShot(120, self._start_single_convert)
                else:
                    self.switchTo(self.queue_page)
                    self.queue_page._clear_all()
                    for d in efmi_dirs:
                        self.queue_page.add_mod(str(d), '')
                    InfoBar.success(tr('app.handle_dropped_paths.title_fb6667'), tr('app.handle_dropped_paths.content_8fdb56', p0=(len(efmi_dirs))), duration=3600, position=InfoBarPosition.TOP_RIGHT, parent=self)
                    QTimer.singleShot(120, self.queue_page._on_run_clicked)

        if unknown and not eff_items and not efmi_dirs:
            InfoBar.warning(tr('app.handle_dropped_paths.title'), tr('app.dropped_unknown.content', items='、'.join(unknown[:2])), duration=4500, position=InfoBarPosition.TOP_RIGHT, parent=self)

    def closeEvent(self, event) -> None:
        self._closing = True
        for timer in self._startup_timers:
            timer.stop()
        if hasattr(self, '_update_timer') and self._update_timer is not None:
            self._update_timer.stop()
        self._persist_settings()
        if self._convert_worker and self._convert_worker.isRunning():
            self._convert_worker.cancel()
        if self._dep_worker and self._dep_worker.isRunning():
            self._dep_worker.cancel()
        for worker in (self._env_worker, self._update_worker, self._inspect_worker):
            if worker and worker.isRunning():
                worker.wait(5000)
        super().closeEvent(event)
