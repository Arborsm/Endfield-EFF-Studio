"""Studio Home Page (compact single-screen dashboard) & Update Notice Dialog."""
from __future__ import annotations
from studio.i18n import tr

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    FluentIcon as FIF,
    PrimaryPushButton,
    PushButton,
    StrongBodyLabel,
    SubtitleLabel,
    TableWidget,
    TitleLabel,
    ToolButton,
    isDarkTheme,
)

from studio.paths import app_root
from studio.version import APP_NAME, APP_VERSION


class _HomeCard(QFrame):
    def __init__(self, parent: QWidget | None = None, tone: str = ''):
        super().__init__(parent)
        self._tone = tone
        self.setObjectName('HomeCard')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.refresh_theme()

    def set_tone(self, tone: str) -> None:
        self._tone = tone
        self.refresh_theme()

    def refresh_theme(self) -> None:
        dark = isDarkTheme()
        if self._tone == 'warn':
            bg = '#2B2416' if dark else '#FFFBEB'
            bd = '#8A631D' if dark else '#FCD34D'
        elif self._tone == 'info':
            bg = '#152538' if dark else '#EFF6FF'
            bd = '#2563EB' if dark else '#93C5FD'
        elif self._tone == 'ok':
            bg = '#142921' if dark else '#ECFDF5'
            bd = '#1F6A4A' if dark else '#6EE7B7'
        else:
            bg = '#1C2029' if dark else '#FFFFFF'
            bd = '#2B3140' if dark else '#E3E7F0'
        self.setStyleSheet(f"""
            QFrame#HomeCard {{
                background-color: {bg};
                border: 1px solid {bd};
                border-radius: 10px;
            }}
        """)


class _Pill(QLabel):
    def __init__(self, text: str, tone: str = 'neutral', parent: QWidget | None = None):
        super().__init__(text, parent)
        self._tone = tone
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(22)
        self.apply_style()

    def set_state(self, tone: str, text: str) -> None:
        self._tone = tone
        self.setText(text)
        self.apply_style()

    def apply_style(self) -> None:
        dark = isDarkTheme()
        tones = {
            'ok': ('#143325' if dark else '#E8F7EE', '#4ADE80' if dark else '#15803D', '#21573D' if dark else '#B7E4C7'),
            'warn': ('#3A2B11' if dark else '#FEF3C7', '#FBBF24' if dark else '#B45309', '#6B4E16' if dark else '#FCD34D'),
            'err': ('#3B1A1E' if dark else '#FEE2E2', '#F87171' if dark else '#B91C1C', '#6E2A31' if dark else '#FCA5A5'),
            'info': ('#152D40' if dark else '#E0F2FE', '#38BDF8' if dark else '#0369A1', '#214B6B' if dark else '#BAE6FD'),
            'neutral': ('#252A36' if dark else '#EEF1F6', '#9CA3AF' if dark else '#4B5563', '#343B4B' if dark else '#DCE1EB'),
        }
        bg, fg, bd = tones.get(self._tone, tones['neutral'])
        self.setStyleSheet(
            f'QLabel {{ background:{bg}; color:{fg}; border:1px solid {bd}; '
            f'border-radius:11px; padding:0 9px; font-size:11px; font-weight:600; }}'
        )


def _make_markdown_browser(markdown_text: str, parent: QWidget, max_height: int = 0) -> QTextBrowser:
    browser = QTextBrowser(parent)
    browser.setMarkdown(str(markdown_text or '').strip())
    browser.setOpenExternalLinks(True)
    browser.setFrameShape(QFrame.Shape.NoFrame)
    browser.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    browser.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    if max_height > 0:
        browser.setMaximumHeight(max_height)
    fg = '#D8DEE9' if isDarkTheme() else '#263041'
    browser.setStyleSheet(f'QTextBrowser {{ background: transparent; border: none; padding: 2px; color: {fg}; }}')
    return browser


class UpdateNoticeDialog(QDialog):
    """Modal dialog summarizing newly detected updates across Studio & runtime modules."""

    install_module_requested = Signal(str, str)  # (dep_key, action)
    skip_versions_requested = Signal(dict)       # {module_key: remote_version}

    def __init__(self, updates: list[dict[str, Any]], parent: QWidget | None = None):
        super().__init__(parent)
        self.updates = list(updates)
        self.setWindowTitle(tr('home.init.window_title', p0=(len(updates)), p1=(APP_NAME)))
        self.resize(720, 520)
        dark = isDarkTheme()
        self.setStyleSheet(f'QDialog {{ background-color: {"#171A21" if dark else "#F5F7FA"}; }}')

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(12)

        lay.addWidget(SubtitleLabel(tr('home.init.text', p0=(len(updates))), self))

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet('QScrollArea { background: transparent; border: none; }')
        inner = QWidget(scroll)
        inner.setStyleSheet('background: transparent;')
        ilay = QVBoxLayout(inner)
        ilay.setContentsMargins(0, 0, 4, 0)
        ilay.setSpacing(8)

        for mod in self.updates:
            card = _HomeCard(inner)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 10, 14, 10)
            cl.setSpacing(5)

            top = QHBoxLayout()
            top.addWidget(StrongBodyLabel(mod['name'], card))
            top.addWidget(_Pill(f"{mod['local_version']} → {mod['remote_version']}", 'info', card))
            top.addStretch(1)
            if mod.get('can_in_app_update') and mod.get('action'):
                btn_go = PrimaryPushButton(FIF.UPDATE, tr('home.btn_go.text'), card)
                btn_go.setFixedHeight(28)
                btn_go.clicked.connect(
                    lambda _=False, k=mod['key'], a=mod['action']: (self.install_module_requested.emit(k, a), self.accept())
                )
                top.addWidget(btn_go)
            if mod.get('url'):
                btn_web = PushButton(FIF.LINK, tr('home.btn_web.text'), card)
                btn_web.setFixedHeight(28)
                btn_web.clicked.connect(lambda _=False, u=mod['url']: QDesktopServices.openUrl(QUrl(u)))
                top.addWidget(btn_web)
            cl.addLayout(top)

            notes = str(mod.get('notes') or '').strip()
            if notes:
                notes_browser = _make_markdown_browser(notes, card, max_height=150)
                notes_browser.setMinimumHeight(72)
                cl.addWidget(notes_browser)
            ilay.addWidget(card)
        ilay.addStretch(1)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)

        footer = QHBoxLayout()
        btn_skip = PushButton(tr('home.btn_skip.text'), self)
        btn_skip.clicked.connect(self._on_skip)
        footer.addWidget(btn_skip)
        footer.addStretch(1)
        btn_later = PrimaryPushButton(tr('home.btn_later.text'), self)
        btn_later.clicked.connect(self.accept)
        footer.addWidget(btn_later)
        lay.addLayout(footer)

    def _on_skip(self) -> None:
        skipped = {m['key']: m['remote_version'] for m in self.updates if m.get('remote_version')}
        self.skip_versions_requested.emit(skipped)
        self.accept()


class ChangelogDialog(QDialog):
    """Markdown dialog shown once after the installed Studio version changes."""

    def __init__(self, version: str, notes_markdown: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr('home.init.window_title_2c0048', p0=(version), p1=(APP_NAME)))
        self.resize(680, 520)
        dark = isDarkTheme()
        self.setStyleSheet(f'QDialog {{ background-color: {"#171A21" if dark else "#F5F7FA"}; }}')

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)
        lay.addWidget(SubtitleLabel(tr('home.init.text_9ff2ce', p0=(version)), self))
        hint = CaptionLabel(tr('home.hint.text'), self)
        hint.setTextColor(QColor('#525866'), QColor('#94A3B8'))
        lay.addWidget(hint)

        browser = _make_markdown_browser(notes_markdown, self)
        browser.setFrameShape(QFrame.Shape.StyledPanel)
        browser.setStyleSheet(
            'QTextBrowser {'
            f'background-color: {"#1C2029" if dark else "#FFFFFF"};'
            f'color: {"#D8DEE9" if dark else "#263041"};'
            f'border: 1px solid {"#2B3140" if dark else "#E3E7F0"};'
            'border-radius: 8px; padding: 10px; }'
        )
        lay.addWidget(browser, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        btn_ok = PrimaryPushButton(tr('home.btn_ok.text'), self)
        btn_ok.setFixedWidth(110)
        btn_ok.clicked.connect(self.accept)
        footer.addWidget(btn_ok)
        lay.addLayout(footer)


class HomePage(QWidget):
    """Single-screen zero-scroll Studio landing page: status overview, EFMI alerts, and version radar."""

    navigate_requested = Signal(str)              # 'workspace' | 'queue' | 'library' | 'deps'
    open_efmi_import_requested = Signal()         # open Mod Library with EFMI batch bar visible
    check_updates_requested = Signal(bool)        # force
    install_missing_deps_requested = Signal()
    dep_action_requested = Signal(str, str)       # (dep_key, action)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName('HomePage')

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 16, 24, 18)
        lay.setSpacing(12)

        # ---- Top Header Bar (clean, zero card bloat) ----
        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        icon_svg = app_root() / 'assets' / 'app_icon.svg'
        if icon_svg.is_file():
            logo_lbl = QLabel(self)
            logo_lbl.setFixedSize(32, 32)
            logo_lbl.setPixmap(QIcon(str(icon_svg)).pixmap(32, 32))
            hdr.addWidget(logo_lbl)
        hdr.addWidget(TitleLabel(APP_NAME, self))
        self.ver_pill = _Pill(f'v{APP_VERSION}', 'info', self)
        hdr.addWidget(self.ver_pill)
        self.guide_overall_pill = _Pill(tr('home.status.checking'), 'neutral', self)
        hdr.addWidget(self.guide_overall_pill)
        hdr.addStretch(1)

        btn_go_conv = PrimaryPushButton(FIF.SYNC, tr('home.btn_go_conv.text'), self)
        btn_go_conv.setFixedHeight(34)
        btn_go_conv.clicked.connect(lambda: self.navigate_requested.emit('workspace'))
        hdr.addWidget(btn_go_conv)

        btn_go_lib = PushButton(FIF.TILES, tr('home.btn_go_lib.text'), self)
        btn_go_lib.setFixedHeight(34)
        btn_go_lib.clicked.connect(lambda: self.navigate_requested.emit('library'))
        hdr.addWidget(btn_go_lib)

        btn_go_deps = PushButton(FIF.UPDATE, tr('home.btn_go_deps.text'), self)
        btn_go_deps.setFixedHeight(34)
        btn_go_deps.clicked.connect(lambda: self.navigate_requested.emit('deps'))
        hdr.addWidget(btn_go_deps)
        lay.addLayout(hdr)

        # ---- Compact Actionable Alert Strip (EFMI mods / Missing deps / Updates) ----
        self.efmi_alert = _HomeCard(self, tone='info')
        ef_lay = QHBoxLayout(self.efmi_alert)
        ef_lay.setContentsMargins(14, 9, 14, 9)
        ef_lay.setSpacing(10)
        self.efmi_alert_lbl = BodyLabel('', self.efmi_alert)
        ef_lay.addWidget(self.efmi_alert_lbl, 1)
        btn_efmi_go = PrimaryPushButton(FIF.DOWNLOAD, tr('home.btn_efmi_go.text'), self.efmi_alert)
        btn_efmi_go.setFixedHeight(28)
        btn_efmi_go.clicked.connect(self.open_efmi_import_requested.emit)
        ef_lay.addWidget(btn_efmi_go)
        self.efmi_alert.hide()
        lay.addWidget(self.efmi_alert)

        self.warn_card = _HomeCard(self, tone='warn')
        w_lay = QHBoxLayout(self.warn_card)
        w_lay.setContentsMargins(14, 9, 14, 9)
        w_lay.setSpacing(10)
        self.warn_body = BodyLabel('', self.warn_card)
        self.warn_body.setWordWrap(True)
        w_lay.addWidget(self.warn_body, 1)
        self.btn_warn_fix = PrimaryPushButton(FIF.UPDATE, tr('home.btn_warn_fix.text'), self.warn_card)
        self.btn_warn_fix.setFixedHeight(28)
        self.btn_warn_fix.clicked.connect(lambda: self.navigate_requested.emit('deps'))
        w_lay.addWidget(self.btn_warn_fix)
        self.warn_card.hide()
        lay.addWidget(self.warn_card)

        # ---- Main 2-Column Dashboard (fits cleanly in 1 screen, zero scroll) ----
        cols = QHBoxLayout()
        cols.setSpacing(14)

        # Left Card: Compact 4-Row Environment Checklist
        self.guide_card = _HomeCard(self)
        g_lay = QVBoxLayout(self.guide_card)
        g_lay.setContentsMargins(16, 14, 16, 14)
        g_lay.setSpacing(12)

        g_hdr = QHBoxLayout()
        g_hdr.addWidget(StrongBodyLabel(tr('home.init.text_5b32a1'), self.guide_card))
        g_hdr.addStretch(1)
        g_lay.addLayout(g_hdr)

        self._steps: dict[str, tuple[_Pill, BodyLabel, CaptionLabel, PushButton]] = {}
        step_defs = [
            ('game', tr('home.steps.game.title'), tr('home.steps.game.action'), lambda: self.navigate_requested.emit('deps')),
            ('runtime', tr('home.steps.runtime.title'), tr('home.steps.runtime.action'), lambda: self.navigate_requested.emit('deps')),
            ('converter', tr('home.steps.converter.title'), tr('home.steps.converter.action'), self.install_missing_deps_requested.emit),
            ('library', tr('home.steps.library.title'), tr('home.steps.library.action'), lambda: self.navigate_requested.emit('library')),
        ]
        self._seps: list[QFrame] = []
        for idx, (key, title, btn_text, cb) in enumerate(step_defs):
            if idx > 0:
                sep = QFrame(self.guide_card)
                sep.setFixedHeight(1)
                self._seps.append(sep)
                g_lay.addWidget(sep)
            row = QHBoxLayout()
            row.setSpacing(10)
            col = QVBoxLayout()
            col.setSpacing(2)
            t_row = QHBoxLayout()
            t_row.setSpacing(8)
            tl = BodyLabel(title, self.guide_card)
            t_row.addWidget(tl)
            pill = _Pill(tr('home.status.checking'), 'neutral', self.guide_card)
            t_row.addWidget(pill)
            t_row.addStretch(1)
            col.addLayout(t_row)

            dl = CaptionLabel(tr('home.dl.text'), self.guide_card)
            dl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
            col.addWidget(dl)
            row.addLayout(col, 1)

            btn = PushButton(btn_text, self.guide_card)
            btn.setFixedHeight(28)
            btn.clicked.connect(cb)
            row.addWidget(btn)
            g_lay.addLayout(row)
            self._steps[key] = (pill, tl, dl, btn)
        g_lay.addStretch(1)
        cols.addWidget(self.guide_card, 4)

        # Right Card: Compact Module Versions Table
        self.upd_card = _HomeCard(self)
        u_lay = QVBoxLayout(self.upd_card)
        u_lay.setContentsMargins(16, 14, 16, 14)
        u_lay.setSpacing(10)

        u_hdr = QHBoxLayout()
        u_hdr.addWidget(StrongBodyLabel(tr('home.init.text_68a0a9'), self.upd_card))
        self.upd_time_lbl = CaptionLabel(tr('home.upd_time_lbl.text'), self.upd_card)
        self.upd_time_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        u_hdr.addWidget(self.upd_time_lbl)
        u_hdr.addStretch(1)
        self.btn_check_upd = ToolButton(FIF.SYNC, self.upd_card)
        self.btn_check_upd.setFixedSize(28, 28)
        self.btn_check_upd.setToolTip(tr('home.btn_check_upd.tooltip'))
        self.btn_check_upd.clicked.connect(lambda: self.check_updates_requested.emit(True))
        u_hdr.addWidget(self.btn_check_upd)
        u_lay.addLayout(u_hdr)

        self.upd_table = TableWidget(self.upd_card)
        self.upd_table.setColumnCount(4)
        self.upd_table.setHorizontalHeaderLabels([tr('home.upd_table.header'), tr('home.upd_table.header_989d1a'), tr('home.upd_table.header_62e951'), tr('home.upd_table.header_f3ea6d')])
        self.upd_table.verticalHeader().setVisible(False)
        self.upd_table.verticalHeader().setDefaultSectionSize(42)
        uh = self.upd_table.horizontalHeader()
        uh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        uh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        uh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        uh.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.upd_table.setColumnWidth(3, 86)
        u_lay.addWidget(self.upd_table, 1)
        cols.addWidget(self.upd_card, 6)

        lay.addLayout(cols, 1)

        self._last_env: dict[str, dict[str, Any]] = {}
        self._last_lib: dict[str, Any] = {}
        self._last_upd: dict[str, Any] = {}
        self._efmi_pending: int = 0
        self._efmi_total: int = 0
        self.refresh_theme()

    def update_environment(self, env_info: dict[str, dict[str, Any]], lib_scan: dict[str, Any] | None = None) -> None:
        self._last_env = env_info or {}
        if lib_scan is not None:
            self._last_lib = lib_scan
        self._refresh_checklist()

    def update_library_summary(self, lib_scan: dict[str, Any]) -> None:
        self._last_lib = lib_scan or {}
        self._refresh_checklist()

    def update_efmi_pending(self, pending: int, total: int) -> None:
        self._efmi_pending = max(0, int(pending))
        self._efmi_total = max(0, int(total))
        self._refresh_checklist()

    def set_checking_updates(self, busy: bool) -> None:
        self.btn_check_upd.setEnabled(not busy)
        if busy:
            self.upd_time_lbl.setText(tr('home.upd_time_lbl.text_5fc65a'))

    def update_version_report(self, report: dict[str, Any]) -> None:
        self._last_upd = report or {}
        checked_at = report.get('checked_at') or '-'
        cnt = int(report.get('update_count') or 0)
        self.upd_time_lbl.setText(
            tr('home.update_time.some', checked_at=checked_at, count=cnt) if cnt else tr('home.update_time.none', checked_at=checked_at)
        )
        mods = report.get('modules') or []
        self.upd_table.setRowCount(len(mods))
        for r, m in enumerate(mods):
            short_name = str(m['name']).split('（')[0].split('(')[0].strip()
            name_item = QTableWidgetItem(short_name)
            name_item.setToolTip(m['name'])
            self.upd_table.setItem(r, 0, name_item)

            lv = str(m.get('local_version') or '-')
            rv = str(m.get('remote_version') or '-')
            ver_txt = f'{lv} → {rv}' if (m.get('has_update') and rv != lv) else lv
            self.upd_table.setItem(r, 1, QTableWidgetItem(ver_txt))

            st_txt = tr('home.update_status.available') if m.get('has_update') else (tr('home.update_status.failed') if m.get('error') else tr('home.update_status.latest'))
            st_item = QTableWidgetItem(st_txt)
            st_item.setToolTip(str(m.get('status_text') or ''))
            if m.get('has_update'):
                st_item.setForeground(QColor('#38BDF8'))
            elif m.get('error'):
                st_item.setForeground(QColor('#F59E0B'))
            else:
                st_item.setForeground(QColor('#22C55E'))
            self.upd_table.setItem(r, 2, st_item)

            cell = QWidget()
            cl = QHBoxLayout(cell)
            cl.setContentsMargins(4, 4, 4, 4)
            cl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if m.get('has_update') and m.get('can_in_app_update') and m.get('action'):
                btn = PrimaryPushButton(tr('home.btn.text'), cell)
                btn.setFixedHeight(26)
                btn.clicked.connect(lambda _=False, k=m['key'], a=m['action']: self.dep_action_requested.emit(k, a))
                cl.addWidget(btn)
            elif m.get('has_update') and m.get('url'):
                btn = PrimaryPushButton(tr('home.btn.text_2b9d01'), cell)
                btn.setFixedHeight(26)
                btn.clicked.connect(lambda _=False, u=m['url']: QDesktopServices.openUrl(QUrl(u)))
                cl.addWidget(btn)
            elif m.get('url'):
                btn = ToolButton(FIF.LINK, cell)
                btn.setFixedSize(26, 26)
                btn.setToolTip(tr('home.btn.tooltip'))
                btn.clicked.connect(lambda _=False, u=m['url']: QDesktopServices.openUrl(QUrl(u)))
                cl.addWidget(btn)
            self.upd_table.setCellWidget(r, 3, cell)
        self._refresh_checklist()

    def _refresh_checklist(self) -> None:
        env = self._last_env
        lib = self._last_lib
        warnings: list[str] = []
        ready_steps = 0

        # 1. Game dir
        gd = env.get('game_dir') or {}
        pill, _, dl, _ = self._steps['game']
        if gd.get('ok'):
            pill.set_state('ok', tr('home.status.located'))
            gpath = str(gd.get('path') or '')
            dl.setText(Path(gpath).name or gpath)
            dl.setToolTip(gpath)
            ready_steps += 1
        else:
            pill.set_state('err', tr('home.status.not_located'))
            dl.setText(tr('home.dl.text_50aef3'))
            warnings.append(tr('home.warning.game_dir_missing'))

        # 2. Runtime + Switcher
        rt = env.get('eff_runtime') or {}
        sw = env.get('eff_switcher') or {}
        pill, _, dl, _ = self._steps['runtime']
        if rt.get('ok') and sw.get('ok'):
            pill.set_state('ok', tr('home.status.ready'))
            dl.setText(tr('home.dl.text_bfc664'))
            ready_steps += 1
        elif rt.get('ok') and sw.get('needs_update'):
            pill.set_state('info', tr('home.status.update_available'))
            dl.setText(tr('home.dl.text_347db1'))
            warnings.append(tr('home.warning.switcher_update'))
        else:
            pill.set_state('warn', tr('home.status.pending_install'))
            miss = [x for ok, x in ((rt.get('ok'), 'EFF'), (sw.get('installed'), tr('home.runtime.switcher_name'))) if not ok]
            dl.setText(tr('home.runtime.missing_short', items=' / '.join(miss)))
            warnings.append(tr('home.warning.runtime_missing', items=' / '.join(miss)))

        # 3. Core deps
        core_keys = ['blender', 'eff_addon', 'shared_tools', 'animestudio', 'eff_index']
        core_ok = sum(1 for k in core_keys if env.get(k, {}).get('ok'))
        pill, _, dl, _ = self._steps['converter']
        if core_ok == len(core_keys):
            pill.set_state('ok', f'{core_ok}/{len(core_keys)}')
            dl.setText(tr('home.dl.text_5ebca5'))
            ready_steps += 1
        else:
            miss_n = len(core_keys) - core_ok
            pill.set_state('warn', f'{core_ok}/{len(core_keys)}')
            dl.setText(tr('home.dl.text_1e9d07', p0=(miss_n)))
            warnings.append(tr('home.warning.core_deps_missing', count=miss_n))

        # 4. Mod library
        pill, _, dl, _ = self._steps['library']
        total_m = len(lib.get('entries') or [])
        act_cnt = int(lib.get('active_count') or 0)
        conflicts = int(lib.get('conflict_count') or 0)
        if conflicts > 0:
            pill.set_state('warn', tr('home.library.conflicts_pill', count=conflicts))
            dl.setText(tr('home.dl.text_e07fd4', p0=(total_m)))
            warnings.append(tr('home.warning.mod_conflicts', count=conflicts))
        else:
            pill.set_state('ok' if total_m else 'neutral', tr('home.library.mods_count', count=total_m))
            extra = tr('home.library.pending_suffix', count=self._efmi_pending) if self._efmi_pending > 0 else ''
            dl.setText(tr('home.dl.text_7b33d7', p0=(act_cnt), p1=(extra)))
            ready_steps += 1

        # EFMI mods reminder banner (shown whenever EFMI Mods dir has unconverted mods)
        if self._efmi_pending > 0:
            self.efmi_alert_lbl.setText(tr('home.efmi_alert_lbl.text', p0=(self._efmi_pending), p1=(self._efmi_total)))
            self.efmi_alert.show()
        else:
            self.efmi_alert.hide()

        upd_cnt = int(self._last_upd.get('update_count') or 0)
        if upd_cnt > 0:
            warnings.append(tr('home.warning.modules_update_available', count=upd_cnt))

        if ready_steps == 4 and not warnings:
            self.guide_overall_pill.set_state('ok', tr('home.status.all_ready'))
            self.warn_card.hide()
        else:
            self.guide_overall_pill.set_state('warn' if ready_steps < 4 else 'info', tr('home.status.ready_fraction', count=ready_steps))
            if warnings:
                self.warn_body.setText(' · '.join(warnings))
                self.warn_card.show()
            else:
                self.warn_card.hide()

    def refresh_theme(self) -> None:
        self.efmi_alert.refresh_theme()
        self.warn_card.refresh_theme()
        self.guide_card.refresh_theme()
        self.upd_card.refresh_theme()
        self.ver_pill.apply_style()
        self.guide_overall_pill.apply_style()
        sep_col = '#2B3140' if isDarkTheme() else '#E5E7EB'
        for sep in self._seps:
            sep.setStyleSheet(f'background-color: {sep_col}; border: none;')
        for pill, _, _, _ in self._steps.values():
            pill.apply_style()
