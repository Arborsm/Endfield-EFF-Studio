"""EFF Mod Library & EFMI Auto-Import Page for Endfield EFF Studio."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QRectF, Qt, QThread, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QKeyEvent,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    Action,
    BodyLabel,
    CaptionLabel,
    ComboBox,
    FluentIcon as FIF,
    InfoBar,
    InfoBarPosition,
    LineEdit,
    PrimaryDropDownPushButton,
    PrimaryPushButton,
    ProgressBar,
    PushButton,
    RoundMenu,
    SearchLineEdit,
    SmoothMode,
    StrongBodyLabel,
    SubtitleLabel,
    TableWidget,
    TitleLabel,
    TogglePushButton,
    ToggleToolButton,
    ToolButton,
    isDarkTheme,
)

import studio.core.mod_library.manager as mlm
import studio.core.texture_optimizer as texopt

_PREVIEW_CACHE: dict[tuple[str, int, int, int], QPixmap] = {}


def _load_cropped_preview(path_str: str, w: int, h: int, top_radius: int = 8, dpr: float = 1.0) -> QPixmap | None:
    if not path_str:
        return None
    p = Path(path_str)
    if not p.is_file():
        return None
    scale_i = max(100, int(round(max(1.0, dpr) * 100)))
    key = (path_str, w, h, scale_i)
    cached = _PREVIEW_CACHE.get(key)
    if cached is not None:
        return cached
    src = QPixmap(path_str)
    if src.isNull():
        return None
    pw = max(1, int(round(w * max(1.0, dpr))))
    ph = max(1, int(round(h * max(1.0, dpr))))
    scaled = src.scaled(pw, ph, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    x = max(0, (scaled.width() - pw) // 2)
    # Upper-center framing keeps character faces/torsos cleanly visible for both portrait & landscape previews
    y = max(0, int((scaled.height() - ph) * 0.16))
    cropped = scaled.copy(x, y, pw, ph)
    out = QPixmap(pw, ph)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    clip = QPainterPath()
    r = top_radius * max(1.0, dpr)
    if r > 0:
        clip.addRoundedRect(QRectF(0, 0, pw, ph + r), r, r)
    else:
        clip.addRect(QRectF(0, 0, pw, ph))
    painter.setClipPath(clip)
    painter.drawPixmap(0, 0, cropped)
    painter.end()
    out.setDevicePixelRatio(max(1.0, dpr))
    _PREVIEW_CACHE[key] = out
    return out


class _ImageLightboxDialog(QDialog):
    """Click-to-zoom preview dialog for a Mod's preview image."""

    def __init__(self, title: str, img_path: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(820, 620)
        dark = isDarkTheme()
        self.setStyleSheet(f'QDialog {{ background-color: {"#111318" if dark else "#F3F5F9"}; }}')
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lbl = QLabel(self)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pm = QPixmap(img_path)
        if not pm.isNull():
            lbl.setPixmap(pm.scaled(780, 560, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        lay.addWidget(lbl, 1)

    def mousePressEvent(self, event) -> None:
        self.accept()


class _ModGridCard(QFrame):
    """Compact high-FPS visual Mod card for Grid View."""

    selected = Signal(str)
    toggle_active = Signal(str, bool)  # (folder_name, currently_active)
    edit_keys = Signal(str, str)       # (folder_name, path)
    open_folder = Signal(str)
    delete_mod = Signal(str, bool)     # (folder_name, in_mods)
    preview_clicked = Signal(str, str) # (folder_name, preview_path)

    def __init__(self, entry: dict[str, Any], is_selected: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.entry = entry
        self._selected = is_selected
        self.setObjectName('ModGridCard')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumWidth(210)
        self.setFixedHeight(258)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 10)
        lay.setSpacing(8)

        # Cover preview box with balanced 4:3 framing (zero aspect-ratio stretching)
        cover = QFrame(self)
        cover.setFixedHeight(168)
        cover.setObjectName('ModCover')
        cover_lay = QVBoxLayout(cover)
        cover_lay.setContentsMargins(8, 8, 8, 8)
        cover_lay.setSpacing(0)

        self.thumb_lbl = QLabel(cover)
        self.thumb_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_lbl.setScaledContents(False)
        self.thumb_lbl.setGeometry(0, 0, 236, 168)
        self._prev_path = str(entry.get('preview_path') or '')
        if self._prev_path and Path(self._prev_path).is_file():
            self.thumb_lbl.setCursor(Qt.CursorShape.PointingHandCursor)
            self.thumb_lbl.mousePressEvent = lambda e, fn=entry['folder_name'], pp=self._prev_path: (
                self.preview_clicked.emit(fn, pp) if e.button() == Qt.MouseButton.LeftButton else None
            )
        else:
            self._prev_path = ''
            self.thumb_lbl.setText('无预览')
            self.thumb_lbl.setStyleSheet('color: #64748B; font-size: 12px;')
        self._cover = cover
        self._last_cover_size = (0, 0)
        self._update_cover_pixmap(236, 168)

        # Overlay pills on top of cover
        top_pills = QHBoxLayout()
        top_pills.setContentsMargins(0, 0, 0, 0)
        char_pill = QLabel(entry['char_display'], cover)
        char_pill.setStyleSheet(
            'QLabel { background: rgba(15, 23, 42, 0.78); color: #F8FAFC; '
            'border-radius: 6px; padding: 2px 7px; font-size: 11px; font-weight: 600; }'
        )
        top_pills.addWidget(char_pill)
        top_pills.addStretch(1)
        if entry.get('active'):
            act_pill = QLabel('● 生效中', cover)
            act_pill.setStyleSheet(
                'QLabel { background: rgba(21, 128, 61, 0.90); color: #ECFDF5; '
                'border-radius: 6px; padding: 2px 7px; font-size: 11px; font-weight: 600; }'
            )
            top_pills.addWidget(act_pill)
        cover_lay.addLayout(top_pills)
        cover_lay.addStretch(1)
        lay.addWidget(cover)

        # Body (name + compact meta)
        body = QVBoxLayout()
        body.setContentsMargins(10, 0, 10, 0)
        body.setSpacing(3)

        name_lbl = QLabel(entry['folder_name'], self)
        name_lbl.setToolTip(entry['folder_name'])
        name_lbl.setFont(QFont('Microsoft YaHei UI', 9, QFont.Weight.DemiBold))
        name_lbl.setMaximumHeight(20)
        self._name_lbl = name_lbl
        body.addWidget(name_lbl)

        sw_cnt = int(entry.get('switch_count') or 0)
        meta_parts = [f"{entry['size_mb']:.1f} MB"]
        if sw_cnt > 0:
            meta_parts.append(f'{sw_cnt} 开关')
        meta_lbl = CaptionLabel(' · '.join(meta_parts), self)
        meta_lbl.setTextColor(QColor('#64748B'), QColor('#94A3B8'))
        body.addWidget(meta_lbl)
        lay.addLayout(body)

        # Action footer
        foot = QHBoxLayout()
        foot.setContentsMargins(10, 0, 10, 0)
        foot.setSpacing(5)
        if entry.get('active'):
            btn_tog = PushButton('停用', self)
            btn_tog.setFixedHeight(28)
        else:
            btn_tog = PrimaryPushButton('启用', self)
            btn_tog.setFixedHeight(28)
        btn_tog.clicked.connect(lambda: self.toggle_active.emit(entry['folder_name'], bool(entry.get('active'))))
        foot.addWidget(btn_tog, 1)

        btn_keys = ToolButton(FIF.SETTING, self)
        btn_keys.setFixedSize(28, 28)
        btn_keys.setEnabled(sw_cnt > 0)
        btn_keys.setToolTip('按键设置' if sw_cnt > 0 else '无部件开关')
        btn_keys.clicked.connect(lambda: self.edit_keys.emit(entry['folder_name'], entry['path']))
        foot.addWidget(btn_keys)

        btn_open = ToolButton(FIF.FOLDER, self)
        btn_open.setFixedSize(28, 28)
        btn_open.setToolTip('打开文件夹')
        btn_open.clicked.connect(lambda: self.open_folder.emit(entry['path']))
        foot.addWidget(btn_open)

        btn_del = ToolButton(FIF.DELETE, self)
        btn_del.setFixedSize(28, 28)
        btn_del.setToolTip('删除')
        btn_del.clicked.connect(lambda: self.delete_mod.emit(entry['folder_name'], bool(entry.get('in_mods'))))
        foot.addWidget(btn_del)
        lay.addLayout(foot)

        self.apply_style()

    def _update_cover_pixmap(self, w: int, h: int) -> None:
        if not self._prev_path or w <= 10 or h <= 10:
            return
        if (w, h) == self._last_cover_size:
            return
        self._last_cover_size = (w, h)
        dpr = float(self.devicePixelRatioF()) if hasattr(self, 'devicePixelRatioF') else 1.0
        pm = _load_cropped_preview(self._prev_path, w, h, top_radius=9, dpr=dpr)
        if pm is not None:
            self.thumb_lbl.setPixmap(pm)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        cw, ch = self._cover.width(), self._cover.height()
        self.thumb_lbl.setGeometry(0, 0, cw, ch)
        self._update_cover_pixmap(cw, ch)

    def set_selected(self, sel: bool) -> None:
        if self._selected != sel:
            self._selected = sel
            self.apply_style()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.selected.emit(self.entry['folder_name'])
        super().mousePressEvent(event)

    def apply_style(self) -> None:
        dark = isDarkTheme()
        bg = '#1C2029' if dark else '#FFFFFF'
        cover_bg = '#141820' if dark else '#EEF2F7'
        if self._selected:
            bd = '#3B82F6'
            bw = '2px'
        elif self.entry.get('active'):
            bd = '#22C55E'
            bw = '1.5px'
        else:
            bd = '#2B3140' if dark else '#E3E7F0'
            bw = '1px'
        self.setStyleSheet(f"""
            QFrame#ModGridCard {{
                background-color: {bg};
                border: {bw} solid {bd};
                border-radius: 10px;
            }}
            QFrame#ModCover {{
                background-color: {cover_bg};
                border-top-left-radius: 9px;
                border-top-right-radius: 9px;
                border: none;
            }}
        """)
        self._name_lbl.setStyleSheet(
            f"color: {'#F1F5F9' if dark else '#111827'}; background: transparent; border: none;"
        )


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
        sub = CaptionLabel('点击按键框按组合键录制，保存即生效', self)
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

    def __init__(self, root: Path, mod_dirs: list[Path], max_dim: int, compress_rgba: bool, half_step: bool, backup: bool, parent=None):
        super().__init__(parent)
        self.root = root
        self.mod_dirs = mod_dirs
        self.max_dim = max_dim
        self.compress_rgba = compress_rgba
        self.half_step = half_step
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
                half_step=self.half_step,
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

        lay.addWidget(SubtitleLabel('贴图显存优化', self))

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
            '4K 上限 (4096px · BC7，适合拼接大图)',
            '智能半降 (8K→4K / 4K→2K · BC7)',
            '2K 上限 (2048px · BC7)',
            '1K 上限 (1024px · BC7)',
            '仅压未压缩 RGBA8 → BC7',
        ])
        self.preset_combo.currentIndexChanged.connect(self._refresh_estimate)
        p_row.addWidget(self.preset_combo)
        lay.addLayout(p_row)

        self.chk_backup = QCheckBox('备份原图（支持一键还原）', self)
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

    def _current_preset(self) -> tuple[int, bool, bool]:
        """Return (max_dim, compress_rgba, half_step)."""
        idx = self.preset_combo.currentIndex()
        return (
            (4096, True, False),
            (0, True, True),
            (2048, True, False),
            (1024, True, False),
            (0, True, False),
        )[idx]

    def _refresh_estimate(self) -> None:
        dirs = self._target_dirs()
        max_dim, comp, half_step = self._current_preset()
        stat = texopt.analyze_packages(dirs, max_dim=max_dim, compress_rgba=comp, half_step=half_step)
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
        max_dim, comp, half_step = self._current_preset()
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

        self._worker = _TexOptWorker(self.root, dirs, max_dim, comp, half_step, self.chk_backup.isChecked(), self)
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
        hdr.addWidget(TitleLabel('Mod 库', self))
        self.summary_lbl = CaptionLabel('等待探测游戏目录', self)
        self.summary_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        hdr.addWidget(self.summary_lbl)
        hdr.addStretch(1)

        btn_texopt = PushButton(FIF.SPEED_HIGH, '贴图优化', self)
        btn_texopt.setFixedHeight(34)
        btn_texopt.setToolTip('贴图显存优化 (VRAM)')
        btn_texopt.clicked.connect(self._open_texture_optimizer)
        hdr.addWidget(btn_texopt)

        self.btn_efmi_toggle = TogglePushButton(FIF.DOWNLOAD, 'EFMI 转库', self)
        self.btn_efmi_toggle.setFixedHeight(34)
        self.btn_efmi_toggle.setToolTip('从 EFMI Mods 目录批量转库')
        self.btn_efmi_toggle.clicked.connect(self._toggle_efmi_bar)
        hdr.addWidget(self.btn_efmi_toggle)

        btn_open_lib = ToolButton(FIF.FOLDER, self)
        btn_open_lib.setFixedSize(34, 34)
        btn_open_lib.setToolTip('打开 mod_library 目录')
        btn_open_lib.clicked.connect(self._open_library_dir)
        hdr.addWidget(btn_open_lib)

        btn_refresh = ToolButton(FIF.SYNC, self)
        btn_refresh.setFixedSize(34, 34)
        btn_refresh.setToolTip('刷新 Mod 库')
        btn_refresh.clicked.connect(self.refresh_library)
        hdr.addWidget(btn_refresh)

        self.btn_import = PrimaryDropDownPushButton(FIF.ADD, '导入', self)
        self.btn_import.setFixedHeight(34)
        imp_menu = RoundMenu(parent=self)
        imp_menu.addAction(Action(FIF.ZIP_FOLDER if hasattr(FIF, 'ZIP_FOLDER') else FIF.ADD, '导入压缩包 (.zip / .7z / .rar)', triggered=self._pick_and_import_archive))
        imp_menu.addAction(Action(FIF.FOLDER_ADD, '导入 Mod 文件夹', triggered=self._pick_and_import_folder))
        imp_menu.addSeparator()
        imp_menu.addAction(Action(FIF.DOWNLOAD, '从 EFMI 目录批量转入…', triggered=self._show_efmi_bar))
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
        self.btn_archive_conflicts = PushButton('收纳冲突项', self.notice_card)
        self.btn_archive_conflicts.setFixedHeight(28)
        self.btn_archive_conflicts.clicked.connect(lambda: self._archive_from_mods(keep_one_per_char=True))
        n_lay.addWidget(self.btn_archive_conflicts)
        self.btn_archive_all = PrimaryPushButton('全部收纳', self.notice_card)
        self.btn_archive_all.setFixedHeight(28)
        self.btn_archive_all.clicked.connect(lambda: self._archive_from_mods(keep_one_per_char=False))
        n_lay.addWidget(self.btn_archive_all)
        btn_dismiss = ToolButton(FIF.CLOSE, self.notice_card)
        btn_dismiss.setFixedSize(28, 28)
        btn_dismiss.setToolTip('忽略')
        btn_dismiss.clicked.connect(self._dismiss_notice)
        n_lay.addWidget(btn_dismiss)
        self.notice_card.hide()
        lay.addWidget(self.notice_card)

        # ---- Collapsible EFMI Batch Convert Bar (hidden unless toggled or pending > 0) ----
        self.efmi_card = _Card(self)
        e_lay = QHBoxLayout(self.efmi_card)
        e_lay.setContentsMargins(12, 8, 12, 8)
        e_lay.setSpacing(6)

        e_lay.addWidget(StrongBodyLabel('EFMI 批量转库', self.efmi_card))
        self.efmi_edit = LineEdit(self.efmi_card)
        self.efmi_edit.setPlaceholderText('EFMI / XXMI Mods 目录…')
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
        btn_auto_efmi.setToolTip('自动探测 EFMI Mods 目录')
        btn_auto_efmi.clicked.connect(self._auto_detect_efmi_dir)
        e_lay.addWidget(btn_auto_efmi)

        btn_browse_efmi = ToolButton(FIF.FOLDER, self.efmi_card)
        btn_browse_efmi.setFixedSize(30, 30)
        btn_browse_efmi.setToolTip('浏览目录')
        btn_browse_efmi.clicked.connect(self._browse_efmi_dir)
        e_lay.addWidget(btn_browse_efmi)

        btn_scan_efmi = ToolButton(FIF.SYNC, self.efmi_card)
        btn_scan_efmi.setFixedSize(30, 30)
        btn_scan_efmi.setToolTip('重新扫描')
        btn_scan_efmi.clicked.connect(self.scan_efmi_sources)
        e_lay.addWidget(btn_scan_efmi)

        self.btn_convert_efmi = PrimaryPushButton(FIF.PLAY, '转库', self.efmi_card)
        self.btn_convert_efmi.setFixedHeight(30)
        self.btn_convert_efmi.clicked.connect(self._trigger_convert_efmi_mods)
        e_lay.addWidget(self.btn_convert_efmi)

        btn_close_efmi = ToolButton(FIF.CLOSE, self.efmi_card)
        btn_close_efmi.setFixedSize(28, 28)
        btn_close_efmi.setToolTip('收起')
        btn_close_efmi.clicked.connect(self._hide_efmi_bar)
        e_lay.addWidget(btn_close_efmi)
        self.efmi_card.hide()
        lay.addWidget(self.efmi_card)

        # ---- Filter & View Switcher Bar ----
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.search_edit = SearchLineEdit(self)
        self.search_edit.setPlaceholderText('搜索角色或 Mod（支持拖入 EFF / EFMI 文件夹或压缩包）')
        self.search_edit.textChanged.connect(self._render_views)
        bar.addWidget(self.search_edit, 1)

        self.char_filter = ComboBox(self)
        self.char_filter.setMinimumWidth(140)
        self.char_filter.addItem('全部角色', userData='')
        self.char_filter.currentIndexChanged.connect(self._render_views)
        bar.addWidget(self.char_filter)

        self.btn_view_grid = ToggleToolButton(FIF.TILES, self)
        self.btn_view_grid.setFixedSize(32, 32)
        self.btn_view_grid.setToolTip('卡片网格视图')
        self.btn_view_grid.clicked.connect(lambda: self._set_view_mode('grid'))
        bar.addWidget(self.btn_view_grid)

        self.btn_view_list = ToggleToolButton(FIF.MENU, self)
        self.btn_view_list.setFixedSize(32, 32)
        self.btn_view_list.setToolTip('紧凑列表视图')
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
        self.table.setHorizontalHeaderLabels(['预览', '角色', 'Mod 名称', '状态', '开关', '大小', '操作'])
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
            self.summary_lbl.setText('未定位游戏目录')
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
        self.char_filter.addItem(f'全部角色 ({len(entries)})', userData='')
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
        self.summary_lbl.setText(f'{len(entries)} 套 · {act_cnt} 生效')
        self._refresh_char_filter(entries)

        if (unmanaged > 0 or conflicts > 0) and not self._notice_dismissed:
            if conflicts > 0:
                self.notice_lbl.setText(f'plugin\\mods 存在 {conflicts} 项同角色冲突，建议收纳到 mod_library')
                self.btn_archive_conflicts.show()
            else:
                self.notice_lbl.setText(f'plugin\\mods 中有 {unmanaged} 个未纳管 Mod，可收纳到 mod_library 交由 F9 切换器管理')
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

            st_txt = '● 生效中' if e['active'] else ('停用残留' if e['in_mods'] else '○ 待命')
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
                btn_tog = PushButton('停用', cell)
                btn_tog.setFixedHeight(28)
                btn_tog.clicked.connect(lambda _=False, fn=e['folder_name']: self._deactivate_one(fn))
            else:
                btn_tog = PrimaryPushButton('启用', cell)
                btn_tog.setFixedHeight(28)
                btn_tog.clicked.connect(lambda _=False, fn=e['folder_name']: self._activate_one(fn))
            cl.addWidget(btn_tog)

            btn_keys = ToolButton(FIF.SETTING, cell)
            btn_keys.setFixedSize(28, 28)
            btn_keys.setEnabled(sw_cnt > 0)
            btn_keys.setToolTip('按键设置' if sw_cnt > 0 else '无部件开关')
            btn_keys.clicked.connect(lambda _=False, fn=e['folder_name'], p=e['path']: self._edit_mod_keys(fn, p))
            cl.addWidget(btn_keys)

            btn_open = ToolButton(FIF.FOLDER, cell)
            btn_open.setFixedSize(28, 28)
            btn_open.setToolTip('打开文件夹')
            btn_open.clicked.connect(lambda _=False, p=e['path']: QDesktopServices.openUrl(QUrl.fromLocalFile(p)))
            cl.addWidget(btn_open)

            btn_del = ToolButton(FIF.DELETE, cell)
            btn_del.setFixedSize(28, 28)
            btn_del.setToolTip('删除')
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
        if self._selected_folder:
            m = next((e for e in entries if e['folder_name'] == self._selected_folder), None)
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
        self.efmi_stat_lbl.setText(f'{len(pending)} 待转 / {total} 总计')
        self.efmi_pending_changed.emit(len(pending), total)
        if self._efmi_user_toggled is None and len(pending) > 0:
            self.efmi_card.show()
            self.btn_efmi_toggle.setChecked(True)
        if not silent:
            InfoBar.info('EFMI 扫描完成', f'共 {total} 个，{len(pending)} 个未收录。', duration=3000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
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
        for card in self._grid_cards.values():
            card.apply_style()
