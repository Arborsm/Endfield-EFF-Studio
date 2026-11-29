"""GameBanana integration: categories/operators, feed/index, detail, NSFW metadata, and job downloads.

API facts verified against the live service and the nahida reference:
- Base URL https://gamebanana.com/apiv13, Endfield game id 21842.
- Categories: GET /Mod/Categories with _idGameRow=21842 or _idCategoryRow=<id>.
- Subfeed: GET /Game/21842/Subfeed with _sSort/_nPage (15 records per page).
- Category Index: GET /Mod/Index with _nPerpage/_aFilters[Generic_Category]/_nPage/_sSort.
- Detail: GET /{ModelName}/{id}/ProfilePage; files in _aFiles[].
- NSFW flag lives at _bHasContentRatings; blurred preview lives at _sFile220Sfw.
"""
from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from studio.server.context import ServerContext
from studio.server.rpc import invalid_params

GAME_ID = '21842'
SKINS_CAT_ID = 35464
OPERATORS_CAT_ID = 42770
BASE = 'https://gamebanana.com/apiv13'
USER_AGENT = 'Endfield-EFF-Studio/1.0 (+https://github.com/endfield-eff-studio)'
MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
RATE_LIMIT_SECONDS = 0.35
CATEGORY_CACHE_TTL = 600.0

_last_request_ts = [0.0]
_category_cache: dict = {'ts': 0.0, 'data': None}


def _throttle() -> None:
    now = time.monotonic()
    wait = RATE_LIMIT_SECONDS - (now - _last_request_ts[0])
    if wait > 0:
        time.sleep(wait)
    _last_request_ts[0] = time.monotonic()


def _get_json(path: str, params: dict | None = None) -> dict | list:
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
    thumb_sfw = ''
    base = shot.get('_sBaseUrl', '')
    file530 = shot.get('_sFile530') or shot.get('_sFile220') or shot.get('_sFile', '')
    file_sfw = shot.get('_sFile220Sfw') or ''
    if base and file530:
        thumb = f'{base}/{file530}'
    if base and file_sfw:
        thumb_sfw = f'{base}/{file_sfw}'
    submitter = rec.get('_aSubmitter') or {}
    sub_cat = rec.get('_aSubCategory') or {}
    root_cat = rec.get('_aRootCategory') or {}
    return {
        'id': rec.get('_idRow'),
        'model': rec.get('_sModelName', 'Mod'),
        'name': rec.get('_sName', ''),
        'thumbnail': thumb,
        'thumbnailSfw': thumb_sfw,
        'nsfw': bool(rec.get('_bHasContentRatings')),
        'likes': rec.get('_nLikeCount', 0),
        'views': rec.get('_nViewCount', 0),
        'downloads': rec.get('_nDownloadCount', 0),
        'submitter': submitter.get('_sName', ''),
        'profileUrl': rec.get('_sProfileUrl', ''),
        'hasFiles': bool(rec.get('_bHasFiles')),
        'obsolete': bool(rec.get('_bIsObsolete')),
        'category': root_cat.get('_sName', ''),
        'subCategory': sub_cat.get('_sName', ''),
        'subCategoryIcon': sub_cat.get('_sIconUrl', ''),
    }


def _category_item(row: dict) -> dict:
    return {
        'id': int(row.get('_idRow') or 0),
        'name': str(row.get('_sName') or ''),
        'count': int(row.get('_nItemCount') or 0),
        'iconUrl': str(row.get('_sIconUrl') or ''),
        'url': str(row.get('_sUrl') or ''),
    }


def register(registry: dict) -> None:
    def gb_categories(ctx: ServerContext, params):
        args = params if isinstance(params, dict) else {}
        force = bool(args.get('force'))
        now = time.monotonic()
        if not force and _category_cache['data'] is not None and (now - _category_cache['ts']) < CATEGORY_CACHE_TTL:
            return _category_cache['data']

        root_raw = _get_json('/Mod/Categories', {'_idGameRow': GAME_ID, '_sSort': 'a_to_z', '_bShowEmpty': 'false'})
        skins_raw = _get_json('/Mod/Categories', {'_idCategoryRow': SKINS_CAT_ID, '_sSort': 'a_to_z', '_bShowEmpty': 'false'})
        ops_raw = _get_json('/Mod/Categories', {'_idCategoryRow': OPERATORS_CAT_ID, '_sSort': 'count', '_bShowEmpty': 'false'})

        result = {
            'root': [_category_item(r) for r in root_raw] if isinstance(root_raw, list) else [],
            'skinsSubcategories': [_category_item(r) for r in skins_raw] if isinstance(skins_raw, list) else [],
            'operators': [_category_item(r) for r in ops_raw] if isinstance(ops_raw, list) else [],
        }
        _category_cache['ts'] = now
        _category_cache['data'] = result
        return result

    def gb_feed(ctx: ServerContext, params):
        args = params if isinstance(params, dict) else {}
        page = max(1, int(args.get('page', 1)))
        sort = str(args.get('sort', 'default') or 'default')
        category_id = int(args.get('categoryId') or 0)
        per_page = max(15, min(50, int(args.get('perPage', 30) or 30)))

        if category_id > 0:
            # /Mod/Index uses Generic_* sort names; map Subfeed 'default' safely.
            idx_sort = 'Generic_Newest' if sort == 'default' else sort
            data = _get_json(
                '/Mod/Index',
                {
                    '_nPerpage': per_page,
                    '_aFilters[Generic_Category]': category_id,
                    '_nPage': page,
                    '_sSort': idx_sort,
                },
            )
            raw_records = data.get('_aRecords', []) if isinstance(data, dict) else []
            meta = (data.get('_aMetadata') or {}) if isinstance(data, dict) else {}
            records = [_record_summary(r) for r in raw_records]
            return {
                'records': records,
                'page': page,
                'categoryId': category_id,
                'totalRecords': meta.get('_nRecordCount', len(records)),
                'perPage': meta.get('_nPerpage', per_page),
                'isComplete': bool(meta.get('_bIsComplete')),
            }

        # All-game Subfeed returns 15/page; fetch 2 pages per view when perPage >= 25 so wide grids fill nicely.
        batch = 2 if per_page >= 25 else 1
        start_sub_page = (page - 1) * batch + 1
        all_recs: list[dict] = []
        seen_ids: set[tuple] = set()
        total_records = 0
        for offset in range(batch):
            data = _get_json(f'/Game/{GAME_ID}/Subfeed', {'_sSort': sort, '_nPage': start_sub_page + offset})
            if isinstance(data, dict):
                meta = data.get('_aMetadata') or {}
                total_records = max(total_records, int(meta.get('_nRecordCount') or 0))
                chunk = data.get('_aRecords', []) or []
                for r in chunk:
                    summary = _record_summary(r)
                    key = (summary['model'], summary['id'])
                    if key not in seen_ids:
                        seen_ids.add(key)
                        all_recs.append(summary)
                if meta.get('_bIsComplete') or len(chunk) < 15:
                    break
        return {
            'records': all_recs,
            'page': page,
            'categoryId': 0,
            'totalRecords': total_records,
            'perPage': 15 * batch,
            'isComplete': len(all_recs) < 15 * batch,
        }

    def gb_detail(ctx: ServerContext, params):
        args = params if isinstance(params, dict) else {}
        model = str(args.get('model') or 'Mod')
        item_id = args.get('id')
        if not item_id:
            raise invalid_params('gb.detail requires "id"')
        data = _get_json(f'/{urllib.parse.quote(model)}/{int(item_id)}/ProfilePage')
        if not isinstance(data, dict):
            raise invalid_params('invalid detail payload')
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
        summary = _record_summary(data)
        return {
            'id': data.get('_idRow'),
            'name': data.get('_sName', ''),
            'description': (data.get('_sDescription') or data.get('_sText') or '')[:4000],
            'nsfw': summary['nsfw'],
            'thumbnail': summary['thumbnail'],
            'thumbnailSfw': summary['thumbnailSfw'],
            'submitter': summary['submitter'],
            'category': summary['category'],
            'subCategory': summary['subCategory'],
            'profileUrl': data.get('_sProfileUrl', ''),
            'likes': data.get('_nLikeCount', 0),
            'views': data.get('_nViewCount', 0),
            'downloads': data.get('_nDownloadCount', 0),
            'files': files,
        }

    def gb_download(ctx: ServerContext, params):
        """Synchronous download + drop classification."""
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

    registry['gb.categories'] = gb_categories
    registry['gb.feed'] = gb_feed
    registry['gb.detail'] = gb_detail
    registry['gb.download'] = gb_download
