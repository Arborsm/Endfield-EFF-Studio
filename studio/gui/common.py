"""Shared import environment for the mechanically split Studio GUI modules."""
from __future__ import annotations

import datetime
import html
import json
import os
import platform
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRectF, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor, QDesktopServices, QDragEnterEvent, QDropEvent, QFont, QIcon,
    QKeyEvent, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
    QSyntaxHighlighter, QTextCharFormat, QTextCursor,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QDialog, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QHeaderView, QLabel, QScrollArea, QSizePolicy,
    QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget,
)
from qfluentwidgets import (
    BodyLabel, CaptionLabel, ComboBox, FluentIcon as FIF, FluentWindow, InfoBar,
    InfoBarPosition, LineEdit, NavigationItemPosition, PillPushButton,
    PlainTextEdit, PrimaryPushButton, ProgressBar, PushButton, SearchLineEdit,
    SmoothMode, StrongBodyLabel, SubtitleLabel, SwitchButton, TableWidget,
    Theme, TitleLabel, ToolButton, isDarkTheme, setTheme, setThemeColor,
)

from studio.paths import app_root, data_root, export_data_root_env
from studio.core.characters import (
    auto_detect_character, list_characters, load_mod_profile, mod_profile_path,
    save_mod_profile,
)
from studio.deps.resolver import DependencyResolver
from studio.core.changelog import extract_upgrade_notes, load_changelog_text
import studio.core.update_checker as update_checker
from studio.version import APP_NAME, APP_VERSION, SWITCHER_VERSION

# ROOT is the writable data root for GUI purposes (inputs/outputs/work/dependencies).
# Resource lookups (assets/config/locales) must use app_root() explicitly.
ROOT = export_data_root_env()
