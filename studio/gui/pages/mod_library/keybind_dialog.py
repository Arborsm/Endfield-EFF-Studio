"""In-place EFF keybind and display-name editor dialog."""
from studio.i18n import tr
from studio.gui.pages.mod_library.common import *  # noqa: F401,F403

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
        self.setWindowTitle(tr('mod_library.keybind_dialog.init.window_title', p0=(mod_name)))
        self.resize(740, 500)
        dark = isDarkTheme()
        self.setStyleSheet(f'QDialog {{ background-color: {"#171A21" if dark else "#F5F7FA"}; }}')

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)

        lay.addWidget(SubtitleLabel(mod_name, self))
        sub = CaptionLabel(tr('mod_library.keybind_dialog.sub.text'), self)
        sub.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        lay.addWidget(sub)

        self.chk_enabled = QCheckBox(tr('mod_library.keybind_dialog.enable_key_switch'), self)
        self.chk_enabled.setChecked(bool(self.data.get('key_switch_enabled', True)))
        lay.addWidget(self.chk_enabled)

        switches = self.data.get('switches') or []
        self.table = TableWidget(self)
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels([
            tr('mod_library.keybind_dialog.table.section'),
            tr('mod_library.keybind_dialog.table.display_name'),
            tr('mod_library.keybind_dialog.table.hotkey'),
            tr('mod_library.keybind_dialog.table.values'),
        ])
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
            key_edit.setPlaceholderText(tr('mod_library.keybind_dialog.key_edit.placeholder'))
            self.table.setCellWidget(r, 2, key_edit)

            val_item = QTableWidgetItem(str(sw.get('values') or '-'))
            val_item.setFlags(val_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(r, 3, val_item)
            self._row_widgets.append((sw['section'], lbl_edit, key_edit))
        lay.addWidget(self.table, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = PushButton(tr('mod_library.keybind_dialog.btn_cancel.text'), self)
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)
        btn_save = PrimaryPushButton(FIF.SAVE, tr('mod_library.keybind_dialog.btn_save.text'), self)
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
            QMessageBox.warning(self, tr('mod_library.keybind_dialog.save.title'), str(exc))
            return
        self.accept()
