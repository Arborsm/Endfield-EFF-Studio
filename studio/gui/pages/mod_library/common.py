"""Shared imports for the mechanically split Mod Library UI modules."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QRectF, Qt, QThread, QUrl, Signal
from PySide6.QtGui import (
    QColor, QDesktopServices, QDragEnterEvent, QDropEvent, QFont, QKeyEvent,
    QPainter, QPainterPath, QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QMessageBox, QScrollArea, QSizePolicy,
    QStackedWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from qfluentwidgets import (
    Action, BodyLabel, CaptionLabel, ComboBox, FluentIcon as FIF, InfoBar,
    InfoBarPosition, LineEdit, PrimaryDropDownPushButton, PrimaryPushButton,
    ProgressBar, PushButton, RoundMenu, SearchLineEdit, SmoothMode,
    StrongBodyLabel, SubtitleLabel, TableWidget, TitleLabel, TogglePushButton,
    ToggleToolButton, ToolButton, isDarkTheme,
)

import studio.core.mod_library.manager as mlm
import studio.core.texture_optimizer as texopt
