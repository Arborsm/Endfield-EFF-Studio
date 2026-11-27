"""Interactive EFF hotkey recorder button."""
from studio.i18n import tr
from studio.gui.common import *  # noqa: F401,F403
from studio.gui.keymap import format_eff_key_display, qt_key_event_to_eff, validate_eff_key

class HotkeyRecorderButton(PushButton):
    """Click to record an EFF-compatible keyboard shortcut directly."""
    key_changed = Signal(str)

    def __init__(self, default_key: str, current_key: str = '', parent: QWidget | None = None):
        super().__init__(parent)
        self._default_key = default_key
        self._key = validate_eff_key(current_key) or ''
        self._recording = False
        self.setFixedHeight(30)
        self.setMinimumWidth(148)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.clicked.connect(self._toggle_record)
        self._refresh_ui()

    def value(self) -> str:
        return self._key

    def set_value(self, key: str) -> None:
        self._recording = False
        self._key = validate_eff_key(key) or ''
        self._refresh_ui()

    def _toggle_record(self) -> None:
        self._recording = not self._recording
        if self._recording:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
        self._refresh_ui()

    def focusOutEvent(self, event) -> None:
        if self._recording:
            self._recording = False
            self._refresh_ui()
        super().focusOutEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not self._recording:
            super().keyPressEvent(event)
            return
        event.accept()
        if event.key() == Qt.Key.Key_Escape and not event.modifiers():
            self._recording = False
            self._refresh_ui()
            return
        if event.key() in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete) and not event.modifiers():
            self._recording = False
            self._key = ''
            self._refresh_ui()
            self.key_changed.emit('')
            return
        mapped = qt_key_event_to_eff(event)
        if mapped:
            self._recording = False
            self._key = mapped
            self._refresh_ui()
            self.key_changed.emit(mapped)
        else:
            # Modifier-only press; wait for main key
            if event.key() not in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta):
                self.setText(tr('widgets.hotkey.key_press_event.text'))

    def _refresh_ui(self) -> None:
        dark = isDarkTheme()
        if self._recording:
            self.setText(tr('widgets.hotkey.refresh_ui.text'))
            self.setStyleSheet("""
                PushButton {
                    background-color: #2563EB;
                    color: #FFFFFF;
                    border: 1.5px solid #60A5FA;
                    border-radius: 6px;
                    font-size: 12px;
                    font-weight: 600;
                    padding: 0 10px;
                }
            """)
        elif self._key:
            self.setText(f'⌨ {format_eff_key_display(self._key)}')
            bg = '#2E2610' if dark else '#FEF9C3'
            fg = '#FACC15' if dark else '#854D0E'
            bd = '#CA8A04'
            self.setStyleSheet(f"""
                PushButton {{
                    background-color: {bg};
                    color: {fg};
                    border: 1px solid {bd};
                    border-radius: 6px;
                    font-size: 12px;
                    font-weight: 600;
                    padding: 0 10px;
                }}
                PushButton:hover {{ border-color: #EAB308; }}
            """)
        else:
            disp = format_eff_key_display(self._default_key) if self._default_key else tr('widgets.hotkey.not_set')
            self.setText(tr('widgets.hotkey.refresh_ui.text_fc5952', p0=(disp)))
            bg = '#232834' if dark else '#F3F5F9'
            fg = '#9CA3AF' if dark else '#4B5563'
            bd = '#343B4B' if dark else '#D1D5DB'
            self.setStyleSheet(f"""
                PushButton {{
                    background-color: {bg};
                    color: {fg};
                    border: 1px solid {bd};
                    border-radius: 6px;
                    font-size: 12px;
                    padding: 0 10px;
                }}
                PushButton:hover {{ border-color: #3B82F6; color: {'#E5E7EB' if dark else '#111827'}; }}
            """)
