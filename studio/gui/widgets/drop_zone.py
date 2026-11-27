"""Workspace drag-and-drop target card."""
from studio.gui.common import *  # noqa: F401,F403
from studio.gui.widgets.cards import StudioCard

class DropZoneCard(StudioCard):
    folder_dropped = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        self._hovered = False
        super().__init__(parent)
        self.setAcceptDrops(True)

    def refresh_theme(self) -> None:
        dark = isDarkTheme()
        if self._hovered:
            bg = '#242938' if dark else '#EFF6FF'
            bd = '#3B82F6'
            style = 'dashed'
        else:
            bg = '#1C2029' if dark else '#FFFFFF'
            bd = '#2B3140' if dark else '#E3E7F0'
            style = 'solid'
        self.setStyleSheet(f"""
            QFrame#StudioCard {{
                background-color: {bg};
                border: 1.5px {style} {bd};
                border-radius: 10px;
            }}
        """)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and Path(url.toLocalFile()).is_dir():
                    self._hovered = True
                    self.refresh_theme()
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._hovered = False
        self.refresh_theme()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._hovered = False
        self.refresh_theme()
        for url in event.mimeData().urls():
            if url.isLocalFile() and Path(url.toLocalFile()).is_dir():
                self.folder_dropped.emit(url.toLocalFile())
                event.acceptProposedAction()
                return
