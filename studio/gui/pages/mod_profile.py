"""Per-mod switch profile editor page."""
from studio.i18n import tr
from studio.gui.common import *  # noqa: F401,F403
from studio.gui.keymap import format_eff_key_display
from studio.gui.widgets.buttons import GoldCTAButton
from studio.gui.widgets.cards import StudioCard
from studio.gui.widgets.hotkey import HotkeyRecorderButton

class SwitchRowWidget(QFrame):
    """One intuitive row representing a single in-game EFF mod key-control button."""
    changed = Signal()

    def __init__(
        self,
        variable: str,
        hint: str,
        source_key: str,
        default_eff_key: str,
        key_auto_mapped: bool,
        default_val: int,
        custom_key: str = '',
        custom_label: str = '',
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.variable = variable
        self.default_eff_key = default_eff_key
        self.default_val = default_val
        self.setObjectName('SwitchRow')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)

        # Col 1: Variable + Part/State Hint
        c1 = QVBoxLayout()
        c1.setSpacing(2)
        self.var_lbl = StrongBodyLabel(variable, self)
        self.var_lbl.setFont(QFont('Consolas', 10, QFont.Weight.DemiBold))
        c1.addWidget(self.var_lbl)
        self.hint_lbl = CaptionLabel(hint or tr('mod_profile.switch_variable'), self)
        self.hint_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        c1.addWidget(self.hint_lbl)
        c1_wrap = QWidget(self)
        c1_wrap.setLayout(c1)
        c1_wrap.setFixedWidth(215)
        lay.addWidget(c1_wrap)

        # Col 2: Effective Default EFF Key (+ mapping note if raw EFMI key was invalid)
        c2 = QVBoxLayout()
        c2.setSpacing(2)
        eff_disp = format_eff_key_display(default_eff_key) if default_eff_key else tr('mod_profile.auto_assign')
        self.def_key_lbl = BodyLabel(eff_disp, self)
        self.def_key_lbl.setFont(QFont('Consolas', 9, QFont.Weight.DemiBold))
        c2.addWidget(self.def_key_lbl)
        if key_auto_mapped and source_key:
            note = tr('mod_profile.key_auto_mapped', p0=source_key)
        elif source_key:
            note = tr('mod_profile.key_from_ini', p0=source_key)
        else:
            note = tr('mod_profile.auto_assign')
        self.def_note_lbl = CaptionLabel(note, self)
        self.def_note_lbl.setTextColor(QColor('#B45309') if key_auto_mapped else QColor('#6B7280'),
                                       QColor('#FBBF24') if key_auto_mapped else QColor('#9CA3AF'))
        c2.addWidget(self.def_note_lbl)
        c2_wrap = QWidget(self)
        c2_wrap.setLayout(c2)
        c2_wrap.setFixedWidth(128)
        lay.addWidget(c2_wrap)

        # Col 3: Interactive Hotkey Recorder + Reset
        self.recorder = HotkeyRecorderButton(default_eff_key, custom_key, self)
        self.recorder.key_changed.connect(self._on_edited)
        lay.addWidget(self.recorder)

        self.btn_reset_key = ToolButton(FIF.CANCEL, self)
        self.btn_reset_key.setFixedSize(30, 30)
        self.btn_reset_key.setToolTip(tr('mod_profile.btn_reset_key.tooltip'))
        self.btn_reset_key.clicked.connect(self._reset_key)
        lay.addWidget(self.btn_reset_key)

        # Col 4: In-game Display Name input
        self.label_edit = LineEdit(self)
        self.label_edit.setFixedHeight(30)
        default_name = f'EFMI_{variable.lstrip("$")}'
        self.label_edit.setPlaceholderText(tr('mod_profile.label_edit.placeholder', p0=(default_name)))
        self.label_edit.setText(custom_label)
        self.label_edit.setClearButtonEnabled(True)
        self.label_edit.textChanged.connect(self._on_edited)
        lay.addWidget(self.label_edit, 1)

        # Col 5: Live In-Game EFF Panel Button Preview
        self.preview_lbl = QLabel(self)
        self.preview_lbl.setFixedSize(210, 30)
        self.preview_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_lbl.setToolTip(tr('mod_profile.preview_lbl.tooltip'))
        lay.addWidget(self.preview_lbl)

        self._update_preview()
        self.refresh_theme()

    def _reset_key(self) -> None:
        self.recorder.set_value('')
        self._on_edited()

    def _on_edited(self, *_args) -> None:
        self._update_preview()
        self.changed.emit()

    def _update_preview(self) -> None:
        eff_key = self.recorder.value() or self.default_eff_key or 'F4'
        disp_key = format_eff_key_display(eff_key)
        disp_name = self.label_edit.text().strip() or f'EFMI_{self.variable.lstrip("$")}'
        preview_txt = f'[{disp_key}]  {disp_name}  {self.default_val}'
        self.preview_lbl.setText(preview_txt)
        self.btn_reset_key.setEnabled(bool(self.recorder.value()))

    def clear_override(self) -> None:
        self.recorder.set_value('')
        self.label_edit.clear()
        self._update_preview()

    def get_override(self) -> dict[str, str]:
        entry: dict[str, str] = {}
        k = self.recorder.value()
        l = self.label_edit.text().strip()
        if k:
            entry['key'] = k
        if l:
            entry['label'] = l
        return entry

    def refresh_theme(self) -> None:
        dark = isDarkTheme()
        bg = '#222733' if dark else '#F8FAFC'
        bd = '#2F3647' if dark else '#E2E8F0'
        self.setStyleSheet(f"""
            QFrame#SwitchRow {{
                background-color: {bg};
                border: 1px solid {bd};
                border-radius: 8px;
            }}
        """)
        self.recorder._refresh_ui()
        # Authentic in-game EFF mod key-control dark slate-blue button styling
        self.preview_lbl.setStyleSheet("""
            QLabel {
                background-color: #1D3554;
                color: #E2E8F0;
                border: 1px solid #2D4E7A;
                border-radius: 5px;
                font-size: 11px;
                font-weight: 600;
                padding: 0 8px;
            }
        """)


class ModProfilePage(QWidget):
    profile_changed = Signal(int, int, bool, bool)
    rescan_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName('ModProfilePage')
        self._mod_dir: Path | None = None
        self._detected_count = 0
        self._rows: list[SwitchRowWidget] = []
        self._dev_open = False
        self.cards: list[StudioCard] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 16, 24, 18)
        lay.setSpacing(12)

        # Header
        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        t_col.addWidget(TitleLabel(tr('mod_profile.init.text'), self))
        self.target_lbl = CaptionLabel(tr('mod_profile.target_lbl.text'), self)
        self.target_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        t_col.addWidget(self.target_lbl)
        hdr.addLayout(t_col, 1)

        btn_scan = PushButton(FIF.SYNC, tr('mod_profile.btn_scan.text'), self)
        btn_scan.clicked.connect(self.rescan_requested.emit)
        hdr.addWidget(btn_scan)

        btn_clr = PushButton(FIF.BROOM, tr('mod_profile.btn_clr.text'), self)
        btn_clr.clicked.connect(self._clear_overrides)
        hdr.addWidget(btn_clr)

        self.btn_save = GoldCTAButton(FIF.SAVE, tr('mod_profile.btn_save.text'), self)
        self.btn_save.setFixedHeight(34)
        self.btn_save.clicked.connect(self._save_profile_explicit)
        hdr.addWidget(self.btn_save)
        lay.addLayout(hdr)

        # Switch List Card
        sw_card = StudioCard(self)
        self.cards.append(sw_card)
        sw_lay = QVBoxLayout(sw_card)
        sw_lay.setContentsMargins(14, 12, 14, 12)
        sw_lay.setSpacing(8)

        # Column headers matching SwitchRowWidget widths
        col_hdr = QHBoxLayout()
        col_hdr.setContentsMargins(12, 0, 18, 0)
        col_hdr.setSpacing(10)
        for text, width in (
            (tr('mod_profile.headers.variable'), 215),
            (tr('mod_profile.headers.default_key'), 128),
            (tr('mod_profile.headers.custom_key'), 188),
            (tr('mod_profile.headers.display_name'), 0),
            (tr('mod_profile.headers.panel_preview'), 210),
        ):
            lbl = CaptionLabel(text, sw_card)
            lbl.setTextColor(QColor('#6B7280'), QColor('#9CA3AF'))
            if width:
                lbl.setFixedWidth(width)
                col_hdr.addWidget(lbl)
            else:
                col_hdr.addWidget(lbl, 1)
        sw_lay.addLayout(col_hdr)

        # Native high-FPS QScrollArea (no 60Hz SmoothScroll lag)
        self.scroll = QScrollArea(sw_card)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet('QScrollArea { background: transparent; border: none; }')
        self.rows_host = QWidget(self.scroll)
        self.rows_host.setStyleSheet('background: transparent;')
        self.rows_lay = QVBoxLayout(self.rows_host)
        self.rows_lay.setContentsMargins(0, 2, 4, 4)
        self.rows_lay.setSpacing(7)

        self.empty_lbl = BodyLabel(tr('mod_profile.empty_lbl.text'), self.rows_host)
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_lbl.setStyleSheet('color: #8E96A4; padding: 40px;')
        self.rows_lay.addWidget(self.empty_lbl)
        self.rows_lay.addStretch(1)

        self.scroll.setWidget(self.rows_host)
        sw_lay.addWidget(self.scroll, 1)
        lay.addWidget(sw_card, 1)

        # Collapsible Developer Overrides Card
        dev_card = StudioCard(self)
        self.cards.append(dev_card)
        dev_lay = QVBoxLayout(dev_card)
        dev_lay.setContentsMargins(14, 10, 14, 10)
        dev_lay.setSpacing(8)

        dev_hdr = QHBoxLayout()
        self.btn_dev = PushButton(FIF.CHEVRON_RIGHT, tr('mod_profile.btn_dev.text'), dev_card)
        self.btn_dev.setFixedHeight(28)
        self.btn_dev.clicked.connect(self._toggle_dev)
        dev_hdr.addWidget(self.btn_dev)
        dev_hdr.addStretch(1)
        dev_lay.addLayout(dev_hdr)

        self.dev_body = QWidget(dev_card)
        db_lay = QVBoxLayout(self.dev_body)
        db_lay.setContentsMargins(0, 4, 0, 0)
        db_lay.setSpacing(8)

        ttl_row = QHBoxLayout()
        ttl_row.addWidget(BodyLabel(tr('mod_profile.init.text_48332f'), self.dev_body))
        self.ttl_token_edit = LineEdit(self.dev_body)
        self.ttl_token_edit.setPlaceholderText(tr('mod_profile.ttl_token_edit.placeholder'))
        self.ttl_token_edit.setClearButtonEnabled(True)
        self.ttl_token_edit.textChanged.connect(self._emit_summary)
        ttl_row.addWidget(self.ttl_token_edit, 1)
        db_lay.addLayout(ttl_row)

        db_lay.addWidget(CaptionLabel(tr('mod_profile.init.text_2adf7c'), self.dev_body))
        self.cloth_json_edit = PlainTextEdit(self.dev_body)
        self.cloth_json_edit.setFixedHeight(84)
        self.cloth_json_edit.setFont(QFont('Consolas', 9))
        self.cloth_json_edit.setPlaceholderText('[]')
        self.cloth_json_edit.textChanged.connect(self._emit_summary)
        db_lay.addWidget(self.cloth_json_edit)

        self.dev_body.hide()
        dev_lay.addWidget(self.dev_body)
        lay.addWidget(dev_card)

    def _toggle_dev(self) -> None:
        self._dev_open = not self._dev_open
        self.dev_body.setVisible(self._dev_open)
        self.btn_dev.setIcon(FIF.CHEVRON_DOWN if self._dev_open else FIF.CHEVRON_RIGHT)

    def load_for_mod(self, mod_dir: str, switches: list[dict[str, Any]], profile: dict[str, Any]) -> None:
        self._mod_dir = Path(mod_dir)
        dest = mod_profile_path(None, self._mod_dir)
        self.target_lbl.setText(tr('mod_profile.target_lbl.text_6df594', p0=(self._mod_dir.name), p1=(dest.name)))

        # Clear existing row widgets
        for row in self._rows:
            self.rows_lay.removeWidget(row)
            row.deleteLater()
        self._rows.clear()

        sw_overrides = profile.get('switch_overrides') or {}
        self._detected_count = len(switches)

        def var_order(item: dict[str, Any]) -> int:
            m = re.search(r'(\d+)$', item['variable'])
            return int(m.group(1)) if m else 9999

        seen: set[str] = set()
        insert_pos = 0
        for item in sorted(switches, key=var_order):
            var = item['variable']
            seen.add(var)
            ov = sw_overrides.get(var, {})
            row = SwitchRowWidget(
                variable=var,
                hint=item.get('hint', ''),
                source_key=item.get('source_key', ''),
                default_eff_key=item.get('default_eff_key', ''),
                key_auto_mapped=bool(item.get('key_auto_mapped', False)),
                default_val=int(item.get('default_val', 0)),
                custom_key=ov.get('key', ''),
                custom_label=ov.get('label', '') or ov.get('name', ''),
                parent=self.rows_host,
            )
            row.changed.connect(self._emit_summary)
            self.rows_lay.insertWidget(insert_pos, row)
            self._rows.append(row)
            insert_pos += 1

        for var, ov in sw_overrides.items():
            if var not in seen:
                row = SwitchRowWidget(
                    variable=var,
                    hint=tr('mod_profile.saved_custom_item'),
                    source_key='',
                    default_eff_key='',
                    key_auto_mapped=False,
                    default_val=0,
                    custom_key=ov.get('key', ''),
                    custom_label=ov.get('label', '') or ov.get('name', ''),
                    parent=self.rows_host,
                )
                row.changed.connect(self._emit_summary)
                self.rows_lay.insertWidget(insert_pos, row)
                self._rows.append(row)
                insert_pos += 1

        self.empty_lbl.setVisible(len(self._rows) == 0)

        self.ttl_token_edit.blockSignals(True)
        self.ttl_token_edit.setText(str(profile.get('ttl_material_token') or ''))
        self.ttl_token_edit.blockSignals(False)

        self.cloth_json_edit.blockSignals(True)
        rules = profile.get('cloth_weight_transfer')
        self.cloth_json_edit.setPlainText(json.dumps(rules, ensure_ascii=False, indent=2) if rules else '')
        self.cloth_json_edit.blockSignals(False)
        self._emit_summary()

    def _clear_overrides(self) -> None:
        for row in self._rows:
            row.clear_override()
        self._emit_summary()

    def collect_switch_overrides(self) -> dict[str, dict[str, str]]:
        out: dict[str, dict[str, str]] = {}
        for row in self._rows:
            entry = row.get_override()
            if entry:
                out[row.variable] = entry
        return out

    def build_profile_dict(self) -> dict[str, Any]:
        prof: dict[str, Any] = {}
        if self._mod_dir:
            prof['mod'] = self._mod_dir.name
        sw = self.collect_switch_overrides()
        if sw:
            prof['switch_overrides'] = sw
        ttl = self.ttl_token_edit.text().strip()
        if ttl:
            prof['ttl_material_token'] = ttl
        cloth_raw = self.cloth_json_edit.toPlainText().strip()
        if cloth_raw:
            parsed = json.loads(cloth_raw)
            if isinstance(parsed, list) and parsed:
                prof['cloth_weight_transfer'] = parsed
        return prof

    def persist_if_loaded(self) -> Path | None:
        if self._mod_dir is None:
            return None
        try:
            prof = self.build_profile_dict()
        except Exception:
            return None
        if len(prof) <= 1:
            p = mod_profile_path(None, self._mod_dir)
            if p.is_file():
                try:
                    p.unlink()
                except Exception:
                    pass
            return None
        return save_mod_profile(None, self._mod_dir, prof)

    def _save_profile_explicit(self) -> None:
        if self._mod_dir is None:
            InfoBar.warning(tr('mod_profile.save_profile_explicit.title_90edc1'), tr('mod_profile.save_profile_explicit.content_69b017'), duration=2400, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        try:
            prof = self.build_profile_dict()
        except Exception as exc:
            InfoBar.error(tr('mod_profile.save_profile_explicit.title_f28576'), tr('mod_profile.save_profile_explicit.content_a9a630', p0=(exc)), duration=4000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        path = save_mod_profile(None, self._mod_dir, prof)
        InfoBar.success(tr('mod_profile.save_profile_explicit.title'), tr('mod_profile.save_profile_explicit.content', p0=(path.name)), duration=2800, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        self._emit_summary()

    def _emit_summary(self, *_args) -> None:
        sw = self.collect_switch_overrides()
        has_ttl = bool(self.ttl_token_edit.text().strip())
        has_cloth = bool(self.cloth_json_edit.toPlainText().strip())
        self.profile_changed.emit(self._detected_count, len(sw), has_ttl, has_cloth)

    def refresh_theme(self) -> None:
        for c in self.cards:
            c.refresh_theme()
        self.btn_save.refresh_theme()
        for r in self._rows:
            r.refresh_theme()
