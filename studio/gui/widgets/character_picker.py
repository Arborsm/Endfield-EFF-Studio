"""Character tile and modal character picker dialog."""
from studio.i18n import tr
from studio.gui.common import *  # noqa: F401,F403
from studio.gui.media import load_avatar

class CharacterTile(QFrame):
    """Lightweight opaque tile used exclusively inside CharacterPickerDialog."""
    clicked = Signal(str)

    def __init__(self, info: dict[str, Any], index: int, selected: bool, parent: QWidget | None = None):
        super().__init__(parent)
        self.info = info
        self.char_id = info['id']
        self._selected = selected
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(56)
        self.setObjectName('PickerTile')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(10)

        av = QLabel(self)
        av.setFixedSize(36, 36)
        av.setPixmap(load_avatar(self.char_id, info['display_name'], 36, index))
        lay.addWidget(av)

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(5)
        name_lbl = QLabel(info['display_name'], self)
        name_lbl.setFont(QFont('Microsoft YaHei UI', 9, QFont.Weight.DemiBold))
        name_lbl.setStyleSheet(f"color: {'#F3F4F6' if isDarkTheme() else '#111827'}; background: transparent; border: none;")
        top.addWidget(name_lbl)
        dot = QLabel('●', self)
        dot.setStyleSheet(f"color: {'#22C55E' if info.get('has_source') else '#F59E0B'}; font-size: 8px; background: transparent; border: none;")
        dot.setToolTip(tr('widgets.character_picker.source_ready') if info.get('has_source') else tr('widgets.character_picker.source_auto'))
        top.addWidget(dot)
        top.addStretch(1)
        col.addLayout(top)

        code_lbl = QLabel(info['internal'], self)
        code_lbl.setFont(QFont('Consolas', 8))
        code_lbl.setStyleSheet(f"color: {'#9CA3AF' if isDarkTheme() else '#6B7280'}; background: transparent; border: none;")
        col.addWidget(code_lbl)
        lay.addLayout(col, 1)

        self._apply_style()

    def _apply_style(self) -> None:
        dark = isDarkTheme()
        if self._selected:
            bg = '#2D2714' if dark else '#FEF9C3'
            bd = '#EAB308'
        else:
            bg = '#232834' if dark else '#F8FAFC'
            bd = '#303747' if dark else '#E2E8F0'
        hv = '#2D3445' if dark else '#EEF2FF'
        self.setStyleSheet(f"""
            QFrame#PickerTile {{
                background-color: {bg};
                border: 1.5px solid {bd};
                border-radius: 9px;
            }}
            QFrame#PickerTile:hover {{
                background-color: {hv};
                border-color: #3B82F6;
            }}
        """)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.char_id)
        super().mousePressEvent(event)


class CharacterPickerDialog(QDialog):
    """Fast searchable 43-character picker opened on demand from the Homepage."""

    def __init__(self, characters: list[dict[str, Any]], current_id: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.characters = characters
        self.selected_id = current_id
        self._filter_mode = 'all'
        self.setWindowTitle(tr('widgets.character_picker.init.window_title', p0=(len(characters))))
        self.resize(780, 580)
        dark = isDarkTheme()
        self.setStyleSheet(f"QDialog {{ background-color: {'#13161C' if dark else '#F3F5F9'}; }}")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText(tr('widgets.character_picker.search.placeholder'))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._rebuild_grid)
        top.addWidget(self.search, 1)

        self.btn_all = PillPushButton(tr('widgets.character_picker.btn_all.text', p0=(len(characters))), self)
        self.btn_all.setCheckable(True)
        self.btn_all.setChecked(True)
        self.btn_all.clicked.connect(lambda: self._set_mode('all'))
        top.addWidget(self.btn_all)

        ready_cnt = sum(1 for c in characters if c.get('has_source'))
        self.btn_ready = PillPushButton(tr('widgets.character_picker.btn_ready.text', p0=(ready_cnt)), self)
        self.btn_ready.setCheckable(True)
        self.btn_ready.clicked.connect(lambda: self._set_mode('ready'))
        top.addWidget(self.btn_ready)
        lay.addLayout(top)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet('QScrollArea { background: transparent; border: none; }')
        self.host = QWidget(self.scroll)
        self.host.setStyleSheet('background: transparent;')
        self.grid = QGridLayout(self.host)
        self.grid.setContentsMargins(0, 2, 6, 4)
        self.grid.setSpacing(8)
        self.scroll.setWidget(self.host)
        lay.addWidget(self.scroll, 1)

        self._rebuild_grid()
        self.search.setFocus()

    def _set_mode(self, mode: str) -> None:
        self._filter_mode = mode
        self.btn_all.setChecked(mode == 'all')
        self.btn_ready.setChecked(mode == 'ready')
        self._rebuild_grid()

    def _rebuild_grid(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        q = self.search.text().strip().lower()
        cols = 3
        pos = 0
        for idx, info in enumerate(self.characters):
            if self._filter_mode == 'ready' and not info.get('has_source'):
                continue
            if q:
                hay = ' '.join([info['display_name'], info['id'], info['internal'], *info.get('aliases', [])]).lower()
                if q not in hay:
                    continue
            tile = CharacterTile(info, idx, info['id'] == self.selected_id, self.host)
            tile.clicked.connect(self._pick)
            self.grid.addWidget(tile, pos // cols, pos % cols)
            pos += 1
        self.grid.setRowStretch((pos + cols - 1) // cols + 1, 1)

    def _pick(self, char_id: str) -> None:
        self.selected_id = char_id
        self.accept()
