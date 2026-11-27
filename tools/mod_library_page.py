"""EFF Mod Library & EFMI Auto-Import Page for Endfield EFF Studio."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QDragEnterEvent, QDropEvent, QKeyEvent, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    FluentIcon as FIF,
    InfoBar,
    InfoBarPosition,
    LineEdit,
    PrimaryPushButton,
    ProgressBar,
    PushButton,
    SearchLineEdit,
    SmoothMode,
    StrongBodyLabel,
    SubtitleLabel,
    TableWidget,
    TitleLabel,
    ToolButton,
    isDarkTheme,
)

import mod_library_manager as mlm
import texture_optimizer as texopt


class _HotkeyRecorderEdit(LineEdit):
    """Click to focus and press any key combo to record a valid EFF hotkey."""

    def keyPressEvent(self, event: QKeyEvent) -> None:
        k = event.key()
        if k in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta, Qt.Key.Key_unknown):
            return
        if k in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            self.clear()
            return
        mods = event.modifiers()
        is_keypad = bool(mods & Qt.KeyboardModifier.KeypadModifier)
        parts: list[str] = []
        if mods & Qt.KeyboardModifier.ControlModifier:
            parts.append('CTRL')
        if mods & Qt.KeyboardModifier.ShiftModifier:
            parts.append('SHIFT')
        if mods & Qt.KeyboardModifier.AltModifier:
            parts.append('ALT')
        key_name = ''
        if Qt.Key.Key_A <= k <= Qt.Key.Key_Z:
            key_name = chr(ord('A') + (k - Qt.Key.Key_A))
        elif Qt.Key.Key_0 <= k <= Qt.Key.Key_9:
            d = chr(ord('0') + (k - Qt.Key.Key_0))
            key_name = f'NUMPAD{d}' if is_keypad else d
        elif Qt.Key.Key_F1 <= k <= Qt.Key.Key_F24:
            key_name = f'F{k - Qt.Key.Key_F1 + 1}'
        else:
            special = {
                Qt.Key.Key_Left: 'LEFT', Qt.Key.Key_Right: 'RIGHT', Qt.Key.Key_Up: 'UP', Qt.Key.Key_Down: 'DOWN',
                Qt.Key.Key_PageUp: 'PAGEUP', Qt.Key.Key_PageDown: 'PAGEDOWN', Qt.Key.Key_Space: 'SPACE',
                Qt.Key.Key_QuoteLeft: 'TILDE', Qt.Key.Key_AsciiTilde: 'TILDE',
            }
            key_name = special.get(k, '')
        if key_name:
            norm = mlm.validate_eff_key_expr('+'.join(parts + [key_name]))
            if norm:
                self.setText(norm)


class ModKeybindDialog(QDialog):
    """In-place editor for an EFF mod's [KeySwitchN] labels and hotkeys (mod.ini / mod.ini.off)."""

    def __init__(self, mod_name: str, mod_path: Path, parent: QWidget | None = None):
        super().__init__(parent)
        self.mod_path = Path(mod_path)
        self.data = mlm.load_eff_mod_switches(self.mod_path)
        self.setWindowTitle(f'编辑按键与显示名 · {mod_name}')
        self.resize(740, 500)
        dark = isDarkTheme()
        self.setStyleSheet(f'QDialog {{ background-color: {"#171A21" if dark else "#F5F7FA"}; }}')

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)

        lay.addWidget(SubtitleLabel(mod_name, self))
        sub = CaptionLabel(
            f"直接修改 {Path(self.data['ini_path']).name if self.data['ini_path'] else 'mod.ini'}，保存后立即生效（无需重新转换） · 按键框支持直接按下组合键录制",
            self,
        )
        sub.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        lay.addWidget(sub)

        self.chk_enabled = QCheckBox('启用此 Mod 的按键切换 (key_switch_enabled=1)', self)
        self.chk_enabled.setChecked(bool(self.data.get('key_switch_enabled', True)))
        lay.addWidget(self.chk_enabled)

        switches = self.data.get('switches') or []
        self.table = TableWidget(self)
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(['开关节', '显示名称 (GUI 按钮文字)', '快捷键 (点击后按键录制)', '档位'])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(40)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(2, 185)
        self.table.setRowCount(len(switches))

        self._row_widgets: list[tuple[str, LineEdit, _HotkeyRecorderEdit]] = []
        for r, sw in enumerate(switches):
            sec_item = QTableWidgetItem(sw['section'])
            sec_item.setFlags(sec_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(r, 0, sec_item)

            lbl_edit = LineEdit(self.table)
            lbl_edit.setText(str(sw.get('label') or ''))
            self.table.setCellWidget(r, 1, lbl_edit)

            key_edit = _HotkeyRecorderEdit(self.table)
            key_edit.setText(str(sw.get('key') or ''))
            key_edit.setPlaceholderText('按下组合键…')
            self.table.setCellWidget(r, 2, key_edit)

            val_item = QTableWidgetItem(str(sw.get('values') or '-'))
            val_item.setFlags(val_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(r, 3, val_item)
            self._row_widgets.append((sw['section'], lbl_edit, key_edit))
        lay.addWidget(self.table, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = PushButton('取消', self)
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)
        btn_save = PrimaryPushButton(FIF.SAVE, '保存到 mod.ini', self)
        btn_save.clicked.connect(self._on_save)
        btns.addWidget(btn_save)
        lay.addLayout(btns)

    def _on_save(self) -> None:
        ini_str = self.data.get('ini_path') or ''
        if not ini_str:
            self.reject()
            return
        edits: dict[str, dict[str, str]] = {}
        for sec, lbl_edit, key_edit in self._row_widgets:
            edits[sec] = {
                'label': lbl_edit.text().strip() or sec,
                'key': key_edit.text().strip(),
            }
        try:
            mlm.save_eff_mod_switches(Path(ini_str), edits, key_switch_enabled=self.chk_enabled.isChecked())
        except Exception as exc:
            QMessageBox.warning(self, '保存失败', str(exc))
            return
        self.accept()


class _TexOptWorker(QThread):
    progress = Signal(int, int, str)
    finished_opt = Signal(dict, str)

    def __init__(self, root: Path, mod_dirs: list[Path], max_dim: int, compress_rgba: bool, backup: bool, parent=None):
        super().__init__(parent)
        self.root = root
        self.mod_dirs = mod_dirs
        self.max_dim = max_dim
        self.compress_rgba = compress_rgba
        self.backup = backup
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            res = texopt.optimize_eff_packages(
                self.root,
                self.mod_dirs,
                max_dim=self.max_dim,
                compress_rgba=self.compress_rgba,
                backup=self.backup,
                progress_cb=lambda d, t, m: self.progress.emit(d, t, m),
                cancel_check=lambda: self._cancel,
            )
            self.finished_opt.emit(res, '')
        except Exception as exc:
            self.finished_opt.emit({}, str(exc))


class TextureOptimizeDialog(QDialog):
    """Optional VRAM / DDS texture optimizer for one mod or the entire Mod Library."""

    def __init__(self, root: Path, all_mod_dirs: list[Path], selected_mod_dir: Path | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.root = root
        self.all_mod_dirs = [Path(p) for p in all_mod_dirs]
        self.selected_mod_dir = Path(selected_mod_dir) if selected_mod_dir else None
        self._worker: _TexOptWorker | None = None
        self.did_modify = False

        self.setWindowTitle('Mod 贴图显存优化 (VRAM 降压)')
        self.resize(620, 380)
        dark = isDarkTheme()
        self.setStyleSheet(f'QDialog {{ background-color: {"#171A21" if dark else "#F5F7FA"}; }}')

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(12)

        lay.addWidget(SubtitleLabel('可选贴图显存优化（缓解多 Mod 爆显存压低 LOD）', self))
        sub = CaptionLabel(
            '很多 Mod 内含 8K (64MB/张) 或未压缩贴图，EFF 运行时常驻显存。缩放到 2K BC7 可将显存占用降低 75%~94%，画质几乎无损。',
            self,
        )
        sub.setWordWrap(True)
        sub.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        lay.addWidget(sub)

        # Scope row
        s_row = QHBoxLayout()
        s_row.addWidget(BodyLabel('优化范围', self))
        s_row.addStretch(1)
        self.scope_combo = ComboBox(self)
        self.scope_combo.setMinimumWidth(340)
        if self.selected_mod_dir is not None:
            self.scope_combo.addItem(f'仅当前选中 Mod（{self.selected_mod_dir.name}）')
        self.scope_combo.addItem(f'整个 Mod 库（全部 {len(self.all_mod_dirs)} 套 Mod）')
        self.scope_combo.currentIndexChanged.connect(self._refresh_estimate)
        s_row.addWidget(self.scope_combo)
        lay.addLayout(s_row)

        # Preset row
        p_row = QHBoxLayout()
        p_row.addWidget(BodyLabel('压缩档位', self))
        p_row.addStretch(1)
        self.preset_combo = ComboBox(self)
        self.preset_combo.setMinimumWidth(340)
        self.preset_combo.addItems([
            '2048px 上限 + BC7（推荐 · 8K→2K 省 94% 显存）',
            '1024px 上限 + BC7（极致省显存 · 适合 8G 显存/多角色）',
            '保持原尺寸 · 仅未压缩 RGBA8 转 BC7',
        ])
        self.preset_combo.currentIndexChanged.connect(self._refresh_estimate)
        p_row.addWidget(self.preset_combo)
        lay.addLayout(p_row)

        self.chk_backup = QCheckBox('备份原贴图到 .orig_textures_backup（允许一键还原，但会额外占磁盘空间）', self)
        self.chk_backup.setChecked(False)
        lay.addWidget(self.chk_backup)

        self.est_card = _Card(self)
        el = QVBoxLayout(self.est_card)
        el.setContentsMargins(14, 10, 14, 10)
        self.est_lbl = BodyLabel('正在统计贴图大小…', self.est_card)
        self.est_lbl.setWordWrap(True)
        el.addWidget(self.est_lbl)
        lay.addWidget(self.est_card)

        self.prog_lbl = CaptionLabel('', self)
        self.prog_lbl.setTextColor(QColor('#525866'), QColor('#94A3B8'))
        self.prog_lbl.hide()
        lay.addWidget(self.prog_lbl)

        self.prog_bar = ProgressBar(self, useAni=False)
        self.prog_bar.setFixedHeight(6)
        self.prog_bar.setRange(0, 100)
        self.prog_bar.hide()
        lay.addWidget(self.prog_bar)

        lay.addStretch(1)

        btns = QHBoxLayout()
        self.btn_restore = PushButton(FIF.HISTORY, '还原已备份原图', self)
        self.btn_restore.clicked.connect(self._on_restore)
        btns.addWidget(self.btn_restore)
        btns.addStretch(1)
        self.btn_close = PushButton('关闭', self)
        self.btn_close.clicked.connect(self._on_close)
        btns.addWidget(self.btn_close)
        self.btn_start = PrimaryPushButton(FIF.PLAY, '开始优化贴图', self)
        self.btn_start.clicked.connect(self._on_start_or_stop)
        btns.addWidget(self.btn_start)
        lay.addLayout(btns)

        self._refresh_estimate()

    def _target_dirs(self) -> list[Path]:
        if self.selected_mod_dir is not None and self.scope_combo.currentIndex() == 0:
            return [self.selected_mod_dir]
        return list(self.all_mod_dirs)

    def _current_preset(self) -> tuple[int, bool]:
        idx = self.preset_combo.currentIndex()
        if idx == 0:
            return 2048, True
        if idx == 1:
            return 1024, True
        return 0, True

    def _refresh_estimate(self) -> None:
        dirs = self._target_dirs()
        max_dim, comp = self._current_preset()
        stat = texopt.analyze_packages(dirs, max_dim=max_dim, compress_rgba=comp)
        if stat['candidate_dds'] > 0:
            self.est_lbl.setText(
                f"扫描 {stat['mod_count']} 套 Mod 共 {stat['total_dds']} 张 DDS，其中 {stat['candidate_dds']} 张可优化：\n"
                f"当前 {stat['before_mb']:.1f} MB → 预计优化后约 {stat['est_after_mb']:.1f} MB（预计可释放约 {stat['est_saved_mb']:.1f} MB 显存与磁盘）"
            )
            self.btn_start.setEnabled(True)
        else:
            self.est_lbl.setText(
                f"扫描 {stat['mod_count']} 套 Mod 共 {stat['total_dds']} 张 DDS：当前档位下所有贴图均已达标，无需重复优化。"
            )
            self.btn_start.setEnabled(False)
        self.btn_restore.setVisible(stat['backup_mods'] > 0)

    def _on_start_or_stop(self) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self.btn_start.setText('正在停止…')
            self.btn_start.setEnabled(False)
            return
        dirs = self._target_dirs()
        max_dim, comp = self._current_preset()
        self.scope_combo.setEnabled(False)
        self.preset_combo.setEnabled(False)
        self.chk_backup.setEnabled(False)
        self.btn_restore.setEnabled(False)
        self.btn_close.setEnabled(False)
        self.btn_start.setText('停止优化')
        self.prog_lbl.setText('正在启动 texconv 并发优化…')
        self.prog_lbl.show()
        self.prog_bar.setValue(0)
        self.prog_bar.show()

        self._worker = _TexOptWorker(self.root, dirs, max_dim, comp, self.chk_backup.isChecked(), self)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_opt.connect(self._on_finished)
        self._worker.start()

    def _on_progress(self, done: int, total: int, msg: str) -> None:
        pct = int(done * 100 / max(1, total))
        self.prog_bar.setValue(pct)
        self.prog_lbl.setText(f'[{done}/{total}] ({pct}%) {msg}')

    def _on_finished(self, res: dict[str, Any], err: str) -> None:
        self.scope_combo.setEnabled(True)
        self.preset_combo.setEnabled(True)
        self.chk_backup.setEnabled(True)
        self.btn_restore.setEnabled(True)
        self.btn_close.setEnabled(True)
        self.btn_start.setText('开始优化贴图')
        if err:
            QMessageBox.warning(self, '贴图优化失败', err)
        else:
            if int(res.get('optimized') or 0) > 0:
                self.did_modify = True
            QMessageBox.information(
                self,
                '贴图优化完成',
                f"已优化 {res.get('optimized', 0)} 张贴图（失败 {res.get('failed', 0)} 张）\n"
                f"体积变化：{res.get('before_mb', 0):.1f} MB → {res.get('after_mb', 0):.1f} MB（共节省 {res.get('saved_mb', 0):.1f} MB 显存与磁盘）",
            )
        self._refresh_estimate()

    def _on_restore(self) -> None:
        dirs = self._target_dirs()
        res = texopt.restore_texture_backups(dirs)
        if res['restored_files'] > 0:
            self.did_modify = True
            QMessageBox.information(self, '已还原原图', f"已还原 {res['restored_mods']} 套 Mod 共 {res['restored_files']} 张原始贴图。")
        self._refresh_estimate()

    def _on_close(self) -> None:
        if self._worker and self._worker.isRunning():
            return
        self.accept() if self.did_modify else self.reject()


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

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 16, 24, 18)
        lay.setSpacing(12)

        # Header
        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        t_col.addWidget(TitleLabel('EFF Mod 库管理', self))
        self.sub_lbl = CaptionLabel('支持直接拖入 EFF 压缩包(.zip/.7z)或文件夹收录到 plugin\\mod_library，配合游戏内 F9 切换器使用', self)
        self.sub_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        t_col.addWidget(self.sub_lbl)
        hdr.addLayout(t_col, 1)

        btn_refresh = PushButton(FIF.SYNC, '刷新', self)
        btn_refresh.clicked.connect(self.refresh_library)
        hdr.addWidget(btn_refresh)

        btn_texopt = PushButton(FIF.SPEED_HIGH, '贴图显存优化', self)
        btn_texopt.setToolTip('将 8K/4K 或未压缩贴图可选缩放为 2K/1K BC7，大幅降低多 Mod 显存占用')
        btn_texopt.clicked.connect(self._open_texture_optimizer)
        hdr.addWidget(btn_texopt)

        btn_open_lib = PushButton(FIF.FOLDER, '打开 mod_library', self)
        btn_open_lib.clicked.connect(self._open_library_dir)
        hdr.addWidget(btn_open_lib)

        btn_imp_zip = PushButton(FIF.ADD, '导入压缩包', self)
        btn_imp_zip.clicked.connect(self._pick_and_import_archive)
        hdr.addWidget(btn_imp_zip)

        btn_imp_dir = PrimaryPushButton(FIF.FOLDER_ADD, '导入 EFF 文件夹', self)
        btn_imp_dir.clicked.connect(self._pick_and_import_folder)
        hdr.addWidget(btn_imp_dir)
        lay.addLayout(hdr)

        # Startup/Live banner for unorganized folders inside plugin/mods/
        self.notice_card = _Card(self, accent='warn')
        n_lay = QHBoxLayout(self.notice_card)
        n_lay.setContentsMargins(14, 10, 14, 10)
        n_lay.setSpacing(8)
        self.notice_lbl = BodyLabel('', self.notice_card)
        self.notice_lbl.setWordWrap(True)
        n_lay.addWidget(self.notice_lbl, 1)
        self.btn_archive_conflicts = PushButton(FIF.SYNC, '仅收纳冲突项', self.notice_card)
        self.btn_archive_conflicts.clicked.connect(lambda: self._archive_from_mods(keep_one_per_char=True))
        n_lay.addWidget(self.btn_archive_conflicts)
        self.btn_archive_all = PrimaryPushButton(FIF.MOVE, '一键归纳到 mod_library', self.notice_card)
        self.btn_archive_all.clicked.connect(lambda: self._archive_from_mods(keep_one_per_char=False))
        n_lay.addWidget(self.btn_archive_all)
        btn_dismiss = ToolButton(FIF.CLOSE, self.notice_card)
        btn_dismiss.setToolTip('本次忽略提示')
        btn_dismiss.clicked.connect(self._dismiss_notice)
        n_lay.addWidget(btn_dismiss)
        self.notice_card.hide()
        lay.addWidget(self.notice_card)

        # EFMI Mods auto-detect & one-click batch convert card
        self.efmi_card = _Card(self)
        e_lay = QVBoxLayout(self.efmi_card)
        e_lay.setContentsMargins(14, 10, 14, 10)
        e_lay.setSpacing(8)

        e_top = QHBoxLayout()
        e_top.addWidget(StrongBodyLabel('从 EFMI / XXMI Mods 目录一键转化并收录到 mod_library', self.efmi_card))
        e_top.addStretch(1)
        self.efmi_stat_lbl = CaptionLabel('未扫描', self.efmi_card)
        self.efmi_stat_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        e_top.addWidget(self.efmi_stat_lbl)
        e_lay.addLayout(e_top)

        e_row = QHBoxLayout()
        e_row.setSpacing(8)
        self.efmi_edit = LineEdit(self.efmi_card)
        self.efmi_edit.setPlaceholderText('自动探测 XXMI Launcher\\EFMI\\Mods 或手动选择 EFMI Mods 根目录…')
        saved_efmi = str(settings.get('efmi_mods_dir') or '')
        if saved_efmi:
            self.efmi_edit.setText(saved_efmi)
            self.efmi_edit.setCursorPosition(0)
        e_row.addWidget(self.efmi_edit, 1)

        btn_auto_efmi = PushButton(FIF.SEARCH, '自动探测', self.efmi_card)
        btn_auto_efmi.clicked.connect(self._auto_detect_efmi_dir)
        e_row.addWidget(btn_auto_efmi)

        btn_browse_efmi = PushButton(FIF.FOLDER, '浏览', self.efmi_card)
        btn_browse_efmi.clicked.connect(self._browse_efmi_dir)
        e_row.addWidget(btn_browse_efmi)

        btn_scan_efmi = PushButton(FIF.SYNC, '扫描', self.efmi_card)
        btn_scan_efmi.clicked.connect(self.scan_efmi_sources)
        e_row.addWidget(btn_scan_efmi)

        self.btn_convert_efmi = PrimaryPushButton(FIF.PLAY, '一键转化并收录', self.efmi_card)
        self.btn_convert_efmi.clicked.connect(self._trigger_convert_efmi_mods)
        e_row.addWidget(self.btn_convert_efmi)
        e_lay.addLayout(e_row)
        lay.addWidget(self.efmi_card)

        # Search + summary bar
        bar = QHBoxLayout()
        self.search_edit = SearchLineEdit(self)
        self.search_edit.setPlaceholderText('搜索角色名或 Mod 名称…（也可直接拖拽 .zip/.7z/文件夹到此处导入）')
        self.search_edit.textChanged.connect(self._render_table)
        bar.addWidget(self.search_edit, 1)

        self.summary_lbl = CaptionLabel('等待探测游戏目录…', self)
        self.summary_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        bar.addWidget(self.summary_lbl)
        lay.addLayout(bar)

        # Mod Library Table
        self.table = TableWidget(self)
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels(['预览', '角色', 'Mod 名称', '状态', '开关', '大小', '操作'])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(54)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 62)
        self.table.setColumnWidth(6, 250)
        delegate = getattr(self.table, 'scrollDelagate', None) or getattr(self.table, 'scrollDelegate', None)
        if delegate is not None:
            for attr in ('verticalSmoothScroll', 'horizonSmoothScroll'):
                eng = getattr(delegate, attr, None)
                if eng is not None and hasattr(eng, 'setSmoothMode'):
                    eng.setSmoothMode(SmoothMode.NO_SMOOTH)
        lay.addWidget(self.table, 1)

    def set_game_dir(self, game_dir: str) -> dict[str, Any]:
        if not game_dir or not Path(game_dir).is_dir():
            self.plugin_dir = None
            self.summary_lbl.setText('未检测到终末地游戏目录，请先在「依赖与下载」页指定 Endfield.exe 目录')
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

    def refresh_library(self) -> dict[str, Any]:
        if self.plugin_dir is None:
            return {}
        self._last_scan = mlm.scan_eff_library(self.root, self.plugin_dir)
        in_mods = int(self._last_scan.get('in_mods_count') or 0)
        conflicts = int(self._last_scan.get('conflict_count') or 0)
        lib_cnt = int(self._last_scan.get('library_count') or 0)
        act_cnt = int(self._last_scan.get('active_count') or 0)
        total = len(self._last_scan.get('entries') or [])
        self.summary_lbl.setText(f'共 {total} 套 EFF Mod（生效中 {act_cnt} · mod_library 待命 {lib_cnt}）')

        if in_mods > 0 and not self._notice_dismissed:
            if conflicts > 0:
                self.notice_lbl.setText(
                    f'检测到 plugin\\mods 中已有 {in_mods} 个 EFF 文件夹（存在 {conflicts} 项同角色冲突），建议归纳到 mod_library 交由游戏内 F9 切换器统一管理。'
                )
                self.btn_archive_conflicts.show()
            else:
                self.notice_lbl.setText(
                    f'检测到 plugin\\mods 中已有 {in_mods} 个 EFF 文件夹，可一键归纳到 mod_library 统一管理（归档后可在游戏内按 F9 随时切换）。'
                )
                self.btn_archive_conflicts.hide()
            self.notice_card.show()
        else:
            self.notice_card.hide()

        self._render_table()
        if self.efmi_edit.text().strip() and Path(self.efmi_edit.text().strip()).is_dir():
            self.scan_efmi_sources(silent=True)
        return self._last_scan

    def _dismiss_notice(self) -> None:
        self._notice_dismissed = True
        self.notice_card.hide()

    def _render_table(self) -> None:
        entries = list(self._last_scan.get('entries') or [])
        q = self.search_edit.text().strip().lower()
        if q:
            entries = [
                e for e in entries
                if q in e['folder_name'].lower() or q in e['char_display'].lower() or q in e['char_id'].lower()
            ]
        self.table.setRowCount(len(entries))
        for r, e in enumerate(entries):
            # Col 0: preview thumbnail
            thumb = QLabel()
            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            prev_path = e.get('preview_path') or ''
            if prev_path and Path(prev_path).is_file():
                pm = QPixmap(prev_path)
                if not pm.isNull():
                    thumb.setPixmap(pm.scaled(46, 46, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
            else:
                thumb.setText('无图')
                thumb.setStyleSheet('color: #64748B; font-size: 11px;')
            self.table.setCellWidget(r, 0, thumb)

            self.table.setItem(r, 1, QTableWidgetItem(e['char_display']))
            self.table.setItem(r, 2, QTableWidgetItem(e['folder_name']))

            st_txt = '● 生效中 (mods)' if e['active'] else ('停用残留 (mods)' if e['in_mods'] else '○ 库中待命')
            st_item = QTableWidgetItem(st_txt)
            if e['active']:
                st_item.setForeground(QColor('#22C55E'))
            self.table.setItem(r, 3, st_item)

            sw_cnt = int(e.get('switch_count') or 0)
            self.table.setItem(r, 4, QTableWidgetItem(f'{sw_cnt} 个' if sw_cnt else '-'))
            self.table.setItem(r, 5, QTableWidgetItem(f"{e['size_mb']:.1f} MB"))

            # Action buttons cell
            cell = QWidget()
            cl = QHBoxLayout(cell)
            cl.setContentsMargins(4, 4, 4, 4)
            cl.setSpacing(6)
            if e['active']:
                btn_tog = PushButton('停用', cell)
                btn_tog.setFixedHeight(28)
                btn_tog.clicked.connect(lambda _=False, fn=e['folder_name']: self._deactivate_one(fn))
            else:
                btn_tog = PrimaryPushButton('启用', cell)
                btn_tog.setFixedHeight(28)
                btn_tog.clicked.connect(lambda _=False, fn=e['folder_name']: self._activate_one(fn))
            cl.addWidget(btn_tog)

            btn_keys = PushButton('按键', cell)
            btn_keys.setFixedHeight(28)
            btn_keys.setEnabled(sw_cnt > 0)
            btn_keys.setToolTip('编辑该 Mod 的开关显示名与快捷键' if sw_cnt > 0 else '该 Mod 无部件开关')
            btn_keys.clicked.connect(lambda _=False, fn=e['folder_name'], p=e['path']: self._edit_mod_keys(fn, p))
            cl.addWidget(btn_keys)

            btn_open = ToolButton(FIF.FOLDER, cell)
            btn_open.setFixedSize(28, 28)
            btn_open.setToolTip('打开文件夹')
            btn_open.clicked.connect(lambda _=False, p=e['path']: QDesktopServices.openUrl(QUrl.fromLocalFile(p)))
            cl.addWidget(btn_open)

            btn_del = ToolButton(FIF.DELETE, cell)
            btn_del.setFixedSize(28, 28)
            btn_del.setToolTip('删除该 Mod')
            btn_del.clicked.connect(lambda _=False, fn=e['folder_name'], im=bool(e['in_mods']): self._delete_one(fn, im))
            cl.addWidget(btn_del)
            self.table.setCellWidget(r, 6, cell)

    def _open_texture_optimizer(self) -> None:
        entries = list(self._last_scan.get('entries') or [])
        if not entries:
            InfoBar.warning('暂无可优化的 Mod', '请先收录 EFF Mod 到 mod_library 或指定游戏目录。', duration=3000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        all_dirs = [Path(e['path']) for e in entries]
        sel_dir = None
        sel_rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if sel_rows:
            row_idx = sel_rows[0].row()
            name_item = self.table.item(row_idx, 2)
            if name_item:
                m = next((e for e in entries if e['folder_name'] == name_item.text()), None)
                if m:
                    sel_dir = Path(m['path'])
        dlg = TextureOptimizeDialog(self.root, all_dirs, sel_dir, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_library()
            InfoBar.success('贴图优化完成', '已刷新 Mod 库体积统计。', duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _open_library_dir(self) -> None:
        if not self.plugin_dir:
            return
        lib = self.plugin_dir / 'mod_library'
        lib.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(lib)))

    def import_paths(self, paths: list[Path]) -> None:
        if not self.plugin_dir:
            InfoBar.warning('未指定游戏目录', '请先在「依赖与下载」页指定终末地游戏目录。', duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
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
            InfoBar.success('已收录到 mod_library', f'成功导入 {len(total_imp)} 套 EFF Mod（可在游戏内按 F9 启用）', duration=3600, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        if errors:
            InfoBar.error('部分导入失败', '；'.join(errors[:2]), duration=5000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _pick_and_import_archive(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            '选择 EFF Mod 压缩包',
            str(Path.home() / 'Downloads'),
            'Archives (*.zip *.7z *.rar);;All Files (*.*)',
        )
        if files:
            self.import_paths([Path(f) for f in files])

    def _pick_and_import_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, '选择 EFF Mod 文件夹', str(self.root))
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
            InfoBar.success('已归纳到 mod_library', f'已归档 {len(moved)} 个 Mod（mod.ini 已设为待命，游戏内按 F9 随时启用）', duration=4000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        if failed:
            InfoBar.warning('部分文件夹被占用', f'{len(failed)} 个文件夹移动失败（请先关闭游戏后重试）', duration=4500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _activate_one(self, folder_name: str) -> None:
        if not self.plugin_dir:
            return
        try:
            res = mlm.activate_mod_in_library(self.root, self.plugin_dir, folder_name)
            self.refresh_library()
            extra = f"（已自动停用同角色旧 Mod {len(res['disabled'])} 套）" if res.get('disabled') else ''
            InfoBar.success('已启用 Mod', f"{res['activated']}{extra}", duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        except Exception as exc:
            InfoBar.error('启用失败', str(exc), duration=4500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _deactivate_one(self, folder_name: str) -> None:
        if not self.plugin_dir:
            return
        try:
            moved = mlm.deactivate_mod_to_library(self.plugin_dir, folder_name)
            self.refresh_library()
            InfoBar.success('已停用并移回 mod_library', moved, duration=3000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        except Exception as exc:
            InfoBar.error('停用失败', str(exc), duration=4500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _edit_mod_keys(self, folder_name: str, mod_path: str) -> None:
        dlg = ModKeybindDialog(folder_name, Path(mod_path), self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_library()
            InfoBar.success('按键设置已保存', f'{folder_name} 的开关名称与热键已写入 INI', duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _delete_one(self, folder_name: str, in_mods: bool) -> None:
        if not self.plugin_dir:
            return
        ans = QMessageBox.question(self, '确认删除 Mod', f'确定永久删除 “{folder_name}” 吗？此操作不可撤销。')
        if ans != QMessageBox.StandardButton.Yes:
            return
        try:
            mlm.delete_eff_mod(self.plugin_dir, folder_name, in_mods)
            self.refresh_library()
            InfoBar.success('已删除', folder_name, duration=2500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        except Exception as exc:
            InfoBar.error('删除失败', str(exc), duration=4500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    # ---- EFMI Mods Auto-Detect & One-Click Convert ----
    def _auto_detect_efmi_dir(self) -> None:
        found = mlm.detect_efmi_mods_dirs(self.root)
        if not found:
            InfoBar.warning('未自动找到 EFMI Mods 目录', '请点击“浏览”手动选择 XXMI Launcher\\EFMI\\Mods 目录。', duration=3600, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        self.efmi_edit.setText(found[0])
        self.efmi_edit.setCursorPosition(0)
        self.efmi_dir_changed.emit(found[0])
        self.scan_efmi_sources()

    def _browse_efmi_dir(self) -> None:
        picked = QFileDialog.getExistingDirectory(self, '选择 EFMI / XXMI Mods 目录', self.efmi_edit.text().strip() or str(self.root))
        if picked:
            self.efmi_edit.setText(picked)
            self.efmi_edit.setCursorPosition(0)
            self.efmi_dir_changed.emit(picked)
            self.scan_efmi_sources()

    def scan_efmi_sources(self, silent: bool = False) -> list[dict[str, Any]]:
        path_str = self.efmi_edit.text().strip()
        if not path_str or not Path(path_str).is_dir():
            if not silent:
                InfoBar.warning('路径无效', '请先选择有效的 EFMI Mods 目录。', duration=2800, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return []
        existing = {e['folder_name'] for e in (self._last_scan.get('entries') or [])}
        self._efmi_candidates = mlm.scan_efmi_mods_dir(Path(path_str), existing)
        total = len(self._efmi_candidates)
        pending = [c for c in self._efmi_candidates if not c['already_in_library']]
        self.efmi_stat_lbl.setText(f'已发现 {total} 个 EFMI Mod · {len(pending)} 个未收录 / {total - len(pending)} 个已在库中')
        if not silent:
            InfoBar.info('EFMI Mods 扫描完成', f'共发现 {total} 个可转换 Mod，其中 {len(pending)} 个尚未收录到 mod_library。', duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        return self._efmi_candidates

    def _trigger_convert_efmi_mods(self) -> None:
        if not self.plugin_dir:
            InfoBar.warning('未指定游戏目录', '请先在「依赖与下载」页指定终末地游戏目录。', duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        if not self.efmi_edit.text().strip():
            self._auto_detect_efmi_dir()
        cands = self.scan_efmi_sources(silent=True)
        if not cands:
            InfoBar.warning('未发现可转换的 EFMI Mod', '请确认 EFMI Mods 目录下包含含 INI 的角色 Mod 文件夹。', duration=3600, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        pending = [c for c in cands if not c['already_in_library']]
        if not pending:
            ans = QMessageBox.question(
                self,
                '全部已在库中',
                f'扫描到的 {len(cands)} 个 EFMI Mod 均已收录在 mod_library 中，是否全部重新转化覆盖？',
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
