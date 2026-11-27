"""Dependency and download center page."""
from studio.gui.common import *  # noqa: F401,F403
from studio.gui.progress import format_index_progress_text
from studio.gui.widgets.cards import StatusBadge, StudioCard
from studio.i18n import tr

class DependencyCard(StudioCard):
    action_requested = Signal(str, str)  # (dep_key, action_name)
    browse_requested = Signal(str)
    cancel_requested = Signal()

    def __init__(
        self,
        key: str,
        title: str,
        actions: list[tuple[str, str, bool]],  # [(action_name, label, is_primary), ...]
        can_browse: bool,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.dep_key = key
        self._path = ''
        self.action_buttons: list[PushButton] = []
        self._action_btn_map: dict[str, PushButton] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.title_lbl = StrongBodyLabel(title, self)
        top.addWidget(self.title_lbl)
        self.badge = StatusBadge(tr('deps.status.checking'), 'neutral', self)
        top.addWidget(self.badge)
        top.addStretch(1)

        if can_browse:
            self.btn_browse = PushButton(FIF.FOLDER, tr('deps.btn_browse.text'), self)
            self.btn_browse.setFixedHeight(30)
            self.btn_browse.clicked.connect(lambda: self.browse_requested.emit(self.dep_key))
            top.addWidget(self.btn_browse)

        self.btn_open = ToolButton(FIF.LINK, self)
        self.btn_open.setFixedSize(30, 30)
        self.btn_open.setToolTip(tr('deps.btn_open.tooltip'))
        self.btn_open.setEnabled(False)
        self.btn_open.clicked.connect(self._open_dir)
        top.addWidget(self.btn_open)

        for action_name, act_label, is_primary in actions:
            if is_primary:
                btn = PrimaryPushButton(FIF.UPDATE, act_label, self)
            else:
                icon = FIF.DELETE if 'uninstall' in action_name else (FIF.FOLDER if action_name == 'import-index' else FIF.DOWNLOAD)
                btn = PushButton(icon, act_label, self)
            btn.setFixedHeight(30)
            btn.clicked.connect(lambda _=False, a=action_name: self.action_requested.emit(self.dep_key, a))
            top.addWidget(btn)
            self.action_buttons.append(btn)
            self._action_btn_map[action_name] = btn
        lay.addLayout(top)

        self.path_lbl = CaptionLabel(tr('deps.path_lbl.text'), self)
        self.path_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        self.path_lbl.setWordWrap(True)
        lay.addWidget(self.path_lbl)

        self.prog_wrap = QWidget(self)
        p_lay = QVBoxLayout(self.prog_wrap)
        p_lay.setContentsMargins(0, 4, 0, 0)
        p_lay.setSpacing(5)
        p_hdr = QHBoxLayout()
        p_hdr.setSpacing(8)
        self.prog_lbl = CaptionLabel('', self.prog_wrap)
        self.prog_lbl.setTextColor(QColor('#1E293B'), QColor('#E2E8F0'))
        p_hdr.addWidget(self.prog_lbl, 1)
        self.btn_stop = PushButton(FIF.CLOSE, tr('deps.btn_stop.text'), self.prog_wrap)
        self.btn_stop.setFixedHeight(24)
        self.btn_stop.clicked.connect(self.cancel_requested.emit)
        p_hdr.addWidget(self.btn_stop)
        p_lay.addLayout(p_hdr)
        self.prog_bar = ProgressBar(self.prog_wrap, useAni=False)
        self.prog_bar.setFixedHeight(6)
        self.prog_bar.setRange(0, 100)
        p_lay.addWidget(self.prog_bar)
        self.prog_wrap.hide()
        lay.addWidget(self.prog_wrap)

    def update_status(self, data: dict[str, Any]) -> None:
        ok = bool(data.get('ok'))
        needs_update = bool(data.get('needs_update'))
        installed = bool(data.get('installed', ok))
        self._path = data.get('path', '')
        if ok:
            self.badge.set_tone('success', tr('deps.status.ready'))
        elif needs_update:
            self.badge.set_tone('info', tr('deps.status.update_available'))
        else:
            self.badge.set_tone('warning', tr('deps.status.not_installed') if self.dep_key in ('eff_switcher', 'eff_runtime') else tr('deps.status.not_ready'))
        hint = data.get('hint', '')
        txt = f'{self._path}  ({hint})' if self._path and hint and hint not in self._path else (self._path or hint)
        self.path_lbl.setText(txt or '-')
        self.btn_open.setEnabled(bool(self._path and Path(self._path).exists()))
        for uninst_key in ('uninstall-switcher', 'uninstall-eff-runtime'):
            uninst_btn = self._action_btn_map.get(uninst_key)
            if uninst_btn is not None:
                uninst_btn.setVisible(installed)
        inst_sw = self._action_btn_map.get('install-switcher')
        if inst_sw is not None:
            inst_sw.setText(tr('deps.action.update_plugin') if needs_update else (tr('deps.action.reinstall') if ok else tr('deps.action.install')))
            inst_sw.setEnabled(bool(data.get('installable', False)))
        inst_rt = self._action_btn_map.get('install-eff-runtime')
        if inst_rt is not None:
            inst_rt.setText(tr('deps.action.check_update') if installed else tr('deps.action.install'))
            inst_rt.setEnabled(bool(data.get('installable', False)))

    def set_progress(self, visible: bool, text: str = '', pct: int = 0) -> None:
        self.prog_wrap.setVisible(visible)
        if visible:
            self.prog_lbl.setText(text)
            if pct < 0:
                self.prog_bar.setRange(0, 0)
            else:
                self.prog_bar.setRange(0, 100)
                self.prog_bar.setValue(max(0, min(100, pct)))

    def _open_dir(self) -> None:
        p = Path(self._path)
        target = p if p.is_dir() else p.parent
        if target.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.resolve())))

    def refresh_theme(self) -> None:
        super().refresh_theme()
        if hasattr(self, 'badge'):
            self.badge._apply_style()


class DepsPage(QScrollArea):
    reprobe_requested = Signal()
    install_dep_requested = Signal(str, str, str)  # (dep_key, action_name, extra_arg)
    install_all_missing_requested = Signal()
    cancel_dep_requested = Signal()
    custom_path_changed = Signal(str, str)
    theme_changed = Signal(str)
    language_changed = Signal(str)

    def __init__(self, settings: dict[str, Any], parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName('DepsPage')
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.cards: dict[str, DependencyCard] = {}
        self._active_dep: str | None = None

        container = QWidget(self)
        container.setObjectName('DepsContainer')
        self.setWidget(container)
        self.setStyleSheet('QScrollArea { background: transparent; border: none; } QWidget#DepsContainer { background: transparent; }')

        lay = QVBoxLayout(container)
        lay.setContentsMargins(24, 16, 24, 22)
        lay.setSpacing(12)

        hdr = QHBoxLayout()
        hdr.addWidget(TitleLabel(tr('deps.init.text'), self))
        hdr.addStretch(1)

        btn_recheck = PushButton(FIF.SYNC, tr('deps.btn_recheck.text'), self)
        btn_recheck.clicked.connect(self.reprobe_requested.emit)
        hdr.addWidget(btn_recheck)

        self.btn_install_all = PrimaryPushButton(FIF.UPDATE, tr('deps.btn_install_all.text'), self)
        self.btn_install_all.clicked.connect(self._on_install_all_or_cancel)
        hdr.addWidget(self.btn_install_all)
        lay.addLayout(hdr)

        specs = [
            ('blender', 'Blender 5.2.5 Portable', [('install-blender', tr('deps.action.download_install'), True)], True),
            ('eff_addon', tr('deps.name.eff_addon'), [('update-addon', tr('deps.action.install_update'), True)], False),
            ('shared_tools', 'EFF Shared Native Tools', [('install-shared-tools', tr('deps.action.auto_prepare'), True)], False),
            ('animestudio', 'AnimeStudio', [('update-animestudio', tr('deps.action.install_update'), True)], False),
            (
                'eff_index',
                tr('deps.name.eff_index'),
                [
                    ('import-index', tr('deps.action.import_local'), False),
                    ('download-index', tr('deps.action.download_prebuilt'), False),
                    ('update-index', tr('deps.action.local_incremental_update'), True),
                ],
                False,
            ),
            ('game_dir', tr('deps.name.game_dir'), [], True),
            (
                'eff_runtime',
                tr('deps.name.eff_runtime'),
                [
                    ('uninstall-eff-runtime', tr('deps.action.uninstall'), False),
                    ('install-eff-runtime', tr('deps.action.install'), True),
                ],
                False,
            ),
            (
                'eff_switcher',
                f'EFF Mod Switcher v{SWITCHER_VERSION}',
                [
                    ('uninstall-switcher', tr('deps.action.uninstall'), False),
                    ('install-switcher', tr('deps.action.install'), True),
                ],
                False,
            ),
        ]
        for key, title, actions, can_browse in specs:
            card = DependencyCard(key, title, actions, can_browse, container)
            card.action_requested.connect(self._on_card_action)
            card.browse_requested.connect(self._browse_dep)
            card.cancel_requested.connect(self.cancel_dep_requested.emit)
            lay.addWidget(card)
            self.cards[key] = card

        self.pref_card = StudioCard(container)
        p_lay = QVBoxLayout(self.pref_card)
        p_lay.setContentsMargins(16, 12, 16, 12)
        p_lay.setSpacing(10)
        p_lay.addWidget(StrongBodyLabel(tr('deps.init.text_b94c34'), self.pref_card))

        t_row = QHBoxLayout()
        t_row.addWidget(BodyLabel(tr('deps.init.text_31472e'), self.pref_card))
        t_row.addStretch(1)
        self.theme_combo = ComboBox(self.pref_card)
        self.theme_combo.addItems([tr('deps.theme_combo.item'), tr('deps.theme_combo.item_a17555'), tr('deps.theme_combo.item_f4bbd9')])
        t_map = {'dark': 0, 'light': 1, 'auto': 2}
        self.theme_combo.setCurrentIndex(t_map.get(settings.get('theme', 'dark'), 0))
        self.theme_combo.currentIndexChanged.connect(lambda i: self.theme_changed.emit(('dark', 'light', 'auto')[i]))
        t_row.addWidget(self.theme_combo)
        p_lay.addLayout(t_row)

        lang_row = QHBoxLayout()
        lang_row.addWidget(BodyLabel(tr('prefs.language'), self.pref_card))
        lang_row.addStretch(1)
        self.language_combo = ComboBox(self.pref_card)
        self.language_combo.addItems([
            tr('prefs.language.system'),
            tr('prefs.language.zh'),
            tr('prefs.language.en'),
        ])
        lang_map = {'system': 0, 'zh-CN': 1, 'en-US': 2}
        self.language_combo.setCurrentIndex(lang_map.get(settings.get('language', 'system'), 0))
        self.language_combo.currentIndexChanged.connect(
            lambda i: self.language_changed.emit(('system', 'zh-CN', 'en-US')[i])
        )
        lang_row.addWidget(self.language_combo)
        p_lay.addLayout(lang_row)

        dl_row = QHBoxLayout()
        dl_row.addWidget(BodyLabel(tr('deps.init.text_5e5dbf'), self.pref_card))
        dl_row.addStretch(1)
        self.sw_auto_dl = SwitchButton(self.pref_card)
        self.sw_auto_dl.setOnText(tr('deps.download_allowed'))
        self.sw_auto_dl.setOffText(tr('deps.download_blocked'))
        self.sw_auto_dl.setChecked(settings.get('allow_download', True))
        dl_row.addWidget(self.sw_auto_dl)
        p_lay.addLayout(dl_row)
        lay.addWidget(self.pref_card)
        lay.addStretch(1)

    def _on_card_action(self, dep_key: str, action_name: str) -> None:
        if action_name == 'import-index':
            picked, _ = QFileDialog.getOpenFileName(
                self,
                tr('deps.qfile_dialog.title'),
                str(ROOT / 'dependencies' / '_downloads'),
                'Endfield Index (*.effindex.gz *.gz);;All Files (*.*)',
            )
            if not picked:
                return
            self.install_dep_requested.emit(dep_key, action_name, picked)
            return
        self.install_dep_requested.emit(dep_key, action_name, '')

    def update_all(self, info: dict[str, dict[str, Any]]) -> None:
        for k, card in self.cards.items():
            if k in info:
                card.update_status(info[k])

    def set_active_dep(self, dep_key: str | None) -> None:
        self._active_dep = dep_key
        busy = dep_key is not None
        for k, card in self.cards.items():
            for btn in card.action_buttons:
                btn.setEnabled(not busy)
            if k != dep_key:
                card.set_progress(False)
        if busy:
            self.btn_install_all.setText(tr('deps.btn_install_all.text_cc6362'))
            self.btn_install_all.setIcon(FIF.CLOSE)
            if dep_key in self.cards:
                self.cards[dep_key].set_progress(True, tr('deps.progress.starting'), -1)
        else:
            self.btn_install_all.setText(tr('deps.btn_install_all.text'))
            self.btn_install_all.setIcon(FIF.UPDATE)

    def handle_progress(self, payload: dict[str, Any]) -> None:
        if not self._active_dep or self._active_dep not in self.cards:
            return
        card = self.cards[self._active_dep]
        stage = payload.get('stage', '')
        name = payload.get('name', '')
        pct = int(payload.get('percent', -1))
        if stage == 'download':
            d_mb = payload.get('done_mb', 0.0)
            t_mb = payload.get('total_mb', 0.0)
            spd = payload.get('speed_mbps', 0.0)
            txt = (
                tr('deps.progress.download_total', name=name, done_mb=d_mb, total_mb=t_mb, percent=pct, speed_mbps=spd)
                if t_mb else
                tr('deps.progress.download_unknown_total', name=name, done_mb=d_mb, speed_mbps=spd)
            )
            card.set_progress(True, txt, pct)
        elif stage == 'extract':
            card.set_progress(True, tr('deps.progress.extract', name=name, percent=pct, done_files=payload.get('done_files', 0), total_files=payload.get('total_files', 0)), pct)
        elif stage == 'index':
            card.set_progress(True, format_index_progress_text(payload), pct)
        elif stage in ('shared_tools', 'download_done', 'switcher', 'eff_runtime', 'addon', 'animestudio'):
            card.set_progress(True, tr('deps.progress.working', name=name), pct)

    def _on_install_all_or_cancel(self) -> None:
        if self._active_dep is not None:
            self.cancel_dep_requested.emit()
        else:
            self.install_all_missing_requested.emit()

    def _browse_dep(self, key: str) -> None:
        if key == 'blender':
            picked, _ = QFileDialog.getOpenFileName(self, tr('deps.qfile_dialog.title_6999c1'), 'C:/Program Files', 'Blender (blender.exe)')
        else:
            picked = QFileDialog.getExistingDirectory(self, tr('deps.qfile_dialog.title_3d4e2f'), str(ROOT))
        if picked:
            self.custom_path_changed.emit(key, picked)

    def refresh_theme(self) -> None:
        for card in self.cards.values():
            card.refresh_theme()
        self.pref_card.refresh_theme()
