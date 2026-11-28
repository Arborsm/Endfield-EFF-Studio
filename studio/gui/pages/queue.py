"""Batch conversion queue page."""
from studio.i18n import tr
from PySide6.QtCore import QThread, Signal as _QtSignal


class IngestWorker(QThread):
    """Background drop/archive ingest: extraction + character detection off the UI thread."""

    item_ready = _QtSignal(str, str, str)   # mod_dir, char_id, detection reason
    bad_archive = _QtSignal(str)            # archive file name with nothing convertible inside
    progress = _QtSignal(int, int)          # done, total
    finished_all = _QtSignal()

    def __init__(self, characters, parent=None):
        super().__init__(parent)
        self.characters = characters
        self._pending: list[str] = []

    def enqueue(self, paths) -> None:
        self._pending.extend(str(p) for p in paths)
        if not self.isRunning():
            self.start()

    def run(self) -> None:
        from studio.core.characters import auto_detect_character
        from studio.core.mod_library.drop import classify_and_prepare_drop
        total0 = len(self._pending)
        done = 0
        while self._pending:
            raw = self._pending.pop(0)
            done += 1
            self.progress.emit(done, max(total0, done))
            p = Path(raw)
            dirs: list[Path] = []
            if p.is_file() and p.suffix.lower() in ('.zip', '.7z', '.rar'):
                try:
                    kind, resolved = classify_and_prepare_drop(p, ROOT / 'work' / 'dropped-efmi')
                except Exception:
                    kind, resolved = 'unknown', []
                if kind == 'efmi' and resolved:
                    dirs = list(resolved)
                else:
                    self.bad_archive.emit(p.name)
            elif p.is_dir():
                dirs = [p]
            for d in dirs:
                try:
                    det, det_reason = auto_detect_character(ROOT, Path(d))
                except Exception:
                    det, det_reason = None, ''
                cid = det or (self.characters[0]['id'] if self.characters else '')
                self.item_ready.emit(str(d), cid, det_reason or tr('queue.reason.unmatched'))
        self.finished_all.emit()

from studio.gui.common import *  # noqa: F401,F403
from studio.gui.settings import load_settings
from studio.gui.ui_helpers import disable_smooth_scroll
from studio.gui.widgets.buttons import GoldCTAButton
from studio.gui.widgets.cards import StudioCard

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

        lay.addWidget(TitleLabel(tr('queue.init.text'), self))

        bar = QHBoxLayout()
        bar.setSpacing(8)
        btn_import_all = PrimaryPushButton(FIF.FOLDER_ADD, tr('queue.btn_import_all.text'), self)
        btn_import_all.clicked.connect(self._import_inputs_folder)
        bar.addWidget(btn_import_all)

        btn_add = PushButton(FIF.ADD, tr('queue.btn_add.text'), self)
        btn_add.clicked.connect(self._browse_add)
        bar.addWidget(btn_add)

        btn_add_arc = PushButton(FIF.ZIP_FOLDER, tr('queue.btn_add_archive.text'), self)
        btn_add_arc.clicked.connect(self._browse_add_archive)
        bar.addWidget(btn_add_arc)

        btn_rm = PushButton(FIF.DELETE, tr('queue.btn_rm.text'), self)
        btn_rm.clicked.connect(self._remove_selected)
        bar.addWidget(btn_rm)

        btn_clr = PushButton(FIF.BROOM, tr('queue.btn_clr.text'), self)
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
        self.table.setHorizontalHeaderLabels([
            tr('common.enabled'), tr('queue.headers.mod_dir'), tr('queue.headers.target_character'),
            tr('queue.headers.detection_reason'), tr('queue.headers.status'),
        ])
        self.table.verticalHeader().hide()
        self.table.setBorderVisible(True)
        self.table.setBorderRadius(8)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        c_lay.addWidget(self.table)
        lay.addWidget(card, 1)

        foot = StudioCard(self)
        self.cards.append(foot)
        f_lay = QHBoxLayout(foot)
        f_lay.setContentsMargins(14, 10, 14, 10)
        f_lay.setSpacing(12)

        self.btn_run = GoldCTAButton(FIF.PLAY, tr('queue.btn_run.text_4d7906'), foot)
        self.btn_run.setFixedHeight(36)
        self.btn_run.setMinimumWidth(156)
        self.btn_run.clicked.connect(self._on_run_clicked)
        f_lay.addWidget(self.btn_run)

        self.batch_prog = ProgressBar(foot)
        self.batch_prog.setRange(0, 100)
        self.batch_prog.setValue(0)
        f_lay.addWidget(self.batch_prog, 1)

        self._ingest = IngestWorker(self.characters, self)
        self._ingest.item_ready.connect(self._on_ingest_item)
        self._ingest.bad_archive.connect(self._on_bad_archive)
        self._ingest.progress.connect(self._on_ingest_progress)
        self._ingest.finished_all.connect(self._on_ingest_finished)

        self.batch_lbl = CaptionLabel(tr('queue.batch_lbl.text'), foot)
        self.batch_lbl.setMinimumWidth(150)
        self.batch_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        f_lay.addWidget(self.batch_lbl)
        lay.addWidget(foot)

    def enqueue_paths(self, paths) -> None:
        """Async ingest entry point for drops/browse/import-all — never blocks the UI thread."""
        self._ingest.enqueue(paths)

    def _on_ingest_item(self, mod_dir: str, char_id: str, det_reason: str) -> None:
        self.add_mod(mod_dir, char_id, det_reason=det_reason or None)

    def _on_bad_archive(self, name: str) -> None:
        InfoBar.warning(tr('queue.archive_unknown.title'), tr('queue.archive_unknown.content', p0=name),
                        duration=3000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _on_ingest_progress(self, done: int, total: int) -> None:
        self.batch_lbl.setText(tr('queue.ingest_progress.text', p0=done, p1=total))

    def _on_ingest_finished(self) -> None:
        self.batch_lbl.setText(tr('queue.batch_lbl.text_e5e51a', p0=(len(self._items))))

    def add_mod(self, mod_dir: str, char_id: str | None = None, det_reason: str | None = None) -> None:
        src = Path(mod_dir)
        if src.is_file() and src.suffix.lower() in ('.zip', '.7z', '.rar'):
            self._ingest.enqueue([str(src)])
            return
        p = str(Path(mod_dir).resolve())
        if any(x['mod_dir'] == p for x in self._items):
            return
        reason = det_reason or tr('queue.reason.manual')
        if not char_id:
            det, det_reason = auto_detect_character(ROOT, Path(p))
            char_id = det or (self.characters[0]['id'] if self.characters else '')
            reason = det_reason or tr('queue.reason.unmatched')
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

        it_status = QTableWidgetItem(tr('queue.status.waiting'))
        it_status.setFlags(it_status.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 4, it_status)

        self._items.append({'mod_dir': p, 'checkbox': chk, 'combo': combo})
        self.batch_lbl.setText(tr('queue.batch_lbl.text_e5e51a', p0=(len(self._items))))

    def _import_inputs_folder(self) -> None:
        base = ROOT / 'inputs' / 'efmi-mods'
        if not base.is_dir():
            InfoBar.warning(tr('queue.import_inputs_folder.title_90adcd'), str(base), duration=2500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        added = 0
        entries = [p for p in sorted(base.iterdir())
                   if (p.is_dir() or p.suffix.lower() in ('.zip', '.7z', '.rar')) and not p.name.startswith('.')]
        self._ingest.enqueue([str(p) for p in entries])
        InfoBar.success(tr('queue.import_inputs_folder.title'), tr('queue.import_inputs_folder.content', p0=(len(entries))), duration=2500, position=InfoBarPosition.TOP_RIGHT, parent=self.window())

    def _browse_add(self) -> None:
        picked = QFileDialog.getExistingDirectory(self, tr('queue.qfile_dialog.title'), str(ROOT / 'inputs' / 'efmi-mods'))
        if picked:
            self._ingest.enqueue([picked])

    def _browse_add_archive(self) -> None:
        picked, _flt = QFileDialog.getOpenFileNames(
            self, tr('queue.archive_dialog.title'), str(ROOT / 'inputs' / 'efmi-mods'),
            'Mod archives (*.zip *.7z *.rar)')
        self._ingest.enqueue(list(picked))

    def _remove_selected(self) -> None:
        if self._running:
            return
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)
            del self._items[r]
        self.batch_lbl.setText(tr('queue.batch_lbl.count_short', p0=len(self._items)) if self._items else tr('queue.batch_lbl.text'))

    def _clear_all(self) -> None:
        if self._running:
            return
        self.table.setRowCount(0)
        self._items.clear()
        self.batch_prog.setValue(0)
        self.batch_lbl.setText(tr('queue.batch_lbl.text'))

    def _on_run_clicked(self) -> None:
        if self._running:
            self.batch_cancel_requested.emit()
            return
        jobs = []
        for idx, item in enumerate(self._items):
            if item['checkbox'].isChecked():
                jobs.append({'row': idx, 'mod_dir': item['mod_dir'], 'char_id': item['combo'].currentData()})
                self.set_row_status(idx, tr('queue.status.queued'))
        if not jobs:
            InfoBar.warning(tr('queue.run_clicked.title'), tr('queue.run_clicked.content'), duration=2400, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
            return
        self.batch_start_requested.emit(jobs)

    def set_running(self, running: bool) -> None:
        self._running = running
        if running:
            self.btn_run.setText(tr('queue.btn_run.text'))
            self.btn_run.set_fluent_icon(FIF.CLOSE)
            self.btn_run.set_danger(True)
        else:
            self.btn_run.setText(tr('queue.btn_run.text_4d7906'))
            self.btn_run.set_fluent_icon(FIF.PLAY)
            self.btn_run.set_danger(False)

    def set_row_status(self, row: int, text: str) -> None:
        if 0 <= row < self.table.rowCount() and self.table.item(row, 4):
            self.table.item(row, 4).setText(text)

    def set_batch_progress(self, done: int, total: int, ok: int, fail: int) -> None:
        pct = int(done * 100 / max(1, total))
        self.batch_prog.setValue(pct)
        self.batch_lbl.setText(tr('queue.batch_lbl.text_40712f', p0=(done), p1=(total), p2=(ok), p3=(fail)))

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            self._ingest.enqueue(paths)

    def refresh_theme(self) -> None:
        for c in self.cards:
            c.refresh_theme()
        self.btn_run.refresh_theme()
