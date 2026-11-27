"""Studio Onboarding Home Page & Multi-Module Update Notice Dialog."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QTableWidgetItem,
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
    isDarkTheme,
)

from version import APP_NAME, APP_VERSION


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


class UpdateNoticeDialog(QDialog):
    """Modal dialog summarizing newly detected updates across Studio & runtime modules."""

    install_module_requested = Signal(str, str)  # (dep_key, action)
    skip_versions_requested = Signal(dict)       # {module_key: remote_version}

    def __init__(self, updates: list[dict[str, Any]], parent: QWidget | None = None):
        super().__init__(parent)
        self.updates = list(updates)
        self.setWindowTitle(f'发现 {len(updates)} 项模块更新 · {APP_NAME}')
        self.resize(680, 420)
        dark = isDarkTheme()
        self.setStyleSheet(f'QDialog {{ background-color: {"#171A21" if dark else "#F5F7FA"}; }}')

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(12)

        lay.addWidget(SubtitleLabel(f'检测到 {len(updates)} 个模块有可用更新', self))
        sub = CaptionLabel('你可以直接在应用内一键更新 EFF 框架/切换器，或前往 GitHub 下载新版 Studio 启动器', self)
        sub.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        lay.addWidget(sub)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet('QScrollArea { background: transparent; border: none; }')
        inner = QWidget(scroll)
        inner.setStyleSheet('background: transparent;')
        ilay = QVBoxLayout(inner)
        ilay.setContentsMargins(0, 0, 4, 0)
        ilay.setSpacing(10)

        for mod in self.updates:
            card = _HomeCard(inner)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 10, 14, 10)
            cl.setSpacing(6)

            top = QHBoxLayout()
            top.addWidget(StrongBodyLabel(mod['name'], card))
            top.addWidget(_Pill(f"{mod['local_version']}  →  {mod['remote_version']}", 'info', card))
            top.addStretch(1)
            if mod.get('can_in_app_update') and mod.get('action'):
                btn_go = PrimaryPushButton(FIF.UPDATE, '立即更新', card)
                btn_go.setFixedHeight(28)
                btn_go.clicked.connect(
                    lambda _=False, k=mod['key'], a=mod['action']: (self.install_module_requested.emit(k, a), self.accept())
                )
                top.addWidget(btn_go)
            if mod.get('url'):
                btn_web = PushButton(FIF.LINK, '前往发布页', card)
                btn_web.setFixedHeight(28)
                btn_web.clicked.connect(lambda _=False, u=mod['url']: QDesktopServices.openUrl(QUrl(u)))
                top.addWidget(btn_web)
            cl.addLayout(top)

            notes = str(mod.get('notes') or '').strip()
            if notes:
                nlbl = CaptionLabel(notes[:260] + ('…' if len(notes) > 260 else ''), card)
                nlbl.setWordWrap(True)
                nlbl.setTextColor(QColor('#525866'), QColor('#94A3B8'))
                cl.addWidget(nlbl)
            ilay.addWidget(card)
        ilay.addStretch(1)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)

        footer = QHBoxLayout()
        btn_skip = PushButton('跳过本次这些版本', self)
        btn_skip.clicked.connect(self._on_skip)
        footer.addWidget(btn_skip)
        footer.addStretch(1)
        btn_later = PrimaryPushButton('稍后提醒', self)
        btn_later.clicked.connect(self.accept)
        footer.addWidget(btn_later)
        lay.addLayout(footer)

    def _on_skip(self) -> None:
        skipped = {m['key']: m['remote_version'] for m in self.updates if m.get('remote_version')}
        self.skip_versions_requested.emit(skipped)
        self.accept()


class HomePage(QScrollArea):
    """Studio landing page: guided readiness checklist, live warnings, and module update radar."""

    navigate_requested = Signal(str)              # 'workspace' | 'queue' | 'library' | 'deps'
    check_updates_requested = Signal(bool)        # force
    install_missing_deps_requested = Signal()
    dep_action_requested = Signal(str, str)       # (dep_key, action)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName('HomePage')
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setStyleSheet('QScrollArea { background: transparent; border: none; } QWidget#HomeContainer { background: transparent; }')

        container = QWidget(self)
        container.setObjectName('HomeContainer')
        self.setWidget(container)
        lay = QVBoxLayout(container)
        lay.setContentsMargins(24, 18, 24, 24)
        lay.setSpacing(14)

        # ---- Hero Welcome Banner ----
        self.hero_card = _HomeCard(container)
        h_lay = QHBoxLayout(self.hero_card)
        h_lay.setContentsMargins(18, 16, 18, 16)
        h_lay.setSpacing(12)

        h_left = QVBoxLayout()
        h_left.setSpacing(4)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_row.addWidget(TitleLabel(APP_NAME, self.hero_card))
        self.ver_pill = _Pill(f'v{APP_VERSION}', 'info', self.hero_card)
        title_row.addWidget(self.ver_pill)
        title_row.addStretch(1)
        h_left.addLayout(title_row)
        sub = CaptionLabel(
            '一站式《明日方舟：终末地》EFMI/XXMI → EFF Mod 转换、Mod 库管理、EFF 运行时更新与 F9 游戏内卡片切换器控制中心',
            self.hero_card,
        )
        sub.setWordWrap(True)
        sub.setTextColor(QColor('#525866'), QColor('#94A3B8'))
        h_left.addWidget(sub)
        h_lay.addLayout(h_left, 1)

        btn_go_conv = PrimaryPushButton(FIF.SYNC, '转换 Mod', self.hero_card)
        btn_go_conv.clicked.connect(lambda: self.navigate_requested.emit('workspace'))
        h_lay.addWidget(btn_go_conv)

        btn_go_lib = PushButton(FIF.TILES, 'Mod 库管理', self.hero_card)
        btn_go_lib.clicked.connect(lambda: self.navigate_requested.emit('library'))
        h_lay.addWidget(btn_go_lib)

        btn_go_deps = PushButton(FIF.UPDATE, '依赖与安装', self.hero_card)
        btn_go_deps.clicked.connect(lambda: self.navigate_requested.emit('deps'))
        h_lay.addWidget(btn_go_deps)
        lay.addWidget(self.hero_card)

        # ---- Alerts / Warnings Banner (shown dynamically when anything needs attention) ----
        self.warn_card = _HomeCard(container, tone='warn')
        w_lay = QVBoxLayout(self.warn_card)
        w_lay.setContentsMargins(16, 12, 16, 12)
        w_lay.setSpacing(6)
        w_hdr = QHBoxLayout()
        self.warn_title = StrongBodyLabel('当前待处理事项与提醒', self.warn_card)
        w_hdr.addWidget(self.warn_title)
        w_hdr.addStretch(1)
        self.btn_warn_fix = PrimaryPushButton(FIF.UPDATE, '前往依赖页处理', self.warn_card)
        self.btn_warn_fix.setFixedHeight(28)
        self.btn_warn_fix.clicked.connect(lambda: self.navigate_requested.emit('deps'))
        w_hdr.addWidget(self.btn_warn_fix)
        w_lay.addLayout(w_hdr)
        self.warn_body = BodyLabel('', self.warn_card)
        self.warn_body.setWordWrap(True)
        w_lay.addWidget(self.warn_body)
        self.warn_card.hide()
        lay.addWidget(self.warn_card)

        # ---- 4-Step Onboarding & Readiness Checklist ----
        self.guide_card = _HomeCard(container)
        g_lay = QVBoxLayout(self.guide_card)
        g_lay.setContentsMargins(16, 14, 16, 14)
        g_lay.setSpacing(10)

        g_hdr = QHBoxLayout()
        g_hdr.addWidget(StrongBodyLabel('新手引导与环境自检', self.guide_card))
        g_hdr.addStretch(1)
        self.guide_overall_pill = _Pill('正在检测环境…', 'neutral', self.guide_card)
        g_hdr.addWidget(self.guide_overall_pill)
        g_lay.addLayout(g_hdr)

        self._steps: dict[str, tuple[_Pill, BodyLabel, CaptionLabel, PushButton]] = {}
        step_defs = [
            ('game', '1. 终末地游戏目录（自动支持国服 / 国际服注册表与 Player.log 探测）', '指定路径', lambda: self.navigate_requested.emit('deps')),
            ('runtime', '2. 游戏内运行环境（EFF 框架 eff.dll + F9 卡片角色切换器）', '去安装 / 更新', lambda: self.navigate_requested.emit('deps')),
            ('converter', '3. 转换核心依赖（Blender 5.2 · EFF_Blender · Native Tools · AnimeStudio · 资产索引）', '一键补全缺失', self.install_missing_deps_requested.emit),
            ('library', '4. EFF Mod 库与开关管理（plugin\\mod_library 统一收录，游戏内按 F9 切皮与切部件）', '打开 Mod 库', lambda: self.navigate_requested.emit('library')),
        ]
        for key, title, btn_text, cb in step_defs:
            row = QHBoxLayout()
            row.setSpacing(10)
            pill = _Pill('检测中', 'neutral', self.guide_card)
            pill.setFixedWidth(74)
            row.addWidget(pill)
            col = QVBoxLayout()
            col.setSpacing(1)
            tl = BodyLabel(title, self.guide_card)
            dl = CaptionLabel('等待环境扫描…', self.guide_card)
            dl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
            dl.setWordWrap(True)
            col.addWidget(tl)
            col.addWidget(dl)
            row.addLayout(col, 1)
            btn = PushButton(btn_text, self.guide_card)
            btn.setFixedHeight(28)
            btn.clicked.connect(cb)
            row.addWidget(btn)
            g_lay.addLayout(row)
            self._steps[key] = (pill, tl, dl, btn)
        lay.addWidget(self.guide_card)

        # ---- Live Module Update Radar ----
        self.upd_card = _HomeCard(container)
        u_lay = QVBoxLayout(self.upd_card)
        u_lay.setContentsMargins(16, 14, 16, 14)
        u_lay.setSpacing(10)

        u_hdr = QHBoxLayout()
        u_hdr.addWidget(StrongBodyLabel('模块版本与自动更新检测', self.upd_card))
        self.upd_time_lbl = CaptionLabel('启动后自动检测 · 每 60 分钟定时轮询', self.upd_card)
        self.upd_time_lbl.setTextColor(QColor('#525866'), QColor('#8E96A4'))
        u_hdr.addWidget(self.upd_time_lbl)
        u_hdr.addStretch(1)
        self.btn_check_upd = PushButton(FIF.SYNC, '立即检查更新', self.upd_card)
        self.btn_check_upd.setFixedHeight(28)
        self.btn_check_upd.clicked.connect(lambda: self.check_updates_requested.emit(True))
        u_hdr.addWidget(self.btn_check_upd)
        u_lay.addLayout(u_hdr)

        self.upd_table = TableWidget(self.upd_card)
        self.upd_table.setColumnCount(5)
        self.upd_table.setHorizontalHeaderLabels(['模块', '当前版本', '最新版本', '状态', '操作'])
        self.upd_table.verticalHeader().setVisible(False)
        self.upd_table.verticalHeader().setDefaultSectionSize(38)
        self.upd_table.setFixedHeight(232)
        uh = self.upd_table.horizontalHeader()
        uh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        uh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        uh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        uh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        uh.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.upd_table.setColumnWidth(4, 120)
        u_lay.addWidget(self.upd_table)
        lay.addWidget(self.upd_card)
        lay.addStretch(1)

        self._last_env: dict[str, dict[str, Any]] = {}
        self._last_lib: dict[str, Any] = {}
        self._last_upd: dict[str, Any] = {}

    def update_environment(self, env_info: dict[str, dict[str, Any]], lib_scan: dict[str, Any] | None = None) -> None:
        self._last_env = env_info or {}
        if lib_scan is not None:
            self._last_lib = lib_scan
        self._refresh_checklist()

    def update_library_summary(self, lib_scan: dict[str, Any]) -> None:
        self._last_lib = lib_scan or {}
        self._refresh_checklist()

    def set_checking_updates(self, busy: bool) -> None:
        self.btn_check_upd.setEnabled(not busy)
        self.btn_check_upd.setText('正在检查…' if busy else '立即检查更新')

    def update_version_report(self, report: dict[str, Any]) -> None:
        self._last_upd = report or {}
        checked_at = report.get('checked_at') or '-'
        cnt = int(report.get('update_count') or 0)
        self.upd_time_lbl.setText(
            f'上次检测：{checked_at} · ' + (f'发现 {cnt} 项新版本' if cnt else '全部模块均为最新') + '（每 60 分钟自动轮询）'
        )
        mods = report.get('modules') or []
        self.upd_table.setRowCount(len(mods))
        for r, m in enumerate(mods):
            self.upd_table.setItem(r, 0, QTableWidgetItem(m['name']))
            self.upd_table.setItem(r, 1, QTableWidgetItem(m['local_version']))
            self.upd_table.setItem(r, 2, QTableWidgetItem(m['remote_version']))
            st_item = QTableWidgetItem(m['status_text'])
            if m.get('has_update'):
                st_item.setForeground(QColor('#38BDF8'))
            elif m.get('error'):
                st_item.setForeground(QColor('#F59E0B'))
            else:
                st_item.setForeground(QColor('#22C55E'))
            self.upd_table.setItem(r, 3, st_item)

            cell = QWidget()
            cl = QHBoxLayout(cell)
            cl.setContentsMargins(4, 3, 4, 3)
            if m.get('has_update') and m.get('can_in_app_update') and m.get('action'):
                btn = PrimaryPushButton('一键更新', cell)
                btn.setFixedHeight(26)
                btn.clicked.connect(lambda _=False, k=m['key'], a=m['action']: self.dep_action_requested.emit(k, a))
                cl.addWidget(btn)
            elif m.get('has_update') and m.get('url'):
                btn = PrimaryPushButton('下载新版', cell)
                btn.setFixedHeight(26)
                btn.clicked.connect(lambda _=False, u=m['url']: QDesktopServices.openUrl(QUrl(u)))
                cl.addWidget(btn)
            elif m.get('url'):
                btn = PushButton('发布页', cell)
                btn.setFixedHeight(26)
                btn.clicked.connect(lambda _=False, u=m['url']: QDesktopServices.openUrl(QUrl(u)))
                cl.addWidget(btn)
            self.upd_table.setCellWidget(r, 4, cell)
        self._refresh_checklist()

    def _refresh_checklist(self) -> None:
        env = self._last_env
        lib = self._last_lib
        warnings: list[str] = []
        ready_steps = 0

        # Step 1: Game dir
        gd = env.get('game_dir') or {}
        pill, _, dl, _ = self._steps['game']
        if gd.get('ok'):
            pill.set_state('ok', '已定位')
            dl.setText(f"{gd.get('path', '')}  ·  {gd.get('hint', '')}")
            ready_steps += 1
        else:
            pill.set_state('err', '未找到')
            dl.setText(gd.get('hint') or '未能自动定位游戏目录，请点右侧按钮手动选择 Endfield.exe 所在目录')
            warnings.append('未检测到终末地游戏目录（请到「依赖与下载」页手动指定 Endfield.exe 目录）。')

        # Step 2: EFF runtime + Switcher
        rt = env.get('eff_runtime') or {}
        sw = env.get('eff_switcher') or {}
        pill, _, dl, _ = self._steps['runtime']
        if rt.get('ok') and sw.get('ok'):
            pill.set_state('ok', '已就绪')
            dl.setText('EFF 框架与 F9 卡片角色切换器均已就绪，进游戏按 F9 即可换皮与切部件。')
            ready_steps += 1
        elif rt.get('ok') and sw.get('needs_update'):
            pill.set_state('info', '可更新')
            dl.setText('EFF 框架已就绪；内置 F9 切换器有新版本可一键覆盖更新。')
            warnings.append('游戏内 EFF Mod Switcher 插件有新版可更新，可在「依赖与下载」页一键更新。')
        else:
            pill.set_state('warn', '待安装')
            miss = []
            if not rt.get('ok'):
                miss.append('EFF 运行时框架')
            if not sw.get('installed'):
                miss.append('EFF Mod Switcher (F9)')
            dl.setText('缺少：' + '、'.join(miss) + '（可在「依赖与下载」页一键安装）')
            warnings.append('游戏内环境尚未安装完整：缺少 ' + '、'.join(miss) + '。')

        # Step 3: Core converter deps
        core_keys = ['blender', 'eff_addon', 'shared_tools', 'animestudio', 'eff_index']
        core_ok = sum(1 for k in core_keys if env.get(k, {}).get('ok'))
        pill, _, dl, _ = self._steps['converter']
        if core_ok == len(core_keys):
            pill.set_state('ok', '5/5 就绪')
            dl.setText('Blender 5.2、EFF_Blender、Shared Native Tools、AnimeStudio 与资产索引全部就绪。')
            ready_steps += 1
        else:
            missing_names = [env.get(k, {}).get('name', k) for k in core_keys if not env.get(k, {}).get('ok')]
            pill.set_state('warn', f'{core_ok}/5 就绪')
            dl.setText('尚缺：' + '、'.join(missing_names))
            warnings.append(f'转换依赖缺失 {len(core_keys) - core_ok} 项（' + '、'.join(missing_names[:3]) + '），可点一键补全。')

        # Step 4: Mod library health
        pill, _, dl, _ = self._steps['library']
        total_m = len(lib.get('entries') or [])
        in_mods = int(lib.get('in_mods_count') or 0)
        conflicts = int(lib.get('conflict_count') or 0)
        lib_cnt = int(lib.get('library_count') or 0)
        if conflicts > 0:
            pill.set_state('warn', f'{conflicts} 冲突')
            dl.setText(f'共 {total_m} 套 Mod，其中 plugin\\mods 存在 {conflicts} 项同角色冲突，建议前往「Mod 库管理」一键归纳。')
            warnings.append(f'plugin\\mods 存在 {conflicts} 项同角色 Mod 冲突，建议在「Mod 库管理」一键归纳到 mod_library。')
        elif total_m > 0:
            pill.set_state('ok', f'{total_m} 套')
            dl.setText(f'mod_library 已收录 {lib_cnt} 套，plugin\\mods 当前 {in_mods} 套。支持直接拖入 EFF 压缩包或从 EFMI Mods 一键转库。')
            ready_steps += 1
        else:
            pill.set_state('info', '空库')
            dl.setText('尚未收录任何 EFF Mod；可在「转换工作台」转换 EFMI Mod，或在「Mod 库管理」拖入 EFF 压缩包 / 一键扫描 EFMI Mods。')
            ready_steps += 1

        # Add update alert if any module has update
        upd_cnt = int(self._last_upd.get('update_count') or 0)
        if upd_cnt > 0:
            names = [m['name'] + ' ' + m['remote_version'] for m in (self._last_upd.get('updates') or [])]
            warnings.append('发现模块新版本：' + '、'.join(names) + '。')

        if ready_steps == 4 and not warnings:
            self.guide_overall_pill.set_state('ok', '全部就绪')
            self.warn_card.hide()
        else:
            self.guide_overall_pill.set_state('warn' if ready_steps < 4 else 'info', f'就绪 {ready_steps}/4')
            if warnings:
                self.warn_body.setText('\n'.join(f'• {w}' for w in warnings))
                self.warn_card.show()
            else:
                self.warn_card.hide()

    def refresh_theme(self) -> None:
        self.hero_card.refresh_theme()
        self.warn_card.refresh_theme()
        self.guide_card.refresh_theme()
        self.upd_card.refresh_theme()
        self.ver_pill.apply_style()
        self.guide_overall_pill.apply_style()
        for pill, _, _, _ in self._steps.values():
            pill.apply_style()
