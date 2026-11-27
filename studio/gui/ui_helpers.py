"""Small Qt widget helper functions."""
from studio.gui.common import *  # noqa: F401,F403

def set_path_text(edit: LineEdit, text: str) -> None:
    """Set text on a path LineEdit and keep the drive prefix visible."""
    edit.setText(text)
    edit.setCursorPosition(0)
    edit.setToolTip(text)


def disable_smooth_scroll(widget: Any) -> None:
    """Disable 60Hz Python SmoothScrollDelegate so scrolling matches native OS refresh rate."""
    delegate = getattr(widget, 'scrollDelagate', None) or getattr(widget, 'scrollDelegate', None)
    if delegate is not None:
        for attr in ('verticalSmoothScroll', 'horizonSmoothScroll'):
            eng = getattr(delegate, attr, None)
            if eng is not None and hasattr(eng, 'setSmoothMode'):
                eng.setSmoothMode(SmoothMode.NO_SMOOTH)
