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

USER_AGENT = 'Endfield-Studio/1.0 (+https://github.com/Arborsm/Endfield-EFF-Studio)'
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

    def start(
        self,
        *,
        url: str,
        file: str,
        md5: str = '',
        mod_id: int = 0,
        mod_name: str = '',
        file_id: int = 0,
        target_ecosystem: str = '',
    ) -> dict:
        if not _valid_download_url(url):
            raise ValueError('download url must be https')
        safe_name = ''.join(c for c in file if c not in chr(92) + '/:*?"<>|') or 'download.bin'
        dl_id = f'dl-{next(self._seq)}-{int(time.time() * 1000) % 100000}'
        target_eco = str(target_ecosystem or '').strip().lower()
        if target_eco not in ('', 'efmi', 'eff', 'bem', 'none'):
            raise ValueError(f'unsupported targetEcosystem: {target_ecosystem}')
        rec = {
            'id': dl_id,
            'file': safe_name,
            'url': url,
            'md5': md5.lower(),
            'modId': mod_id,
            'modName': mod_name,
            'fileId': file_id,
            'targetEcosystem': target_eco,
            'deployState': 'pending',
            'deployJobId': '',
            'fallbackPath': '',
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
        target_eco = str(rec.get('targetEcosystem') or '').strip().lower()
        kind, outcome, deploy_state, deploy_job_id, fallback_path = self._deploy_payload(dest, target_eco)
        self._update(
            rec,
            save=True,
            status='done',
            kind=kind,
            outcome=outcome,
            deployState=deploy_state,
            deployJobId=deploy_job_id,
            fallbackPath=fallback_path,
            md5=digest or rec.get('md5') or '',
            finishedAt=time.time(),
        )

    def _deploy_payload(self, dest: Path, target_eco: str) -> tuple[str, dict, str, str, str]:
        """Classify ``dest`` and execute ecosystem-aware deployment with failure fallback."""
        outcome: dict = {}
        kind = 'unknown'
        deploy_state = 'saved'
        deploy_job_id = ''
        fallback_path = ''
        try:
            from studio.core.mod_library.drop import classify_and_prepare_drop
            from studio.ecosystems.registry import get_adapter

            staging_root = self.ctx.data_root / 'inputs' / 'efmi-mods' / '_staging'
            staging_root.mkdir(parents=True, exist_ok=True)
            kind, targets, _reason = classify_and_prepare_drop(dest, staging_root)
            if target_eco == 'none':
                if kind == 'efmi':
                    outcome['staged'] = [str(t) for t in targets]
                    fallback_path = str(targets[0]) if targets else str(dest)
                else:
                    outcome['saved'] = str(dest)
                return kind, outcome, 'saved', '', fallback_path

            if kind in ('bem', 'bem_bundle'):
                if target_eco in ('', 'bem'):
                    res = get_adapter('bem').import_mod(self.ctx, dest)
                    outcome['imported'] = res.get('imported', [])
                    outcome['ecosystem'] = 'bem'
                    deploy_state = 'deployed'
                else:
                    outcome['mismatch'] = f'BEM package cannot be deployed to {target_eco.upper()}; deploy to BEM instead'
                    fallback_path = str(dest)
                    deploy_state = 'failed_fallback_ready'
            elif kind == 'eff':
                if target_eco in ('', 'eff'):
                    from studio.server.methods.library import import_into_library
                    outcome['imported'] = import_into_library(self.ctx, list(targets or [dest]), params={})
                    outcome['ecosystem'] = 'eff'
                    deploy_state = 'deployed'
                else:
                    outcome['mismatch'] = f'EFF package cannot be deployed to {target_eco.upper()}; deploy to EFF instead'
                    fallback_path = str(dest)
                    deploy_state = 'failed_fallback_ready'
            elif kind == 'efmi':
                staged = [str(t) for t in targets]
                outcome['staged'] = staged
                fallback_path = staged[0] if staged else str(dest)
                if target_eco == 'efmi':
                    res = get_adapter('efmi').import_mod(self.ctx, dest)
                    outcome['imported'] = res.get('imported', [])
                    outcome['ecosystem'] = 'efmi'
                    deploy_state = 'deployed'
                elif target_eco == 'eff':
                    from studio.core.characters import auto_detect_character
                    from studio.server.methods.queue import queue_for
                    default_install = str(self.ctx.settings().get('install_dir') or '').strip()
                    q_entries = []
                    for mod_p in targets:
                        try:
                            det, reason = auto_detect_character(None, Path(mod_p))
                        except Exception:
                            det, reason = '', ''
                        item = {
                            'modDir': str(mod_p),
                            'name': Path(mod_p).name,
                            'character': det or '',
                            'detectedCharacter': det or '',
                            'detectionReason': reason or '',
                            'targetEcosystem': 'eff',
                            'enabled': True,
                        }
                        if default_install:
                            item['installDir'] = default_install
                        q_entries.append(item)
                    added = queue_for(self.ctx).add(q_entries)
                    outcome['queued'] = [a['queueId'] for a in added]
                    outcome['ecosystem'] = 'eff'
                    deploy_state = 'queued_convert'
                elif target_eco == 'bem':
                    # Run pure-Python EFMI -> BEM conversion immediately & deploy into BE library!
                    from studio.ecosystems.bem.converter import convert_efmi_to_bem, sanitize_package_id
                    from studio.ecosystems.bem.library import import_bem_source
                    bem_out_dir = self.ctx.data_root / 'outputs' / 'bem-exports'
                    bem_out_dir.mkdir(parents=True, exist_ok=True)
                    converted: list[dict] = []
                    errors: list[str] = []
                    for mod_p in targets:
                        out_bem = bem_out_dir / f'{sanitize_package_id(Path(mod_p).name)}.bem'
                        try:
                            rep = convert_efmi_to_bem(
                                Path(mod_p),
                                out_bem,
                                data_root=self.ctx.data_root,
                                resource_root=self.ctx.resource_root,
                            )
                            imp = import_bem_source(self.ctx, out_bem, overwrite=True)
                            converted.append({'output': str(out_bem), 'imported': imp, 'character': rep.get('character_id', '')})
                        except Exception as conv_exc:  # noqa: BLE001
                            errors.append(str(conv_exc)[:220])
                    if converted and not errors:
                        outcome['converted'] = converted
                        outcome['ecosystem'] = 'bem'
                        deploy_state = 'deployed'
                    else:
                        outcome['converted'] = converted
                        outcome['error'] = '; '.join(errors) or 'BEM conversion failed'
                        outcome['ecosystem'] = 'bem'
                        deploy_state = 'failed_fallback_ready'
                else:
                    # Legacy default (target_eco == ''): keep EFMI staged without extra mutation
                    deploy_state = 'staged'
        except Exception as exc:  # noqa: BLE001 - keep the file, report the failure
            kind = 'error'
            outcome['error'] = str(exc)[:200]
            fallback_path = str(dest)
            deploy_state = 'failed_fallback_ready'
        return kind, outcome, deploy_state, deploy_job_id, fallback_path

    def redeploy(self, dl_id: str, target_ecosystem: str) -> dict:
        """Redeploy an already-downloaded archive/staged mod into another ecosystem without re-downloading."""
        target_eco = str(target_ecosystem or '').strip().lower()
        if target_eco not in ('efmi', 'eff', 'bem'):
            raise ValueError(f'redeploy requires targetEcosystem in ("efmi", "eff", "bem"), got {target_ecosystem!r}')
        with self._lock:
            rec = self._records.get(str(dl_id))
        if rec is None:
            raise ValueError(f'download record not found: {dl_id}')
        src = Path(str(rec.get('fallbackPath') or rec.get('path') or ''))
        if not src.exists():
            src = Path(str(rec.get('path') or ''))
        if not src.exists():
            raise ValueError(f'downloaded file no longer exists on disk: {src}')
        self._update(rec, targetEcosystem=target_eco, status='processing')
        kind, outcome, deploy_state, deploy_job_id, fallback_path = self._deploy_payload(src, target_eco)
        self._update(
            rec,
            save=True,
            status='done',
            kind=kind,
            outcome=outcome,
            deployState=deploy_state,
            deployJobId=deploy_job_id,
            fallbackPath=fallback_path or rec.get('fallbackPath') or str(src),
            finishedAt=time.time(),
        )
        return self._snapshot(rec)

    def _finish_error(self, rec: dict, message: str) -> None:
        self._update(rec, save=True, status='error', error=message, finishedAt=time.time(), speed=0)

    def _finish_cancelled(self, rec: dict) -> None:
        if rec.get('_part'):
            Path(str(rec['_part'])).unlink(missing_ok=True)
        self._update(rec, save=True, status='cancelled', finishedAt=time.time(), speed=0)


class _Cancelled(Exception):
    pass
