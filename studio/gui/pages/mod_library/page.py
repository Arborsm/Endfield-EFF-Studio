"""EFF Mod Library & EFMI Auto-Import Page for Endfield EFF Studio."""
from studio.i18n import tr
from studio.gui.pages.mod_library.common import *  # noqa: F401,F403
from studio.gui.pages.mod_library.cards import _ImageLightboxDialog, _ModGridCard, _load_cropped_preview  # noqa: F401,E402
from studio.gui.pages.mod_library.keybind_dialog import ModKeybindDialog  # noqa: F401,E402
from studio.gui.pages.mod_library.texture_dialog import TextureOptimizeDialog  # noqa: F401,E402

class _Card(QFrame):
    def __init__(self, parent: QWidget | None = None, accent: str = ''):
        super().__init__(parent)
        self._accent = accent
        self.setObjectName('LibCard')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.refresh_theme()

    def refresh_theme(self) -> None:
        dark = isDarkTheme()
        if self._accent == 'warn':
            bg = '#2B2416' if dark else '#FFFBEB'
            bd = '#8A631D' if dark else '#FCD34D'
        else:
            bg = '#1C2029' if dark else '#FFFFFF'
            bd = '#2B3140' if dark else '#E3E7F0'
        self.setStyleSheet(f"""
            QFrame#LibCard {{
                background-color: {bg};
                border: 1px solid {bd};
                border-radius: 10px;
            }}
        """)


class ModLibraryPage(QWidget):
    """Manage EFF mods in plugin/mod_library + plugin/mods, import archives, and batch-convert from EFMI Mods."""

    convert_efmi_mods_requested = Signal(list, str)  # ([mod_dir, ...], target_library_dir)
    efmi_dir_changed = Signal(str)
    efmi_pending_changed = Signal(int, int)          # (pending_count, total_count)
    view_mode_changed = Signal(str)                  # 'grid' | 'list'
    paths_dropped = Signal(list)                     # list[Path] routed to smart drop handler

    def __init__(self, root: Path, settings: dict[str, Any], parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName('ModLibraryPage')
        self.setAcceptDrops(True)
        self.root = root
        self.settings = settings
        self.plugin_dir: Path | None = None
        self._last_scan: dict[str, Any] = {}
        self._efmi_candidates: list[dict[str, Any]] = []
        self._notice_dismissed = False
        self._efmi_user_toggled: bool | None = None
        self._selected_folder: str = ''
        self._grid_cards: dict[str, _ModGridCard] = {}
        self._last_grid_cols: int = 0
        self._view_mode: str = str(settings.get('library_view_mode') or 'grid')
        if self._view_mode not in ('grid', 'list'):
            self._view_mode = 'grid'

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 14, 22, 16)
        lay.setSpacing(10)

        # ---- Clean Header: Title + Count Pill + Compact Icon Toolbar ----
        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        hdr.addWidget(TitleLabel(tr('mod_library.page.init.text'), self))
        self.summary_lbl = CaptionLabel(tr('mod_library.page.summary_lbl.text'), self)
        self.summary_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        hdr.addWidget(self.summary_lbl)
        hdr.addStretch(1)

        btn_texopt = PushButton(FIF.SPEED_HIGH, tr('mod_library.page.btn_texopt.text'), self)
        btn_texopt.setFixedHeight(34)
        btn_texopt.setToolTip(tr('mod_library.page.btn_texopt.tooltip'))
        btn_texopt.clicked.connect(self._open_texture_optimizer)
        hdr.addWidget(btn_texopt)

        self.btn_efmi_toggle = TogglePushButton(FIF.DOWNLOAD, tr('mod_library.page.efmi_import_toggle'), self)
        self.btn_efmi_toggle.setFixedHeight(34)
        self.btn_efmi_toggle.setToolTip(tr('mod_library.page.btn_efmi_toggle.tooltip'))
        self.btn_efmi_toggle.clicked.connect(self._toggle_efmi_bar)
        hdr.addWidget(self.btn_efmi_toggle)

        btn_open_lib = ToolButton(FIF.FOLDER, self)
        btn_open_lib.setFixedSize(34, 34)
        btn_open_lib.setToolTip(tr('mod_library.page.btn_open_lib.tooltip'))
        btn_open_lib.clicked.connect(self._open_library_dir)
        hdr.addWidget(btn_open_lib)

        btn_refresh = ToolButton(FIF.SYNC, self)
        btn_refresh.setFixedSize(34, 34)
        btn_refresh.setToolTip(tr('mod_library.page.btn_refresh.tooltip'))
        btn_refresh.clicked.connect(self.refresh_library)
        hdr.addWidget(btn_refresh)

        self.btn_import = PrimaryDropDownPushButton(FIF.ADD, tr('mod_library.page.import'), self)
        self.btn_import.setFixedHeight(34)
        imp_menu = RoundMenu(parent=self)
        imp_menu.addAction(Action(FIF.ZIP_FOLDER if hasattr(FIF, 'ZIP_FOLDER') else FIF.ADD, tr('mod_library.page.import_archive'), triggered=self._pick_and_import_archive))
        imp_menu.addAction(Action(FIF.FOLDER_ADD, tr('mod_library.page.import_folder'), triggered=self._pick_and_import_folder))
        imp_menu.addSeparator()
        imp_menu.addAction(Action(FIF.DOWNLOAD, tr('mod_library.page.import_efmi_batch'), triggered=self._show_efmi_bar))
        self.btn_import.setMenu(imp_menu)
        hdr.addWidget(self.btn_import)
        lay.addLayout(hdr)

        # ---- Startup/Live Banner for unorganized folders inside plugin/mods/ ----
        self.notice_card = _Card(self, accent='warn')
        n_lay = QHBoxLayout(self.notice_card)
        n_lay.setContentsMargins(14, 8, 14, 8)
        n_lay.setSpacing(8)
        self.notice_lbl = BodyLabel('', self.notice_card)
        self.notice_lbl.setWordWrap(True)
        n_lay.addWidget(self.notice_lbl, 1)
        self.btn_archive_conflicts = PushButton(tr('mod_library.page.btn_archive_conflicts.text'), self.notice_card)
        self.btn_archive_conflicts.setFixedHeight(28)
        self.btn_archive_conflicts.clicked.connect(lambda: self._archive_from_mods(keep_one_per_char=True))
        n_lay.addWidget(self.btn_archive_conflicts)
        self.btn_archive_all = PrimaryPushButton(tr('mod_library.page.btn_archive_all.text'), self.notice_card)
        self.btn_archive_all.setFixedHeight(28)
        self.btn_archive_all.clicked.connect(lambda: self._archive_from_mods(keep_one_per_char=False))
        n_lay.addWidget(self.btn_archive_all)
        btn_dismiss = ToolButton(FIF.CLOSE, self.notice_card)
        btn_dismiss.setFixedSize(28, 28)
        btn_dismiss.setToolTip(tr('mod_library.page.btn_dismiss.tooltip'))
        btn_dismiss.clicked.connect(self._dismiss_notice)
        n_lay.addWidget(btn_dismiss)
        self.notice_card.hide()
        lay.addWidget(self.notice_card)

        # ---- Collapsible EFMI Batch Convert Bar (hidden unless toggled or pending > 0) ----
        self.efmi_card = _Card(self)
        e_lay = QHBoxLayout(self.efmi_card)
        e_lay.setContentsMargins(12, 8, 12, 8)
        e_lay.setSpacing(6)

        e_lay.addWidget(StrongBodyLabel(tr('mod_library.page.init.text_63677a'), self.efmi_card))
        self.efmi_edit = LineEdit(self.efmi_card)
        self.efmi_edit.setPlaceholderText(tr('mod_library.page.efmi_edit.placeholder'))
        saved_efmi = str(settings.get('efmi_mods_dir') or '')
        if saved_efmi:
            self.efmi_edit.setText(saved_efmi)
            self.efmi_edit.setCursorPosition(0)
        e_lay.addWidget(self.efmi_edit, 1)

        self.efmi_stat_lbl = CaptionLabel('', self.efmi_card)
        self.efmi_stat_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        e_lay.addWidget(self.efmi_stat_lbl)

        btn_auto_efmi = ToolButton(FIF.SEARCH, self.efmi_card)
        btn_auto_efmi.setFixedSize(30, 30)
        btn_auto_efmi.setToolTip(tr('mod_library.page.btn_auto_efmi.tooltip'))
        btn_auto_efmi.clicked.connect(self._auto_detect_efmi_dir)
        e_lay.addWidget(btn_auto_efmi)

        btn_browse_efmi = ToolButton(FIF.FOLDER, self.efmi_card)
        btn_browse_efmi.setFixedSize(30, 30)
        btn_browse_efmi.setToolTip(tr('mod_library.page.btn_browse_efmi.tooltip'))
        btn_browse_efmi.clicked.connect(self._browse_efmi_dir)
        e_lay.addWidget(btn_browse_efmi)

        btn_scan_efmi = ToolButton(FIF.SYNC, self.efmi_card)
        btn_scan_efmi.setFixedSize(30, 30)
        btn_scan_efmi.setToolTip(tr('mod_library.page.btn_scan_efmi.tooltip'))
        btn_scan_efmi.clicked.connect(self.scan_efmi_sources)
        e_lay.addWidget(btn_scan_efmi)

        self.btn_convert_efmi = PrimaryPushButton(FIF.PLAY, tr('mod_library.page.btn_convert_efmi.text'), self.efmi_card)
        self.btn_convert_efmi.setFixedHeight(30)
        self.btn_convert_efmi.clicked.connect(self._trigger_convert_efmi_mods)
        e_lay.addWidget(self.btn_convert_efmi)

        btn_close_efmi = ToolButton(FIF.CLOSE, self.efmi_card)
        btn_close_efmi.setFixedSize(28, 28)
        btn_close_efmi.setToolTip(tr('mod_library.page.btn_close_efmi.tooltip'))
        btn_close_efmi.clicked.connect(self._hide_efmi_bar)
        e_lay.addWidget(btn_close_efmi)
        self.efmi_card.hide()
        lay.addWidget(self.efmi_card)

        # ---- Filter & View Switcher Bar ----
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.search_edit = SearchLineEdit(self)
        self.search_edit.setPlaceholderText(tr('mod_library.page.search_edit.placeholder'))
        self.search_edit.textChanged.connect(self._render_views)
        bar.addWidget(self.search_edit, 1)

        self.char_filter = ComboBox(self)
        self.char_filter.setMinimumWidth(140)
        self.char_filter.addItem(tr('mod_library.page.char_filter.item'), userData='')
        self.char_filter.currentIndexChanged.connect(self._render_views)
        bar.addWidget(self.char_filter)

        self.btn_view_grid = ToggleToolButton(FIF.TILES, self)
        self.btn_view_grid.setFixedSize(32, 32)
        self.btn_view_grid.setToolTip(tr('mod_library.page.btn_view_grid.tooltip'))
        self.btn_view_grid.clicked.connect(lambda: self._set_view_mode('grid'))
        bar.addWidget(self.btn_view_grid)

        self.btn_view_list = ToggleToolButton(FIF.MENU, self)
        self.btn_view_list.setFixedSize(32, 32)
        self.btn_view_list.setToolTip(tr('mod_library.page.btn_view_list.tooltip'))
        self.btn_view_list.clicked.connect(lambda: self._set_view_mode('list'))
        bar.addWidget(self.btn_view_list)
        lay.addLayout(bar)

        # ---- Dual View Stack: 0 = Card Grid, 1 = Table List ----
        self.view_stack = QStackedWidget(self)

        # View 0: Responsive Card Grid
        self.grid_scroll = QScrollArea(self.view_stack)
        self.grid_scroll.setWidgetResizable(True)
        self.grid_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.grid_scroll.setStyleSheet('QScrollArea { background: transparent; border: none; }')
        self.grid_host = QWidget(self.grid_scroll)
        self.grid_host.setStyleSheet('background: transparent;')
        self.grid_layout = QGridLayout(self.grid_host)
        self.grid_layout.setContentsMargins(0, 2, 6, 8)
        self.grid_layout.setSpacing(12)
        self.grid_scroll.setWidget(self.grid_host)
        self.view_stack.addWidget(self.grid_scroll)

        # View 1: Compact List Table
        self.table = TableWidget(self.view_stack)
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels([tr('mod_library.page.table.header'), tr('mod_library.page.table.header_6b2669'), tr('mod_library.page.table.header_72b492'), tr('mod_library.page.table.header_62e951'), tr('mod_library.page.table.header_d7716c'), tr('mod_library.page.table.header_fd2070'), tr('mod_library.page.table.header_f3ea6d')])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(52)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._on_table_selection_changed)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 58)
        self.table.setColumnWidth(6, 178)
        delegate = getattr(self.table, 'scrollDelagate', None) or getattr(self.table, 'scrollDelegate', None)
        if delegate is not None:
            for attr in ('verticalSmoothScroll', 'horizonSmoothScroll'):
                eng = getattr(delegate, attr, None)
                if eng is not None and hasattr(eng, 'setSmoothMode'):
                    eng.setSmoothMode(SmoothMode.NO_SMOOTH)
        self.view_stack.addWidget(self.table)

        lay.addWidget(self.view_stack, 1)
        self._apply_view_mode_ui()

    def _toggle_efmi_bar(self) -> None:
        show = self.btn_efmi_toggle.isChecked()
        self._efmi_user_toggled = show
        self.efmi_card.setVisible(show)

    def _show_efmi_bar(self) -> None:
        self._efmi_user_toggled = True
        self.btn_efmi_toggle.setChecked(True)
        self.efmi_card.show()

    def _hide_efmi_bar(self) -> None:
        self._efmi_user_toggled = False
        self.btn_efmi_toggle.setChecked(False)
        self.efmi_card.hide()

    def _apply_view_mode_ui(self) -> None:
        is_grid = self._view_mode == 'grid'
        self.btn_view_grid.setChecked(is_grid)
        self.btn_view_list.setChecked(not is_grid)
        self.view_stack.setCurrentIndex(0 if is_grid else 1)

    def _set_view_mode(self, mode: str) -> None:
        if mode not in ('grid', 'list'):
            return
        self._view_mode = mode
        self._apply_view_mode_ui()
        self.view_mode_changed.emit(mode)
        self._render_views()

    def _compute_grid_cols(self) -> int:
        vp_w = self.grid_scroll.viewport().width()
        win_w = self.window().width() - 96 if self.window() else 1040
        w = max(vp_w, self.width() - 48, win_w if vp_w < 300 else 0)
        return max(2, min(5, w // 236))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._view_mode == 'grid' and self._last_scan:
            cols = self._compute_grid_cols()
            if cols != self._last_grid_cols:
                self._render_grid(self._filtered_entries())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._view_mode == 'grid' and self._last_scan:
            cols = self._compute_grid_cols()
            if cols != self._last_grid_cols:
                self._render_grid(self._filtered_entries())

    def set_game_dir(self, game_dir: str) -> dict[str, Any]:
        if not game_dir or not Path(game_dir).is_dir():
            self.plugin_dir = None
            self.summary_lbl.setText(tr('mod_library.page.summary_lbl.text_aed343'))
            self.notice_card.hide()
            return {}
        self.plugin_dir = (Path(game_dir) / 'plugin').resolve()
        self.plugin_dir.mkdir(parents=True, exist_ok=True)
        (self.plugin_dir / 'mod_library').mkdir(parents=True, exist_ok=True)
        if not self.efmi_edit.text().strip():
            detected = mlm.detect_efmi_mods_dirs(self.root)
            if detected:
                self.efmi_edit.setText(detected[0])
                self.efmi_edit.setCursorPosition(0)
        return self.refresh_library()

    def _refresh_char_filter(self, entries: list[dict[str, Any]]) -> None:
        cur_data = self.char_filter.currentData() if self.char_filter.count() > 0 else ''
        seen: dict[str, int] = {}
        for e in entries:
            c = e['char_display']
            seen[c] = seen.get(c, 0) + 1
        self.char_filter.blockSignals(True)
        self.char_filter.clear()
        self.char_filter.addItem(tr('mod_library.page.char_filter.item_62d56f', p0=(len(entries))), userData='')
        for c_name in sorted(seen.keys()):
            self.char_filter.addItem(f'{c_name} ({seen[c_name]})', userData=c_name)
        idx = 0
        if cur_data:
            for i in range(self.char_filter.count()):
                if self.char_filter.itemData(i) == cur_data:
                    idx = i
                    break
        self.char_filter.setCurrentIndex(idx)
        self.char_filter.blockSignals(False)

    def refresh_library(self) -> dict[str, Any]:
        if self.plugin_dir is None:
            return {}
        self._last_scan = mlm.scan_eff_library(self.root, self.plugin_dir)
        unmanaged = int(self._last_scan.get('unmanaged_in_mods_count') or 0)
        conflicts = int(self._last_scan.get('conflict_count') or 0)
        act_cnt = int(self._last_scan.get('active_count') or 0)
        entries = list(self._last_scan.get('entries') or [])
        self.summary_lbl.setText(tr('mod_library.page.summary_lbl.text_d29290', p0=(len(entries)), p1=(act_cnt)))
        self._refresh_char_filter(entries)

        if (unmanaged > 0 or conflicts > 0) and not self._notice_dismissed:
            if conflicts > 0:
                self.notice_lbl.setText(tr('mod_library.page.notice_lbl.text', p0=(conflicts)))
                self.btn_archive_conflicts.show()
            else:
                self.notice_lbl.setText(tr('mod_library.page.notice_lbl.text_98f91a', p0=(unmanaged)))
                self.btn_archive_conflicts.hide()
            self.notice_card.show()
        else:
            self.notice_card.hide()

        self._render_views()
        if self.efmi_edit.text().strip() and Path(self.efmi_edit.text().strip()).is_dir():
            self.scan_efmi_sources(silent=True)
        return self._last_scan

    def _dismiss_notice(self) -> None:
        self._notice_dismissed = True
        self.notice_card.hide()

    def _filtered_entries(self) -> list[dict[str, Any]]:
        entries = list(self._last_scan.get('entries') or [])
        char_pick = self.char_filter.currentData() if self.char_filter.count() > 0 else ''
        if char_pick:
            entries = [e for e in entries if e['char_display'] == char_pick]
        q = self.search_edit.text().strip().lower()
        if q:
            entries = [
                e for e in entries
                if q in e['folder_name'].lower() or q in e['char_display'].lower() or q in e['char_id'].lower()
            ]
        return entries

    def _render_views(self) -> None:
        entries = self._filtered_entries()
        if self._view_mode == 'grid':
            self._render_grid(entries)
        else:
            self._render_table(entries)

    def _select_folder(self, folder_name: str) -> None:
        self._selected_folder = folder_name
        for fn, card in self._grid_cards.items():
            card.set_selected(fn == folder_name)

    def _on_table_selection_changed(self) -> None:
        sel_rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if sel_rows:
            item = self.table.item(sel_rows[0].row(), 2)
            if item:
                self._selected_folder = item.text()

    def _open_preview_lightbox(self, folder_name: str, prev_path: str) -> None:
        if prev_path and Path(prev_path).is_file():
            dlg = _ImageLightboxDialog(folder_name, prev_path, self)
            dlg.exec()

    def _render_grid(self, entries: list[dict[str, Any]]) -> None:
        # Recreating the lightweight grid host clears all stale row stretches and guarantees
        # QScrollArea computes exact scrollable height with zero overlapping cards.
        old_host = self.grid_scroll.takeWidget()
        if old_host is not None:
            old_host.deleteLater()
        self.grid_host = QWidget(self.grid_scroll)
        self.grid_host.setStyleSheet('background: transparent;')
        self.grid_layout = QGridLayout(self.grid_host)
        self.grid_layout.setContentsMargins(0, 2, 6, 8)
        self.grid_layout.setSpacing(12)
        self._grid_cards.clear()
        cols = self._compute_grid_cols()
        self._last_grid_cols = cols
        for idx, e in enumerate(entries):
            card = _ModGridCard(e, is_selected=(e['folder_name'] == self._selected_folder), parent=self.grid_host)
            card.selected.connect(self._select_folder)
            card.toggle_active.connect(lambda fn, act: self._deactivate_one(fn) if act else self._activate_one(fn))
            card.edit_keys.connect(self._edit_mod_keys)
            card.open_folder.connect(lambda p: QDesktopServices.openUrl(QUrl.fromLocalFile(p)))
            card.delete_mod.connect(self._delete_one)
            card.preview_clicked.connect(self._open_preview_lightbox)
            self.grid_layout.addWidget(card, idx // cols, idx % cols)
            self._grid_cards[e['folder_name']] = card
        for c in range(cols):
            self.grid_layout.setColumnStretch(c, 1)
        rows = (len(entries) + cols - 1) // cols if entries else 0
        self.grid_layout.setRowStretch(rows, 1)
        self.grid_scroll.setWidget(self.grid_host)

    def _render_table(self, entries: list[dict[str, Any]] | None = None) -> None:
        if entries is None:
            entries = self._filtered_entries()
        self.table.setRowCount(len(entries))
        for r, e in enumerate(entries):
            thumb = QLabel()
            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            prev_path = e.get('preview_path') or ''
            pm = _load_cropped_preview(prev_path, 44, 44, top_radius=6)
            if pm is not None:
                thumb.setPixmap(pm)
                thumb.setCursor(Qt.CursorShape.PointingHandCursor)
                thumb.mousePressEvent = lambda ev, fn=e['folder_name'], pp=prev_path: (
                    self._open_preview_lightbox(fn, pp) if ev.button() == Qt.MouseButton.LeftButton else None
                )
            else:
                thumb.setText('-')
                thumb.setStyleSheet('color: #64748B; font-size: 11px;')
            self.table.setCellWidget(r, 0, thumb)

            self.table.setItem(r, 1, QTableWidgetItem(e['char_display']))
            self.table.setItem(r, 2, QTableWidgetItem(e['folder_name']))

            st_txt = tr('mod_library.page.status.active') if e['active'] else (tr('mod_library.page.status.disabled_residue') if e['in_mods'] else tr('mod_library.page.status.standby'))
            st_item = QTableWidgetItem(st_txt)
            if e['active']:
                st_item.setForeground(QColor('#22C55E'))
            self.table.setItem(r, 3, st_item)

            sw_cnt = int(e.get('switch_count') or 0)
            self.table.setItem(r, 4, QTableWidgetItem(f'{sw_cnt}' if sw_cnt else '-'))
            self.table.setItem(r, 5, QTableWidgetItem(f"{e['size_mb']:.1f} MB"))

            cell = QWidget()
            cl = QHBoxLayout(cell)
            cl.setContentsMargins(4, 4, 4, 4)
            cl.setSpacing(5)
            if e['active']:
                btn_tog = PushButton(tr('mod_library.page.btn_tog.text'), cell)
                btn_tog.setFixedHeight(28)
                btn_tog.clicked.connect(lambda _=False, fn=e['folder_name']: self._deactivate_one(fn))
            else:
                btn_tog = PrimaryPushButton(tr('mod_library.page.btn_tog.text_d4e9ca'), cell)
                btn_tog.setFixedHeight(28)
                btn_tog.clicked.connect(lambda _=False, fn=e['folder_name']: self._activate_one(fn))
            cl.addWidget(btn_tog)

            btn_keys = ToolButton(FIF.SETTING, cell)
            btn_keys.setFixedSize(28, 28)
            btn_keys.setEnabled(sw_cnt > 0)
            btn_keys.setToolTip(tr('mod_library.cards.keys_tooltip.enabled') if sw_cnt > 0 else tr('mod_library.cards.keys_tooltip.disabled'))
            btn_keys.clicked.connect(lambda _=False, fn=e['folder_name'], p=e['path']: self._edit_mod_keys(fn, p))
            cl.addWidget(btn_keys)

            btn_open = ToolButton(FIF.FOLDER, cell)
            btn_open.setFixedSize(28, 28)
            btn_open.setToolTip(tr('mod_library.page.btn_open.tooltip'))
            btn_open.clicked.connect(lambda _=False, p=e['path']: QDesktopServices.openUrl(QUrl.fromLocalFile(p)))
            cl.addWidget(btn_open)

            btn_del = ToolButton(FIF.DELETE, cell)
            btn_del.setFixedSize(28, 28)
            btn_del.setToolTip(tr('mod_library.page.btn_del.tooltip'))
            btn_del.clicked.connect(lambda _=False, fn=e['folder_name'], im=bool(e['in_mods']): self._delete_one(fn, im))
            cl.addWidget(btn_del)
            self.table.setCellWidget(r, 6, cell)

    def _open_texture_optimizer(self) -> None:
        entries = list(self._last_scan.get('entries') or [])
        if not entries:
            InfoBar.warning(tr('mod_library.page.open_texture_optimizer.title'), tr('mod_library.page.open_texture_optimizer.content'), duration=3000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        all_dirs = [Path(e['path']) for e in entries]
        sel_dir = None
        if self._selected_folder:
            m = next((e for e in entries if e['folder_name'] == self._selected_folder), None)
            if m:
                sel_dir = Path(m['path'])
        dlg = TextureOptimizeDialog(self.root, all_dirs, sel_dir, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_library()
            InfoBar.success(tr('mod_library.page.open_texture_optimizer.title_5a3d43'), tr('mod_library.page.open_texture_optimizer.content_56ce60'), duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _open_library_dir(self) -> None:
        if not self.plugin_dir:
            return
        lib = self.plugin_dir / 'mod_library'
        lib.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(lib)))

    def import_paths(self, paths: list[Path]) -> None:
        if not self.plugin_dir:
            InfoBar.warning(tr('mod_library.page.import_paths.title'), tr('mod_library.page.import_paths.content'), duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        total_imp: list[Path] = []
        errors: list[str] = []
        for p in paths:
            try:
                total_imp.extend(mlm.import_eff_source(p, self.plugin_dir))
            except Exception as exc:
                errors.append(f'{p.name}: {exc}')
        self.refresh_library()
        if total_imp:
            InfoBar.success(tr('mod_library.page.import_paths.title_ecd174'), tr('mod_library.page.import_paths.content_b4f4f6', p0=(len(total_imp))), duration=3600, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        if errors:
            InfoBar.error(tr('mod_library.page.import_paths.title_98e026'), '；'.join(errors[:2]), duration=5000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _pick_and_import_archive(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            tr('mod_library.page.qfile_dialog.title'),
            str(Path.home() / 'Downloads'),
            'Archives (*.zip *.7z *.rar);;All Files (*.*)',
        )
        if files:
            self.import_paths([Path(f) for f in files])

    def _pick_and_import_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr('mod_library.page.qfile_dialog.title_3a8544'), str(self.root))
        if folder:
            self.import_paths([Path(folder)])

    def _archive_from_mods(self, keep_one_per_char: bool) -> None:
        if not self.plugin_dir:
            return
        res = mlm.archive_mods_to_library(self.root, self.plugin_dir, keep_one_per_char=keep_one_per_char)
        moved = res.get('moved') or []
        failed = res.get('failed') or []
        self.refresh_library()
        if moved:
            InfoBar.success(tr('mod_library.page.archive_from_mods.title'), tr('mod_library.page.archive_from_mods.content', p0=(len(moved))), duration=4000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        if failed:
            InfoBar.warning(tr('mod_library.page.archive_from_mods.title_66f78e'), tr('mod_library.page.archive_from_mods.content_adddee', p0=(len(failed))), duration=4500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _activate_one(self, folder_name: str) -> None:
        if not self.plugin_dir:
            return
        try:
            res = mlm.activate_mod_in_library(self.root, self.plugin_dir, folder_name)
            self.refresh_library()
            extra = tr('mod_library.page.activation_disabled_extra', count=len(res['disabled'])) if res.get('disabled') else ''
            InfoBar.success(tr('mod_library.page.activate_one.title'), f"{res['activated']}{extra}", duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        except Exception as exc:
            InfoBar.error(tr('mod_library.page.activate_one.title_b8a2f0'), str(exc), duration=4500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _deactivate_one(self, folder_name: str) -> None:
        if not self.plugin_dir:
            return
        try:
            moved = mlm.deactivate_mod_to_library(self.plugin_dir, folder_name)
            self.refresh_library()
            InfoBar.success(tr('mod_library.page.deactivate_one.title'), moved, duration=3000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        except Exception as exc:
            InfoBar.error(tr('mod_library.page.deactivate_one.title_fe3a1a'), str(exc), duration=4500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _edit_mod_keys(self, folder_name: str, mod_path: str) -> None:
        dlg = ModKeybindDialog(folder_name, Path(mod_path), self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_library()
            InfoBar.success(tr('mod_library.page.edit_mod_keys.title'), tr('mod_library.page.edit_mod_keys.content', p0=(folder_name)), duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _delete_one(self, folder_name: str, in_mods: bool) -> None:
        if not self.plugin_dir:
            return
        ans = QMessageBox.question(self, tr('mod_library.page.ans.title'), tr('mod_library.page.ans.text', p0=(folder_name)))
        if ans != QMessageBox.StandardButton.Yes:
            return
        try:
            mlm.delete_eff_mod(self.plugin_dir, folder_name, in_mods)
            self.refresh_library()
            InfoBar.success(tr('mod_library.page.delete_one.title'), folder_name, duration=2500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        except Exception as exc:
            InfoBar.error(tr('mod_library.page.delete_one.title_72250c'), str(exc), duration=4500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    # ---- EFMI Mods Auto-Detect & One-Click Convert ----
    def _auto_detect_efmi_dir(self) -> None:
        found = mlm.detect_efmi_mods_dirs(self.root)
        if not found:
            InfoBar.warning(tr('mod_library.page.auto_detect_efmi_dir.title'), tr('mod_library.page.auto_detect_efmi_dir.content'), duration=3600, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        self.efmi_edit.setText(found[0])
        self.efmi_edit.setCursorPosition(0)
        self.efmi_dir_changed.emit(found[0])
        self.scan_efmi_sources()

    def _browse_efmi_dir(self) -> None:
        picked = QFileDialog.getExistingDirectory(self, tr('mod_library.page.qfile_dialog.title_1bc79d'), self.efmi_edit.text().strip() or str(self.root))
        if picked:
            self.efmi_edit.setText(picked)
            self.efmi_edit.setCursorPosition(0)
            self.efmi_dir_changed.emit(picked)
            self.scan_efmi_sources()

    def scan_efmi_sources(self, silent: bool = False) -> list[dict[str, Any]]:
        path_str = self.efmi_edit.text().strip()
        if not path_str or not Path(path_str).is_dir():
            if not silent:
                InfoBar.warning(tr('mod_library.page.scan_efmi_sources.title_226a29'), tr('mod_library.page.scan_efmi_sources.content_d5ec32'), duration=2800, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return []
        existing = {e['folder_name'] for e in (self._last_scan.get('entries') or [])}
        self._efmi_candidates = mlm.scan_efmi_mods_dir(Path(path_str), existing)
        total = len(self._efmi_candidates)
        pending = [c for c in self._efmi_candidates if not c['already_in_library']]
        self.efmi_stat_lbl.setText(tr('mod_library.page.efmi_stat_lbl.text', p0=(len(pending)), p1=(total)))
        self.efmi_pending_changed.emit(len(pending), total)
        if self._efmi_user_toggled is None and len(pending) > 0:
            self.efmi_card.show()
            self.btn_efmi_toggle.setChecked(True)
        if not silent:
            InfoBar.info(tr('mod_library.page.scan_efmi_sources.title'), tr('mod_library.page.scan_efmi_sources.content', p0=(total), p1=(len(pending))), duration=3000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        return self._efmi_candidates

    def _trigger_convert_efmi_mods(self) -> None:
        if not self.plugin_dir:
            InfoBar.warning(tr('mod_library.page.trigger_convert_efmi_mods.title'), tr('mod_library.page.trigger_convert_efmi_mods.content'), duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        if not self.efmi_edit.text().strip():
            self._auto_detect_efmi_dir()
        cands = self.scan_efmi_sources(silent=True)
        if not cands:
            InfoBar.warning(tr('mod_library.page.trigger_convert_efmi_mods.title_f74fe0'), tr('mod_library.page.trigger_convert_efmi_mods.content_d2234e'), duration=3600, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        pending = [c for c in cands if not c['already_in_library']]
        if not pending:
            ans = QMessageBox.question(
                self,
                tr('mod_library.page.ans.title_749ab8'),
                tr('mod_library.page.ans.text_782646', p0=(len(cands))),
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
            to_convert = [c['path'] for c in cands]
        else:
            to_convert = [c['path'] for c in pending]
        lib_dir = str((self.plugin_dir / 'mod_library').resolve())
        self.convert_efmi_mods_requested.emit(to_convert, lib_dir)

    # ---- Drag & Drop ----
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.paths_dropped.emit(paths)

    def refresh_theme(self) -> None:
        self.notice_card.refresh_theme()
        self.efmi_card.refresh_theme()
        for card in self._grid_cards.values():
            card.apply_style()
