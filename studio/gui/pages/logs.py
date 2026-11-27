"""Full conversion task log page."""
from studio.i18n import tr
from studio.gui.common import *  # noqa: F401,F403
from studio.gui.log_format import _log_line_level
from studio.gui.widgets.cards import StudioCard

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
        hdr.addWidget(TitleLabel(tr('logs.init.text'), self))
        hdr.addStretch(1)

        btn_export_log = PushButton(FIF.SAVE, tr('logs.btn_export_log.text'), self)
        btn_export_log.setToolTip(tr('logs.btn_export_log.tooltip'))
        btn_export_log.clicked.connect(self._export_log_file)
        hdr.addWidget(btn_export_log)

        btn_export_zip = PrimaryPushButton(FIF.ZIP_FOLDER if hasattr(FIF, 'ZIP_FOLDER') else FIF.SHARE, tr('logs.btn_export_zip.text'), self)
        btn_export_zip.setToolTip(tr('logs.btn_export_zip.tooltip'))
        btn_export_zip.clicked.connect(self._export_diagnostic_zip)
        hdr.addWidget(btn_export_zip)
        lay.addLayout(hdr)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.filter_edit = SearchLineEdit(self)
        self.filter_edit.setPlaceholderText(tr('logs.filter_edit.placeholder'))
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(self._rerender)
        bar.addWidget(self.filter_edit, 1)

        self.btn_only_issues = PillPushButton(tr('logs.btn_only_issues.text'), self)
        self.btn_only_issues.setCheckable(True)
        self.btn_only_issues.setFixedHeight(32)
        self.btn_only_issues.clicked.connect(self._toggle_only_issues)
        bar.addWidget(self.btn_only_issues)

        btn_copy = ToolButton(FIF.COPY, self)
        btn_copy.setFixedSize(32, 32)
        btn_copy.setToolTip(tr('logs.btn_copy.tooltip'))
        btn_copy.clicked.connect(self._copy_all)
        bar.addWidget(btn_copy)

        btn_clr = ToolButton(FIF.BROOM, self)
        btn_clr.setFixedSize(32, 32)
        btn_clr.setToolTip(tr('logs.btn_clr.tooltip'))
        btn_clr.clicked.connect(self._clear)
        bar.addWidget(btn_clr)

        btn_logs = ToolButton(FIF.FOLDER, self)
        btn_logs.setFixedSize(32, 32)
        btn_logs.setToolTip(tr('logs.btn_logs.tooltip'))
        btn_logs.clicked.connect(lambda: self._open_dir(self.last_paths.get('logs') or str(ROOT / 'work' / 'convert')))
        bar.addWidget(btn_logs)

        btn_rep = ToolButton(FIF.DOCUMENT, self)
        btn_rep.setFixedSize(32, 32)
        btn_rep.setToolTip(tr('logs.btn_rep.tooltip'))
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
        picked, _ = QFileDialog.getSaveFileName(self, tr('logs.export_log_file.dialog_title'), default_path, 'Log Files (*.log *.txt);;All Files (*.*)')
        if not picked:
            return
        try:
            Path(picked).write_text(''.join(self._raw_lines), encoding='utf-8')
            InfoBar.success(tr('logs.export_log_file.title'), Path(picked).name, duration=3200, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        except Exception as exc:
            InfoBar.error(tr('logs.export_log_file.error_title'), str(exc), duration=4500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _export_diagnostic_zip(self) -> None:
        ts = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
        base_dir = Path.home() / 'Desktop' if (Path.home() / 'Desktop').is_dir() else ROOT
        default_path = str(base_dir / f'eff-studio-diag-{ts}.zip')
        picked, _ = QFileDialog.getSaveFileName(self, tr('logs.export_diagnostic_zip.dialog_title'), default_path, 'ZIP Archive (*.zip)')
        if not picked:
            return
        try:
            cnt = self.write_diagnostic_zip(Path(picked))
            InfoBar.success(tr('logs.export_diagnostic_zip.title'), tr('logs.export_diagnostic_zip.content', p0=(Path(picked).name), p1=(cnt)), duration=4000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        except Exception as exc:
            InfoBar.error(tr('logs.export_diagnostic_zip.error_title'), str(exc), duration=5000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _clear(self) -> None:
        self._raw_lines.clear()
        self.console.clear()

    def _copy_all(self) -> None:
        QApplication.clipboard().setText(''.join(self._raw_lines))
        InfoBar.success(tr('logs.copy_all.title'), tr('logs.copy_all.content'), duration=2000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _open_dir(self, path_str: str) -> None:
        p = Path(path_str)
        if p.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.resolve())))
        else:
            InfoBar.warning(tr('logs.open_dir.title'), str(p), duration=2500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def refresh_theme(self) -> None:
        self.card.refresh_theme()
        self._rerender()
