"""Reusable opaque Studio cards and status badges."""
from studio.gui.common import *  # noqa: F401,F403

class StudioCard(QFrame):
    """Lightweight opaque card surface without BackgroundAnimationWidget overhead."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName('StudioCard')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.refresh_theme()

    def refresh_theme(self) -> None:
        dark = isDarkTheme()
        bg = '#1C2029' if dark else '#FFFFFF'
        bd = '#2B3140' if dark else '#E3E7F0'
        self.setStyleSheet(f"""
            QFrame#StudioCard {{
                background-color: {bg};
                border: 1px solid {bd};
                border-radius: 10px;
            }}
        """)


class StatusBadge(QLabel):
    def __init__(self, text: str, tone: str = 'neutral', parent: QWidget | None = None):
        super().__init__(text, parent)
        self._tone = tone
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(22)
        self._apply_style()

    def set_tone(self, tone: str, text: str | None = None) -> None:
        self._tone = tone
        if text is not None:
            self.setText(text)
        self._apply_style()

    def _apply_style(self) -> None:
        dark = isDarkTheme()
        tones = {
            'success': ('#143325' if dark else '#E8F7EE', '#4ADE80' if dark else '#15803D', '#21573D' if dark else '#B7E4C7'),
            'accent': ('#F2C200', '#111827', '#D9AD00'),
            'warning': ('#3A2B11' if dark else '#FEF3C7', '#FBBF24' if dark else '#B45309', '#6B4E16' if dark else '#FCD34D'),
            'error': ('#3B1A1E' if dark else '#FEE2E2', '#F87171' if dark else '#B91C1C', '#6E2A31' if dark else '#FCA5A5'),
            'info': ('#152D40' if dark else '#E0F2FE', '#38BDF8' if dark else '#0369A1', '#214B6B' if dark else '#BAE6FD'),
            'neutral': ('#252A36' if dark else '#EEF1F6', '#9CA3AF' if dark else '#4B5563', '#343B4B' if dark else '#DCE1EB'),
        }
        bg, fg, bd = tones.get(self._tone, tones['neutral'])
        fw = '600' if self._tone in ('accent', 'success', 'warning', 'error', 'info') else '500'
        self.setStyleSheet(f"""
            QLabel {{
                background-color: {bg};
                color: {fg};
                border: 1px solid {bd};
                border-radius: 11px;
                padding: 0 9px;
                font-size: 11px;
                font-weight: {fw};
            }}
        """)
