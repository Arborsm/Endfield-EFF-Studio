"""Single-mod conversion workspace page."""
from studio.i18n import tr
from studio.gui.common import *  # noqa: F401,F403
from studio.gui.constants import PIPELINE_STAGES
from studio.gui.log_format import _MiniLogHighlighter
from studio.gui.media import load_avatar
from studio.gui.progress import format_index_progress_text
from studio.gui.settings import load_settings
from studio.gui.ui_helpers import disable_smooth_scroll, set_path_text
from studio.gui.widgets.buttons import GoldCTAButton
from studio.gui.widgets.cards import StatusBadge, StudioCard
from studio.gui.widgets.character_picker import CharacterPickerDialog
from studio.gui.widgets.drop_zone import DropZoneCard

class WorkspacePage(QWidget):
    mod_selected = Signal(str)
    add_to_queue_requested = Signal(str, str)
    open_profile_requested = Signal()
    open_log_requested = Signal()
    open_deps_requested = Signal()
    detect_install_requested = Signal()
    convert_requested = Signal()
    cancel_requested = Signal()

    def __init__(self, characters: list[dict[str, Any]], settings: dict[str, Any], parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName('WorkspacePage')
        self.characters = characters
        self.char_by_id = {c['id']: (idx, c) for idx, c in enumerate(characters)}
        self.selected_char_id = settings.get('character') or (characters[0]['id'] if characters else '')
        if self.selected_char_id not in self.char_by_id and characters:
            self.selected_char_id = characters[0]['id']

        self.cards: list[StudioCard] = []
        self.stage_pills: dict[str, StatusBadge] = {}
        self.last_paths: dict[str, str] = {}
        self._running = False
        self._run_started = 0.0
        self._adv_open = False

        self._clock = QTimer(self)
        self._clock.setInterval(500)
        self._clock.timeout.connect(self._tick_elapsed)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 12, 22, 14)
        outer.setSpacing(10)

        # ---- Top Header ----
        hdr = QHBoxLayout()
        hdr.setSpacing(12)
        t_box = QVBoxLayout()
        t_box.setSpacing(2)
        t_box.addWidget(TitleLabel(tr('workspace.init.text'), self))
        hdr.addLayout(t_box, 1)

        self.env_pill = StatusBadge(tr('workspace.env.checking'), 'neutral', self)
        self.env_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.env_pill.mousePressEvent = lambda _e: self.open_deps_requested.emit()
        hdr.addWidget(self.env_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(hdr)

        # ---- Card 1: Source Mod + Target Character ----
        self.dropzone = DropZoneCard(self)
        self.dropzone.folder_dropped.connect(self.set_mod_dir)
        self.cards.append(self.dropzone)
        dz_lay = QVBoxLayout(self.dropzone)
        dz_lay.setContentsMargins(16, 12, 16, 12)
        dz_lay.setSpacing(9)

        dz_row = QHBoxLayout()
        dz_row.setSpacing(8)
        self.mod_edit = LineEdit(self)
        self.mod_edit.setPlaceholderText(tr('workspace.mod_edit.placeholder'))
        self.mod_edit.setClearButtonEnabled(True)
        if settings.get('mod_dir'):
            set_path_text(self.mod_edit, settings['mod_dir'])
        self.mod_edit.editingFinished.connect(lambda: self._emit_mod(self.mod_edit.text().strip()))
        dz_row.addWidget(self.mod_edit, 1)

        self.quick_combo = ComboBox(self)
        self.quick_combo.setMinimumWidth(180)
        self._populate_quick_mods()
        self.quick_combo.currentIndexChanged.connect(self._on_quick_picked)
        if self.quick_combo.count() > 0:
            dz_row.addWidget(self.quick_combo)
        else:
            self.quick_combo.hide()

        btn_browse = ToolButton(FIF.FOLDER, self)
        btn_browse.setToolTip(tr('workspace.btn_browse.tooltip'))
        btn_browse.clicked.connect(self._browse_mod)
        dz_row.addWidget(btn_browse)

        btn_enqueue = ToolButton(FIF.ADD, self)
        btn_enqueue.setToolTip(tr('workspace.btn_enqueue.tooltip'))
        btn_enqueue.clicked.connect(self._emit_enqueue)
        dz_row.addWidget(btn_enqueue)
        dz_lay.addLayout(dz_row)

        self.sep1 = QFrame(self.dropzone)
        self.sep1.setFixedHeight(1)
        dz_lay.addWidget(self.sep1)

        # Integrated Character + Mod Info Strip
        char_row = QHBoxLayout()
        char_row.setSpacing(10)
        self.sel_avatar = QLabel(self.dropzone)
        self.sel_avatar.setFixedSize(40, 40)
        char_row.addWidget(self.sel_avatar)

        c_info = QVBoxLayout()
        c_info.setSpacing(3)
        c_top = QHBoxLayout()
        c_top.setSpacing(6)
        self.sel_name_lbl = SubtitleLabel('-', self.dropzone)
        c_top.addWidget(self.sel_name_lbl)
        self.sel_src_badge = StatusBadge('-', 'neutral', self.dropzone)
        c_top.addWidget(self.sel_src_badge)
        self.pill_format = StatusBadge('', 'neutral', self.dropzone)
        self.pill_comps = StatusBadge('', 'neutral', self.dropzone)
        self.pill_ttl = StatusBadge('', 'info', self.dropzone)
        self.pill_switches = StatusBadge('', 'success', self.dropzone)
        self.pill_detect = StatusBadge('', 'success', self.dropzone)
        for p in (self.pill_format, self.pill_comps, self.pill_ttl, self.pill_switches, self.pill_detect):
            p.hide()
            c_top.addWidget(p)
        c_top.addStretch(1)
        c_info.addLayout(c_top)

        self.sel_code_lbl = CaptionLabel('-', self.dropzone)
        self.sel_code_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        c_info.addWidget(self.sel_code_lbl)
        char_row.addLayout(c_info, 1)

        self.btn_pick_char = PushButton(FIF.PEOPLE, tr('workspace.btn_pick_char.text'), self.dropzone)
        self.btn_pick_char.setToolTip(tr('workspace.btn_pick_char.tooltip', p0=(len(characters))))
        self.btn_pick_char.setFixedHeight(32)
        self.btn_pick_char.clicked.connect(self._open_char_picker)
        char_row.addWidget(self.btn_pick_char)
        dz_lay.addLayout(char_row)
        outer.addWidget(self.dropzone)

        # ---- Card 2: Compact Essential Options + Collapsible Advanced Options ----
        opt_card = StudioCard(self)
        opt_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.cards.append(opt_card)
        opt_lay = QVBoxLayout(opt_card)
        opt_lay.setContentsMargins(16, 12, 16, 12)
        opt_lay.setSpacing(10)

        # Essential row: Install dir + Texture cap
        ess_row = QHBoxLayout()
        ess_row.setSpacing(10)
        ess_row.addWidget(BodyLabel(tr('workspace.init.text_cb25aa'), opt_card))
        self.install_edit = LineEdit(opt_card)
        self.install_edit.setPlaceholderText(tr('workspace.install_edit.placeholder'))
        self.install_edit.setClearButtonEnabled(True)
        if settings.get('install_dir'):
            set_path_text(self.install_edit, settings['install_dir'])
        ess_row.addWidget(self.install_edit, 1)
        btn_detect_inst = ToolButton(FIF.SEARCH, opt_card)
        btn_detect_inst.setToolTip(tr('workspace.btn_detect_inst.tooltip'))
        btn_detect_inst.clicked.connect(self.detect_install_requested.emit)
        ess_row.addWidget(btn_detect_inst)
        btn_inst_dir = ToolButton(FIF.FOLDER, opt_card)
        btn_inst_dir.setToolTip(tr('workspace.btn_inst_dir.tooltip'))
        btn_inst_dir.clicked.connect(lambda: self._browse_line(self.install_edit, tr('workspace.dialog.install_dir')))
        ess_row.addWidget(btn_inst_dir)

        ess_row.addSpacing(8)
        ess_row.addWidget(BodyLabel(tr('workspace.init.text_0e11b3'), opt_card))
        self.tex_cap_combo = ComboBox(opt_card)
        self.tex_cap_combo.addItems([
            tr('workspace.tex_cap_combo.item'),
            tr('workspace.tex_cap_combo.item_f1b55b'),
            tr('workspace.tex_cap_combo.item_01d28c'),
            tr('workspace.tex_cap_combo.item_c6e3ff'),
            tr('workspace.tex_cap_combo.item_5adffd'),
        ])
        self.tex_cap_combo.setMinimumWidth(185)
        saved_cap = int(settings.get('max_texture_size', 0) or 0)
        cap_idx = {0: 0, 4096: 1, -1: 2, 2048: 3, 1024: 4}.get(saved_cap, 0)
        self.tex_cap_combo.setCurrentIndex(cap_idx)
        self.tex_cap_combo.setToolTip(tr('workspace.tex_cap_combo.tooltip'))
        ess_row.addWidget(self.tex_cap_combo)
        opt_lay.addLayout(ess_row)

        # Collapsible Advanced Options Header
        adv_hdr = QHBoxLayout()
        adv_hdr.setSpacing(8)
        self.btn_toggle_adv = PushButton(FIF.CHEVRON_RIGHT, tr('workspace.btn_toggle_adv.text'), opt_card)
        self.btn_toggle_adv.setFixedHeight(28)
        self.btn_toggle_adv.clicked.connect(self._toggle_adv_paths)
        adv_hdr.addWidget(self.btn_toggle_adv)
        self.adv_summary_lbl = CaptionLabel('', opt_card)
        self.adv_summary_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        adv_hdr.addWidget(self.adv_summary_lbl, 1)
        self.profile_lbl = CaptionLabel('', opt_card)
        self.profile_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        self.profile_lbl.hide()
        opt_lay.addLayout(adv_hdr)

        # Hidden Advanced Options Panel (LODs, Switches, Custom Paths)
        self.adv_box = QWidget(opt_card)
        adv_lay = QVBoxLayout(self.adv_box)
        adv_lay.setContentsMargins(0, 4, 0, 0)
        adv_lay.setSpacing(9)

        self.sep2 = QFrame(self.adv_box)
        self.sep2.setFixedHeight(1)
        adv_lay.addWidget(self.sep2)

        lod_row = QHBoxLayout()
        lod_row.setSpacing(6)
        lod_row.addWidget(CaptionLabel(tr('workspace.init.text_5006d4'), self.adv_box))
        self.lod_buttons: list[PillPushButton] = []
        saved_lods = set(str(settings.get('lods', '0,1,2,3')).split(','))
        for i in range(4):
            b = PillPushButton(f'LOD{i}', self.adv_box)
            b.setCheckable(True)
            b.setChecked(str(i) in saved_lods or not saved_lods)
            b.setFixedHeight(25)
            b.clicked.connect(self._update_adv_summary)
            lod_row.addWidget(b)
            self.lod_buttons.append(b)
        lod_row.addStretch(1)
        adv_lay.addLayout(lod_row)

        sw_grid = QGridLayout()
        sw_grid.setHorizontalSpacing(22)
        sw_grid.setVerticalSpacing(6)

        def _as_bool(value: Any) -> bool:
            if isinstance(value, str):
                return value.strip().strip("'\"").lower() in ('true', '1', 'on', 'yes')
            return bool(value)

        def make_sw(row: int, col: int, text: str, checked: bool) -> SwitchButton:
            box = QHBoxLayout()
            box.setSpacing(6)
            box.addWidget(BodyLabel(text, self.adv_box))
            box.addStretch(1)
            sw = SwitchButton(self.adv_box)
            sw.setOnText(tr('workspace.switch.on'))
            sw.setOffText(tr('workspace.switch.off'))
            sw.setChecked(_as_bool(checked))
            sw.checkedChanged.connect(self._update_adv_summary)
            box.addWidget(sw)
            sw_grid.addLayout(box, row, col)
            return sw

        self.sw_switches = make_sw(0, 0, tr('workspace.options.switches'), settings.get('switches', True))
        self.sw_colors = make_sw(0, 1, tr('workspace.options.colors'), settings.get('colors', True))
        self.sw_ttl = make_sw(0, 2, tr('workspace.options.ttl'), settings.get('ttl', True))
        self.sw_audit = make_sw(1, 0, tr('workspace.options.audit'), settings.get('audit', True))
        self.sw_physics = make_sw(1, 1, tr('workspace.options.physics'), settings.get('physics', False))
        adv_lay.addLayout(sw_grid)

        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        self.out_edit = LineEdit(self.adv_box)
        self.out_edit.setPlaceholderText(tr('workspace.out_edit.placeholder'))
        self.out_edit.setClearButtonEnabled(True)
        if settings.get('out_dir'):
            set_path_text(self.out_edit, settings['out_dir'])
        path_row.addWidget(self.out_edit, 1)
        b_out = ToolButton(FIF.FOLDER, self.adv_box)
        b_out.setToolTip(tr('workspace.b_out.tooltip'))
        b_out.clicked.connect(lambda: self._browse_line(self.out_edit, tr('workspace.dialog.output_dir')))
        path_row.addWidget(b_out)

        self.eff_edit = LineEdit(self.adv_box)
        self.eff_edit.setPlaceholderText(tr('workspace.eff_edit.placeholder'))
        self.eff_edit.setClearButtonEnabled(True)
        path_row.addWidget(self.eff_edit, 1)
        b_eff = ToolButton(FIF.FOLDER, self.adv_box)
        b_eff.setToolTip(tr('workspace.b_eff.tooltip'))
        b_eff.clicked.connect(lambda: self._browse_line(self.eff_edit, tr('workspace.dialog.eff_dir')))
        path_row.addWidget(b_eff)
        adv_lay.addLayout(path_row)

        self.adv_box.hide()
        opt_lay.addWidget(self.adv_box)
        self._update_adv_summary()
        outer.addWidget(opt_card)

        # ---- Card 3: Execution Deck ----
        run_card = StudioCard(self)
        self.cards.append(run_card)
        run_lay = QVBoxLayout(run_card)
        run_lay.setContentsMargins(16, 12, 16, 12)
        run_lay.setSpacing(8)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.btn_convert = GoldCTAButton(FIF.PLAY, tr('workspace.btn_convert.text'), run_card)
        self.btn_convert.setFixedHeight(36)
        self.btn_convert.setMinimumWidth(168)
        self.btn_convert.clicked.connect(self._on_primary_clicked)
        act_row.addWidget(self.btn_convert)

        self.btn_open_install = ToolButton(FIF.FOLDER, run_card)
        self.btn_open_install.setFixedSize(36, 36)
        self.btn_open_install.setToolTip(tr('workspace.btn_open_install.tooltip'))
        self.btn_open_install.setEnabled(bool(self.install_edit.text().strip()))
        self.btn_open_install.clicked.connect(self._open_install_dir)
        act_row.addWidget(self.btn_open_install)

        self.btn_open_out = ToolButton(FIF.LINK, run_card)
        self.btn_open_out.setFixedSize(36, 36)
        self.btn_open_out.setToolTip(tr('workspace.btn_open_out.tooltip'))
        self.btn_open_out.setEnabled(False)
        self.btn_open_out.clicked.connect(self._open_out_dir)
        act_row.addWidget(self.btn_open_out)

        btn_lib = ToolButton(FIF.TILES, run_card)
        btn_lib.setFixedSize(36, 36)
        btn_lib.setToolTip(tr('workspace.btn_lib.tooltip'))
        btn_lib.clicked.connect(self.open_profile_requested.emit)
        act_row.addWidget(btn_lib)

        act_row.addStretch(1)

        btn_log = ToolButton(FIF.CODE, run_card)
        btn_log.setFixedSize(36, 36)
        btn_log.setToolTip(tr('workspace.btn_log.tooltip'))
        btn_log.clicked.connect(self.open_log_requested.emit)
        act_row.addWidget(btn_log)
        run_lay.addLayout(act_row)

        # Sub-progress banner (downloads / extraction / index build)
        self.sub_prog_frame = QFrame(run_card)
        self.sub_prog_frame.setObjectName('SubProgFrame')
        self.sub_prog_frame.setStyleSheet("""
            QFrame#SubProgFrame {
                background-color: #1E293B;
                border: 1px solid #3B82F6;
                border-radius: 8px;
            }
        """)
        sp_lay = QVBoxLayout(self.sub_prog_frame)
        sp_lay.setContentsMargins(12, 8, 12, 8)
        sp_lay.setSpacing(4)
        self.sub_prog_lbl = CaptionLabel(tr('workspace.sub_prog_lbl.text'), self.sub_prog_frame)
        self.sub_prog_lbl.setStyleSheet('color: #E2E8F0; background: transparent;')
        sp_lay.addWidget(self.sub_prog_lbl)
        self.sub_prog_bar = ProgressBar(self.sub_prog_frame, useAni=False)
        self.sub_prog_bar.setFixedHeight(6)
        self.sub_prog_bar.setRange(0, 100)
        sp_lay.addWidget(self.sub_prog_bar)
        self.sub_prog_frame.hide()
        run_lay.addWidget(self.sub_prog_frame)

        # Main progress + single-row 8-stage timeline
        st_row = QHBoxLayout()
        self.stage_lbl = CaptionLabel(tr('workspace.stage_lbl.text'), run_card)
        self.stage_lbl.setTextColor(QColor('#525866'), QColor('#9CA3AF'))
        st_row.addWidget(self.stage_lbl, 1)
        self.elapsed_lbl = CaptionLabel('', run_card)
        self.elapsed_lbl.setTextColor(QColor('#525866'), QColor('#9CA3AF'))
        st_row.addWidget(self.elapsed_lbl)
        run_lay.addLayout(st_row)

        self.progress_bar = ProgressBar(run_card, useAni=False)
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        run_lay.addWidget(self.progress_bar)

        st_strip = QHBoxLayout()
        st_strip.setSpacing(6)
        for key, label in PIPELINE_STAGES:
            pill = StatusBadge(tr(label), 'neutral', run_card)
            st_strip.addWidget(pill, 1)
            self.stage_pills[key] = pill
        run_lay.addLayout(st_strip)

        self.mini_log = PlainTextEdit(run_card)
        self.mini_log.setReadOnly(True)
        self.mini_log.setMinimumHeight(96)
        self.mini_log.setFont(QFont('Consolas', 9))
        self.mini_log.setPlaceholderText(tr('workspace.mini_log.placeholder'))
        self._mini_highlighter = _MiniLogHighlighter(self.mini_log.document())
        disable_smooth_scroll(self.mini_log)

        # Inline warning banner (shown when conversion finishes with audit/pipeline warnings)
        self.warn_banner = QFrame(run_card)
        self.warn_banner.setObjectName('WarnBanner')
        wb_lay = QHBoxLayout(self.warn_banner)
        wb_lay.setContentsMargins(12, 7, 12, 7)
        wb_lay.setSpacing(8)
        self.warn_banner_lbl = BodyLabel('', self.warn_banner)
        self.warn_banner_lbl.setWordWrap(True)
        wb_lay.addWidget(self.warn_banner_lbl, 1)
        self.warn_banner.hide()
        run_lay.addWidget(self.warn_banner)

        run_lay.addWidget(self.mini_log, 1)

        outer.addWidget(run_card, 1)

        if self.selected_char_id:
            self.select_character(self.selected_char_id)
        self.refresh_theme()

    def _toggle_adv_paths(self) -> None:
        self._adv_open = not self._adv_open
        self.adv_box.setVisible(self._adv_open)
        down_icon = getattr(FIF, 'CHEVRON_DOWN_MED', FIF.DOWN)
        self.btn_toggle_adv.setIcon(down_icon if self._adv_open else FIF.CHEVRON_RIGHT)
        if self.adv_box.parentWidget() is not None:
            self.adv_box.parentWidget().updateGeometry()
            self.adv_box.parentWidget().adjustSize()

    def _update_adv_summary(self) -> None:
        lods = [str(i) for i, b in enumerate(self.lod_buttons) if b.isChecked()]
        lod_txt = f"LOD{lods[0]}-{lods[-1]}" if len(lods) > 1 and lods == [str(x) for x in range(int(lods[0]), int(lods[-1]) + 1)] else ('LOD' + ','.join(lods) if lods else 'LOD0')
        enabled = []
        if self.sw_switches.isChecked():
            enabled.append('Switch')
        if self.sw_colors.isChecked():
            enabled.append(tr('workspace.summary.colors'))
        if self.sw_ttl.isChecked():
            enabled.append('TTL')
        if self.sw_audit.isChecked():
            enabled.append(tr('workspace.summary.audit'))
        if self.sw_physics.isChecked():
            enabled.append(tr('workspace.summary.physics'))
        parts = [lod_txt, '/'.join(enabled) if enabled else tr('workspace.summary.static_only')]
        self.adv_summary_lbl.setText(' · '.join(parts))

    def _open_char_picker(self) -> None:
        dlg = CharacterPickerDialog(self.characters, self.selected_char_id, self.window())
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_id:
            self.select_character(dlg.selected_id)

    def _populate_quick_mods(self) -> None:
        self.quick_combo.blockSignals(True)
        self.quick_combo.clear()
        mods_root = ROOT / 'inputs' / 'efmi-mods'
        if mods_root.is_dir():
            dirs = sorted(p for p in mods_root.iterdir() if p.is_dir() and not p.name.startswith('.'))
            if dirs:
                self.quick_combo.addItem(tr('workspace.quick_combo.item'), userData='')
                for p in dirs:
                    self.quick_combo.addItem(p.name, userData=str(p))
        self.quick_combo.blockSignals(False)

    def _on_quick_picked(self, idx: int) -> None:
        val = self.quick_combo.itemData(idx)
        if val:
            self.set_mod_dir(str(val))

    def set_mod_dir(self, path: str) -> None:
        set_path_text(self.mod_edit, path)
        self._emit_mod(path)

    def _emit_mod(self, path: str) -> None:
        if path and Path(path).is_dir():
            self.pill_format.set_tone('info', tr('workspace.inspect.parsing'))
            self.pill_format.show()
            for p in (self.pill_comps, self.pill_ttl, self.pill_switches, self.pill_detect):
                p.hide()
            self.mod_selected.emit(path)

    def _emit_enqueue(self) -> None:
        p = self.mod_edit.text().strip()
        if p and Path(p).is_dir():
            self.add_to_queue_requested.emit(p, self.selected_char_id)
        else:
            InfoBar.warning(tr('workspace.emit_enqueue.title'), tr('workspace.emit_enqueue.content'), duration=2400, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _browse_mod(self) -> None:
        start = self.mod_edit.text().strip() or str(ROOT / 'inputs' / 'efmi-mods')
        if not Path(start).is_dir():
            start = str(ROOT)
        picked = QFileDialog.getExistingDirectory(self, tr('workspace.qfile_dialog.title'), start)
        if picked:
            self.set_mod_dir(picked)

    def _browse_line(self, edit: LineEdit, title: str) -> None:
        start = edit.text().strip() or str(ROOT)
        if not Path(start).is_dir():
            start = str(ROOT)
        picked = QFileDialog.getExistingDirectory(self, title, start)
        if picked:
            set_path_text(edit, picked)
            if edit is self.install_edit:
                self.btn_open_install.setEnabled(True)

    def select_character(self, char_id: str) -> None:
        if char_id not in self.char_by_id:
            return
        self.selected_char_id = char_id
        idx, info = self.char_by_id[char_id]
        self.sel_avatar.setPixmap(load_avatar(char_id, info['display_name'], 42, idx))
        self.sel_name_lbl.setText(info['display_name'])
        self.sel_code_lbl.setText(f"{info['internal']}  ·  id: {info['id']}")
        if info.get('has_source'):
            self.sel_src_badge.set_tone('success', tr('workspace.source.local_ready'))
        else:
            self.sel_src_badge.set_tone('warning', tr('workspace.source.first_generate'))

    def get_lods_string(self) -> str:
        picked = [str(i) for i, b in enumerate(self.lod_buttons) if b.isChecked()]
        return ','.join(picked) if picked else '0'

    def update_mod_inspect(self, result: dict[str, Any]) -> None:
        if result.get('ok'):
            self.pill_format.set_tone('accent', result['format'])
            self.pill_format.show()
            self.pill_comps.set_tone('neutral', tr('workspace.inspect.components', count=result['components']))
            self.pill_comps.show()
            if result.get('ttl_draws'):
                self.pill_ttl.set_tone('info', f"{result['ttl_draws']} TTL")
                self.pill_ttl.show()
            else:
                self.pill_ttl.hide()
            sw_cnt = len(result.get('switches') or [])
            if sw_cnt:
                self.pill_switches.set_tone('success', tr('workspace.inspect.keys', count=sw_cnt))
                self.pill_switches.show()
            else:
                self.pill_switches.hide()
            det = result.get('detected_character')
            if det and det in self.char_by_id:
                self.select_character(det)
                self.pill_detect.set_tone('success', tr('workspace.inspect.auto_detected'))
                self.pill_detect.setToolTip(result.get('detected_reason', ''))
                self.pill_detect.show()
            else:
                self.pill_detect.hide()
        else:
            self.pill_format.set_tone('error', tr('workspace.inspect.failed'))
            self.pill_format.show()
            self.pill_comps.set_tone('neutral', result.get('error', '')[:36])
            self.pill_comps.show()
            self.pill_ttl.hide()
            self.pill_switches.hide()
            self.pill_detect.hide()

    def update_profile_summary(self, detected_sw: int, overrides_cnt: int, has_custom_ttl: bool, has_cloth_rules: bool) -> None:
        extras = []
        if overrides_cnt:
            extras.append(tr('workspace.profile.custom_overrides', count=overrides_cnt))
        if has_custom_ttl:
            extras.append(tr('workspace.profile.manual_ttl'))
        if has_cloth_rules:
            extras.append(tr('workspace.profile.cloth_physics'))
        detail = ' · '.join(extras) if extras else tr('workspace.profile.default_keys')
        self.profile_lbl.setText(tr('workspace.profile_lbl.text', p0=(detected_sw), p1=(detail)))

    def update_env_summary(self, info: dict[str, dict[str, Any]]) -> None:
        core_ok = info.get('blender', {}).get('ok') and info.get('eff_addon', {}).get('ok')
        ready = sum(1 for v in info.values() if v.get('ok'))
        total = len(info)
        if core_ok:
            self.env_pill.set_tone('success', tr('workspace.env.ready', ready=ready, total=total))
        else:
            self.env_pill.set_tone('warning', tr('workspace.env.missing_core', ready=ready, total=total))
        if not self.install_edit.text().strip():
            mods_dir = info.get('game_dir', {}).get('mods_dir', '')
            if mods_dir:
                set_path_text(self.install_edit, mods_dir)
                self.btn_open_install.setEnabled(True)

    def set_running(self, running: bool) -> None:
        self._running = running
        if running:
            self._run_started = time.perf_counter()
            self._clock.start()
            self.btn_convert.setText(tr('workspace.btn_convert.text_604a15'))
            self.btn_convert.set_fluent_icon(FIF.CLOSE)
            self.btn_convert.set_danger(True)
            self.mini_log.clear()
            self.warn_banner.hide()
            self.sub_prog_frame.hide()
            for pill in self.stage_pills.values():
                pill.set_tone('neutral')
            self.progress_bar.setValue(4)
            self.stage_lbl.setText(tr('workspace.stage_lbl.text_74ad6b'))
            self.elapsed_lbl.setText('00:00')
        else:
            self._clock.stop()
            self.sub_prog_frame.hide()
            self.btn_convert.setText(tr('workspace.btn_convert.text'))
            self.btn_convert.set_fluent_icon(FIF.PLAY)
            self.btn_convert.set_danger(False)

    def _tick_elapsed(self) -> None:
        sec = int(time.perf_counter() - self._run_started)
        self.elapsed_lbl.setText(f'{sec // 60:02d}:{sec % 60:02d}')

    def handle_progress_event(self, payload: dict[str, Any]) -> None:
        stage = payload.get('stage', '')
        name = payload.get('name', '')
        pct = int(payload.get('percent', -1))

        if stage == 'download':
            self.sub_prog_frame.show()
            done_mb = payload.get('done_mb', 0.0)
            total_mb = payload.get('total_mb', 0.0)
            spd = payload.get('speed_mbps', 0.0)
            if total_mb > 0:
                self.sub_prog_bar.setRange(0, 100)
                self.sub_prog_bar.setValue(max(0, min(100, pct)))
                self.sub_prog_lbl.setText(tr('workspace.sub_prog_lbl.text_b77008', p0=(name), p1=(done_mb), p2=(total_mb), p3=(spd)))
            else:
                self.sub_prog_bar.setRange(0, 0)
                self.sub_prog_lbl.setText(tr('workspace.sub_prog_lbl.text_2c0733', p0=(name), p1=(done_mb), p2=(spd)))
            self.stage_lbl.setText(tr('workspace.stage_lbl.text_4c29a8', p0=(name)))
            return

        if stage == 'extract':
            self.sub_prog_frame.show()
            self.sub_prog_bar.setRange(0, 100)
            self.sub_prog_bar.setValue(max(0, min(100, pct)))
            self.sub_prog_lbl.setText(tr('workspace.sub_prog_lbl.text_dd91b7', p0=(name), p1=(pct)))
            return

        if stage in ('download_done', 'shared_tools'):
            self.sub_prog_frame.show()
            if pct < 0:
                self.sub_prog_bar.setRange(0, 0)
            else:
                self.sub_prog_bar.setRange(0, 100)
                self.sub_prog_bar.setValue(pct)
            self.sub_prog_lbl.setText(f'⚙ {name}')
            return

        if stage == 'index':
            self.sub_prog_frame.show()
            self.stage_pills['source'].set_tone('accent')
            txt = format_index_progress_text(payload)
            if pct >= 0:
                self.sub_prog_bar.setRange(0, 100)
                self.sub_prog_bar.setValue(max(0, min(100, pct)))
            else:
                self.sub_prog_bar.setRange(0, 0)
            self.sub_prog_lbl.setText(txt)
            self.stage_lbl.setText(name)
            return

        if stage == 'source':
            self.sub_prog_frame.hide()
            self.stage_pills['source'].set_tone('success' if pct >= 100 else 'accent')
            self.stage_lbl.setText(name)
            return

        if stage == 'pipeline':
            self.sub_prog_frame.hide()
            step = payload.get('step', '')
            order = [k for k, _ in PIPELINE_STAGES]
            if step in order:
                idx = order.index(step)
                for i, k in enumerate(order):
                    if i < idx:
                        if k == 'source' and self.stage_pills[k]._tone == 'neutral':
                            continue
                        if k == 'physics' and not self.sw_physics.isChecked():
                            continue
                        self.stage_pills[k].set_tone('success')
                    elif i == idx:
                        self.stage_pills[k].set_tone('accent')
            if pct >= 0:
                self.progress_bar.setValue(min(100, pct))
            self.stage_lbl.setText(name)

    def mark_finished(self, code: int, elapsed: float, warnings: list[str] | None = None) -> None:
        self.set_running(False)
        self.elapsed_lbl.setText(f'{elapsed:.1f}s')
        warns = [w.strip() for w in (warnings or []) if w.strip()]
        if code == 0:
            for k, pill in self.stage_pills.items():
                if k in ('source', 'physics') and pill._tone == 'neutral':
                    continue
                if k == 'install' and not self.install_edit.text().strip():
                    continue
                pill.set_tone('success')
            self.progress_bar.setValue(100)
            if warns:
                self.stage_lbl.setText(tr('workspace.stage_lbl.text_541820', p0=(len(warns))))
                preview = '\n'.join(f'• {w}' for w in warns[:4])
                if len(warns) > 4:
                    preview += tr('workspace.warnings.more', count=len(warns) - 4)
                self.warn_banner_lbl.setText(tr('workspace.warn_banner_lbl.text', p0=(len(warns)), p1=(preview)))
                self.warn_banner.show()
            else:
                self.stage_lbl.setText(tr('workspace.stage_lbl.text_2f0564'))
                self.warn_banner.hide()
            self.btn_open_out.setEnabled(bool(self.last_paths.get('out')))
            self.btn_open_install.setEnabled(bool(self.last_paths.get('installed') or self.install_edit.text().strip()))
        elif code == -1:
            self.stage_lbl.setText(tr('workspace.stage_lbl.text_428e87'))
            self.warn_banner.hide()
        else:
            for pill in self.stage_pills.values():
                if pill._tone == 'accent':
                    pill.set_tone('error')
            self.stage_lbl.setText(tr('workspace.stage_lbl.text_3cb237', p0=(code)))
            self.warn_banner.hide()

    def append_mini_log(self, text: str) -> None:
        self.mini_log.moveCursor(QTextCursor.MoveOperation.End)
        self.mini_log.insertPlainText(text)
        self.mini_log.moveCursor(QTextCursor.MoveOperation.End)

    def _on_primary_clicked(self) -> None:
        if self._running:
            self.cancel_requested.emit()
        else:
            self.convert_requested.emit()

    def _open_out_dir(self) -> None:
        p = self.last_paths.get('out') or self.out_edit.text().strip()
        if p and Path(p).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(p).resolve())))

    def _open_install_dir(self) -> None:
        p = self.last_paths.get('installed') or self.install_edit.text().strip()
        if p and Path(p).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(p).resolve())))

    def refresh_theme(self) -> None:
        for card in self.cards:
            card.refresh_theme()
        self.btn_convert.refresh_theme()
        sep_col = '#2B3140' if isDarkTheme() else '#E5E7EB'
        self.sep1.setStyleSheet(f'background-color: {sep_col}; border: none;')
        self.sep2.setStyleSheet(f'background-color: {sep_col}; border: none;')
        dark = isDarkTheme()
        wb_bg = '#3A2B11' if dark else '#FFFBEB'
        wb_bd = '#B45309' if dark else '#F59E0B'
        wb_fg = '#FDE68A' if dark else '#92400E'
        self.warn_banner.setStyleSheet(
            f'QFrame#WarnBanner {{ background-color: {wb_bg}; border: 1px solid {wb_bd}; border-radius: 8px; }}'
        )
        self.warn_banner_lbl.setStyleSheet(f'color: {wb_fg}; background: transparent;')
        self._mini_highlighter.rehighlight()
        for pill in (
            self.env_pill, self.pill_format, self.pill_comps,
            self.pill_ttl, self.pill_switches, self.pill_detect, self.sel_src_badge,
            *self.stage_pills.values(),
        ):
            pill._apply_style()
