"""VRAM texture optimization dialog and worker."""
from studio.gui.pages.mod_library.common import *  # noqa: F401,F403

class _TexOptWorker(QThread):
    progress = Signal(int, int, str)
    finished_opt = Signal(dict, str)

    def __init__(self, root: Path, mod_dirs: list[Path], max_dim: int, compress_rgba: bool, half_step: bool, backup: bool, parent=None):
        super().__init__(parent)
        self.root = root
        self.mod_dirs = mod_dirs
        self.max_dim = max_dim
        self.compress_rgba = compress_rgba
        self.half_step = half_step
        self.backup = backup
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            res = texopt.optimize_eff_packages(
                self.root,
                self.mod_dirs,
                max_dim=self.max_dim,
                compress_rgba=self.compress_rgba,
                half_step=self.half_step,
                backup=self.backup,
                progress_cb=lambda d, t, m: self.progress.emit(d, t, m),
                cancel_check=lambda: self._cancel,
            )
            self.finished_opt.emit(res, '')
        except Exception as exc:
            self.finished_opt.emit({}, str(exc))


class TextureOptimizeDialog(QDialog):
    """Optional VRAM / DDS texture optimizer for one mod or the entire Mod Library."""

    def __init__(self, root: Path, all_mod_dirs: list[Path], selected_mod_dir: Path | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.root = root
        self.all_mod_dirs = [Path(p) for p in all_mod_dirs]
        self.selected_mod_dir = Path(selected_mod_dir) if selected_mod_dir else None
        self._worker: _TexOptWorker | None = None
        self.did_modify = False

        self.setWindowTitle('Mod 贴图显存优化 (VRAM 降压)')
        self.resize(620, 380)
        dark = isDarkTheme()
        self.setStyleSheet(f'QDialog {{ background-color: {"#171A21" if dark else "#F5F7FA"}; }}')

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(12)

        lay.addWidget(SubtitleLabel('贴图显存优化', self))

        # Scope row
        s_row = QHBoxLayout()
        s_row.addWidget(BodyLabel('优化范围', self))
        s_row.addStretch(1)
        self.scope_combo = ComboBox(self)
        self.scope_combo.setMinimumWidth(340)
        if self.selected_mod_dir is not None:
            self.scope_combo.addItem(f'仅当前选中 Mod（{self.selected_mod_dir.name}）')
        self.scope_combo.addItem(f'整个 Mod 库（全部 {len(self.all_mod_dirs)} 套 Mod）')
        self.scope_combo.currentIndexChanged.connect(self._refresh_estimate)
        s_row.addWidget(self.scope_combo)
        lay.addLayout(s_row)

        # Preset row
        p_row = QHBoxLayout()
        p_row.addWidget(BodyLabel('压缩档位', self))
        p_row.addStretch(1)
        self.preset_combo = ComboBox(self)
        self.preset_combo.setMinimumWidth(340)
        self.preset_combo.addItems([
            '4K 上限 (4096px · BC7，适合拼接大图)',
            '智能半降 (8K→4K / 4K→2K · BC7)',
            '2K 上限 (2048px · BC7)',
            '1K 上限 (1024px · BC7)',
            '仅压未压缩 RGBA8 → BC7',
        ])
        self.preset_combo.currentIndexChanged.connect(self._refresh_estimate)
        p_row.addWidget(self.preset_combo)
        lay.addLayout(p_row)

        self.chk_backup = QCheckBox('备份原图（支持一键还原）', self)
        self.chk_backup.setChecked(False)
        lay.addWidget(self.chk_backup)

        self.est_card = _Card(self)
        el = QVBoxLayout(self.est_card)
        el.setContentsMargins(14, 10, 14, 10)
        self.est_lbl = BodyLabel('正在统计贴图大小…', self.est_card)
        self.est_lbl.setWordWrap(True)
        el.addWidget(self.est_lbl)
        lay.addWidget(self.est_card)

        self.prog_lbl = CaptionLabel('', self)
        self.prog_lbl.setTextColor(QColor('#525866'), QColor('#94A3B8'))
        self.prog_lbl.hide()
        lay.addWidget(self.prog_lbl)

        self.prog_bar = ProgressBar(self, useAni=False)
        self.prog_bar.setFixedHeight(6)
        self.prog_bar.setRange(0, 100)
        self.prog_bar.hide()
        lay.addWidget(self.prog_bar)

        lay.addStretch(1)

        btns = QHBoxLayout()
        self.btn_restore = PushButton(FIF.HISTORY, '还原已备份原图', self)
        self.btn_restore.clicked.connect(self._on_restore)
        btns.addWidget(self.btn_restore)
        btns.addStretch(1)
        self.btn_close = PushButton('关闭', self)
        self.btn_close.clicked.connect(self._on_close)
        btns.addWidget(self.btn_close)
        self.btn_start = PrimaryPushButton(FIF.PLAY, '开始优化贴图', self)
        self.btn_start.clicked.connect(self._on_start_or_stop)
        btns.addWidget(self.btn_start)
        lay.addLayout(btns)

        self._refresh_estimate()

    def _target_dirs(self) -> list[Path]:
        if self.selected_mod_dir is not None and self.scope_combo.currentIndex() == 0:
            return [self.selected_mod_dir]
        return list(self.all_mod_dirs)

    def _current_preset(self) -> tuple[int, bool, bool]:
        """Return (max_dim, compress_rgba, half_step)."""
        idx = self.preset_combo.currentIndex()
        return (
            (4096, True, False),
            (0, True, True),
            (2048, True, False),
            (1024, True, False),
            (0, True, False),
        )[idx]

    def _refresh_estimate(self) -> None:
        dirs = self._target_dirs()
        max_dim, comp, half_step = self._current_preset()
        stat = texopt.analyze_packages(dirs, max_dim=max_dim, compress_rgba=comp, half_step=half_step)
        if stat['candidate_dds'] > 0:
            self.est_lbl.setText(
                f"扫描 {stat['mod_count']} 套 Mod 共 {stat['total_dds']} 张 DDS，其中 {stat['candidate_dds']} 张可优化：\n"
                f"当前 {stat['before_mb']:.1f} MB → 预计优化后约 {stat['est_after_mb']:.1f} MB（预计可释放约 {stat['est_saved_mb']:.1f} MB 显存与磁盘）"
            )
            self.btn_start.setEnabled(True)
        else:
            self.est_lbl.setText(
                f"扫描 {stat['mod_count']} 套 Mod 共 {stat['total_dds']} 张 DDS：当前档位下所有贴图均已达标，无需重复优化。"
            )
            self.btn_start.setEnabled(False)
        self.btn_restore.setVisible(stat['backup_mods'] > 0)

    def _on_start_or_stop(self) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self.btn_start.setText('正在停止…')
            self.btn_start.setEnabled(False)
            return
        dirs = self._target_dirs()
        max_dim, comp, half_step = self._current_preset()
        self.scope_combo.setEnabled(False)
        self.preset_combo.setEnabled(False)
        self.chk_backup.setEnabled(False)
        self.btn_restore.setEnabled(False)
        self.btn_close.setEnabled(False)
        self.btn_start.setText('停止优化')
        self.prog_lbl.setText('正在启动 texconv 并发优化…')
        self.prog_lbl.show()
        self.prog_bar.setValue(0)
        self.prog_bar.show()

        self._worker = _TexOptWorker(self.root, dirs, max_dim, comp, half_step, self.chk_backup.isChecked(), self)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_opt.connect(self._on_finished)
        self._worker.start()

    def _on_progress(self, done: int, total: int, msg: str) -> None:
        pct = int(done * 100 / max(1, total))
        self.prog_bar.setValue(pct)
        self.prog_lbl.setText(f'[{done}/{total}] ({pct}%) {msg}')

    def _on_finished(self, res: dict[str, Any], err: str) -> None:
        self.scope_combo.setEnabled(True)
        self.preset_combo.setEnabled(True)
        self.chk_backup.setEnabled(True)
        self.btn_restore.setEnabled(True)
        self.btn_close.setEnabled(True)
        self.btn_start.setText('开始优化贴图')
        if err:
            QMessageBox.warning(self, '贴图优化失败', err)
        else:
            if int(res.get('optimized') or 0) > 0:
                self.did_modify = True
            QMessageBox.information(
                self,
                '贴图优化完成',
                f"已优化 {res.get('optimized', 0)} 张贴图（失败 {res.get('failed', 0)} 张）\n"
                f"体积变化：{res.get('before_mb', 0):.1f} MB → {res.get('after_mb', 0):.1f} MB（共节省 {res.get('saved_mb', 0):.1f} MB 显存与磁盘）",
            )
        self._refresh_estimate()

    def _on_restore(self) -> None:
        dirs = self._target_dirs()
        res = texopt.restore_texture_backups(dirs)
        if res['restored_files'] > 0:
            self.did_modify = True
            QMessageBox.information(self, '已还原原图', f"已还原 {res['restored_mods']} 套 Mod 共 {res['restored_files']} 张原始贴图。")
        self._refresh_estimate()

    def _on_close(self) -> None:
        if self._worker and self._worker.isRunning():
            return
        self.accept() if self.did_modify else self.reject()
