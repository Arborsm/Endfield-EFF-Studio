"""EFMI / XXMI -> EFF Studio GUI (PySide6 + PySide6-Fluent-Widgets).

Architecture highlights:
  - High-FPS rendering: opaque cards (no nested rgba/hover QPropertyAnimations),
    native zero-latency scrolling (SmoothMode.NO_SMOOTH), instant page transitions,
    and on-demand CharacterPickerDialog instead of a heavy 43-tile wall on the homepage.
  - Visual in-game keybind & display name editor: interactive hotkey recorder with
    exact EFF key vocabulary validation, auto-mapped default key preview, part hints,
    and a live preview matching the in-game "EFF Mod 按键控制" button layout.
  - Dedicated Batch Conversion Queue, Dependency & Download Center with live MB/s
    progress, and Color-Coded Task Console.
"""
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

from PySide6.QtCore import (
    QObject,
    QRectF,
    Qt,
    QThread,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QIcon,
    QKeyEvent,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    FluentIcon as FIF,
    FluentWindow,
    InfoBar,
    InfoBarPosition,
    LineEdit,
    NavigationItemPosition,
    PillPushButton,
    PlainTextEdit,
    PrimaryPushButton,
    ProgressBar,
    PushButton,
    SearchLineEdit,
    SmoothMode,
    StrongBodyLabel,
    SubtitleLabel,
    SwitchButton,
    TableWidget,
    Theme,
    TitleLabel,
    ToolButton,
    isDarkTheme,
    setTheme,
    setThemeColor,
)


def app_root() -> Path:
    if getattr(sys, 'frozen', False):
        exe_dir = Path(sys.executable).resolve().parent
        for candidate in (exe_dir, exe_dir / '_internal'):
            if (candidate / 'tools' / 'convert_mod.py').is_file():
                return candidate
        return exe_dir
    return Path(__file__).resolve().parents[1]


ROOT = app_root()
TOOLS_DIR = ROOT / 'tools'
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from character_registry import (  # noqa: E402
    auto_detect_character,
    list_characters,
    load_mod_profile,
    mod_profile_path,
    save_mod_profile,
)
from dependency_manager import DependencyResolver  # noqa: E402
from changelog import extract_upgrade_notes, load_changelog_text  # noqa: E402
from home_page import ChangelogDialog, HomePage, UpdateNoticeDialog  # noqa: E402
from mod_library_page import ModLibraryPage  # noqa: E402
import update_checker  # noqa: E402
from version import APP_NAME, APP_VERSION, SWITCHER_VERSION  # noqa: E402

SETTINGS_PATH = ROOT / 'work' / 'gui-settings.json'

# Fluent accent blue provides crisp readability in both Light and Dark themes;
# primary conversion CTA uses signature Endfield gold with dark ink text.
ACCENT_COLOR = '#2563EB'
LIGHT_BG = QColor('#F3F5F9')
DARK_BG = QColor('#13161C')

AVATAR_PALETTES = [
    ('#F59E0B', '#B45309'),
    ('#06B6D4', '#0E7490'),
    ('#8B5CF6', '#5B21B6'),
    ('#EC4899', '#9D174D'),
    ('#10B981', '#047857'),
    ('#3B82F6', '#1D4ED8'),
    ('#EF4444', '#991B1B'),
    ('#14B8A6', '#0F766E'),
]

PIPELINE_STAGES = [
    ('source', '官方源'),
    ('slotmap', '槽位'),
    ('reconstruct', '重建'),
    ('bones', '骨骼'),
    ('attach', '挂接'),
    ('physics', '物理'),
    ('export', '导出'),
    ('install', '安装'),
]

# Exact key vocabulary accepted by EFF_Blender / Endfield runtime INI parser.
EFF_SPECIAL_KEYS = {
    'INSERT', 'DELETE', 'HOME', 'END', 'PAGEUP', 'PAGEDOWN',
    'LEFT', 'RIGHT', 'UP', 'DOWN', 'SPACE', 'ENTER', 'ESC',
    'TAB', 'BACKSPACE', 'CAPSLOCK', 'TILDE',
    'NUMPADPLUS', 'NUMPADMINUS', 'NUMPADMULTIPLY',
    'NUMPADDIVIDE', 'NUMPADDECIMAL',
}

_AVATAR_CACHE: dict[tuple[str, int], QPixmap] = {}


def load_settings() -> dict[str, Any]:
    try:
        if SETTINGS_PATH.is_file():
            return json.loads(SETTINGS_PATH.read_text(encoding='utf-8-sig'))
    except Exception:
        pass
    return {}


def save_settings(data: dict[str, Any]) -> None:
    try:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    except Exception:
        pass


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


def validate_eff_key(raw: str) -> str | None:
    """Validate and normalize a hotkey string using EFF_Blender's exact vocabulary."""
    parts = [p.strip().upper() for p in re.split(r'[\s+]+', str(raw or '').strip()) if p.strip()]
    if not parts:
        return None
    modifiers = parts[:-1]
    if any(m not in {'CTRL', 'SHIFT', 'ALT'} for m in modifiers):
        return None
    if len(set(modifiers)) != len(modifiers):
        return None
    key = parts[-1]
    if not (
        re.fullmatch(r'[A-Z0-9]', key)
        or re.fullmatch(r'NUMPAD[0-9]', key)
        or key in EFF_SPECIAL_KEYS
        or re.fullmatch(r'F(?:[1-9]|1[0-9]|2[0-4])', key)
    ):
        return None
    ordered = [m for m in ('CTRL', 'SHIFT', 'ALT') if m in modifiers]
    return '+'.join(ordered + [key])


def format_eff_key_display(key: str) -> str:
    """Format canonical EFF key (e.g. CTRL+I -> Ctrl+I) like the in-game panel."""
    if not key:
        return ''
    nice = {'CTRL': 'Ctrl', 'SHIFT': 'Shift', 'ALT': 'Alt'}
    return '+'.join(nice.get(p, p) for p in key.split('+'))


def resolve_default_eff_keys(switches: list[dict[str, Any]]) -> None:
    """Mirror export_reconstructed_efmi.py's exact variable ordering and F4..F24 fallback."""
    def var_order(item: dict[str, Any]) -> int:
        m = re.search(r'(\d+)$', item['variable'])
        return int(m.group(1)) if m else 9999

    used: set[str] = set()
    for item in sorted(switches, key=var_order):
        raw = item.get('source_key', '')
        valid = validate_eff_key(raw)
        if valid and valid not in used:
            used.add(valid)
            item['default_eff_key'] = valid
            item['key_auto_mapped'] = False
            continue
        assigned = ''
        for idx in range(4, 25):
            fb = f'F{idx}'
            if fb not in used:
                used.add(fb)
                assigned = fb
                break
        item['default_eff_key'] = assigned or 'F4'
        item['key_auto_mapped'] = True


def qt_key_event_to_eff(event: QKeyEvent) -> str | None:
    """Convert a Qt QKeyEvent into a canonical EFF hotkey string."""
    k = event.key()
    if k in (
        Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt,
        Qt.Key.Key_Meta, Qt.Key.Key_unknown,
    ):
        return None

    mods = event.modifiers()
    is_keypad = bool(mods & Qt.KeyboardModifier.KeypadModifier)
    mod_parts: list[str] = []
    if mods & Qt.KeyboardModifier.ControlModifier:
        mod_parts.append('CTRL')
    if mods & Qt.KeyboardModifier.ShiftModifier:
        mod_parts.append('SHIFT')
    if mods & Qt.KeyboardModifier.AltModifier:
        mod_parts.append('ALT')

    key_name = ''
    if Qt.Key.Key_A <= k <= Qt.Key.Key_Z:
        key_name = chr(ord('A') + (k - Qt.Key.Key_A))
    elif Qt.Key.Key_0 <= k <= Qt.Key.Key_9:
        digit = chr(ord('0') + (k - Qt.Key.Key_0))
        key_name = f'NUMPAD{digit}' if is_keypad else digit
    elif Qt.Key.Key_F1 <= k <= Qt.Key.Key_F24:
        key_name = f'F{k - Qt.Key.Key_F1 + 1}'
    else:
        special_map = {
            Qt.Key.Key_Insert: 'INSERT',
            Qt.Key.Key_Delete: 'DELETE',
            Qt.Key.Key_Home: 'HOME',
            Qt.Key.Key_End: 'END',
            Qt.Key.Key_PageUp: 'PAGEUP',
            Qt.Key.Key_PageDown: 'PAGEDOWN',
            Qt.Key.Key_Left: 'LEFT',
            Qt.Key.Key_Right: 'RIGHT',
            Qt.Key.Key_Up: 'UP',
            Qt.Key.Key_Down: 'DOWN',
            Qt.Key.Key_Space: 'SPACE',
            Qt.Key.Key_Return: 'ENTER',
            Qt.Key.Key_Enter: 'ENTER',
            Qt.Key.Key_Tab: 'TAB',
            Qt.Key.Key_Backspace: 'BACKSPACE',
            Qt.Key.Key_CapsLock: 'CAPSLOCK',
            Qt.Key.Key_QuoteLeft: 'TILDE',
            Qt.Key.Key_AsciiTilde: 'TILDE',
        }
        keypad_map = {
            Qt.Key.Key_Plus: 'NUMPADPLUS',
            Qt.Key.Key_Minus: 'NUMPADMINUS',
            Qt.Key.Key_Asterisk: 'NUMPADMULTIPLY',
            Qt.Key.Key_Slash: 'NUMPADDIVIDE',
            Qt.Key.Key_Period: 'NUMPADDECIMAL',
        }
        if is_keypad and k in keypad_map:
            key_name = keypad_map[k]
        elif k in special_map:
            key_name = special_map[k]

    if not key_name:
        return None
    return validate_eff_key('+'.join(mod_parts + [key_name]))


def make_monogram_pixmap(text: str, size: int, idx: int) -> QPixmap:
    c1, c2 = AVATAR_PALETTES[idx % len(AVATAR_PALETTES)]
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), 8, 8)
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor(c1))
    grad.setColorAt(1.0, QColor(c2))
    painter.fillPath(path, grad)
    painter.setPen(QColor('#FFFFFF'))
    font = QFont('Microsoft YaHei UI', max(10, int(size * 0.38)), QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, (text or '?')[:1])
    painter.end()
    return pm


def load_avatar(char_id: str, display_name: str, size: int, idx: int) -> QPixmap:
    key = (char_id, size)
    cached = _AVATAR_CACHE.get(key)
    if cached is not None:
        return cached
    avatar_path = None
    for candidate in (
        ROOT / 'assets' / 'character_icons' / f'{char_id}.png',
        ROOT / 'config' / 'avatars' / f'{char_id}.png',
    ):
        if candidate.is_file():
            avatar_path = candidate
            break
    if avatar_path is not None:
        src = QPixmap(str(avatar_path))
        if not src.isNull():
            scaled = src.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            x = max(0, (scaled.width() - size) // 2)
            y = max(0, (scaled.height() - size) // 2)
            cropped = scaled.copy(x, y, size, size)
            out = QPixmap(size, size)
            out.fill(Qt.GlobalColor.transparent)
            painter = QPainter(out)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            radius = max(7.0, size * 0.22)
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(0.5, 0.5, size - 1.0, size - 1.0), radius, radius)
            painter.setClipPath(clip)
            # Subtle Endfield dark-slate backdrop so transparent portrait borders pop crisply
            grad = QLinearGradient(0, 0, 0, size)
            grad.setColorAt(0.0, QColor('#1F2633'))
            grad.setColorAt(1.0, QColor('#121720'))
            painter.fillRect(0, 0, size, size, grad)
            painter.drawPixmap(0, 0, cropped)
            painter.setClipping(False)
            pen = QPen(QColor(255, 255, 255, 42), 1.0)
            painter.setPen(pen)
            painter.drawPath(clip)
            painter.end()
            _AVATAR_CACHE[key] = out
            return out
    pm = make_monogram_pixmap(display_name, size, idx)
    _AVATAR_CACHE[key] = pm
    return pm


def parse_progress_line(line: str) -> dict[str, Any] | None:
    stripped = line.strip()
    if not stripped.startswith('[PROGRESS] '):
        return None
    try:
        return json.loads(stripped[len('[PROGRESS] '):])
    except Exception:
        return None


def format_index_progress_text(payload: dict[str, Any]) -> str:
    name = str(payload.get('name') or '更新 Endfield 资产索引')
    done = int(payload.get('done') or 0)
    total = int(payload.get('total') or 0)
    pct = int(payload.get('percent', -1))
    if total > 0:
        parsed = int(payload.get('parsed') or 0)
        reused = int(payload.get('reused') or 0)
        rate = float(payload.get('rate') or 0.0)
        eta = int(payload.get('eta_sec') or 0)
        bits = [f'🗂 {name}：{done:,} / {total:,} ({max(0, min(100, pct))}%)']
        bits.append(f'新增 {parsed:,} · 复用 {reused:,}')
        if rate > 0:
            bits.append(f'{rate:.0f} 包/秒')
        if eta > 0:
            m, s = divmod(eta, 60)
            bits.append(f'约剩 {m}分{s:02d}秒' if m else f'约剩 {s}秒')
        return '  |  '.join(bits)
    if pct >= 0:
        return f'🗂 {name} ({pct}%)'
    return f'🗂 {name}…'


def kill_process_tree(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        if os.name == 'nt':
            subprocess.run(
                ['taskkill', '/F', '/T', '/PID', str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
        else:
            proc.terminate()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Background Workers
# ---------------------------------------------------------------------------

class ModInspectWorker(QThread):
    finished_inspect = Signal(str, dict)

    def __init__(self, mod_dir: str, parent: QObject | None = None):
        super().__init__(parent)
        self.mod_dir = mod_dir

    @staticmethod
    def _clean_part_name(mesh_name: str, cid: int) -> str:
        name = re.sub(r'^Component\d+_', '', str(mesh_name or ''), flags=re.IGNORECASE)
        name = re.sub(r'^CommandList_Draw_', '', name, flags=re.IGNORECASE)
        # Strip raw XXMI hash prefixes like 0f9e1087-156318-0.001_copy
        name = re.sub(r'^[0-9a-f]{6,10}-\d+-[0-9._]*', '', name, flags=re.IGNORECASE)
        name = re.sub(r'^_+copy$|_copy$', '', name, flags=re.IGNORECASE)
        name = re.sub(r'\.\d+$', '', name).strip('_- ')
        if not name or name.lower() in ('copy', 'mesh', 'draw'):
            return f'组件 C{cid}'
        return name[:22]

    def run(self) -> None:
        result: dict[str, Any] = {'ok': False, 'error': '', 'mod_dir': self.mod_dir}
        try:
            import efmi_mod_reconstruct as recon
            mod_path = Path(self.mod_dir)
            parsed = recon.parse_mod(mod_path)
            total_draws = sum(len(c.draws) for c in parsed.components.values())
            ttl_draws = sum(1 for c in parsed.components.values() for d in c.draws if d.ttl)

            color_vars: set[str] = set()
            var_parts: dict[str, list[str]] = {}
            var_has_ttl: dict[str, bool] = {}
            var_values_seen: dict[str, set[int]] = {}
            cond_var_re = re.compile(r'(\$\w+)\s*==\s*(-?\d+)')

            for cid, c in parsed.components.items():
                for d in c.draws:
                    part = self._clean_part_name(d.mesh_name, cid)
                    for cb in d.color_bindings:
                        var = str(cb.get('variable') or '')
                        if var:
                            color_vars.add(var)
                            lst = var_parts.setdefault(var, [])
                            if part not in lst:
                                lst.append(part)
                            try:
                                var_values_seen.setdefault(var, set()).add(int(cb.get('value', 0)))
                            except Exception:
                                pass
                    for cond in d.conditions:
                        if 'efmittl' in cond.lower() or '$ttl_' in cond.lower():
                            continue
                        for m in cond_var_re.finditer(cond):
                            var = m.group(1)
                            val = int(m.group(2))
                            lst = var_parts.setdefault(var, [])
                            if part not in lst:
                                lst.append(part)
                            if d.ttl:
                                var_has_ttl[var] = True
                            var_values_seen.setdefault(var, set()).add(val)

            switches: list[dict[str, Any]] = []
            seen_vars: set[str] = set()
            for var, meta in parsed.key_swaps.items():
                seen_vars.add(var)
                vals = [int(v) for v in (meta.get('values') or []) if isinstance(v, (int, float))]
                for v in sorted(var_values_seen.get(var, ())):
                    if v not in vals:
                        vals.append(v)
                if len(vals) < 2:
                    vals = [0, 1]
                is_color = var in color_vars or 'color' in var.lower()
                parts = var_parts.get(var, [])
                hint_bits = []
                if is_color:
                    hint_bits.append(f'配色 · {len(vals)} 档')
                else:
                    hint_bits.append(f'开关 · {len(vals)} 档')
                if var_has_ttl.get(var):
                    hint_bits.append('TTL透明')
                if parts:
                    shown = ' / '.join(parts[:2]) + (f' 等{len(parts)}项' if len(parts) > 2 else '')
                    hint_bits.append(shown)
                switches.append({
                    'variable': var,
                    'source_key': meta.get('key', ''),
                    'values': vals,
                    'default_val': int(parsed.defaults.get(var, vals[0] if vals else 0)),
                    'is_color': is_color,
                    'hint': ' · '.join(hint_bits),
                })

            for var in sorted(color_vars):
                if var not in seen_vars:
                    vals = sorted(var_values_seen.get(var, {0, 1}))
                    parts = var_parts.get(var, [])
                    shown = ' / '.join(parts[:2]) if parts else ''
                    switches.append({
                        'variable': var,
                        'source_key': '',
                        'values': vals,
                        'default_val': int(parsed.defaults.get(var, 0)),
                        'is_color': True,
                        'hint': f'配色 · {len(vals)} 档' + (f' · {shown}' if shown else ''),
                    })

            resolve_default_eff_keys(switches)
            det_char, det_reason = auto_detect_character(ROOT, mod_path, parsed=parsed)
            profile, profile_path = load_mod_profile(ROOT, mod_path)
            result.update({
                'ok': True,
                'ini_name': parsed.ini_path.name,
                'format': 'raw XXMI' if getattr(parsed, 'raw_xxmi', False) else 'EFMI',
                'components': len(parsed.components),
                'draws': total_draws,
                'ttl_draws': ttl_draws,
                'switches': switches,
                'color_vars': sorted(color_vars),
                'detected_character': det_char,
                'detected_reason': det_reason,
                'profile': profile,
                'profile_path': str(profile_path) if profile_path else '',
            })
        except Exception as exc:
            result['error'] = str(exc)
        self.finished_inspect.emit(self.mod_dir, result)


class EnvProbeWorker(QThread):
    finished_probe = Signal(dict)

    def __init__(self, explicit_game: str = '', explicit_blender: str = '', parent: QObject | None = None):
        super().__init__(parent)
        self.explicit_game = explicit_game
        self.explicit_blender = explicit_blender

    def run(self) -> None:
        resolver = DependencyResolver(ROOT, interactive=False, assume_yes=False, allow_download=False)
        info = resolver.probe_all(
            explicit_game=self.explicit_game or None,
            explicit_blender=self.explicit_blender or None,
        )
        self.finished_probe.emit(info)


class UpdateCheckWorker(QThread):
    finished_check = Signal(dict, bool, bool)  # (report, is_manual, silent)

    def __init__(self, env_info: dict[str, dict[str, Any]], force: bool = False, silent: bool = False, parent: QObject | None = None):
        super().__init__(parent)
        self.env_info = dict(env_info or {})
        self.force = force
        self.silent = silent

    def run(self) -> None:
        report = update_checker.check_all_updates(ROOT, self.env_info, force=self.force)
        self.finished_check.emit(report, self.force, self.silent)


class ProcessStreamWorker(QThread):
    line_received = Signal(str)
    progress_received = Signal(dict)
    paths_detected = Signal(dict)
    finished_process = Signal(int, float)

    def __init__(self, cmd: list[str], cwd: Path, parent: QObject | None = None):
        super().__init__(parent)
        self.cmd = cmd
        self.cwd = cwd
        self._proc: subprocess.Popen | None = None
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        kill_process_tree(self._proc)

    def run(self) -> None:
        started = time.perf_counter()
        detected: dict[str, str] = {}
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
        env = dict(os.environ)
        env['PYTHONUTF8'] = '1'
        env['PYTHONIOENCODING'] = 'utf-8'
        try:
            self._proc = subprocess.Popen(
                self.cmd,
                cwd=str(self.cwd),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                bufsize=1,
                creationflags=flags,
            )
            assert self._proc.stdout is not None
            for raw in self._proc.stdout:
                prog = parse_progress_line(raw)
                if prog is not None:
                    self.progress_received.emit(prog)
                    continue
                self.line_received.emit(raw)
                stripped = raw.strip()
                for prefix, key in (
                    ('INSTALLED ', 'installed'),
                    ('DONE ', 'out'),
                    ('WORK ', 'work'),
                    ('LOGS ', 'logs'),
                    ('REPORTS ', 'reports'),
                ):
                    if stripped.startswith(prefix):
                        detected[key] = stripped[len(prefix):].strip()
                        self.paths_detected.emit(dict(detected))
            code = self._proc.wait()
            if self._cancelled:
                code = -1
        except Exception as exc:
            self.line_received.emit(f'ERROR {exc}\n')
            code = 1
        self.finished_process.emit(code, time.perf_counter() - started)


# ---------------------------------------------------------------------------
# Fast, Opaque UI Building Blocks (Zero hover-animation / rgba repaint lag)
# ---------------------------------------------------------------------------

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
                self.setText('不支持该键，请换字母/数字/F键')

    def _refresh_ui(self) -> None:
        dark = isDarkTheme()
        if self._recording:
            self.setText('请按下按键… (Esc 取消)')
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
            disp = format_eff_key_display(self._default_key) if self._default_key else '未设置'
            self.setText(f'点击修改 ({disp})')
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
        dot.setToolTip('本地官方源已就绪' if info.get('has_source') else '首次转换自动生成官方源')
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
        self.setWindowTitle(f'选择目标角色（共 {len(characters)} 位）')
        self.resize(780, 580)
        dark = isDarkTheme()
        self.setStyleSheet(f"QDialog {{ background-color: {'#13161C' if dark else '#F3F5F9'}; }}")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText('搜索中文名、英文代号、别名或 chr_xxxx 编号…')
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._rebuild_grid)
        top.addWidget(self.search, 1)

        self.btn_all = PillPushButton(f'全部 ({len(characters)})', self)
        self.btn_all.setCheckable(True)
        self.btn_all.setChecked(True)
        self.btn_all.clicked.connect(lambda: self._set_mode('all'))
        top.addWidget(self.btn_all)

        ready_cnt = sum(1 for c in characters if c.get('has_source'))
        self.btn_ready = PillPushButton(f'本地源就绪 ({ready_cnt})', self)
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


# ---------------------------------------------------------------------------
# Page 1: Clean, High-FPS Studio Workbench
# ---------------------------------------------------------------------------

_LOG_LEVEL_RE = re.compile(
    r'^\s*(?:\[(?!warn(?:ing)?\]|error\]|fail(?:ed)?\]|traceback\]|exception\]|audit_fail\])[^\]]+\]\s*)*'
    r'\[?(warning|warn|error|fail|failed|traceback|exception|audit_fail)\]?(?=\s*(?::|$)|\s+(?!=))',
    re.IGNORECASE,
)
_PY_WARNING_RE = re.compile(r'\b\w*Warning:')
_PY_ERROR_RE = re.compile(r'\b\w*Error:')


def _log_line_level(line: str) -> str:
    m = _LOG_LEVEL_RE.match(line)
    if m:
        return 'warning' if m.group(1).lower() in ('warn', 'warning') else 'error'
    if _PY_WARNING_RE.search(line):
        return 'warning'
    if _PY_ERROR_RE.search(line):
        return 'error'
    return ''


class _MiniLogHighlighter(QSyntaxHighlighter):
    """Highlight WARNING / ERROR / DONE lines directly inside WorkspacePage.mini_log."""

    def highlightBlock(self, text: str) -> None:
        if not text:
            return
        dark = isDarkTheme()
        up = text.upper()
        level = _log_line_level(text)
        fmt = QTextCharFormat()
        if level == 'error' or 'EXIT CODE' in up:
            fmt.setForeground(QColor('#F87171' if dark else '#DC2626'))
            fmt.setFontWeight(QFont.Weight.Bold)
            self.setFormat(0, len(text), fmt)
        elif level == 'warning':
            fmt.setForeground(QColor('#FBBF24' if dark else '#B45309'))
            fmt.setBackground(QColor('#3A2B11' if dark else '#FEF3C7'))
            fmt.setFontWeight(QFont.Weight.Bold)
            self.setFormat(0, len(text), fmt)
        elif text.startswith(('DONE ', 'INSTALLED ')):
            fmt.setForeground(QColor('#4ADE80' if dark else '#15803D'))
            fmt.setFontWeight(QFont.Weight.DemiBold)
            self.setFormat(0, len(text), fmt)


class WorkspacePage(QWidget):
    mod_selected = Signal(str)
    add_to_queue_requested = Signal(str, str)
    open_profile_requested = Signal()
    open_log_requested = Signal()
    open_deps_requested = Signal()
    detect_install_requested = Signal()
    convert_requested = Signal()
    cancel_requested = Signal()

    def __init__(self, characters: list[dict[str, Any]], settings: dict[str, Any], parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName('WorkspacePage')
        self.characters = characters
        self.char_by_id = {c['id']: (idx, c) for idx, c in enumerate(characters)}
        self.selected_char_id = settings.get('character') or (characters[0]['id'] if characters else '')
        if self.selected_char_id not in self.char_by_id and characters:
            self.selected_char_id = characters[0]['id']

        self.cards: list[StudioCard] = []
        self.stage_pills: dict[str, StatusBadge] = {}
        self.last_paths: dict[str, str] = {}
        self._running = False
        self._run_started = 0.0
        self._adv_open = False

        self._clock = QTimer(self)
        self._clock.setInterval(500)
        self._clock.timeout.connect(self._tick_elapsed)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 12, 22, 14)
        outer.setSpacing(10)

        # ---- Top Header ----
        hdr = QHBoxLayout()
        hdr.setSpacing(12)
        t_box = QVBoxLayout()
        t_box.setSpacing(2)
        t_box.addWidget(TitleLabel('转换工作台', self))
        hdr.addLayout(t_box, 1)

        self.env_pill = StatusBadge('检测依赖中…', 'neutral', self)
        self.env_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.env_pill.mousePressEvent = lambda _e: self.open_deps_requested.emit()
        hdr.addWidget(self.env_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(hdr)

        # ---- Card 1: Source Mod + Target Character ----
        self.dropzone = DropZoneCard(self)
        self.dropzone.folder_dropped.connect(self.set_mod_dir)
        self.cards.append(self.dropzone)
        dz_lay = QVBoxLayout(self.dropzone)
        dz_lay.setContentsMargins(16, 12, 16, 12)
        dz_lay.setSpacing(9)

        dz_row = QHBoxLayout()
        dz_row.setSpacing(8)
        self.mod_edit = LineEdit(self)
        self.mod_edit.setPlaceholderText('拖入 EFMI / XXMI Mod 目录，或点击右侧浏览…')
        self.mod_edit.setClearButtonEnabled(True)
        if settings.get('mod_dir'):
            set_path_text(self.mod_edit, settings['mod_dir'])
        self.mod_edit.editingFinished.connect(lambda: self._emit_mod(self.mod_edit.text().strip()))
        dz_row.addWidget(self.mod_edit, 1)

        self.quick_combo = ComboBox(self)
        self.quick_combo.setMinimumWidth(180)
        self._populate_quick_mods()
        self.quick_combo.currentIndexChanged.connect(self._on_quick_picked)
        if self.quick_combo.count() > 0:
            dz_row.addWidget(self.quick_combo)
        else:
            self.quick_combo.hide()

        btn_browse = ToolButton(FIF.FOLDER, self)
        btn_browse.setToolTip('浏览选择 EFMI / XXMI Mod 目录')
        btn_browse.clicked.connect(self._browse_mod)
        dz_row.addWidget(btn_browse)

        btn_enqueue = ToolButton(FIF.ADD, self)
        btn_enqueue.setToolTip('加入批量转换队列')
        btn_enqueue.clicked.connect(self._emit_enqueue)
        dz_row.addWidget(btn_enqueue)
        dz_lay.addLayout(dz_row)

        self.sep1 = QFrame(self.dropzone)
        self.sep1.setFixedHeight(1)
        dz_lay.addWidget(self.sep1)

        # Integrated Character + Mod Info Strip
        char_row = QHBoxLayout()
        char_row.setSpacing(10)
        self.sel_avatar = QLabel(self.dropzone)
        self.sel_avatar.setFixedSize(40, 40)
        char_row.addWidget(self.sel_avatar)

        c_info = QVBoxLayout()
        c_info.setSpacing(3)
        c_top = QHBoxLayout()
        c_top.setSpacing(6)
        self.sel_name_lbl = SubtitleLabel('-', self.dropzone)
        c_top.addWidget(self.sel_name_lbl)
        self.sel_src_badge = StatusBadge('-', 'neutral', self.dropzone)
        c_top.addWidget(self.sel_src_badge)
        self.pill_format = StatusBadge('', 'neutral', self.dropzone)
        self.pill_comps = StatusBadge('', 'neutral', self.dropzone)
        self.pill_ttl = StatusBadge('', 'info', self.dropzone)
        self.pill_switches = StatusBadge('', 'success', self.dropzone)
        self.pill_detect = StatusBadge('', 'success', self.dropzone)
        for p in (self.pill_format, self.pill_comps, self.pill_ttl, self.pill_switches, self.pill_detect):
            p.hide()
            c_top.addWidget(p)
        c_top.addStretch(1)
        c_info.addLayout(c_top)

        self.sel_code_lbl = CaptionLabel('-', self.dropzone)
        self.sel_code_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        c_info.addWidget(self.sel_code_lbl)
        char_row.addLayout(c_info, 1)

        self.btn_pick_char = PushButton(FIF.PEOPLE, '切换角色', self.dropzone)
        self.btn_pick_char.setToolTip(f'手动指定目标角色（共 {len(characters)} 位）')
        self.btn_pick_char.setFixedHeight(32)
        self.btn_pick_char.clicked.connect(self._open_char_picker)
        char_row.addWidget(self.btn_pick_char)
        dz_lay.addLayout(char_row)
        outer.addWidget(self.dropzone)

        # ---- Card 2: Compact Essential Options + Collapsible Advanced Options ----
        opt_card = StudioCard(self)
        opt_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.cards.append(opt_card)
        opt_lay = QVBoxLayout(opt_card)
        opt_lay.setContentsMargins(16, 12, 16, 12)
        opt_lay.setSpacing(10)

        # Essential row: Install dir + Texture cap
        ess_row = QHBoxLayout()
        ess_row.setSpacing(10)
        ess_row.addWidget(BodyLabel('收录目录', opt_card))
        self.install_edit = LineEdit(opt_card)
        self.install_edit.setPlaceholderText(r'plugin\mod_library（可留空）')
        self.install_edit.setClearButtonEnabled(True)
        if settings.get('install_dir'):
            set_path_text(self.install_edit, settings['install_dir'])
        ess_row.addWidget(self.install_edit, 1)
        btn_detect_inst = ToolButton(FIF.SEARCH, opt_card)
        btn_detect_inst.setToolTip('自动探测游戏目录')
        btn_detect_inst.clicked.connect(self.detect_install_requested.emit)
        ess_row.addWidget(btn_detect_inst)
        btn_inst_dir = ToolButton(FIF.FOLDER, opt_card)
        btn_inst_dir.setToolTip('浏览收录目录')
        btn_inst_dir.clicked.connect(lambda: self._browse_line(self.install_edit, '选择游戏 plugin/mod_library 目录'))
        ess_row.addWidget(btn_inst_dir)

        ess_row.addSpacing(8)
        ess_row.addWidget(BodyLabel('贴图', opt_card))
        self.tex_cap_combo = ComboBox(opt_card)
        self.tex_cap_combo.addItems([
            '原图不压缩',
            '4K 上限 (4096px)',
            '智能半降 (8K→4K/4K→2K)',
            '2K 上限 (2048px)',
            '1K 上限 (1024px)',
        ])
        self.tex_cap_combo.setMinimumWidth(185)
        saved_cap = int(settings.get('max_texture_size', 0) or 0)
        cap_idx = {0: 0, 4096: 1, -1: 2, 2048: 3, 1024: 4}.get(saved_cap, 0)
        self.tex_cap_combo.setCurrentIndex(cap_idx)
        self.tex_cap_combo.setToolTip('可选压缩超大贴图防止爆显存；拼接大图推荐 4K 或智能半降')
        ess_row.addWidget(self.tex_cap_combo)
        opt_lay.addLayout(ess_row)

        # Collapsible Advanced Options Header
        adv_hdr = QHBoxLayout()
        adv_hdr.setSpacing(8)
        self.btn_toggle_adv = PushButton(FIF.CHEVRON_RIGHT, '高级选项', opt_card)
        self.btn_toggle_adv.setFixedHeight(28)
        self.btn_toggle_adv.clicked.connect(self._toggle_adv_paths)
        adv_hdr.addWidget(self.btn_toggle_adv)
        self.adv_summary_lbl = CaptionLabel('', opt_card)
        self.adv_summary_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        adv_hdr.addWidget(self.adv_summary_lbl, 1)
        self.profile_lbl = CaptionLabel('', opt_card)
        self.profile_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        self.profile_lbl.hide()
        opt_lay.addLayout(adv_hdr)

        # Hidden Advanced Options Panel (LODs, Switches, Custom Paths)
        self.adv_box = QWidget(opt_card)
        adv_lay = QVBoxLayout(self.adv_box)
        adv_lay.setContentsMargins(0, 4, 0, 0)
        adv_lay.setSpacing(9)

        self.sep2 = QFrame(self.adv_box)
        self.sep2.setFixedHeight(1)
        adv_lay.addWidget(self.sep2)

        lod_row = QHBoxLayout()
        lod_row.setSpacing(6)
        lod_row.addWidget(CaptionLabel('目标 LOD', self.adv_box))
        self.lod_buttons: list[PillPushButton] = []
        saved_lods = set(str(settings.get('lods', '0,1,2,3')).split(','))
        for i in range(4):
            b = PillPushButton(f'LOD{i}', self.adv_box)
            b.setCheckable(True)
            b.setChecked(str(i) in saved_lods or not saved_lods)
            b.setFixedHeight(25)
            b.clicked.connect(self._update_adv_summary)
            lod_row.addWidget(b)
            self.lod_buttons.append(b)
        lod_row.addStretch(1)
        adv_lay.addLayout(lod_row)

        sw_grid = QGridLayout()
        sw_grid.setHorizontalSpacing(22)
        sw_grid.setVerticalSpacing(6)

        def make_sw(row: int, col: int, text: str, checked: bool) -> SwitchButton:
            box = QHBoxLayout()
            box.setSpacing(6)
            box.addWidget(BodyLabel(text, self.adv_box))
            box.addStretch(1)
            sw = SwitchButton(self.adv_box)
            sw.setOnText('开')
            sw.setOffText('关')
            sw.setChecked(checked)
            sw.checkedChanged.connect(self._update_adv_summary)
            box.addWidget(sw)
            sw_grid.addLayout(box, row, col)
            return sw

        self.sw_switches = make_sw(0, 0, 'Switch 按键切换', settings.get('switches', True))
        self.sw_colors = make_sw(0, 1, '自动颜色变体', settings.get('colors', True))
        self.sw_ttl = make_sw(0, 2, '自动 TTL 透明', settings.get('ttl', True))
        self.sw_audit = make_sw(1, 0, 'Blender 审查', settings.get('audit', True))
        self.sw_physics = make_sw(1, 1, '实验性物理', settings.get('physics', False))
        adv_lay.addLayout(sw_grid)

        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        self.out_edit = LineEdit(self.adv_box)
        self.out_edit.setPlaceholderText('自定义输出目录（留空默认 outputs/exports）')
        self.out_edit.setClearButtonEnabled(True)
        if settings.get('out_dir'):
            set_path_text(self.out_edit, settings['out_dir'])
        path_row.addWidget(self.out_edit, 1)
        b_out = ToolButton(FIF.FOLDER, self.adv_box)
        b_out.setToolTip('选择输出包目录')
        b_out.clicked.connect(lambda: self._browse_line(self.out_edit, '选择输出包目录'))
        path_row.addWidget(b_out)

        self.eff_edit = LineEdit(self.adv_box)
        self.eff_edit.setPlaceholderText('手动覆盖官方 .eff 源（留空自动解析）')
        self.eff_edit.setClearButtonEnabled(True)
        path_row.addWidget(self.eff_edit, 1)
        b_eff = ToolButton(FIF.FOLDER, self.adv_box)
        b_eff.setToolTip('选择官方 .eff 解包目录')
        b_eff.clicked.connect(lambda: self._browse_line(self.eff_edit, '选择官方 .eff 解包目录'))
        path_row.addWidget(b_eff)
        adv_lay.addLayout(path_row)

        self.adv_box.hide()
        opt_lay.addWidget(self.adv_box)
        self._update_adv_summary()
        outer.addWidget(opt_card)

        # ---- Card 3: Execution Deck ----
        run_card = StudioCard(self)
        self.cards.append(run_card)
        run_lay = QVBoxLayout(run_card)
        run_lay.setContentsMargins(16, 12, 16, 12)
        run_lay.setSpacing(8)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.btn_convert = GoldCTAButton(FIF.PLAY, '开始转换', run_card)
        self.btn_convert.setFixedHeight(36)
        self.btn_convert.setMinimumWidth(168)
        self.btn_convert.clicked.connect(self._on_primary_clicked)
        act_row.addWidget(self.btn_convert)

        self.btn_open_install = ToolButton(FIF.FOLDER, run_card)
        self.btn_open_install.setFixedSize(36, 36)
        self.btn_open_install.setToolTip('打开游戏收录目录')
        self.btn_open_install.setEnabled(bool(self.install_edit.text().strip()))
        self.btn_open_install.clicked.connect(self._open_install_dir)
        act_row.addWidget(self.btn_open_install)

        self.btn_open_out = ToolButton(FIF.LINK, run_card)
        self.btn_open_out.setFixedSize(36, 36)
        self.btn_open_out.setToolTip('打开输出包目录')
        self.btn_open_out.setEnabled(False)
        self.btn_open_out.clicked.connect(self._open_out_dir)
        act_row.addWidget(self.btn_open_out)

        btn_lib = ToolButton(FIF.TILES, run_card)
        btn_lib.setFixedSize(36, 36)
        btn_lib.setToolTip('打开 Mod 库管理')
        btn_lib.clicked.connect(self.open_profile_requested.emit)
        act_row.addWidget(btn_lib)

        act_row.addStretch(1)

        btn_log = ToolButton(FIF.CODE, run_card)
        btn_log.setFixedSize(36, 36)
        btn_log.setToolTip('查看完整任务日志')
        btn_log.clicked.connect(self.open_log_requested.emit)
        act_row.addWidget(btn_log)
        run_lay.addLayout(act_row)

        # Sub-progress banner (downloads / extraction / index build)
        self.sub_prog_frame = QFrame(run_card)
        self.sub_prog_frame.setObjectName('SubProgFrame')
        self.sub_prog_frame.setStyleSheet("""
            QFrame#SubProgFrame {
                background-color: #1E293B;
                border: 1px solid #3B82F6;
                border-radius: 8px;
            }
        """)
        sp_lay = QVBoxLayout(self.sub_prog_frame)
        sp_lay.setContentsMargins(12, 8, 12, 8)
        sp_lay.setSpacing(4)
        self.sub_prog_lbl = CaptionLabel('正在准备依赖…', self.sub_prog_frame)
        self.sub_prog_lbl.setStyleSheet('color: #E2E8F0; background: transparent;')
        sp_lay.addWidget(self.sub_prog_lbl)
        self.sub_prog_bar = ProgressBar(self.sub_prog_frame, useAni=False)
        self.sub_prog_bar.setFixedHeight(6)
        self.sub_prog_bar.setRange(0, 100)
        sp_lay.addWidget(self.sub_prog_bar)
        self.sub_prog_frame.hide()
        run_lay.addWidget(self.sub_prog_frame)

        # Main progress + single-row 8-stage timeline
        st_row = QHBoxLayout()
        self.stage_lbl = CaptionLabel('就绪', run_card)
        self.stage_lbl.setTextColor(QColor('#525866'), QColor('#9CA3AF'))
        st_row.addWidget(self.stage_lbl, 1)
        self.elapsed_lbl = CaptionLabel('', run_card)
        self.elapsed_lbl.setTextColor(QColor('#525866'), QColor('#9CA3AF'))
        st_row.addWidget(self.elapsed_lbl)
        run_lay.addLayout(st_row)

        self.progress_bar = ProgressBar(run_card, useAni=False)
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        run_lay.addWidget(self.progress_bar)

        st_strip = QHBoxLayout()
        st_strip.setSpacing(6)
        for key, label in PIPELINE_STAGES:
            pill = StatusBadge(label, 'neutral', run_card)
            st_strip.addWidget(pill, 1)
            self.stage_pills[key] = pill
        run_lay.addLayout(st_strip)

        self.mini_log = PlainTextEdit(run_card)
        self.mini_log.setReadOnly(True)
        self.mini_log.setMinimumHeight(96)
        self.mini_log.setFont(QFont('Consolas', 9))
        self.mini_log.setPlaceholderText('转换日志输出…')
        self._mini_highlighter = _MiniLogHighlighter(self.mini_log.document())
        disable_smooth_scroll(self.mini_log)

        # Inline warning banner (shown when conversion finishes with audit/pipeline warnings)
        self.warn_banner = QFrame(run_card)
        self.warn_banner.setObjectName('WarnBanner')
        wb_lay = QHBoxLayout(self.warn_banner)
        wb_lay.setContentsMargins(12, 7, 12, 7)
        wb_lay.setSpacing(8)
        self.warn_banner_lbl = BodyLabel('', self.warn_banner)
        self.warn_banner_lbl.setWordWrap(True)
        wb_lay.addWidget(self.warn_banner_lbl, 1)
        self.warn_banner.hide()
        run_lay.addWidget(self.warn_banner)

        run_lay.addWidget(self.mini_log, 1)

        outer.addWidget(run_card, 1)

        if self.selected_char_id:
            self.select_character(self.selected_char_id)
        self.refresh_theme()

    def _toggle_adv_paths(self) -> None:
        self._adv_open = not self._adv_open
        self.adv_box.setVisible(self._adv_open)
        down_icon = getattr(FIF, 'CHEVRON_DOWN_MED', FIF.DOWN)
        self.btn_toggle_adv.setIcon(down_icon if self._adv_open else FIF.CHEVRON_RIGHT)
        if self.adv_box.parentWidget() is not None:
            self.adv_box.parentWidget().updateGeometry()
            self.adv_box.parentWidget().adjustSize()

    def _update_adv_summary(self) -> None:
        lods = [str(i) for i, b in enumerate(self.lod_buttons) if b.isChecked()]
        lod_txt = f"LOD{lods[0]}-{lods[-1]}" if len(lods) > 1 and lods == [str(x) for x in range(int(lods[0]), int(lods[-1]) + 1)] else ('LOD' + ','.join(lods) if lods else 'LOD0')
        enabled = []
        if self.sw_switches.isChecked():
            enabled.append('Switch')
        if self.sw_colors.isChecked():
            enabled.append('配色')
        if self.sw_ttl.isChecked():
            enabled.append('TTL')
        if self.sw_audit.isChecked():
            enabled.append('审查')
        if self.sw_physics.isChecked():
            enabled.append('物理')
        parts = [lod_txt, '/'.join(enabled) if enabled else '纯静态']
        self.adv_summary_lbl.setText(' · '.join(parts))

    def _open_char_picker(self) -> None:
        dlg = CharacterPickerDialog(self.characters, self.selected_char_id, self.window())
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_id:
            self.select_character(dlg.selected_id)

    def _populate_quick_mods(self) -> None:
        self.quick_combo.blockSignals(True)
        self.quick_combo.clear()
        mods_root = ROOT / 'inputs' / 'efmi-mods'
        if mods_root.is_dir():
            dirs = sorted(p for p in mods_root.iterdir() if p.is_dir() and not p.name.startswith('.'))
            if dirs:
                self.quick_combo.addItem('快速选择 inputs/efmi-mods…', userData='')
                for p in dirs:
                    self.quick_combo.addItem(p.name, userData=str(p))
        self.quick_combo.blockSignals(False)

    def _on_quick_picked(self, idx: int) -> None:
        val = self.quick_combo.itemData(idx)
        if val:
            self.set_mod_dir(str(val))

    def set_mod_dir(self, path: str) -> None:
        set_path_text(self.mod_edit, path)
        self._emit_mod(path)

    def _emit_mod(self, path: str) -> None:
        if path and Path(path).is_dir():
            self.pill_format.set_tone('info', '解析中…')
            self.pill_format.show()
            for p in (self.pill_comps, self.pill_ttl, self.pill_switches, self.pill_detect):
                p.hide()
            self.mod_selected.emit(path)

    def _emit_enqueue(self) -> None:
        p = self.mod_edit.text().strip()
        if p and Path(p).is_dir():
            self.add_to_queue_requested.emit(p, self.selected_char_id)
        else:
            InfoBar.warning('请先选择 Mod', '请先选择或拖入有效的 Mod 目录再加入队列。', duration=2400, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _browse_mod(self) -> None:
        start = self.mod_edit.text().strip() or str(ROOT / 'inputs' / 'efmi-mods')
        if not Path(start).is_dir():
            start = str(ROOT)
        picked = QFileDialog.getExistingDirectory(self, '选择 EFMI/XXMI Mod 目录', start)
        if picked:
            self.set_mod_dir(picked)

    def _browse_line(self, edit: LineEdit, title: str) -> None:
        start = edit.text().strip() or str(ROOT)
        if not Path(start).is_dir():
            start = str(ROOT)
        picked = QFileDialog.getExistingDirectory(self, title, start)
        if picked:
            set_path_text(edit, picked)
            if edit is self.install_edit:
                self.btn_open_install.setEnabled(True)

    def select_character(self, char_id: str) -> None:
        if char_id not in self.char_by_id:
            return
        self.selected_char_id = char_id
        idx, info = self.char_by_id[char_id]
        self.sel_avatar.setPixmap(load_avatar(char_id, info['display_name'], 42, idx))
        self.sel_name_lbl.setText(info['display_name'])
        self.sel_code_lbl.setText(f"{info['internal']}  ·  id: {info['id']}")
        if info.get('has_source'):
            self.sel_src_badge.set_tone('success', '本地官方源就绪')
        else:
            self.sel_src_badge.set_tone('warning', '首次自动生成源')

    def get_lods_string(self) -> str:
        picked = [str(i) for i, b in enumerate(self.lod_buttons) if b.isChecked()]
        return ','.join(picked) if picked else '0'

    def update_mod_inspect(self, result: dict[str, Any]) -> None:
        if result.get('ok'):
            self.pill_format.set_tone('accent', result['format'])
            self.pill_format.show()
            self.pill_comps.set_tone('neutral', f"{result['components']} 组件")
            self.pill_comps.show()
            if result.get('ttl_draws'):
                self.pill_ttl.set_tone('info', f"{result['ttl_draws']} TTL")
                self.pill_ttl.show()
            else:
                self.pill_ttl.hide()
            sw_cnt = len(result.get('switches') or [])
            if sw_cnt:
                self.pill_switches.set_tone('success', f'{sw_cnt} 按键')
                self.pill_switches.show()
            else:
                self.pill_switches.hide()
            det = result.get('detected_character')
            if det and det in self.char_by_id:
                self.select_character(det)
                self.pill_detect.set_tone('success', '自动识别')
                self.pill_detect.setToolTip(result.get('detected_reason', ''))
                self.pill_detect.show()
            else:
                self.pill_detect.hide()
        else:
            self.pill_format.set_tone('error', '解析失败')
            self.pill_format.show()
            self.pill_comps.set_tone('neutral', result.get('error', '')[:36])
            self.pill_comps.show()
            self.pill_ttl.hide()
            self.pill_switches.hide()
            self.pill_detect.hide()

    def update_profile_summary(self, detected_sw: int, overrides_cnt: int, has_custom_ttl: bool, has_cloth_rules: bool) -> None:
        extras = []
        if overrides_cnt:
            extras.append(f'已自定义 {overrides_cnt} 项按键/名称')
        if has_custom_ttl:
            extras.append('手动 TTL')
        if has_cloth_rules:
            extras.append('布料物理')
        detail = ' · '.join(extras) if extras else '全部使用默认键位与名称'
        self.profile_lbl.setText(f'识别到 {detected_sw} 个游戏内按键 · {detail}')

    def update_env_summary(self, info: dict[str, dict[str, Any]]) -> None:
        core_ok = info.get('blender', {}).get('ok') and info.get('eff_addon', {}).get('ok')
        ready = sum(1 for v in info.values() if v.get('ok'))
        total = len(info)
        if core_ok:
            self.env_pill.set_tone('success', f'● 依赖就绪 ({ready}/{total})')
        else:
            self.env_pill.set_tone('warning', f'● 缺少核心依赖 ({ready}/{total}) · 点击管理')
        if not self.install_edit.text().strip():
            mods_dir = info.get('game_dir', {}).get('mods_dir', '')
            if mods_dir:
                set_path_text(self.install_edit, mods_dir)
                self.btn_open_install.setEnabled(True)

    def set_running(self, running: bool) -> None:
        self._running = running
        if running:
            self._run_started = time.perf_counter()
            self._clock.start()
            self.btn_convert.setText('停止转换')
            self.btn_convert.set_fluent_icon(FIF.CLOSE)
            self.btn_convert.set_danger(True)
            self.mini_log.clear()
            self.warn_banner.hide()
            self.sub_prog_frame.hide()
            for pill in self.stage_pills.values():
                pill.set_tone('neutral')
            self.progress_bar.setValue(4)
            self.stage_lbl.setText('正在初始化转换流程…')
            self.elapsed_lbl.setText('00:00')
        else:
            self._clock.stop()
            self.sub_prog_frame.hide()
            self.btn_convert.setText('开始转换')
            self.btn_convert.set_fluent_icon(FIF.PLAY)
            self.btn_convert.set_danger(False)

    def _tick_elapsed(self) -> None:
        sec = int(time.perf_counter() - self._run_started)
        self.elapsed_lbl.setText(f'{sec // 60:02d}:{sec % 60:02d}')

    def handle_progress_event(self, payload: dict[str, Any]) -> None:
        stage = payload.get('stage', '')
        name = payload.get('name', '')
        pct = int(payload.get('percent', -1))

        if stage == 'download':
            self.sub_prog_frame.show()
            done_mb = payload.get('done_mb', 0.0)
            total_mb = payload.get('total_mb', 0.0)
            spd = payload.get('speed_mbps', 0.0)
            if total_mb > 0:
                self.sub_prog_bar.setRange(0, 100)
                self.sub_prog_bar.setValue(max(0, min(100, pct)))
                self.sub_prog_lbl.setText(f'⬇ 下载 {name}：{done_mb:.1f} / {total_mb:.1f} MB ({spd:.1f} MB/s)')
            else:
                self.sub_prog_bar.setRange(0, 0)
                self.sub_prog_lbl.setText(f'⬇ 下载 {name}：{done_mb:.1f} MB ({spd:.1f} MB/s)')
            self.stage_lbl.setText(f'正在下载依赖：{name}')
            return

        if stage == 'extract':
            self.sub_prog_frame.show()
            self.sub_prog_bar.setRange(0, 100)
            self.sub_prog_bar.setValue(max(0, min(100, pct)))
            self.sub_prog_lbl.setText(f'📦 解压 {name}：{pct}%')
            return

        if stage in ('download_done', 'shared_tools'):
            self.sub_prog_frame.show()
            if pct < 0:
                self.sub_prog_bar.setRange(0, 0)
            else:
                self.sub_prog_bar.setRange(0, 100)
                self.sub_prog_bar.setValue(pct)
            self.sub_prog_lbl.setText(f'⚙ {name}')
            return

        if stage == 'index':
            self.sub_prog_frame.show()
            self.stage_pills['source'].set_tone('accent')
            txt = format_index_progress_text(payload)
            if pct >= 0:
                self.sub_prog_bar.setRange(0, 100)
                self.sub_prog_bar.setValue(max(0, min(100, pct)))
            else:
                self.sub_prog_bar.setRange(0, 0)
            self.sub_prog_lbl.setText(txt)
            self.stage_lbl.setText(name)
            return

        if stage == 'source':
            self.sub_prog_frame.hide()
            self.stage_pills['source'].set_tone('success' if pct >= 100 else 'accent')
            self.stage_lbl.setText(name)
            return

        if stage == 'pipeline':
            self.sub_prog_frame.hide()
            step = payload.get('step', '')
            order = [k for k, _ in PIPELINE_STAGES]
            if step in order:
                idx = order.index(step)
                for i, k in enumerate(order):
                    if i < idx:
                        if k == 'source' and self.stage_pills[k]._tone == 'neutral':
                            continue
                        if k == 'physics' and not self.sw_physics.isChecked():
                            continue
                        self.stage_pills[k].set_tone('success')
                    elif i == idx:
                        self.stage_pills[k].set_tone('accent')
            if pct >= 0:
                self.progress_bar.setValue(min(100, pct))
            self.stage_lbl.setText(name)

    def mark_finished(self, code: int, elapsed: float, warnings: list[str] | None = None) -> None:
        self.set_running(False)
        self.elapsed_lbl.setText(f'{elapsed:.1f}s')
        warns = [w.strip() for w in (warnings or []) if w.strip()]
        if code == 0:
            for k, pill in self.stage_pills.items():
                if k in ('source', 'physics') and pill._tone == 'neutral':
                    continue
                if k == 'install' and not self.install_edit.text().strip():
                    continue
                pill.set_tone('success')
            self.progress_bar.setValue(100)
            if warns:
                self.stage_lbl.setText(f'⚠ 转换完成（含 {len(warns)} 条警告）')
                preview = '\n'.join(f'• {w}' for w in warns[:4])
                if len(warns) > 4:
                    preview += f'\n… 其余 {len(warns) - 4} 条请点右上角完整日志查看'
                self.warn_banner_lbl.setText(f'检测到 {len(warns)} 条转换警告：\n{preview}')
                self.warn_banner.show()
            else:
                self.stage_lbl.setText('✓ 转换完成')
                self.warn_banner.hide()
            self.btn_open_out.setEnabled(bool(self.last_paths.get('out')))
            self.btn_open_install.setEnabled(bool(self.last_paths.get('installed') or self.install_edit.text().strip()))
        elif code == -1:
            self.stage_lbl.setText('已手动停止')
            self.warn_banner.hide()
        else:
            for pill in self.stage_pills.values():
                if pill._tone == 'accent':
                    pill.set_tone('error')
            self.stage_lbl.setText(f'✗ 失败（退出码 {code}）')
            self.warn_banner.hide()

    def append_mini_log(self, text: str) -> None:
        self.mini_log.moveCursor(QTextCursor.MoveOperation.End)
        self.mini_log.insertPlainText(text)
        self.mini_log.moveCursor(QTextCursor.MoveOperation.End)

    def _on_primary_clicked(self) -> None:
        if self._running:
            self.cancel_requested.emit()
        else:
            self.convert_requested.emit()

    def _open_out_dir(self) -> None:
        p = self.last_paths.get('out') or self.out_edit.text().strip()
        if p and Path(p).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(p).resolve())))

    def _open_install_dir(self) -> None:
        p = self.last_paths.get('installed') or self.install_edit.text().strip()
        if p and Path(p).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(p).resolve())))

    def refresh_theme(self) -> None:
        for card in self.cards:
            card.refresh_theme()
        self.btn_convert.refresh_theme()
        sep_col = '#2B3140' if isDarkTheme() else '#E5E7EB'
        self.sep1.setStyleSheet(f'background-color: {sep_col}; border: none;')
        self.sep2.setStyleSheet(f'background-color: {sep_col}; border: none;')
        dark = isDarkTheme()
        wb_bg = '#3A2B11' if dark else '#FFFBEB'
        wb_bd = '#B45309' if dark else '#F59E0B'
        wb_fg = '#FDE68A' if dark else '#92400E'
        self.warn_banner.setStyleSheet(
            f'QFrame#WarnBanner {{ background-color: {wb_bg}; border: 1px solid {wb_bd}; border-radius: 8px; }}'
        )
        self.warn_banner_lbl.setStyleSheet(f'color: {wb_fg}; background: transparent;')
        self._mini_highlighter.rehighlight()
        for pill in (
            self.env_pill, self.pill_format, self.pill_comps,
            self.pill_ttl, self.pill_switches, self.pill_detect, self.sel_src_badge,
            *self.stage_pills.values(),
        ):
            pill._apply_style()


# ---------------------------------------------------------------------------
# Page 2: Batch Conversion Queue
# ---------------------------------------------------------------------------

class QueuePage(QWidget):
    batch_start_requested = Signal(list)
    batch_cancel_requested = Signal()

    def __init__(self, characters: list[dict[str, Any]], parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName('QueuePage')
        self.setAcceptDrops(True)
        self.characters = characters
        self._running = False
        self._items: list[dict[str, Any]] = []
        self.cards: list[StudioCard] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 16, 24, 18)
        lay.setSpacing(12)

        lay.addWidget(TitleLabel('批量队列', self))

        bar = QHBoxLayout()
        bar.setSpacing(8)
        btn_import_all = PrimaryPushButton(FIF.FOLDER_ADD, '导入 inputs/efmi-mods 全部', self)
        btn_import_all.clicked.connect(self._import_inputs_folder)
        bar.addWidget(btn_import_all)

        btn_add = PushButton(FIF.ADD, '添加目录', self)
        btn_add.clicked.connect(self._browse_add)
        bar.addWidget(btn_add)

        btn_rm = PushButton(FIF.DELETE, '移除选中', self)
        btn_rm.clicked.connect(self._remove_selected)
        bar.addWidget(btn_rm)

        btn_clr = PushButton(FIF.BROOM, '清空列表', self)
        btn_clr.clicked.connect(self._clear_all)
        bar.addWidget(btn_clr)
        bar.addStretch(1)
        lay.addLayout(bar)

        card = StudioCard(self)
        self.cards.append(card)
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(10, 10, 10, 10)
        self.table = TableWidget(card)
        disable_smooth_scroll(self.table)
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(['启用', 'Mod 目录', '目标角色（自动识别 / 可修改）', '识别依据', '状态'])
        self.table.verticalHeader().hide()
        self.table.setBorderVisible(True)
        self.table.setBorderRadius(8)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 52)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(2, 220)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(4, 150)
        c_lay.addWidget(self.table)
        lay.addWidget(card, 1)

        foot = StudioCard(self)
        self.cards.append(foot)
        f_lay = QHBoxLayout(foot)
        f_lay.setContentsMargins(14, 10, 14, 10)
        f_lay.setSpacing(12)

        self.btn_run = GoldCTAButton(FIF.PLAY, '开始批量转换', foot)
        self.btn_run.setFixedHeight(36)
        self.btn_run.setMinimumWidth(156)
        self.btn_run.clicked.connect(self._on_run_clicked)
        f_lay.addWidget(self.btn_run)

        self.batch_prog = ProgressBar(foot)
        self.batch_prog.setRange(0, 100)
        self.batch_prog.setValue(0)
        f_lay.addWidget(self.batch_prog, 1)

        self.batch_lbl = CaptionLabel('队列为空', foot)
        self.batch_lbl.setMinimumWidth(150)
        self.batch_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        f_lay.addWidget(self.batch_lbl)
        lay.addWidget(foot)

    def add_mod(self, mod_dir: str, char_id: str | None = None) -> None:
        p = str(Path(mod_dir).resolve())
        if any(x['mod_dir'] == p for x in self._items):
            return
        reason = '手动指定'
        if not char_id:
            det, det_reason = auto_detect_character(ROOT, Path(p))
            char_id = det or (self.characters[0]['id'] if self.characters else '')
            reason = det_reason or '未命中，请核对'
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setRowHeight(row, 42)

        chk_wrap = QWidget()
        chk_lay = QHBoxLayout(chk_wrap)
        chk_lay.setContentsMargins(0, 0, 0, 0)
        chk_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        chk = QCheckBox()
        chk.setChecked(True)
        chk_lay.addWidget(chk)
        self.table.setCellWidget(row, 0, chk_wrap)

        it_name = QTableWidgetItem(Path(p).name)
        it_name.setToolTip(p)
        it_name.setFlags(it_name.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 1, it_name)

        combo = ComboBox()
        sel_idx = 0
        for i, c in enumerate(self.characters):
            combo.addItem(f"{c['display_name']} ({c['internal'].replace('chr_', '')})", userData=c['id'])
            if c['id'] == char_id:
                sel_idx = i
        combo.setCurrentIndex(sel_idx)
        self.table.setCellWidget(row, 2, combo)

        it_reason = QTableWidgetItem(reason)
        it_reason.setFlags(it_reason.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 3, it_reason)

        it_status = QTableWidgetItem('等待中')
        it_status.setFlags(it_status.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 4, it_status)

        self._items.append({'mod_dir': p, 'checkbox': chk, 'combo': combo})
        self.batch_lbl.setText(f'共 {len(self._items)} 项待处理')

    def _import_inputs_folder(self) -> None:
        base = ROOT / 'inputs' / 'efmi-mods'
        if not base.is_dir():
            InfoBar.warning('目录不存在', str(base), duration=2500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        added = 0
        for p in sorted(base.iterdir()):
            if p.is_dir() and not p.name.startswith('.'):
                before = len(self._items)
                self.add_mod(str(p))
                if len(self._items) > before:
                    added += 1
        InfoBar.success('导入完成', f'新增 {added} 个 Mod 到批量队列', duration=2500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _browse_add(self) -> None:
        picked = QFileDialog.getExistingDirectory(self, '添加 EFMI/XXMI Mod 目录', str(ROOT / 'inputs' / 'efmi-mods'))
        if picked:
            self.add_mod(picked)

    def _remove_selected(self) -> None:
        if self._running:
            return
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)
            del self._items[r]
        self.batch_lbl.setText(f'共 {len(self._items)} 项' if self._items else '队列为空')

    def _clear_all(self) -> None:
        if self._running:
            return
        self.table.setRowCount(0)
        self._items.clear()
        self.batch_prog.setValue(0)
        self.batch_lbl.setText('队列为空')

    def _on_run_clicked(self) -> None:
        if self._running:
            self.batch_cancel_requested.emit()
            return
        jobs = []
        for idx, item in enumerate(self._items):
            if item['checkbox'].isChecked():
                jobs.append({'row': idx, 'mod_dir': item['mod_dir'], 'char_id': item['combo'].currentData()})
                self.set_row_status(idx, '排队中…')
        if not jobs:
            InfoBar.warning('队列为空', '请先添加并勾选至少一个 Mod。', duration=2400, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        self.batch_start_requested.emit(jobs)

    def set_running(self, running: bool) -> None:
        self._running = running
        if running:
            self.btn_run.setText('停止批量任务')
            self.btn_run.set_fluent_icon(FIF.CLOSE)
            self.btn_run.set_danger(True)
        else:
            self.btn_run.setText('开始批量转换')
            self.btn_run.set_fluent_icon(FIF.PLAY)
            self.btn_run.set_danger(False)

    def set_row_status(self, row: int, text: str) -> None:
        if 0 <= row < self.table.rowCount() and self.table.item(row, 4):
            self.table.item(row, 4).setText(text)

    def set_batch_progress(self, done: int, total: int, ok: int, fail: int) -> None:
        pct = int(done * 100 / max(1, total))
        self.batch_prog.setValue(pct)
        self.batch_lbl.setText(f'进度 {done}/{total} · 成功 {ok} · 失败 {fail}')

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            if url.isLocalFile() and Path(url.toLocalFile()).is_dir():
                self.add_mod(url.toLocalFile())

    def refresh_theme(self) -> None:
        for c in self.cards:
            c.refresh_theme()
        self.btn_run.refresh_theme()


# ---------------------------------------------------------------------------
# Page 3: Visual In-Game Keybind & Display Name Editor (+ Per-Mod Overrides)
# ---------------------------------------------------------------------------

class SwitchRowWidget(QFrame):
    """One intuitive row representing a single in-game EFF Mod 按键控制 button."""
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
        self.hint_lbl = CaptionLabel(hint or '开关变量', self)
        self.hint_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        c1.addWidget(self.hint_lbl)
        c1_wrap = QWidget(self)
        c1_wrap.setLayout(c1)
        c1_wrap.setFixedWidth(215)
        lay.addWidget(c1_wrap)

        # Col 2: Effective Default EFF Key (+ mapping note if raw EFMI key was invalid)
        c2 = QVBoxLayout()
        c2.setSpacing(2)
        eff_disp = format_eff_key_display(default_eff_key) if default_eff_key else '自动分配'
        self.def_key_lbl = BodyLabel(eff_disp, self)
        self.def_key_lbl.setFont(QFont('Consolas', 9, QFont.Weight.DemiBold))
        c2.addWidget(self.def_key_lbl)
        if key_auto_mapped and source_key:
            note = f'原 {source_key} 自动映射'
        elif source_key:
            note = f'来自 INI ({source_key})'
        else:
            note = '自动分配'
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
        self.btn_reset_key.setToolTip('恢复默认快捷键')
        self.btn_reset_key.clicked.connect(self._reset_key)
        lay.addWidget(self.btn_reset_key)

        # Col 4: In-game Display Name input
        self.label_edit = LineEdit(self)
        self.label_edit.setFixedHeight(30)
        default_name = f'EFMI_{variable.lstrip("$")}'
        self.label_edit.setPlaceholderText(f'留空显示 {default_name}（例如：外套配色 / 纱裙）')
        self.label_edit.setText(custom_label)
        self.label_edit.setClearButtonEnabled(True)
        self.label_edit.textChanged.connect(self._on_edited)
        lay.addWidget(self.label_edit, 1)

        # Col 5: Live In-Game EFF Panel Button Preview
        self.preview_lbl = QLabel(self)
        self.preview_lbl.setFixedSize(210, 30)
        self.preview_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_lbl.setToolTip('导出后在游戏内「EFF Mod 按键控制」面板中显示的实际效果')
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
        # Authentic in-game EFF Mod 按键控制 dark slate-blue button styling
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
        t_col.addWidget(TitleLabel('游戏内按键与显示名配置', self))
        self.target_lbl = CaptionLabel('修改后的快捷键与中文名称会直接写入导出包 mod.ini，并在游戏内「EFF Mod 按键控制」面板显示（按单个 Mod 独立保存）', self)
        self.target_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        t_col.addWidget(self.target_lbl)
        hdr.addLayout(t_col, 1)

        btn_scan = PushButton(FIF.SYNC, '重新扫描 INI', self)
        btn_scan.clicked.connect(self.rescan_requested.emit)
        hdr.addWidget(btn_scan)

        btn_clr = PushButton(FIF.BROOM, '全部恢复默认', self)
        btn_clr.clicked.connect(self._clear_overrides)
        hdr.addWidget(btn_clr)

        self.btn_save = GoldCTAButton(FIF.SAVE, '保存到当前 Mod', self)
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
            ('变量 / 作用部位', 215),
            ('默认 EFF 按键', 128),
            ('自定义快捷键（点击录制）', 188),
            ('游戏内显示名称（直接输入）', 0),
            ('游戏内面板预览', 210),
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

        self.empty_lbl = BodyLabel('请先在“转换工作台”加载一个 EFMI / XXMI Mod，这里将自动列出所有可自定义的游戏内按键。', self.rows_host)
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
        self.btn_dev = PushButton(FIF.CHEVRON_RIGHT, '高级覆写（手动 TTL 透明材质 Token / 布料物理权重规则，通常无需修改）', dev_card)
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
        ttl_row.addWidget(BodyLabel('手动 TTL Donor Token:', self.dev_body))
        self.ttl_token_edit = LineEdit(self.dev_body)
        self.ttl_token_edit.setPlaceholderText('留空 = 自动探测官方透明布料（推荐）；例：S_actor_zhuangfy_cloth_02_lod0')
        self.ttl_token_edit.setClearButtonEnabled(True)
        self.ttl_token_edit.textChanged.connect(self._emit_summary)
        ttl_row.addWidget(self.ttl_token_edit, 1)
        db_lay.addLayout(ttl_row)

        db_lay.addWidget(CaptionLabel('实验性布料物理权重转移规则 JSON（仅在开启 Physics 时生效）', self.dev_body))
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
        dest = mod_profile_path(ROOT, self._mod_dir)
        self.target_lbl.setText(f'当前 Mod：{self._mod_dir.name}  ·  修改实时生效于转换导出  ·  配置文件：{dest.name}')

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
                    hint='已保存自定义项',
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
            p = mod_profile_path(ROOT, self._mod_dir)
            if p.is_file():
                try:
                    p.unlink()
                except Exception:
                    pass
            return None
        return save_mod_profile(ROOT, self._mod_dir, prof)

    def _save_profile_explicit(self) -> None:
        if self._mod_dir is None:
            InfoBar.warning('请先选择 Mod', '请先在工作台加载一个 Mod 目录。', duration=2400, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        try:
            prof = self.build_profile_dict()
        except Exception as exc:
            InfoBar.error('JSON 格式错误', f'布料物理规则 JSON 解析失败：{exc}', duration=4000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        path = save_mod_profile(ROOT, self._mod_dir, prof)
        InfoBar.success('已保存按键与专属配置', f'下次转换自动生效：{path.name}', duration=2800, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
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


# ---------------------------------------------------------------------------
# Page 4: Dependency & Download Center
# ---------------------------------------------------------------------------

class DependencyCard(StudioCard):
    action_requested = Signal(str, str)  # (dep_key, action_name)
    browse_requested = Signal(str)
    cancel_requested = Signal()

    def __init__(
        self,
        key: str,
        title: str,
        actions: list[tuple[str, str, bool]],  # [(action_name, label, is_primary), ...]
        can_browse: bool,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.dep_key = key
        self._path = ''
        self.action_buttons: list[PushButton] = []
        self._action_btn_map: dict[str, PushButton] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.title_lbl = StrongBodyLabel(title, self)
        top.addWidget(self.title_lbl)
        self.badge = StatusBadge('检测中', 'neutral', self)
        top.addWidget(self.badge)
        top.addStretch(1)

        if can_browse:
            self.btn_browse = PushButton(FIF.FOLDER, '指定路径', self)
            self.btn_browse.setFixedHeight(30)
            self.btn_browse.clicked.connect(lambda: self.browse_requested.emit(self.dep_key))
            top.addWidget(self.btn_browse)

        self.btn_open = ToolButton(FIF.LINK, self)
        self.btn_open.setFixedSize(30, 30)
        self.btn_open.setToolTip('打开所在目录')
        self.btn_open.setEnabled(False)
        self.btn_open.clicked.connect(self._open_dir)
        top.addWidget(self.btn_open)

        for action_name, act_label, is_primary in actions:
            if is_primary:
                btn = PrimaryPushButton(FIF.UPDATE, act_label, self)
            else:
                icon = FIF.DELETE if 'uninstall' in action_name else (FIF.FOLDER if action_name == 'import-index' else FIF.DOWNLOAD)
                btn = PushButton(icon, act_label, self)
            btn.setFixedHeight(30)
            btn.clicked.connect(lambda _=False, a=action_name: self.action_requested.emit(self.dep_key, a))
            top.addWidget(btn)
            self.action_buttons.append(btn)
            self._action_btn_map[action_name] = btn
        lay.addLayout(top)

        self.path_lbl = CaptionLabel('正在检测…', self)
        self.path_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        self.path_lbl.setWordWrap(True)
        lay.addWidget(self.path_lbl)

        self.prog_wrap = QWidget(self)
        p_lay = QVBoxLayout(self.prog_wrap)
        p_lay.setContentsMargins(0, 4, 0, 0)
        p_lay.setSpacing(5)
        p_hdr = QHBoxLayout()
        p_hdr.setSpacing(8)
        self.prog_lbl = CaptionLabel('', self.prog_wrap)
        self.prog_lbl.setTextColor(QColor('#1E293B'), QColor('#E2E8F0'))
        p_hdr.addWidget(self.prog_lbl, 1)
        self.btn_stop = PushButton(FIF.CLOSE, '停止', self.prog_wrap)
        self.btn_stop.setFixedHeight(24)
        self.btn_stop.clicked.connect(self.cancel_requested.emit)
        p_hdr.addWidget(self.btn_stop)
        p_lay.addLayout(p_hdr)
        self.prog_bar = ProgressBar(self.prog_wrap, useAni=False)
        self.prog_bar.setFixedHeight(6)
        self.prog_bar.setRange(0, 100)
        p_lay.addWidget(self.prog_bar)
        self.prog_wrap.hide()
        lay.addWidget(self.prog_wrap)

    def update_status(self, data: dict[str, Any]) -> None:
        ok = bool(data.get('ok'))
        needs_update = bool(data.get('needs_update'))
        installed = bool(data.get('installed', ok))
        self._path = data.get('path', '')
        if ok:
            self.badge.set_tone('success', '已就绪')
        elif needs_update:
            self.badge.set_tone('info', '可更新')
        else:
            self.badge.set_tone('warning', '未安装' if self.dep_key in ('eff_switcher', 'eff_runtime') else '未就绪')
        hint = data.get('hint', '')
        txt = f'{self._path}  ({hint})' if self._path and hint and hint not in self._path else (self._path or hint)
        self.path_lbl.setText(txt or '-')
        self.btn_open.setEnabled(bool(self._path and Path(self._path).exists()))
        for uninst_key in ('uninstall-switcher', 'uninstall-eff-runtime'):
            uninst_btn = self._action_btn_map.get(uninst_key)
            if uninst_btn is not None:
                uninst_btn.setVisible(installed)
        inst_sw = self._action_btn_map.get('install-switcher')
        if inst_sw is not None:
            inst_sw.setText('更新插件' if needs_update else ('重新安装' if ok else '一键安装'))
            inst_sw.setEnabled(bool(data.get('installable', False)))
        inst_rt = self._action_btn_map.get('install-eff-runtime')
        if inst_rt is not None:
            inst_rt.setText('检查并更新' if installed else '一键安装')
            inst_rt.setEnabled(bool(data.get('installable', False)))

    def set_progress(self, visible: bool, text: str = '', pct: int = 0) -> None:
        self.prog_wrap.setVisible(visible)
        if visible:
            self.prog_lbl.setText(text)
            if pct < 0:
                self.prog_bar.setRange(0, 0)
            else:
                self.prog_bar.setRange(0, 100)
                self.prog_bar.setValue(max(0, min(100, pct)))

    def _open_dir(self) -> None:
        p = Path(self._path)
        target = p if p.is_dir() else p.parent
        if target.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.resolve())))

    def refresh_theme(self) -> None:
        super().refresh_theme()
        if hasattr(self, 'badge'):
            self.badge._apply_style()


class DepsPage(QScrollArea):
    reprobe_requested = Signal()
    install_dep_requested = Signal(str, str, str)  # (dep_key, action_name, extra_arg)
    install_all_missing_requested = Signal()
    cancel_dep_requested = Signal()
    custom_path_changed = Signal(str, str)
    theme_changed = Signal(str)

    def __init__(self, settings: dict[str, Any], parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName('DepsPage')
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.cards: dict[str, DependencyCard] = {}
        self._active_dep: str | None = None

        container = QWidget(self)
        container.setObjectName('DepsContainer')
        self.setWidget(container)
        self.setStyleSheet('QScrollArea { background: transparent; border: none; } QWidget#DepsContainer { background: transparent; }')

        lay = QVBoxLayout(container)
        lay.setContentsMargins(24, 16, 24, 22)
        lay.setSpacing(12)

        hdr = QHBoxLayout()
        hdr.addWidget(TitleLabel('依赖与下载', self))
        hdr.addStretch(1)

        btn_recheck = PushButton(FIF.SYNC, '重新检测', self)
        btn_recheck.clicked.connect(self.reprobe_requested.emit)
        hdr.addWidget(btn_recheck)

        self.btn_install_all = PrimaryPushButton(FIF.UPDATE, '一键补全缺失依赖', self)
        self.btn_install_all.clicked.connect(self._on_install_all_or_cancel)
        hdr.addWidget(self.btn_install_all)
        lay.addLayout(hdr)

        specs = [
            ('blender', 'Blender 5.2.5 Portable', [('install-blender', '下载安装', True)], True),
            ('eff_addon', 'EFF_Blender 插件', [('update-addon', '安装 / 更新', True)], False),
            ('shared_tools', 'EFF Shared Native Tools', [('install-shared-tools', '自动准备', True)], False),
            ('animestudio', 'AnimeStudio', [('update-animestudio', '安装 / 更新', True)], False),
            (
                'eff_index',
                'Endfield 资产索引 (eidx)',
                [
                    ('import-index', '导入本地包', False),
                    ('download-index', '下载预建索引', False),
                    ('update-index', '本地增量更新', True),
                ],
                False,
            ),
            ('game_dir', '终末地游戏目录', [], True),
            (
                'eff_runtime',
                'EFF 运行时框架 (eff.dll)',
                [
                    ('uninstall-eff-runtime', '卸载', False),
                    ('install-eff-runtime', '一键安装', True),
                ],
                False,
            ),
            (
                'eff_switcher',
                f'EFF Mod Switcher v{SWITCHER_VERSION}',
                [
                    ('uninstall-switcher', '卸载', False),
                    ('install-switcher', '一键安装', True),
                ],
                False,
            ),
        ]
        for key, title, actions, can_browse in specs:
            card = DependencyCard(key, title, actions, can_browse, container)
            card.action_requested.connect(self._on_card_action)
            card.browse_requested.connect(self._browse_dep)
            card.cancel_requested.connect(self.cancel_dep_requested.emit)
            lay.addWidget(card)
            self.cards[key] = card

        self.pref_card = StudioCard(container)
        p_lay = QVBoxLayout(self.pref_card)
        p_lay.setContentsMargins(16, 12, 16, 12)
        p_lay.setSpacing(10)
        p_lay.addWidget(StrongBodyLabel('界面与下载偏好', self.pref_card))

        t_row = QHBoxLayout()
        t_row.addWidget(BodyLabel('界面主题', self.pref_card))
        t_row.addStretch(1)
        self.theme_combo = ComboBox(self.pref_card)
        self.theme_combo.addItems(['深色模式', '浅色模式', '跟随系统'])
        t_map = {'dark': 0, 'light': 1, 'auto': 2}
        self.theme_combo.setCurrentIndex(t_map.get(settings.get('theme', 'dark'), 0))
        self.theme_combo.currentIndexChanged.connect(lambda i: self.theme_changed.emit(('dark', 'light', 'auto')[i]))
        t_row.addWidget(self.theme_combo)
        p_lay.addLayout(t_row)

        dl_row = QHBoxLayout()
        dl_row.addWidget(BodyLabel('转换时若缺少依赖自动下载', self.pref_card))
        dl_row.addStretch(1)
        self.sw_auto_dl = SwitchButton(self.pref_card)
        self.sw_auto_dl.setOnText('允许')
        self.sw_auto_dl.setOffText('禁止')
        self.sw_auto_dl.setChecked(settings.get('allow_download', True))
        dl_row.addWidget(self.sw_auto_dl)
        p_lay.addLayout(dl_row)
        lay.addWidget(self.pref_card)
        lay.addStretch(1)

    def _on_card_action(self, dep_key: str, action_name: str) -> None:
        if action_name == 'import-index':
            picked, _ = QFileDialog.getOpenFileName(
                self,
                '选择预建索引压缩包 (.effindex.gz)',
                str(ROOT / 'dependencies' / '_downloads'),
                'Endfield Index (*.effindex.gz *.gz);;All Files (*.*)',
            )
            if not picked:
                return
            self.install_dep_requested.emit(dep_key, action_name, picked)
            return
        self.install_dep_requested.emit(dep_key, action_name, '')

    def update_all(self, info: dict[str, dict[str, Any]]) -> None:
        for k, card in self.cards.items():
            if k in info:
                card.update_status(info[k])

    def set_active_dep(self, dep_key: str | None) -> None:
        self._active_dep = dep_key
        busy = dep_key is not None
        for k, card in self.cards.items():
            for btn in card.action_buttons:
                btn.setEnabled(not busy)
            if k != dep_key:
                card.set_progress(False)
        if busy:
            self.btn_install_all.setText('停止当前任务')
            self.btn_install_all.setIcon(FIF.CLOSE)
            if dep_key in self.cards:
                self.cards[dep_key].set_progress(True, '正在启动任务…', -1)
        else:
            self.btn_install_all.setText('一键补全缺失依赖')
            self.btn_install_all.setIcon(FIF.UPDATE)

    def handle_progress(self, payload: dict[str, Any]) -> None:
        if not self._active_dep or self._active_dep not in self.cards:
            return
        card = self.cards[self._active_dep]
        stage = payload.get('stage', '')
        name = payload.get('name', '')
        pct = int(payload.get('percent', -1))
        if stage == 'download':
            d_mb = payload.get('done_mb', 0.0)
            t_mb = payload.get('total_mb', 0.0)
            spd = payload.get('speed_mbps', 0.0)
            txt = (
                f'⬇ 正在下载 {name}：{d_mb:.1f} / {t_mb:.1f} MB ({pct}%)  |  {spd:.1f} MB/s'
                if t_mb else
                f'⬇ 正在下载 {name}：{d_mb:.1f} MB  |  {spd:.1f} MB/s'
            )
            card.set_progress(True, txt, pct)
        elif stage == 'extract':
            card.set_progress(True, f'📦 正在解压 {name}：{pct}% ({payload.get("done_files", 0):,} / {payload.get("total_files", 0):,} 文件)', pct)
        elif stage == 'index':
            card.set_progress(True, format_index_progress_text(payload), pct)
        elif stage in ('shared_tools', 'download_done', 'switcher', 'eff_runtime', 'addon', 'animestudio'):
            card.set_progress(True, f'⚙ {name}', pct)

    def _on_install_all_or_cancel(self) -> None:
        if self._active_dep is not None:
            self.cancel_dep_requested.emit()
        else:
            self.install_all_missing_requested.emit()

    def _browse_dep(self, key: str) -> None:
        if key == 'blender':
            picked, _ = QFileDialog.getOpenFileName(self, '选择 Blender 5.2 blender.exe', 'C:/Program Files', 'Blender (blender.exe)')
        else:
            picked = QFileDialog.getExistingDirectory(self, '选择终末地游戏目录（含 Endfield.exe）', str(ROOT))
        if picked:
            self.custom_path_changed.emit(key, picked)

    def refresh_theme(self) -> None:
        for card in self.cards.values():
            card.refresh_theme()
        self.pref_card.refresh_theme()


# ---------------------------------------------------------------------------
# Page 5: Color-Coded Task Console
# ---------------------------------------------------------------------------

class LogPage(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName('LogPage')
        self.last_paths: dict[str, str] = {}
        self.env_info: dict[str, dict[str, Any]] = {}
        self._raw_lines: list[str] = []
        self._only_issues = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 16, 24, 18)
        lay.setSpacing(10)

        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        hdr.addWidget(TitleLabel('任务日志', self))
        hdr.addStretch(1)

        btn_export_log = PushButton(FIF.SAVE, '导出日志', self)
        btn_export_log.setToolTip('将当前控制台日志保存为 .log 文件')
        btn_export_log.clicked.connect(self._export_log_file)
        hdr.addWidget(btn_export_log)

        btn_export_zip = PrimaryPushButton(FIF.ZIP_FOLDER if hasattr(FIF, 'ZIP_FOLDER') else FIF.SHARE, '导出诊断包', self)
        btn_export_zip.setToolTip('一键打包控制台日志、转换日志、审查报告与游戏插件日志 (.zip)')
        btn_export_zip.clicked.connect(self._export_diagnostic_zip)
        hdr.addWidget(btn_export_zip)
        lay.addLayout(hdr)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.filter_edit = SearchLineEdit(self)
        self.filter_edit.setPlaceholderText('过滤日志关键字（如 WARNING / ERROR / INSTALLED）…')
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(self._rerender)
        bar.addWidget(self.filter_edit, 1)

        self.btn_only_issues = PillPushButton('仅警告/错误', self)
        self.btn_only_issues.setCheckable(True)
        self.btn_only_issues.setFixedHeight(32)
        self.btn_only_issues.clicked.connect(self._toggle_only_issues)
        bar.addWidget(self.btn_only_issues)

        btn_copy = ToolButton(FIF.COPY, self)
        btn_copy.setFixedSize(32, 32)
        btn_copy.setToolTip('复制全部日志')
        btn_copy.clicked.connect(self._copy_all)
        bar.addWidget(btn_copy)

        btn_clr = ToolButton(FIF.BROOM, self)
        btn_clr.setFixedSize(32, 32)
        btn_clr.setToolTip('清空日志')
        btn_clr.clicked.connect(self._clear)
        bar.addWidget(btn_clr)

        btn_logs = ToolButton(FIF.FOLDER, self)
        btn_logs.setFixedSize(32, 32)
        btn_logs.setToolTip('打开阶段日志目录')
        btn_logs.clicked.connect(lambda: self._open_dir(self.last_paths.get('logs') or str(ROOT / 'work' / 'convert')))
        bar.addWidget(btn_logs)

        btn_rep = ToolButton(FIF.DOCUMENT, self)
        btn_rep.setFixedSize(32, 32)
        btn_rep.setToolTip('打开审查报告目录')
        btn_rep.clicked.connect(lambda: self._open_dir(self.last_paths.get('reports') or str(ROOT / 'outputs' / 'reports')))
        bar.addWidget(btn_rep)
        lay.addLayout(bar)

        self.card = StudioCard(self)
        c_lay = QVBoxLayout(self.card)
        c_lay.setContentsMargins(10, 10, 10, 10)
        self.console = QTextEdit(self.card)
        self.console.setReadOnly(True)
        self.console.setFont(QFont('Consolas', 10))
        self.console.setStyleSheet('QTextEdit { background: transparent; border: none; }')
        c_lay.addWidget(self.console)
        lay.addWidget(self.card, 1)

    @staticmethod
    def _is_issue_line(line: str) -> bool:
        return bool(_log_line_level(line))

    def _toggle_only_issues(self) -> None:
        self._only_issues = self.btn_only_issues.isChecked()
        self._rerender()

    def _color_for(self, line: str) -> tuple[str, str]:
        dark = isDarkTheme()
        level = _log_line_level(line)
        if level == 'error':
            return ('#F87171' if dark else '#DC2626', '')
        if level == 'warning':
            return ('#FBBF24' if dark else '#B45309', '#3A2B11' if dark else '#FEF3C7')
        if line.startswith(('INSTALLED ', 'DONE ', 'READY ')):
            return ('#4ADE80' if dark else '#15803D', '')
        if line.startswith(('[deps]', '[source]', '[character]', '[profile]', 'AUTO_TTL_DONOR')):
            return ('#FBBF24' if dark else '#B45309', '')
        if line.startswith(('+ ', '$ ')):
            return ('#60A5FA' if dark else '#2563EB', '')
        return ('#D1D5DB' if dark else '#1F2937', '')

    def append_line(self, text: str) -> None:
        self._raw_lines.append(text)
        if self._only_issues and not self._is_issue_line(text):
            return
        flt = self.filter_edit.text().strip().lower()
        if flt and flt not in text.lower():
            return
        self._append_html(text)

    def _append_html(self, text: str) -> None:
        color, bg = self._color_for(text)
        escaped = html.escape(text.rstrip('\r\n'))
        extra = f' background-color:{bg}; font-weight:600;' if bg else ''
        self.console.moveCursor(QTextCursor.MoveOperation.End)
        self.console.insertHtml(f'<span style="color:{color};{extra} white-space:pre-wrap;">{escaped}</span><br>')
        self.console.moveCursor(QTextCursor.MoveOperation.End)

    def _rerender(self) -> None:
        self.console.clear()
        flt = self.filter_edit.text().strip().lower()
        for line in self._raw_lines:
            if self._only_issues and not self._is_issue_line(line):
                continue
            if not flt or flt in line.lower():
                self._append_html(line)

    def write_diagnostic_zip(self, dest_path: Path) -> int:
        file_count = 0
        with zipfile.ZipFile(dest_path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('studio_console.log', ''.join(self._raw_lines) or '(empty)\n')
            file_count += 1

            env_snap = {
                'app_name': APP_NAME,
                'app_version': APP_VERSION,
                'switcher_version': SWITCHER_VERSION,
                'exported_at': datetime.datetime.now().isoformat(timespec='seconds'),
                'platform': platform.platform(),
                'python': sys.version,
                'frozen': bool(getattr(sys, 'frozen', False)),
                'last_paths': self.last_paths,
                'env_info': self.env_info,
            }
            zf.writestr('env_summary.json', json.dumps(env_snap, ensure_ascii=False, indent=2))
            file_count += 1

            logs_dir = Path(self.last_paths.get('logs') or '')
            if logs_dir.is_dir():
                for lp in sorted(logs_dir.glob('*.log')):
                    zf.write(lp, f'convert_logs/{lp.name}')
                    file_count += 1

            rep_dir = Path(self.last_paths.get('reports') or (ROOT / 'outputs' / 'reports'))
            if rep_dir.is_dir():
                recent_reps = sorted(rep_dir.glob('*.json'), key=lambda p: p.stat().st_mtime, reverse=True)[:6]
                for rp in recent_reps:
                    zf.write(rp, f'reports/{rp.name}')
                    file_count += 1

            game_dir = Path(str((self.env_info.get('game_dir') or {}).get('path') or ''))
            if game_dir.is_dir():
                for glog in (
                    game_dir / 'plugin' / 'eff_mod_switcher.log',
                    game_dir / 'plugin' / 'eff.log',
                    game_dir / 'eff.log',
                ):
                    if glog.is_file():
                        zf.write(glog, f'game_logs/{glog.name}')
                        file_count += 1
        return file_count

    def _export_log_file(self) -> None:
        ts = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
        base_dir = Path.home() / 'Desktop' if (Path.home() / 'Desktop').is_dir() else ROOT
        default_path = str(base_dir / f'eff-studio-{ts}.log')
        picked, _ = QFileDialog.getSaveFileName(self, '导出运行日志', default_path, 'Log Files (*.log *.txt);;All Files (*.*)')
        if not picked:
            return
        try:
            Path(picked).write_text(''.join(self._raw_lines), encoding='utf-8')
            InfoBar.success('日志已导出', Path(picked).name, duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        except Exception as exc:
            InfoBar.error('导出失败', str(exc), duration=4500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _export_diagnostic_zip(self) -> None:
        ts = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
        base_dir = Path.home() / 'Desktop' if (Path.home() / 'Desktop').is_dir() else ROOT
        default_path = str(base_dir / f'eff-studio-diag-{ts}.zip')
        picked, _ = QFileDialog.getSaveFileName(self, '导出诊断日志包', default_path, 'ZIP Archive (*.zip)')
        if not picked:
            return
        try:
            cnt = self.write_diagnostic_zip(Path(picked))
            InfoBar.success('诊断包已导出', f'{Path(picked).name}（共 {cnt} 个文件）', duration=4000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        except Exception as exc:
            InfoBar.error('导出诊断包失败', str(exc), duration=5000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _clear(self) -> None:
        self._raw_lines.clear()
        self.console.clear()

    def _copy_all(self) -> None:
        QApplication.clipboard().setText(''.join(self._raw_lines))
        InfoBar.success('已复制', '完整日志已复制到剪贴板', duration=2000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _open_dir(self, path_str: str) -> None:
        p = Path(path_str)
        if p.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.resolve())))
        else:
            InfoBar.warning('目录尚不存在', str(p), duration=2500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def refresh_theme(self) -> None:
        self.card.refresh_theme()
        self._rerender()


# ---------------------------------------------------------------------------
# Main Window
# ---------------------------------------------------------------------------

class ConverterStudioWindow(FluentWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = load_settings()
        self.characters = list_characters(ROOT)
        self._last_env_info: dict[str, dict[str, Any]] = {}

        self._inspect_worker: ModInspectWorker | None = None
        self._env_worker: EnvProbeWorker | None = None
        self._update_worker: UpdateCheckWorker | None = None
        self._convert_worker: ProcessStreamWorker | None = None
        self._dep_worker: ProcessStreamWorker | None = None
        self._dep_queue: list[str] = []
        self._prompted_update_sig: str = ''
        self._recheck_updates_after_probe = False

        self._batch_jobs: list[dict[str, Any]] = []
        self._batch_index = -1
        self._batch_ok = 0
        self._batch_fail = 0

        self.setMicaEffectEnabled(False)
        self.setCustomBackgroundColor(LIGHT_BG, DARK_BG)
        self.setWindowTitle(f'{APP_NAME} v{APP_VERSION}')
        icon_file = ROOT / 'assets' / 'app_icon.svg'
        if not icon_file.is_file():
            icon_file = ROOT / 'assets' / 'app_icon.ico'
        if icon_file.is_file():
            self.setWindowIcon(QIcon(str(icon_file)))
        self.resize(1160, 780)
        self.setMinimumSize(980, 680)
        self.setAcceptDrops(True)

        self.home_page = HomePage(self)
        self.workspace_page = WorkspacePage(self.characters, self.settings, self)
        self.queue_page = QueuePage(self.characters, self)
        self.library_page = ModLibraryPage(ROOT, self.settings, self)
        self.deps_page = DepsPage(self.settings, self)
        self.log_page = LogPage(self)
        self._startup_mods_prompted = False

        self.addSubInterface(self.home_page, FIF.HOME, '首页')
        self.addSubInterface(self.workspace_page, FIF.SYNC, '转换工作台')
        self.addSubInterface(self.queue_page, FIF.ALIGNMENT, '批量队列')
        self.addSubInterface(self.library_page, FIF.TILES, 'Mod 库管理')
        self.addSubInterface(self.deps_page, FIF.UPDATE, '依赖与下载')
        self.addSubInterface(self.log_page, FIF.CODE, '任务日志')

        self.navigationInterface.addItem(
            routeKey='toggle_theme',
            icon=FIF.CONSTRACT,
            text='切换明暗主题',
            onClick=self._toggle_theme,
            selectable=False,
            position=NavigationItemPosition.BOTTOM,
        )

        # Wire Home
        self.home_page.navigate_requested.connect(self._navigate_to_key)
        self.home_page.open_efmi_import_requested.connect(self._open_library_efmi_bar)
        self.home_page.check_updates_requested.connect(self._start_update_check)
        self.home_page.install_missing_deps_requested.connect(self._start_install_all_missing)
        self.home_page.dep_action_requested.connect(self._on_home_dep_action)

        # Wire Workspace
        self.workspace_page.mod_selected.connect(self._start_mod_inspect)
        self.workspace_page.add_to_queue_requested.connect(self._on_add_to_queue)
        self.workspace_page.open_profile_requested.connect(lambda: self.switchTo(self.library_page))
        self.workspace_page.open_log_requested.connect(lambda: self.switchTo(self.log_page))
        self.workspace_page.open_deps_requested.connect(lambda: self.switchTo(self.deps_page))
        self.workspace_page.detect_install_requested.connect(self._detect_install_async)
        self.workspace_page.convert_requested.connect(self._start_single_convert)
        self.workspace_page.cancel_requested.connect(self._cancel_convert)

        # Wire Queue
        self.queue_page.batch_start_requested.connect(self._start_batch_convert)
        self.queue_page.batch_cancel_requested.connect(self._cancel_batch)

        # Wire Mod Library
        self.library_page.convert_efmi_mods_requested.connect(self._on_convert_efmi_to_library)
        self.library_page.efmi_dir_changed.connect(self._on_efmi_dir_changed)
        self.library_page.efmi_pending_changed.connect(self.home_page.update_efmi_pending)
        self.library_page.view_mode_changed.connect(self._on_library_view_mode_changed)
        self.library_page.paths_dropped.connect(self._handle_dropped_paths)

        # Wire Deps
        self.deps_page.reprobe_requested.connect(self._start_env_probe)
        self.deps_page.install_dep_requested.connect(self._start_dep_install)
        self.deps_page.install_all_missing_requested.connect(self._start_install_all_missing)
        self.deps_page.cancel_dep_requested.connect(self._cancel_dep_install)
        self.deps_page.custom_path_changed.connect(self._on_dep_custom_path)
        self.deps_page.theme_changed.connect(self._apply_theme)

        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y() + (geo.height() - self.height()) // 2)

        QTimer.singleShot(60, self._start_env_probe)
        if self.workspace_page.mod_edit.text().strip() and Path(self.workspace_page.mod_edit.text().strip()).is_dir():
            QTimer.singleShot(140, self._rescan_current_mod)

        # Periodic background update polling every 60 minutes (plus initial check after env probe)
        self._update_timer = QTimer(self)
        self._update_timer.setInterval(60 * 60 * 1000)
        self._update_timer.timeout.connect(lambda: self._start_update_check(False))
        self._update_timer.start()
        self._initial_update_checked = False
        QTimer.singleShot(650, self._show_version_changelog_if_needed)

    def switchTo(self, interface: QWidget) -> None:
        """Instant zero-lag page switching with navigation indicator sync."""
        super().switchTo(interface)
        try:
            self.navigationInterface.setCurrentItem(interface.objectName())
        except Exception:
            pass

    def addSubInterface(self, interface: QWidget, icon, text: str, position=NavigationItemPosition.TOP, parent=None, isTransparent=False):
        item = super().addSubInterface(interface, icon, text, position=position, parent=parent, isTransparent=isTransparent)
        try:
            view = self.stackedWidget.view
            if hasattr(view, 'aniInfos') and view.aniInfos:
                view.aniInfos[-1].ani.setDuration(0)
        except Exception:
            pass
        return item

    # ---- Theme ----
    def _apply_theme(self, mode: str) -> None:
        self.settings['theme'] = mode
        save_settings(self.settings)
        if mode == 'light':
            setTheme(Theme.LIGHT)
        elif mode == 'auto':
            setTheme(Theme.AUTO)
        else:
            setTheme(Theme.DARK)
        # Apply background immediately without slow fade animation
        self.setBackgroundColor(DARK_BG if isDarkTheme() else LIGHT_BG)
        self.home_page.refresh_theme()
        self.workspace_page.refresh_theme()
        self.queue_page.refresh_theme()
        self.library_page.refresh_theme()
        self.deps_page.refresh_theme()
        self.log_page.refresh_theme()
        self.repaint()

    def _toggle_theme(self) -> None:
        next_mode = 'light' if isDarkTheme() else 'dark'
        self.deps_page.theme_combo.blockSignals(True)
        self.deps_page.theme_combo.setCurrentIndex(1 if next_mode == 'light' else 0)
        self.deps_page.theme_combo.blockSignals(False)
        self._apply_theme(next_mode)

    # ---- Env Probe & Dependency Downloads ----
    def _preferred_install_dir(self, info: dict[str, dict[str, Any]]) -> str:
        """Default to plugin/mod_library so converted mods integrate seamlessly with F9 switcher."""
        ginfo = info.get('game_dir') or {}
        lib_dir = str(ginfo.get('library_dir') or '')
        mods_dir = str(ginfo.get('mods_dir') or '')
        if lib_dir:
            return lib_dir
        return mods_dir

    def _detect_install_async(self) -> None:
        target_dir = self._preferred_install_dir(self._last_env_info)
        if target_dir and Path(target_dir).parent.is_dir():
            set_path_text(self.workspace_page.install_edit, target_dir)
            self.workspace_page.btn_open_install.setEnabled(True)
            InfoBar.success('已设置收录目录 (mod_library)', target_dir, duration=2800, position=InfoBarPosition.TOP_RIGHT, parent=self)
            return
        self._start_env_probe()
        InfoBar.info('正在后台探测游戏目录', '请稍候…', duration=2000, position=InfoBarPosition.TOP_RIGHT, parent=self)

    def _start_env_probe(self) -> None:
        if self._env_worker and self._env_worker.isRunning():
            return
        self._env_worker = EnvProbeWorker(
            explicit_game=self.settings.get('game_dir', ''),
            explicit_blender=self.settings.get('blender_path', ''),
            parent=self,
        )
        self._env_worker.finished_probe.connect(self._on_env_probed)
        self._env_worker.start()

    def _on_env_probed(self, info: dict[str, dict[str, Any]]) -> None:
        self._last_env_info = info
        self.log_page.env_info = dict(info)
        self.deps_page.update_all(info)
        self.workspace_page.update_env_summary(info)
        game_dir = str((info.get('game_dir') or {}).get('path') or '')
        # Default install dir to plugin/mod_library when empty
        if game_dir and not self.workspace_page.install_edit.text().strip():
            pref = self._preferred_install_dir(info)
            if pref:
                set_path_text(self.workspace_page.install_edit, pref)
                self.workspace_page.btn_open_install.setEnabled(True)
        scan = self.library_page.set_game_dir(game_dir)
        self.home_page.update_environment(info, scan)
        if not self._initial_update_checked:
            self._initial_update_checked = True
            QTimer.singleShot(800, lambda: self._start_update_check(False, False))
        elif self._recheck_updates_after_probe:
            self._recheck_updates_after_probe = False
            self._start_update_check(False, True)
        # Startup prompt only when plugin/mods/ contains UNMANAGED folders or conflicts
        if not self._startup_mods_prompted and scan and (int(scan.get('unmanaged_in_mods_count') or 0) > 0 or int(scan.get('conflict_count') or 0) > 0):
            self._startup_mods_prompted = True
            cnt = int(scan.get('unmanaged_in_mods_count') or scan.get('in_mods_count') or 0)
            conflicts = int(scan.get('conflict_count') or 0)
            bar = InfoBar.warning(
                title=f'发现 plugin\\mods 中有 {cnt} 个未纳管 Mod' if not conflicts else f'发现 plugin\\mods 存在 {conflicts} 项 Mod 冲突',
                content='可前往「Mod 库」一键收纳到 mod_library，由 F9 切换器统一管理。',
                duration=9000,
                position=InfoBarPosition.TOP_RIGHT,
                parent=self,
            )
            btn_go = PushButton('去归纳', bar)
            btn_go.clicked.connect(lambda: (self.switchTo(self.library_page), bar.close()))
            bar.addWidget(btn_go)

    def _navigate_to_key(self, key: str) -> None:
        pages = {
            'home': self.home_page,
            'workspace': self.workspace_page,
            'queue': self.queue_page,
            'library': self.library_page,
            'deps': self.deps_page,
            'log': self.log_page,
        }
        target = pages.get(key)
        if target is not None:
            self.switchTo(target)

    def _open_library_efmi_bar(self) -> None:
        self.switchTo(self.library_page)
        self.library_page._show_efmi_bar()

    def _on_home_dep_action(self, dep_key: str, action: str) -> None:
        self.switchTo(self.deps_page)
        self._start_dep_install(dep_key, action, '')

    def _start_update_check(self, force: bool = False, silent: bool = False) -> None:
        if self._update_worker and self._update_worker.isRunning():
            return
        self.home_page.set_checking_updates(True)
        self._update_worker = UpdateCheckWorker(self._last_env_info, force=force, silent=silent, parent=self)
        self._update_worker.finished_check.connect(self._on_update_checked)
        self._update_worker.start()

    def _on_update_checked(self, report: dict[str, Any], is_manual: bool, silent: bool = False) -> None:
        self.home_page.set_checking_updates(False)
        self.home_page.update_version_report(report)
        if silent:
            return
        updates = list(report.get('updates') or [])
        ignored = dict(self.settings.get('ignored_updates') or {})
        visible_updates = [
            m for m in updates
            if is_manual or ignored.get(m['key']) != m.get('remote_version')
        ]
        if visible_updates:
            sig = '|'.join(f"{m['key']}={m['remote_version']}" for m in visible_updates)
            if is_manual or sig != self._prompted_update_sig:
                self._prompted_update_sig = sig
                dlg = UpdateNoticeDialog(visible_updates, self)
                dlg.install_module_requested.connect(self._on_home_dep_action)
                dlg.skip_versions_requested.connect(self._on_skip_updates)
                dlg.exec()
        elif is_manual:
            InfoBar.success('已是最新版本', 'Studio 启动器与所有关联模块均为最新版本。', duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self)

    def _show_version_changelog_if_needed(self) -> None:
        seen_version = str(self.settings.get('changelog_seen_version') or '').strip()
        if seen_version == APP_VERSION:
            return
        try:
            notes = extract_upgrade_notes(load_changelog_text(ROOT), APP_VERSION, seen_version)
        except Exception:
            return
        if notes:
            ChangelogDialog(APP_VERSION, notes, self).exec()
        self.settings['changelog_seen_version'] = APP_VERSION
        save_settings(self.settings)

    def _on_skip_updates(self, skipped: dict[str, str]) -> None:
        ignored = dict(self.settings.get('ignored_updates') or {})
        ignored.update(skipped)
        self.settings['ignored_updates'] = ignored
        save_settings(self.settings)

    def _on_efmi_dir_changed(self, path: str) -> None:
        self.settings['efmi_mods_dir'] = path
        save_settings(self.settings)

    def _on_library_view_mode_changed(self, mode: str) -> None:
        self.settings['library_view_mode'] = mode
        save_settings(self.settings)

    def _on_convert_efmi_to_library(self, mod_dirs: list[str], library_dir: str) -> None:
        if not mod_dirs:
            return
        set_path_text(self.workspace_page.install_edit, library_dir)
        self.workspace_page.btn_open_install.setEnabled(True)
        self._persist_settings()
        self.switchTo(self.queue_page)
        self.queue_page._clear_all()
        for d in mod_dirs:
            self.queue_page.add_mod(d, '')
        InfoBar.info('开始批量转化收录', f'共 {len(mod_dirs)} 个 EFMI Mod 将转化并自动收录到 mod_library', duration=4000, position=InfoBarPosition.TOP_RIGHT, parent=self)
        self.queue_page._on_run_clicked()

    def _on_dep_custom_path(self, key: str, path: str) -> None:
        if key == 'blender':
            self.settings['blender_path'] = path
        elif key == 'game_dir':
            self.settings['game_dir'] = path
            lib = Path(path) / 'plugin' / 'mod_library'
            if lib.parent.is_dir():
                set_path_text(self.workspace_page.install_edit, str(lib))
        save_settings(self.settings)
        self._start_env_probe()

    def _dep_action_for(self, key: str) -> str | None:
        return {
            'blender': 'install-blender',
            'eff_addon': 'install-addon',
            'shared_tools': 'install-shared-tools',
            'animestudio': 'install-animestudio',
            'eff_index': 'update-index',
            'eff_runtime': 'install-eff-runtime',
            'eff_switcher': 'install-switcher',
        }.get(key)

    def _start_install_all_missing(self) -> None:
        order = ['blender', 'eff_addon', 'shared_tools', 'animestudio']
        missing = [k for k in order if not self._last_env_info.get(k, {}).get('ok')]
        if not missing:
            InfoBar.success('依赖全部就绪', '所有核心运行依赖均已安装，无需下载。', duration=2600, position=InfoBarPosition.TOP_RIGHT, parent=self)
            return
        self._dep_queue = missing[1:]
        self._start_dep_install(missing[0], '', '')

    def _start_dep_install(self, dep_key: str, action_override: str = '', extra_arg: str = '') -> None:
        if self._dep_worker and self._dep_worker.isRunning():
            InfoBar.warning('已有依赖任务运行中', '请等待当前下载/准备任务完成。', duration=2400, position=InfoBarPosition.TOP_RIGHT, parent=self)
            return
        action = action_override or self._dep_action_for(dep_key)
        if not action:
            return
        if getattr(sys, 'frozen', False):
            cli_dir = Path(sys.executable).resolve().parent
            cli = cli_dir / 'efmi2eff-cli.exe'
            if not cli.is_file():
                cli = cli_dir / 'efmi-converter-cli.exe'
            cmd = [str(cli), '--deps-action', action, '--yes']
        else:
            cmd = [sys.executable, str(ROOT / 'tools' / 'dependency_manager.py'), '--action', action, '--yes']
        if extra_arg and action == 'import-index':
            cmd += ['--index-file', extra_arg]
        if self.settings.get('game_dir'):
            cmd += ['--game', self.settings['game_dir']]
        if self.settings.get('blender_path'):
            cmd += ['--blender', self.settings['blender_path']]

        self.deps_page.set_active_dep(dep_key)
        self.log_page.append_line(f'\n$ {" ".join(cmd)}\n')
        self._dep_worker = ProcessStreamWorker(cmd, ROOT, self)
        self._dep_worker.line_received.connect(self.log_page.append_line)
        self._dep_worker.progress_received.connect(self.deps_page.handle_progress)
        self._dep_worker.finished_process.connect(lambda code, sec, k=dep_key: self._on_dep_finished(k, code, sec))
        self._dep_worker.start()

    def _cancel_dep_install(self) -> None:
        self._dep_queue.clear()
        if self._dep_worker and self._dep_worker.isRunning():
            self._dep_worker.cancel()

    def _on_dep_finished(self, dep_key: str, code: int, elapsed: float) -> None:
        self.deps_page.set_active_dep(None)
        if code == 0:
            self._recheck_updates_after_probe = True
        self._start_env_probe()
        if code == 0:
            InfoBar.success('依赖已就绪', f'{dep_key} 完成（{elapsed:.1f}s）', duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self)
            if self._dep_queue:
                nxt = self._dep_queue.pop(0)
                QTimer.singleShot(250, lambda: self._start_dep_install(nxt, '', ''))
        elif code == -1:
            InfoBar.warning('已取消', '依赖安装任务已停止。', duration=2600, position=InfoBarPosition.TOP_RIGHT, parent=self)
        else:
            self._dep_queue.clear()
            InfoBar.error('依赖安装失败', f'{dep_key} 退出码 {code}，请查看“任务日志”。', duration=5000, position=InfoBarPosition.TOP_RIGHT, parent=self)

    # ---- Mod Inspection ----
    def _rescan_current_mod(self) -> None:
        path = self.workspace_page.mod_edit.text().strip()
        if path and Path(path).is_dir():
            self._start_mod_inspect(path)

    def _start_mod_inspect(self, mod_dir: str) -> None:
        self._inspect_worker = ModInspectWorker(mod_dir, self)
        self._inspect_worker.finished_inspect.connect(self._on_mod_inspected)
        self._inspect_worker.start()

    def _on_mod_inspected(self, mod_dir: str, result: dict[str, Any]) -> None:
        if mod_dir != self.workspace_page.mod_edit.text().strip():
            return
        self.workspace_page.update_mod_inspect(result)
        if result.get('ok'):
            sw_cnt = len(result.get('switches') or [])
            self.workspace_page.update_profile_summary(sw_cnt, 0, False, 0)

    def _on_add_to_queue(self, mod_dir: str, char_id: str) -> None:
        self.queue_page.add_mod(mod_dir, char_id)
        InfoBar.success('已加入批量队列', Path(mod_dir).name, duration=2000, position=InfoBarPosition.TOP_RIGHT, parent=self)

    # ---- Conversion Command Builder ----
    def _build_convert_cmd(self, mod_dir: str, char_id: str, custom_out: str = '', custom_eff: str = '', profile_path: Path | None = None) -> list[str]:
        if getattr(sys, 'frozen', False):
            cli_dir = Path(sys.executable).resolve().parent
            cli = cli_dir / 'efmi2eff-cli.exe'
            if not cli.is_file():
                cli = cli_dir / 'efmi-converter-cli.exe'
            cmd = [str(cli)]
        else:
            cmd = [sys.executable, str(ROOT / 'tools' / 'convert_mod.py')]

        cmd += ['--mod', mod_dir, '--lods', self.workspace_page.get_lods_string(), '--yes', '--non-interactive']
        if char_id:
            cmd += ['--character', char_id]
        if custom_eff:
            cmd += ['--eff', custom_eff]
        if custom_out:
            cmd += ['--out', custom_out]
        install_dir = self.workspace_page.install_edit.text().strip()
        if install_dir:
            cmd += ['--install', install_dir]
        if self.settings.get('blender_path'):
            cmd += ['--blender', self.settings['blender_path']]
        if self.settings.get('game_dir'):
            cmd += ['--game', self.settings['game_dir']]
        if not self.workspace_page.sw_switches.isChecked():
            cmd.append('--no-switches')
        if not self.workspace_page.sw_colors.isChecked():
            cmd.append('--no-colors')
        if not self.workspace_page.sw_ttl.isChecked():
            cmd.append('--no-ttl')
        if self.workspace_page.sw_physics.isChecked():
            cmd += ['--physics', 'inherit']
        if self.workspace_page.sw_audit.isChecked():
            cmd.append('--audit')
        max_tex = (0, 4096, -1, 2048, 1024)[self.workspace_page.tex_cap_combo.currentIndex()]
        if max_tex != 0:
            cmd += ['--max-texture-size', str(max_tex)]
        if not self.deps_page.sw_auto_dl.isChecked():
            cmd.append('--no-download')
        if profile_path:
            cmd += ['--profile', str(profile_path)]
        return cmd

    def _persist_settings(self) -> None:
        self.settings.update({
            'mod_dir': self.workspace_page.mod_edit.text().strip(),
            'character': self.workspace_page.selected_char_id,
            'install_dir': self.workspace_page.install_edit.text().strip(),
            'out_dir': self.workspace_page.out_edit.text().strip(),
            'lods': self.workspace_page.get_lods_string(),
            'switches': self.workspace_page.sw_switches.isChecked(),
            'colors': self.workspace_page.sw_colors.isChecked(),
            'ttl': self.workspace_page.sw_ttl.isChecked(),
            'physics': self.workspace_page.sw_physics.isChecked(),
            'audit': self.workspace_page.sw_audit.isChecked(),
            'max_texture_size': (0, 4096, -1, 2048, 1024)[self.workspace_page.tex_cap_combo.currentIndex()],
            'allow_download': self.deps_page.sw_auto_dl.isChecked(),
        })
        save_settings(self.settings)

    # ---- Single Conversion ----
    def _start_single_convert(self) -> None:
        if self._convert_worker and self._convert_worker.isRunning():
            return
        mod_dir = self.workspace_page.mod_edit.text().strip()
        if not mod_dir or not Path(mod_dir).is_dir():
            InfoBar.error('缺少源 Mod 目录', '请先选择或拖入有效的 EFMI/XXMI Mod 目录。', duration=3000, position=InfoBarPosition.TOP_RIGHT, parent=self)
            return
        self._persist_settings()
        cmd = self._build_convert_cmd(
            mod_dir=mod_dir,
            char_id=self.workspace_page.selected_char_id,
            custom_out=self.workspace_page.out_edit.text().strip(),
            custom_eff=self.workspace_page.eff_edit.text().strip(),
            profile_path=None,
        )
        self._batch_jobs = []
        self._batch_index = -1
        self._single_warnings: list[str] = []
        self.workspace_page.set_running(True)
        header = '$ ' + ' '.join(cmd) + '\n'
        self.workspace_page.append_mini_log(header)
        self.log_page.append_line('\n' + '=' * 72 + '\n' + header)

        self._convert_worker = ProcessStreamWorker(cmd, ROOT, self)
        self._convert_worker.line_received.connect(self._on_single_log)
        self._convert_worker.progress_received.connect(self.workspace_page.handle_progress_event)
        self._convert_worker.paths_detected.connect(self._on_paths_detected)
        self._convert_worker.finished_process.connect(self._on_single_finished)
        self._convert_worker.start()

    def _cancel_convert(self) -> None:
        if self._convert_worker and self._convert_worker.isRunning():
            self._convert_worker.cancel()

    def _on_single_log(self, line: str) -> None:
        self.workspace_page.append_mini_log(line)
        self.log_page.append_line(line)
        st = line.strip()
        if st and _log_line_level(st) == 'warning':
            if st not in self._single_warnings:
                self._single_warnings.append(st)

    def _on_paths_detected(self, paths: dict[str, str]) -> None:
        self.workspace_page.last_paths = dict(paths)
        self.log_page.last_paths = dict(paths)

    def _on_single_finished(self, code: int, elapsed: float) -> None:
        warns = list(getattr(self, '_single_warnings', []) or [])
        self.workspace_page.mark_finished(code, elapsed, warns)
        self.log_page.append_line(f'\n[退出码: {code} | 耗时: {elapsed:.1f}s | 警告: {len(warns)}]\n')
        if code == 0:
            self.library_page.refresh_library()
            target = self.workspace_page.last_paths.get('installed') or self.workspace_page.last_paths.get('out') or ''
            if warns:
                InfoBar.warning(
                    f'转换完成（含 {len(warns)} 条警告）',
                    warns[0],
                    duration=8000,
                    position=InfoBarPosition.TOP_RIGHT,
                    parent=self,
                )
            else:
                InfoBar.success('转换完成', f'耗时 {elapsed:.1f}s · {target}', duration=5000, position=InfoBarPosition.TOP_RIGHT, parent=self)
        elif code == -1:
            InfoBar.warning('已停止', '转换任务已取消。', duration=2800, position=InfoBarPosition.TOP_RIGHT, parent=self)
        else:
            InfoBar.error('转换失败', f'退出码 {code}，请查看“任务日志”排查。', duration=6000, position=InfoBarPosition.TOP_RIGHT, parent=self)

    # ---- Batch Conversion ----
    def _start_batch_convert(self, jobs: list[dict[str, Any]]) -> None:
        if self._convert_worker and self._convert_worker.isRunning():
            InfoBar.warning('已有任务正在运行', '请等待当前转换结束后再启动批量队列。', duration=2600, position=InfoBarPosition.TOP_RIGHT, parent=self)
            return
        self._persist_settings()
        self._batch_jobs = list(jobs)
        self._batch_index = -1
        self._batch_ok = 0
        self._batch_fail = 0
        self.queue_page.set_running(True)
        self.queue_page.set_batch_progress(0, len(jobs), 0, 0)
        self._run_next_batch_job()

    def _run_next_batch_job(self) -> None:
        self._batch_index += 1
        if self._batch_index >= len(self._batch_jobs):
            self.queue_page.set_running(False)
            self.library_page.refresh_library()
            InfoBar.success(
                '批量转换完成',
                f'共 {len(self._batch_jobs)} 项 · 成功 {self._batch_ok} · 失败 {self._batch_fail}',
                duration=5500,
                position=InfoBarPosition.TOP_RIGHT,
                parent=self,
            )
            return
        job = self._batch_jobs[self._batch_index]
        row = job['row']
        self.queue_page.set_row_status(row, '转换中 0%')
        cmd = self._build_convert_cmd(mod_dir=job['mod_dir'], char_id=job['char_id'])
        self.log_page.append_line(f'\n===== [BATCH {self._batch_index + 1}/{len(self._batch_jobs)}] {Path(job["mod_dir"]).name} =====\n$ {" ".join(cmd)}\n')

        self._convert_worker = ProcessStreamWorker(cmd, ROOT, self)
        self._convert_worker.line_received.connect(self.log_page.append_line)
        self._convert_worker.progress_received.connect(lambda p, r=row: self._on_batch_progress(r, p))
        self._convert_worker.finished_process.connect(lambda code, sec, r=row: self._on_batch_item_done(r, code, sec))
        self._convert_worker.start()

    def _on_batch_progress(self, row: int, payload: dict[str, Any]) -> None:
        stage = payload.get('stage', '')
        pct = int(payload.get('percent', -1))
        name = payload.get('name', '')
        if stage == 'download':
            self.queue_page.set_row_status(row, f'下载 {pct}%' if pct >= 0 else '下载中…')
        elif pct >= 0:
            self.queue_page.set_row_status(row, f'{name[:8]} {pct}%')

    def _on_batch_item_done(self, row: int, code: int, elapsed: float) -> None:
        if code == -1:
            self.queue_page.set_row_status(row, '已取消')
            self.queue_page.set_running(False)
            self._batch_jobs = []
            return
        if code == 0:
            self._batch_ok += 1
            self.queue_page.set_row_status(row, f'✓ 完成 ({elapsed:.1f}s)')
        else:
            self._batch_fail += 1
            self.queue_page.set_row_status(row, f'✗ 失败 ({code})')
        self.queue_page.set_batch_progress(self._batch_index + 1, len(self._batch_jobs), self._batch_ok, self._batch_fail)
        self._run_next_batch_job()

    def _cancel_batch(self) -> None:
        if self._convert_worker and self._convert_worker.isRunning():
            self._convert_worker.cancel()

    # ---- Drag & Drop + Close ----
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self._handle_dropped_paths(paths)

    def _missing_convert_deps(self) -> list[str]:
        """Return list of human-readable missing dependencies required to convert & install."""
        env = self._last_env_info or {}
        if not env:
            env = DependencyResolver(ROOT, interactive=False, allow_download=False).probe_all(
                explicit_game=self.settings.get('game_dir') or None,
                explicit_blender=self.settings.get('blender_path') or None,
            )
            self._last_env_info = env
        missing: list[str] = []
        checks = (
            ('game_dir', '终末地游戏目录'),
            ('blender', 'Blender 5.2'),
            ('eff_addon', 'EFF_Blender 插件'),
            ('shared_tools', 'EFF Shared Native Tools'),
        )
        for key, label in checks:
            if not (env.get(key) or {}).get('ok'):
                missing.append(label)
        return missing

    def _handle_dropped_paths(self, paths: list[Path]) -> None:
        import mod_library_manager as mlm

        eff_items: list[Path] = []
        efmi_dirs: list[Path] = []
        unknown: list[str] = []
        staging = ROOT / 'work' / 'dropped-efmi'

        for p in paths:
            try:
                kind, resolved = mlm.classify_and_prepare_drop(p, staging)
            except Exception as exc:
                unknown.append(f'{p.name} ({exc})')
                continue
            if kind == 'eff':
                eff_items.extend(resolved)
            elif kind == 'efmi':
                efmi_dirs.extend(resolved)
            else:
                unknown.append(p.name)

        if eff_items:
            self.switchTo(self.library_page)
            self.library_page.import_paths(eff_items)

        if efmi_dirs:
            missing = self._missing_convert_deps()
            # Preload dropped EFMI mod(s) so user never has to re-drop even if deps are missing
            if len(efmi_dirs) == 1:
                self.workspace_page.set_mod_dir(str(efmi_dirs[0]))
            else:
                for d in efmi_dirs:
                    self.queue_page.add_mod(str(d), '')

            if missing:
                self.switchTo(self.deps_page)
                InfoBar.warning(
                    '检测到缺少必要环境，无法直接转换',
                    '缺少：' + '、'.join(missing) + '。请先在本页补全依赖后，再回到工作台/队列开始转换（已自动填入刚拖入的 EFMI Mod）。',
                    duration=7500,
                    position=InfoBarPosition.TOP_RIGHT,
                    parent=self,
                )
            else:
                # Environment is ready: default install target to mod_library and start immediately!
                pref_lib = self._preferred_install_dir(self._last_env_info)
                if pref_lib:
                    set_path_text(self.workspace_page.install_edit, pref_lib)
                    self.workspace_page.btn_open_install.setEnabled(True)
                if self._convert_worker and self._convert_worker.isRunning():
                    self.switchTo(self.queue_page)
                    for d in efmi_dirs:
                        self.queue_page.add_mod(str(d), '')
                    InfoBar.info('当前有转换任务运行中', f'已将拖入的 {len(efmi_dirs)} 个 EFMI Mod 加入批量队列。', duration=3500, position=InfoBarPosition.TOP_RIGHT, parent=self)
                elif len(efmi_dirs) == 1:
                    self.switchTo(self.workspace_page)
                    self.workspace_page.selected_char_id = ''
                    InfoBar.success('已识别 EFMI Mod，立即开始转换并收录', efmi_dirs[0].name, duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self)
                    QTimer.singleShot(120, self._start_single_convert)
                else:
                    self.switchTo(self.queue_page)
                    self.queue_page._clear_all()
                    for d in efmi_dirs:
                        self.queue_page.add_mod(str(d), '')
                    InfoBar.success('已识别多个 EFMI Mod，立即批量转换收录', f'共 {len(efmi_dirs)} 个将自动收录到 mod_library', duration=3600, position=InfoBarPosition.TOP_RIGHT, parent=self)
                    QTimer.singleShot(120, self.queue_page._on_run_clicked)

        if unknown and not eff_items and not efmi_dirs:
            InfoBar.warning('未能识别拖入内容', '请拖入 EFF Mod（含 mod.ini）或 EFMI/XXMI 角色 Mod 文件夹/压缩包：' + '、'.join(unknown[:2]), duration=4500, position=InfoBarPosition.TOP_RIGHT, parent=self)

    def closeEvent(self, event) -> None:
        self._persist_settings()
        if self._convert_worker and self._convert_worker.isRunning():
            self._convert_worker.cancel()
        if self._dep_worker and self._dep_worker.isRunning():
            self._dep_worker.cancel()
        super().closeEvent(event)


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setFont(QFont('Microsoft YaHei UI', 10))
    icon_file = ROOT / 'assets' / 'app_icon.svg'
    if not icon_file.is_file():
        icon_file = ROOT / 'assets' / 'app_icon.ico'
    if icon_file.is_file():
        app.setWindowIcon(QIcon(str(icon_file)))

    saved = load_settings()
    theme_mode = saved.get('theme', 'dark')
    if theme_mode == 'light':
        setTheme(Theme.LIGHT)
    elif theme_mode == 'auto':
        setTheme(Theme.AUTO)
    else:
        setTheme(Theme.DARK)
    setThemeColor(ACCENT_COLOR)

    window = ConverterStudioWindow()
    window.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
