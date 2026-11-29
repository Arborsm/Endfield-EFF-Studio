"""GameBanana integration: feed/search/detail proxying and job-based downloads.

API facts verified against the live service (2026-03) and the nahida reference:
- Base URL https://gamebanana.com/apiv13, Endfield game id 21842.
- Subfeed: GET /Game/21842/Subfeed with _sSort/_nPage.
- Detail: GET /{ModelName}/{id}/ProfilePage; files in _aFiles[] with
  _idRow/_sDownloadUrl/_sFile/_sMd5Checksum/_sVersion.
- Anonymous access works for public content; login-walled download URLs must
  be detected and reported rather than silently failing.

Downloads stream to <data_root>/work/gb-downloads/, verify MD5 when the
response metadata provides one, then hand off to the existing drop pipeline
(classify_and_prepare_drop) so EFF packages land in the library and EFMI
packages enter the conversion queue path.
"""
from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from studio.server.context import ServerContext
from studio.server.rpc import invalid_params

GAME_ID = '21842'
BASE = 'https://gamebanana.com/apiv13'
USER_AGENT = 'Endfield-EFF-Studio/1.0 (+https://github.com/endfield-eff-studio)'
MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
RATE_LIMIT_SECONDS = 1.0

_last_request_ts = [0.0]


def _throttle() -> None:
    import time
    now = time.monotonic()
    wait = RATE_LIMIT_SECONDS - (now - _last_request_ts[0])
    if wait > 0:
        time.sleep(wait)
    _last_request_ts[0] = time.monotonic()


def _get_json(path: str, params: dict | None = None) -> dict:
    _throttle()
    url = f'{BASE}{path}'
    if params:
        url += '?' + urllib.parse.urlencode(params, doseq=True)
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        raise invalid_params(f'gamebanana http {exc.code} for {path}')
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise invalid_params(f'gamebanana request failed: {str(exc)[:120]}')


def _record_summary(rec: dict) -> dict:
    preview = rec.get('_aPreviewContent') or {}
    shot = preview.get('screenshot') or {}
    thumb = ''
    base = shot.get('_sBaseUrl', '')
    file530 = shot.get('_sFile530') or shot.get('_sFile220') or shot.get('_sFile', '')
    if base and file530:
        thumb = f'{base}/{file530}'
    submitter = rec.get('_aSubmitter') or {}
    return {
        'id': rec.get('_idRow'),
        'model': rec.get('_sModelName', 'Mod'),
        'name': rec.get('_sName', ''),
        'thumbnail': thumb,
        'likes': rec.get('_nLikeCount', 0),
        'views': rec.get('_nViewCount', 0),
        'downloads': rec.get('_nDownloadCount', 0),
        'submitter': submitter.get('_sName', ''),
        'profileUrl': rec.get('_sProfileUrl', ''),
        'hasFiles': bool(rec.get('_bHasFiles')),
        'obsolete': bool(rec.get('_bIsObsolete')),
        'category': (rec.get('_aRootCategory') or {}).get('_sName', ''),
    }


def register(registry: dict) -> None:
    def gb_feed(ctx: ServerContext, params):
        args = params if isinstance(params, dict) else {}
        page = max(1, int(args.get('page', 1)))
        sort = str(args.get('sort', 'default'))
        data = _get_json(f'/Game/{GAME_ID}/Subfeed', {'_sSort': sort, '_nPage': page})
        records = [_record_summary(r) for r in data.get('_aRecords', [])]
        meta = data.get('_aMetadata') or {}
        return {
            'records': records,
            'page': page,
            'totalRecords': meta.get('_nRecordCount', 0),
            'perPage': meta.get('_nPerpage', 15),
        }

    def gb_detail(ctx: ServerContext, params):
        args = params if isinstance(params, dict) else {}
        model = str(args.get('model') or 'Mod')
        item_id = args.get('id')
        if not item_id:
            raise invalid_params('gb.detail requires "id"')
        data = _get_json(f'/{urllib.parse.quote(model)}/{int(item_id)}/ProfilePage')
        files = []
        for f in data.get('_aFiles', []) or []:
            files.append({
                'id': f.get('_idRow'),
                'file': f.get('_sFile', ''),
                'downloadUrl': f.get('_sDownloadUrl', ''),
                'md5': f.get('_sMd5Checksum', ''),
                'version': f.get('_sVersion', ''),
                'size': f.get('_nFilesize', 0),
                'downloads': f.get('_nDownloadCount', 0),
            })
        return {
            'id': data.get('_idRow'),
            'name': data.get('_sName', ''),
            'description': (data.get('_sDescription') or '')[:4000],
            'files': files,
        }

    def gb_download(ctx: ServerContext, params):
        """Synchronous download + drop classification. Runs on an RPC worker
        thread like the library lifecycle operations; the size cap and read
        timeout bound the worst case, and the UI shows a pending state."""
        args = params if isinstance(params, dict) else {}
        url = str(args.get('downloadUrl') or '').strip()
        name = str(args.get('file') or 'download.bin').strip()
        expected_md5 = str(args.get('md5') or '').strip().lower()
        if not url.startswith('https://'):
            raise invalid_params('gb.download requires an https downloadUrl')
        safe_name = ''.join(c for c in name if c not in chr(92) + '/:*?"<>|') or 'download.bin'

        _throttle()
        dest_dir = ctx.data_root / 'work' / 'gb-downloads'
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / safe_name
        req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                final_url = resp.geturl()
                ctype = resp.headers.get('Content-Type', '')
                if 'text/html' in ctype:
                    raise invalid_params('download url returns html — content is login-walled or removed')
                total = resp.headers.get('Content-Length')
                total_bytes = int(total) if total and total.isdigit() else 0
                if total_bytes > MAX_DOWNLOAD_BYTES:
                    raise invalid_params(f'file too large: {total_bytes} bytes')
                hasher = hashlib.md5(usedforsecurity=False)
                written = 0
                with dest.open('wb') as fh:
                    while True:
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        fh.write(chunk)
                        hasher.update(chunk)
                        written += len(chunk)
                        if written > MAX_DOWNLOAD_BYTES:
                            raise invalid_params('file exceeds size cap')
            digest = hasher.hexdigest()
            if expected_md5 and digest != expected_md5:
                dest.unlink(missing_ok=True)
                raise invalid_params(f'md5 mismatch: got {digest}, expected {expected_md5}')
        except (urllib.error.URLError, TimeoutError) as exc:
            dest.unlink(missing_ok=True)
            raise invalid_params(f'download failed: {str(exc)[:120]}')

        # Reuse the library drop pipeline for classification/import.
        from studio.core.mod_library.drop import classify_and_prepare_drop
        staging_root = ctx.data_root / 'inputs' / 'efmi-mods' / '_staging'
        staging_root.mkdir(parents=True, exist_ok=True)
        try:
            kind, targets = classify_and_prepare_drop(dest, staging_root)
        except Exception as exc:  # noqa: BLE001
            return {'file': str(dest), 'bytes': written, 'md5': digest, 'kind': 'error', 'error': str(exc)[:200]}

        outcome: dict = {'file': str(dest), 'bytes': written, 'md5': digest, 'kind': kind}
        if kind == 'eff':
            from studio.server.methods.library import import_into_library
            outcome['imported'] = import_into_library(ctx, list(targets or [dest]), params=args)
        elif kind == 'efmi':
            outcome['staged'] = [str(t) for t in targets]
        return outcome

    registry['gb.feed'] = gb_feed
    registry['gb.detail'] = gb_detail
    registry['gb.download'] = gb_download
