"""Reusable gold call-to-action button."""
from studio.gui.common import *  # noqa: F401,F403

class GoldCTAButton(PushButton):
    """High-contrast Endfield gold primary button (dark ink text & icon in both themes)."""

    def __init__(self, icon, text: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._fluent_icon = icon
        self.setText(text)
        self._danger = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._apply()

    def set_fluent_icon(self, icon) -> None:
        self._fluent_icon = icon
        self._apply()

    def set_danger(self, danger: bool) -> None:
        self._danger = danger
        self._apply()

    def refresh_theme(self) -> None:
        self._apply()

    def _apply(self) -> None:
        if hasattr(self._fluent_icon, 'icon'):
            self.setIcon(self._fluent_icon.icon(Theme.DARK if self._danger else Theme.LIGHT))
        else:
            self.setIcon(self._fluent_icon)
        if self._danger:
            self.setStyleSheet("""
                PushButton {
                    background-color: #DC2626;
                    color: #FFFFFF;
                    border: 1px solid #B91C1C;
                    border-radius: 8px;
                    font-size: 13px;
                    font-weight: 700;
                    padding: 6px 18px 6px 38px;
                }
                PushButton:hover { background-color: #EF4444; }
                PushButton:pressed { background-color: #B91C1C; }
            """)
        else:
            self.setStyleSheet("""
                PushButton {
                    background-color: #F2C200;
                    color: #111827;
                    border: 1px solid #D9AD00;
                    border-radius: 8px;
                    font-size: 13px;
                    font-weight: 700;
                    padding: 6px 18px 6px 38px;
                }
                PushButton:hover { background-color: #FAD02C; }
                PushButton:pressed { background-color: #D9AD00; }
            """)
