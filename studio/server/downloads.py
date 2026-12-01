"""Asynchronous GameBanana download manager.

Downloads run on worker threads, never inside RPC handler threads. Each
download is tracked as a record with a stable id; the frontend subscribes to
``gb.download.progress`` notifications (full record snapshots) and can resync
at any time via ``gb.download.list``.

Status flow: queued -> downloading -> verifying -> processing -> done
                                                          -> error
                                                          -> cancelled
Records persist in ``work/gb-downloads/downloads.json`` so the manager view
survives app restarts; downloads in flight when the app exits are marked
``interrupted`` on next launch because partial files are not resumable.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from studio.server.context import ServerContext

USER_AGENT = 'Endfield-EFF-Studio/1.0 (+https://github.com/endfield-eff-studio)'
MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
CHUNK_BYTES = 256 * 1024
PROGRESS_INTERVAL = 0.25
MAX_PARALLEL = 2
JOURNAL_LIMIT = 100

_manager_lock = threading.Lock()
_manager: 'DownloadManager | None' = None


def get_manager(ctx: 'ServerContext') -> 'DownloadManager':
    global _manager
    with _manager_lock:
        if _manager is None:
            _manager = DownloadManager(ctx)
        return _manager


def reset_manager_for_tests() -> None:
    global _manager
    with _manager_lock:
        _manager = None


def _valid_download_url(url: str) -> bool:
    if url.startswith('https://'):
        return True
    # Plain http is only acceptable for loopback test servers.
    host = urllib.parse.urlparse(url).hostname or ''
    return url.startswith('http://') and host in ('127.0.0.1', 'localhost', '::1')


class DownloadManager:
    def __init__(self, ctx: 'ServerContext') -> None:
        self.ctx = ctx
        self.dir = ctx.data_root / 'work' / 'gb-downloads'
        self.dir.mkdir(parents=True, exist_ok=True)
        self.journal_path = self.dir / 'downloads.json'
        self._lock = threading.Lock()
        self._seq = itertools.count(1)
        self._slots = threading.Semaphore(MAX_PARALLEL)
        self._cancel_flags: dict[str, threading.Event] = {}
        self._records: dict[str, dict] = {}
        self._load_journal()

    # ---- journal ---------------------------------------------------------

    def _load_journal(self) -> None:
        try:
            raw = json.loads(self.journal_path.read_text(encoding='utf-8'))
        except Exception:  # noqa: BLE001 - missing/corrupt journal is fine
            return
        if not isinstance(raw, list):
            return
        for rec in raw:
            if not isinstance(rec, dict) or not rec.get('id'):
                continue
            if rec.get('status') in ('queued', 'downloading', 'verifying', 'processing'):
                rec['status'] = 'interrupted'
                rec['error'] = 'app exited before download finished'
            self._records[str(rec['id'])] = rec

    def _save_journal(self) -> None:
        with self._lock:
            records = sorted(self._records.values(), key=lambda r: r.get('createdAt', 0), reverse=True)
        finished = [r for r in records if r.get('status') not in ('queued', 'downloading', 'verifying', 'processing')]
        active = [r for r in records if r.get('status') in ('queued', 'downloading', 'verifying', 'processing')]
        keep = active + finished[: max(0, JOURNAL_LIMIT - len(active))]
        try:
            self.journal_path.write_text(json.dumps(keep, ensure_ascii=False, indent=1), encoding='utf-8')
        except OSError:
            pass

    # ---- record helpers ----------------------------------------------------

    def _snapshot(self, rec: dict) -> dict:
        return {k: v for k, v in rec.items() if k != '_internal'}

    def _emit(self, rec: dict) -> None:
        self.ctx.notify('gb.download.progress', self._snapshot(rec))

    def _update(self, rec: dict, *, save: bool = False, **fields) -> None:
        with self._lock:
            rec.update(fields)
            snap = self._snapshot(rec)
        if save:
            self._save_journal()
        self.ctx.notify('gb.download.progress', snap)

    # ---- public API --------------------------------------------------------

    def list(self) -> list[dict]:
        with self._lock:
            records = [self._snapshot(r) for r in self._records.values()]
        return sorted(records, key=lambda r: r.get('createdAt', 0), reverse=True)

    def start(self, *, url: str, file: str, md5: str = '', mod_id: int = 0, mod_name: str = '', file_id: int = 0) -> dict:
        if not _valid_download_url(url):
            raise ValueError('download url must be https')
        safe_name = ''.join(c for c in file if c not in chr(92) + '/:*?"<>|') or 'download.bin'
        dl_id = f'dl-{next(self._seq)}-{int(time.time() * 1000) % 100000}'
        rec = {
            'id': dl_id,
            'file': safe_name,
            'url': url,
            'md5': md5.lower(),
            'modId': mod_id,
            'modName': mod_name,
            'fileId': file_id,
            'status': 'queued',
            'bytes': 0,
            'total': 0,
            'speed': 0,
            'error': '',
            'kind': '',
            'outcome': None,
            'path': str(self.dir / safe_name),
            'createdAt': time.time(),
            'startedAt': 0.0,
            'finishedAt': 0.0,
        }
        cancel_flag = threading.Event()
        with self._lock:
            self._records[dl_id] = rec
            self._cancel_flags[dl_id] = cancel_flag
        self._save_journal()
        thread = threading.Thread(target=self._run, args=(rec, cancel_flag), name=f'{dl_id}-worker', daemon=True)
        thread.start()
        return self._snapshot(rec)

    def cancel(self, dl_id: str) -> bool:
        with self._lock:
            rec = self._records.get(str(dl_id))
            flag = self._cancel_flags.get(str(dl_id))
        if rec is None:
            return False
        if rec.get('status') not in ('queued', 'downloading', 'verifying', 'processing'):
            return False
        if flag is not None:
            flag.set()
        # Queued workers never start once the flag is set; mark immediately so
        # the UI stops offering cancel for a dead entry.
        if rec.get('status') == 'queued':
            self._update(rec, save=True, status='cancelled', finishedAt=time.time())
        return True

    def remove(self, dl_id: str) -> bool:
        with self._lock:
            rec = self._records.get(str(dl_id))
            if rec is None or rec.get('status') in ('queued', 'downloading', 'verifying', 'processing'):
                return False
            del self._records[str(dl_id)]
        self._save_journal()
        return True

    def clear_finished(self) -> int:
        with self._lock:
            doomed = [
                rid
                for rid, rec in self._records.items()
                if rec.get('status') in ('done', 'error', 'cancelled', 'interrupted')
            ]
            for rid in doomed:
                del self._records[rid]
        if doomed:
            self._save_journal()
        return len(doomed)

    # ---- worker --------------------------------------------------------------

    def _run(self, rec: dict, cancel_flag: threading.Event) -> None:
        with self._slots:
            if cancel_flag.is_set():
                return  # already marked cancelled while queued
            self._update(rec, status='downloading', startedAt=time.time())
            try:
                self._download(rec, cancel_flag)
            except _Cancelled:
                self._finish_cancelled(rec)
            except Exception as exc:  # noqa: BLE001 - per-download isolation
                self._finish_error(rec, str(exc)[:200])
                return
            else:
                self._postprocess(rec, cancel_flag)
            finally:
                with self._lock:
                    self._cancel_flags.pop(rec['id'], None)

    def _download(self, rec: dict, cancel_flag: threading.Event) -> None:
        dest = Path(rec['path'])
        part = dest.with_name(dest.name + '.part')
        req = urllib.request.Request(rec['url'], headers={'User-Agent': USER_AGENT})
        written = 0
        hasher = hashlib.md5(usedforsecurity=False)
        last_emit = 0.0
        last_bytes = 0
        last_ts = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                ctype = resp.headers.get('Content-Type', '')
                if 'text/html' in ctype:
                    raise ValueError('download url returns html — content is login-walled or removed')
                total = resp.headers.get('Content-Length')
                total_bytes = int(total) if total and total.isdigit() else 0
                if total_bytes > MAX_DOWNLOAD_BYTES:
                    raise ValueError(f'file too large: {total_bytes} bytes')
                if total_bytes:
                    self._update(rec, total=total_bytes)
                with part.open('wb') as fh:
                    while True:
                        if cancel_flag.is_set():
                            raise _Cancelled()
                        chunk = resp.read(CHUNK_BYTES)
                        if not chunk:
                            break
                        fh.write(chunk)
                        hasher.update(chunk)
                        written += len(chunk)
                        if written > MAX_DOWNLOAD_BYTES:
                            raise ValueError('file exceeds size cap')
                        now = time.monotonic()
                        if now - last_emit >= PROGRESS_INTERVAL:
                            dt = now - last_ts
                            speed = int((written - last_bytes) / dt) if dt > 0 else 0
                            last_emit, last_bytes, last_ts = now, written, now
                            self._update(rec, bytes=written, speed=speed)
        except _Cancelled:
            part.unlink(missing_ok=True)
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            part.unlink(missing_ok=True)
            raise ValueError(f'download failed: {str(exc)[:150]}') from exc
        rec['_digest'] = hasher.hexdigest()
        rec['_part'] = str(part)
        self._update(rec, bytes=written, speed=0)

    def _postprocess(self, rec: dict, cancel_flag: threading.Event) -> None:
        dest = Path(rec['path'])
        part = Path(rec.get('_part') or '')
        digest = str(rec.get('_digest') or '')
        expected = rec.get('md5') or ''
        if cancel_flag.is_set():
            part.unlink(missing_ok=True)
            self._finish_cancelled(rec)
            return
        self._update(rec, status='verifying')
        if expected and digest != expected:
            part.unlink(missing_ok=True)
            self._finish_error(rec, f'md5 mismatch: got {digest}, expected {expected}')
            return
        try:
            dest.unlink(missing_ok=True)
            part.replace(dest)
        except OSError as exc:
            self._finish_error(rec, f'cannot move into place: {str(exc)[:120]}')
            return

        self._update(rec, status='processing')
        outcome: dict = {}
        kind = 'unknown'
        try:
            from studio.core.mod_library.drop import classify_and_prepare_drop

            staging_root = self.ctx.data_root / 'inputs' / 'efmi-mods' / '_staging'
            staging_root.mkdir(parents=True, exist_ok=True)
            kind, targets, _reason = classify_and_prepare_drop(dest, staging_root)
            if kind == 'eff':
                from studio.server.methods.library import import_into_library

                outcome['imported'] = import_into_library(self.ctx, list(targets or [dest]), params={})
            elif kind == 'efmi':
                outcome['staged'] = [str(t) for t in targets]
        except Exception as exc:  # noqa: BLE001 - keep the file, report the failure
            kind = 'error'
            outcome['error'] = str(exc)[:200]
        self._update(
            rec,
            save=True,
            status='done',
            kind=kind,
            outcome=outcome,
            md5=digest or rec.get('md5') or '',
            finishedAt=time.time(),
        )

    def _finish_error(self, rec: dict, message: str) -> None:
        self._update(rec, save=True, status='error', error=message, finishedAt=time.time(), speed=0)

    def _finish_cancelled(self, rec: dict) -> None:
        if rec.get('_part'):
            Path(str(rec['_part'])).unlink(missing_ok=True)
        self._update(rec, save=True, status='cancelled', finishedAt=time.time(), speed=0)


class _Cancelled(Exception):
    pass
