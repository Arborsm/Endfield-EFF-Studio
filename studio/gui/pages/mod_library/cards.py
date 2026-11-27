"""Mod grid preview cards and image lightbox."""
from studio.i18n import tr
from studio.gui.pages.mod_library.common import *  # noqa: F401,F403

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
            self.thumb_lbl.setText(tr('mod_library.cards.thumb_lbl.text'))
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
            act_pill = QLabel(tr('mod_library.cards.active_badge'), cover)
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
            meta_parts.append(tr('mod_library.cards.switch_count', count=sw_cnt))
        meta_lbl = CaptionLabel(' · '.join(meta_parts), self)
        meta_lbl.setTextColor(QColor('#64748B'), QColor('#94A3B8'))
        body.addWidget(meta_lbl)
        lay.addLayout(body)

        # Action footer
        foot = QHBoxLayout()
        foot.setContentsMargins(10, 0, 10, 0)
        foot.setSpacing(5)
        if entry.get('active'):
            btn_tog = PushButton(tr('mod_library.cards.btn_tog.text'), self)
            btn_tog.setFixedHeight(28)
        else:
            btn_tog = PrimaryPushButton(tr('mod_library.cards.btn_tog.text_d4e9ca'), self)
            btn_tog.setFixedHeight(28)
        btn_tog.clicked.connect(lambda: self.toggle_active.emit(entry['folder_name'], bool(entry.get('active'))))
        foot.addWidget(btn_tog, 1)

        btn_keys = ToolButton(FIF.SETTING, self)
        btn_keys.setFixedSize(28, 28)
        btn_keys.setEnabled(sw_cnt > 0)
        btn_keys.setToolTip(tr('mod_library.cards.keys_tooltip.enabled') if sw_cnt > 0 else tr('mod_library.cards.keys_tooltip.disabled'))
        btn_keys.clicked.connect(lambda: self.edit_keys.emit(entry['folder_name'], entry['path']))
        foot.addWidget(btn_keys)

        btn_open = ToolButton(FIF.FOLDER, self)
        btn_open.setFixedSize(28, 28)
        btn_open.setToolTip(tr('mod_library.cards.btn_open.tooltip'))
        btn_open.clicked.connect(lambda: self.open_folder.emit(entry['path']))
        foot.addWidget(btn_open)

        btn_del = ToolButton(FIF.DELETE, self)
        btn_del.setFixedSize(28, 28)
        btn_del.setToolTip(tr('mod_library.cards.btn_del.tooltip'))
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
