"""On-demand Warfarin Studio animation clip catalog & downloader.

Resolves Endfield actor names (e.g. ``ardelia``, ``pelica``, ``seraph``,
``zhuangfy``) to Warfarin character keys (e.g. ``chr_0025_ardelia``), reads
local cached clips from ``inputs/warfarin/`` first, and falls back to fetching
the index & individual clip ``.bin`` (GLB) files on demand from
``assets.warfarin.wiki`` into ``<data_root>/work/warfarin-cache/``.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import gzip
import http.client
import json
from pathlib import Path
import queue
import re
import ssl
import struct
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from studio.viewer.motion import featured_motion

UA = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
)
REFERER = 'https://studio.warfarin.wiki/'
FALLBACK_VERSION = 'c0727135872664fd4c33eabd73c925dd'
CATALOG_TTL_SECONDS = 24 * 60 * 60

_POOL_LOCK = threading.Lock()
_HTTPS_POOLS: dict[tuple[str, int], queue.LifoQueue] = {}
_MEM_CACHE_LOCK = threading.Lock()
_CATALOG_MEM_CACHE: dict[str, tuple[int, int, dict]] = {}
_VERSION_MEM_CACHE: dict[str, tuple[float, str]] = {}


def _get_pool(host: str, port: int) -> queue.LifoQueue:
    key = (host, port)
    with _POOL_LOCK:
        pool = _HTTPS_POOLS.get(key)
        if pool is None:
            pool = queue.LifoQueue(maxsize=8)
            _HTTPS_POOLS[key] = pool
        return pool


def http_get(url: str, timeout: int = 30) -> bytes:
    """Fetch *url* using a thread-safe HTTPS Keep-Alive connection pool with gzip support."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname:
        req = urllib.request.Request(url, headers={'User-Agent': UA, 'Referer': REFERER, 'Accept-Encoding': 'gzip'})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            if resp.headers.get('Content-Encoding', '').lower() == 'gzip':
                return gzip.decompress(raw)
            return raw

    host = parsed.hostname
    port = parsed.port or 443
    path = parsed.path or '/'
    if parsed.query:
        path = f'{path}?{parsed.query}'
    headers = {
        'Host': parsed.netloc,
        'User-Agent': UA,
        'Referer': REFERER,
        'Accept-Encoding': 'gzip',
        'Connection': 'keep-alive',
    }
    pool = _get_pool(host, port)
    last_exc: Exception | None = None
    for attempt in range(3):
        conn: http.client.HTTPSConnection | None = None
        reused = False
        try:
            try:
                conn = pool.get_nowait()
                reused = True
            except queue.Empty:
                conn = http.client.HTTPSConnection(host, port, timeout=timeout)
            conn.timeout = timeout
            if conn.sock is not None:
                conn.sock.settimeout(timeout)
            conn.request('GET', path, headers=headers)
            resp = conn.getresponse()
            body = resp.read()
            status = resp.status
            resp_headers = resp.headers
            should_close = resp.will_close or (resp_headers.get('Connection') or '').lower() == 'close'
            if should_close:
                conn.close()
            else:
                try:
                    pool.put_nowait(conn)
                except queue.Full:
                    conn.close()
            conn = None
            if status in (301, 302, 303, 307, 308):
                loc = resp_headers.get('Location')
                if loc:
                    return http_get(urllib.parse.urljoin(url, loc), timeout=timeout)
            if status >= 400:
                raise urllib.error.HTTPError(url, status, resp.reason, resp_headers, None)
            if (resp_headers.get('Content-Encoding') or '').lower() == 'gzip' and body[:2] == b'\x1f\x8b':
                return gzip.decompress(body)
            return body
        except urllib.error.HTTPError:
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass
            raise
        except (http.client.HTTPException, ConnectionError, TimeoutError, OSError, ssl.SSLError) as exc:
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass
            last_exc = exc
            # Stale keep-alive sockets fail on first read; retry immediately without sleeping.
            if attempt == 2:
                raise urllib.error.URLError(exc) from exc
            if not reused:
                time.sleep(0.2 * (attempt + 1))
    raise urllib.error.URLError(last_exc or RuntimeError('http request failed'))

# Known Endfield actor/display aliases -> Warfarin catalog key.
ACTOR_TO_WARFARIN_KEY: dict[str, str] = {
    'endminm': 'chr_0002_endminm',
    'endministrator-male': 'chr_0002_endminm',
    'endminf': 'chr_0003_endminf',
    'endministrator-female': 'chr_0003_endminf',
    'pelica': 'chr_0004_pelica',
    'perlica': 'chr_0004_pelica',
    'chen': 'chr_0005_chen',
    'chen-qianyu': 'chr_0005_chen',
    'wolfgd': 'chr_0006_wolfgd',
    'wulfgard': 'chr_0006_wolfgd',
    'ikut': 'chr_0007_ikut',
    'arclight': 'chr_0007_ikut',
    'azrila': 'chr_0009_azrila',
    'ember': 'chr_0009_azrila',
    'seraph': 'chr_0011_seraph',
    'xaihi': 'chr_0011_seraph',
    'avywen': 'chr_0012_avywen',
    'avywenna': 'chr_0012_avywen',
    'aglina': 'chr_0013_aglina',
    'gilberta': 'chr_0013_aglina',
    'aurora': 'chr_0014_aurora',
    'snowshine': 'chr_0014_aurora',
    'lifeng': 'chr_0015_lifeng',
    'laevat': 'chr_0016_laevat',
    'laevatain': 'chr_0016_laevat',
    'surtr': 'chr_0016_laevat',
    '42': 'chr_0016_laevat',
    'yvonne': 'chr_0017_yvonne',
    'dapan': 'chr_0018_dapan',
    'da-pan': 'chr_0018_dapan',
    'karin': 'chr_0019_karin',
    'akekuri': 'chr_0019_karin',
    'meurs': 'chr_0020_meurs',
    'catcher': 'chr_0020_meurs',
    'whiten': 'chr_0021_whiten',
    'estella': 'chr_0021_whiten',
    'bounda': 'chr_0022_bounda',
    'fluorite': 'chr_0022_bounda',
    'antal': 'chr_0023_antal',
    'deepfin': 'chr_0024_deepfin',
    'alesh': 'chr_0024_deepfin',
    'ardelia': 'chr_0025_ardelia',
    'xiaoyang': 'chr_0025_ardelia',
    'lastrite': 'chr_0026_lastrite',
    'last-rite': 'chr_0026_lastrite',
    'tangtang': 'chr_0027_tangtang',
    'wulfa': 'chr_0028_wulfa',
    'rossi': 'chr_0028_wulfa',
    'pograni': 'chr_0029_pograni',
    'pogranichnik': 'chr_0029_pograni',
    'zhuangfy': 'chr_0030_zhuangfy',
    'zhuang-fangyi': 'chr_0030_zhuangfy',
    'zhuangfangyi': 'chr_0030_zhuangfy',
    'mifu': 'chr_0031_mifu',
    'mi-fu': 'chr_0031_mifu',
    'lizhiyan': 'chr_0032_lizhiyan',
    'arcane': 'chr_0032_lizhiyan',
    'camille': 'chr_0033_camille',
    'typhoea': 'chr_0034_typhoea',
    'typhoeus': 'chr_0034_typhoea',
    'liino': 'chr_0035_liino',
    'lino': 'chr_0035_liino',
    'jsspsi': 'chr_0036_jsspsi',
    'si': 'chr_0036_jsspsi',
    'minghe': 'chr_0037_minghe',
    'argent-flow': 'chr_0037_minghe',
    'purrche': 'chr_0038_purrche',
    'purrchena': 'chr_0038_purrche',
    'mimino': 'chr_0039_mimino',
    'miminuo': 'chr_0039_mimino',
    'sweetpie': 'chr_0040_sweetpie',
    'kay': 'chr_0040_sweetpie',
}


def _discover_version(cache_dir: Path) -> str:
    ver_file = cache_dir / 'studio_version.txt'
    cache_key = str(ver_file)
    with _MEM_CACHE_LOCK:
        mem = _VERSION_MEM_CACHE.get(cache_key)
        if mem is not None and (time.time() - mem[0]) < CATALOG_TTL_SECONDS and ver_file.is_file():
            return mem[1]
    if ver_file.is_file():
        mtime = ver_file.stat().st_mtime
        if (time.time() - mtime) < CATALOG_TTL_SECONDS:
            cached = ver_file.read_text(encoding='utf-8').strip()
            if cached:
                with _MEM_CACHE_LOCK:
                    _VERSION_MEM_CACHE[cache_key] = (mtime, cached)
                return cached
    try:
        html = http_get('https://studio.warfarin.wiki/', timeout=12).decode('utf-8', 'ignore')
        hit = re.search(r'/studio/([0-9a-f]{32})/', html)
        if hit:
            ver_file.parent.mkdir(parents=True, exist_ok=True)
            ver_file.write_text(hit.group(1), encoding='utf-8')
            with _MEM_CACHE_LOCK:
                _VERSION_MEM_CACHE[cache_key] = (time.time(), hit.group(1))
            return hit.group(1)
        entries = re.findall(r'_app/immutable/(?:entry/app|chunks)/[A-Za-z0-9_.-]+\.js', html)
        for entry in entries[:6]:
            try:
                js = http_get(f'https://studio.warfarin.wiki/{entry}', timeout=12).decode('utf-8', 'ignore')
            except (OSError, http.client.HTTPException, urllib.error.URLError, ValueError):
                continue
            m = re.search(r'assets\.warfarin\.wiki/studio/([0-9a-f]{32})', js)
            if m:
                ver_file.parent.mkdir(parents=True, exist_ok=True)
                ver_file.write_text(m.group(1), encoding='utf-8')
                with _MEM_CACHE_LOCK:
                    _VERSION_MEM_CACHE[cache_key] = (time.time(), m.group(1))
                return m.group(1)
    except (OSError, http.client.HTTPException, urllib.error.URLError, ValueError):
        pass
    return FALLBACK_VERSION


def load_catalog(cache_dir: Path) -> tuple[dict, str]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    cat_path = cache_dir / 'catalog-v8.json'
    version = _discover_version(cache_dir)
    if cat_path.is_file():
        st = cat_path.stat()
        if (time.time() - st.st_mtime) < CATALOG_TTL_SECONDS:
            ckey = str(cat_path)
            with _MEM_CACHE_LOCK:
                mem = _CATALOG_MEM_CACHE.get(ckey)
                if mem is not None and mem[0] == st.st_mtime_ns and mem[1] == st.st_size:
                    return mem[2], version
            try:
                cat = json.loads(cat_path.read_text(encoding='utf-8'))
                with _MEM_CACHE_LOCK:
                    _CATALOG_MEM_CACHE[ckey] = (st.st_mtime_ns, st.st_size, cat)
                return cat, version
            except (OSError, ValueError, TypeError):
                pass
    try:
        data = http_get(f'https://assets.warfarin.wiki/studio/{version}/data/catalog-v8.json', timeout=25)
        cat = json.loads(data)
        write_cached(cat_path, data)
        st = cat_path.stat()
        with _MEM_CACHE_LOCK:
            _CATALOG_MEM_CACHE[str(cat_path)] = (st.st_mtime_ns, st.st_size, cat)
        return cat, version
    except (OSError, http.client.HTTPException, urllib.error.URLError, ValueError):
        if cat_path.is_file():
            try:
                return json.loads(cat_path.read_text(encoding='utf-8')), version
            except (OSError, ValueError):
                pass
    return {}, version


def resolve_character_key(character_hint: str, catalog_models: dict | None = None) -> str | None:
    hint = character_hint.strip().lower()
    if not hint:
        return None
    if hint in ACTOR_TO_WARFARIN_KEY:
        return ACTOR_TO_WARFARIN_KEY[hint]
    # Exact key match (e.g. chr_0025_ardelia)
    if hint.startswith('chr_'):
        return hint
    normalized = hint.replace('_', '').replace('-', '')
    for k, target in ACTOR_TO_WARFARIN_KEY.items():
        if k.replace('_', '').replace('-', '') == normalized:
            return target
    if catalog_models:
        for key, entry in catalog_models.items():
            if not key.startswith('chr_'):
                continue
            name = str((entry or {}).get('name') or '').lower().replace(' ', '-')
            if key.lower().endswith('_' + hint) or hint in key.lower() or hint == name:
                return key
    return None


def _clip_roots(data_root: Path, resource_root: Path | None) -> list[Path]:
    roots = [data_root / 'inputs' / 'warfarin', data_root / 'work' / 'warfarin-cache']
    if resource_root and resource_root != data_root:
        roots.append(resource_root / 'inputs' / 'warfarin')
    return roots


def write_cached(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        temp.write_bytes(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def motion_asset(data_root: Path, kind: str, file: str) -> Path:
    suffixes = {'props': 'bin', 'effects': 'bin', 'data': 'json', 'audio': 'm4a', 'textures': 'bin', 'models': 'bin'}
    if kind not in suffixes or not re.fullmatch(r'[0-9a-f]{16}\.' + suffixes[kind], file):
        raise ValueError('invalid motion asset')
    cache = data_root / 'work' / 'warfarin-cache'
    dest = cache / kind / file
    if not dest.is_file():
        version = _discover_version(cache)
        write_cached(dest, http_get(f'https://assets.warfarin.wiki/studio/{version}/{kind}/{file}'))
    return dest


def studio_stage_asset(data_root: Path) -> Path | None:
    catalog, _ = load_catalog(data_root / 'work' / 'warfarin-cache')
    stage = catalog.get('stage')
    return motion_asset(data_root, 'models', stage) if stage else None


def motion_textures(data_root: Path, glb: Path) -> dict[str, Path]:
    # Warfarin keeps images in bufferViews. Some of those views point into a
    # separate, hashed texture buffer rather than the binary chunk of this GLB.
    blobs: dict[str, Path] = {}
    with glb.open('rb') as stream:
        header = stream.read(20)
        if len(header) != 20 or header[:4] != b'glTF':
            return blobs
        document = json.loads(stream.read(struct.unpack_from('<I', header, 12)[0]))
    pending: list[tuple[str, str]] = []
    for buffer in document.get('buffers', []):
        uri = buffer.get('uri', '')
        match = re.fullmatch(r'\.\./textures/([0-9a-f]{16})(?:\.bin)?', uri)
        if match:
            pending.append((uri, match[1] + '.bin'))
    if not pending:
        return blobs
    if len(pending) == 1:
        uri, fname = pending[0]
        blobs[uri] = motion_asset(data_root, 'textures', fname)
        return blobs
    # Download external texture blobs concurrently over the shared Keep-Alive pool.
    with ThreadPoolExecutor(max_workers=min(6, len(pending))) as pool:
        futures = {uri: pool.submit(motion_asset, data_root, 'textures', fname) for uri, fname in pending}
        for uri, fut in futures.items():
            blobs[uri] = fut.result()
    return blobs


def fetch_and_cache_data_json(cache_path: Path, data_hash: str, version: str, cache_dir: Path) -> dict | None:
    if cache_path.is_file():
        try:
            return json.loads(cache_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            pass
    if not data_hash:
        return None
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        raw = http_get(f'https://assets.warfarin.wiki/studio/{version}/data/{data_hash}', timeout=25)
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 404) and version != FALLBACK_VERSION:
            (cache_dir / 'studio_version.txt').unlink(missing_ok=True)
            version = _discover_version(cache_dir)
            raw = http_get(f'https://assets.warfarin.wiki/studio/{version}/data/{data_hash}', timeout=25)
        else:
            return None
    except (OSError, http.client.HTTPException, urllib.error.URLError, ValueError):
        return None
    try:
        parsed = json.loads(raw)
        write_cached(cache_path, raw)
        return parsed
    except (OSError, ValueError):
        return None


def _build_featured_groups(clips: list[dict], menu: dict | None, opening: dict | None) -> tuple[str | None, list[dict]]:
    by_file = {c['file']: c for c in clips}
    by_name = {c['name'].lower(): c for c in clips}

    def find_clip_by_patterns(patterns: list[str]) -> dict | None:
        for pat in patterns:
            rx = re.compile(pat, re.I)
            hit = next((c for c in clips if rx.search(c['name'])), None)
            if hit:
                return hit
        return None

    default_clip: str | None = None
    if isinstance(menu, dict):
        def_state = str(menu.get('default') or '')
        states = menu.get('states') or {}
        if def_state and isinstance(states.get(def_state), dict):
            cf = str(states[def_state].get('clip') or '')
            if cf in by_file:
                default_clip = cf
    if not default_clip:
        ov = find_clip_by_patterns([r'ui_overview_loop', r'_overview_loop'])
        if ov:
            default_clip = ov['file']
    if not default_clip and isinstance(opening, dict) and opening.get('clip'):
        op_name = str(opening['clip']).lower()
        hit = next((c for name, c in by_name.items() if name.endswith(op_name)), None)
        if hit:
            default_clip = hit['file']
    if not default_clip:
        idl = find_clip_by_patterns([r'relax_loop$', r'idle_loop$', r'_relax_loop', r'_idle_loop'])
        if idl:
            default_clip = idl['file']

    def make_item(item_id: str, label_key: str, clip: dict | None) -> dict | None:
        if not clip:
            return None
        return {
            'id': item_id,
            'labelKey': label_key,
            'name': clip['name'],
            'file': clip['file'],
            'bytes': clip.get('bytes', 0),
            'downloaded': clip.get('downloaded', False),
            'source': clip.get('source', ''),
        }

    def state_clip(state_name: str, fallback_patterns: list[str]) -> dict | None:
        if isinstance(menu, dict):
            st = (menu.get('states') or {}).get(state_name)
            if isinstance(st, dict) and st.get('clip') in by_file:
                return by_file[st['clip']]
        return find_clip_by_patterns(fallback_patterns)

    menu_items = [x for x in [
        make_item('overview', 'viewer.anim.featured.overview', state_clip('Overview.OverviewIdle', [r'ui_overview_loop'])),
        make_item('weapon', 'viewer.anim.featured.weapon', state_clip('Weapon.WeaponIdle', [r'ui_weapon_loop', r'overview_weapon'])),
        make_item('equip', 'viewer.anim.featured.equip', state_clip('Equip.EquipIdle', [r'ui_overview_equip_loop', r'equip_loop'])),
        make_item('talent', 'viewer.anim.featured.talent', state_clip('Talent.TalentIdle', [r'ui_overview_skill_loop', r'skill_loop'])),
        make_item('upgrade', 'viewer.anim.featured.upgrade', state_clip('LevelUp.LevelUpIdle', [r'levelup', r'upgrade'])),
        make_item('preview', 'viewer.anim.featured.preview', state_clip('Preview.PreviewIdle', [r'ui_preview', r'overview_start'])),
        make_item('gacha', 'viewer.anim.featured.gacha', find_clip_by_patterns([r'_gacha$'])),
    ] if x]

    # Add special relax actions 1/2
    for idx, sp_pat in enumerate([r'relax_sp_01$', r'relax_sp_02$'], start=1):
        c = find_clip_by_patterns([sp_pat])
        if c:
            item = make_item(f'special_{idx}', f'viewer.anim.featured.special{idx}', c)
            if item:
                menu_items.append(item)

    idle_items = [x for x in [
        make_item('relax_loop', 'viewer.anim.featured.relaxLoop', find_clip_by_patterns([r'_relax_loop$'])),
        make_item('idle_to_relax', 'viewer.anim.featured.idleToRelax', find_clip_by_patterns([r'_idle_to_relax$'])),
        make_item('sit_loop', 'viewer.anim.featured.sitLoop', find_clip_by_patterns([r'interact_sit_loop$'])),
    ] if x]

    battle_items = [x for x in [
        make_item('battle_loop', 'viewer.anim.featured.battleLoop', find_clip_by_patterns([r'battle_loop$', r'fight_idle'])),
        make_item('normal_skill', 'viewer.anim.featured.normalSkill', find_clip_by_patterns([r'battle_normal_skill$'])),
        make_item('combo_skill', 'viewer.anim.featured.comboSkill', find_clip_by_patterns([r'battle_combo_skill$'])),
        make_item('ult_loop', 'viewer.anim.featured.ultSkill', find_clip_by_patterns([r'battle_skill_ult', r'battle_ult'])),
        make_item('attack_01', 'viewer.anim.featured.attack01', find_clip_by_patterns([r'battle_attack_01$'])),
    ] if x]

    groups = []
    if menu_items:
        groups.append({'id': 'menu', 'labelKey': 'viewer.anim.group.menu', 'items': menu_items})
    if idle_items:
        groups.append({'id': 'idle', 'labelKey': 'viewer.anim.group.idle', 'items': idle_items})
    if battle_items:
        groups.append({'id': 'battle', 'labelKey': 'viewer.anim.group.battle', 'items': battle_items})
    return default_clip, groups


def list_character_clips(data_root: Path, resource_root: Path | None, character_hint: str) -> dict:
    cache_dir = data_root / 'work' / 'warfarin-cache'
    roots = _clip_roots(data_root, resource_root)

    # Gather characters already present locally first
    local_chars: dict[str, Path] = {}
    for root in roots:
        if root.is_dir():
            for d in root.iterdir():
                if d.is_dir() and d.name.startswith('chr_') and (d / 'clips.json').is_file():
                    local_chars.setdefault(d.name, d)

    catalog: dict = {}
    version = FALLBACK_VERSION
    chr_key = resolve_character_key(character_hint)

    # Check if hinted character exists locally
    if not chr_key and character_hint:
        low = character_hint.strip().lower()
        chr_key = next((c for c in sorted(local_chars) if c.lower().endswith('_' + low) or low in c.lower()), None)

    if not chr_key or chr_key not in local_chars:
        catalog, version = load_catalog(cache_dir)
        models = catalog.get('models') or {}
        if not chr_key and character_hint:
            chr_key = resolve_character_key(character_hint, models)
    else:
        models = {}

    all_chars = sorted(set(local_chars.keys()) | {k for k in models if k.startswith('chr_')})
    if not chr_key:
        return {'characters': all_chars, 'matched': None, 'clips': [], 'defaultClip': None, 'featured': [], 'rootId': None}

    entries: list[dict] = []
    clips_dir = None
    char_dir = local_chars.get(chr_key)
    metadata: dict = {}
    menu_data: dict | None = None
    opening_data: dict | None = None

    if char_dir is not None:
        try:
            entries = json.loads((char_dir / 'clips.json').read_text(encoding='utf-8'))
            if (char_dir / 'clips').is_dir():
                clips_dir = char_dir / 'clips'
        except (OSError, http.client.HTTPException, urllib.error.URLError, ValueError):
            entries = []
        meta_file = char_dir / 'metadata.json'
        if meta_file.is_file():
            try:
                metadata = json.loads(meta_file.read_text(encoding='utf-8'))
                menu_data = metadata.get('menu')
            except (OSError, ValueError, TypeError):
                menu_data = None
        if menu_data is None and (char_dir / 'menu.json').is_file():
            try:
                menu_data = json.loads((char_dir / 'menu.json').read_text(encoding='utf-8'))
            except (OSError, ValueError, TypeError):
                menu_data = None

    if not entries:
        if not models:
            catalog, version = load_catalog(cache_dir)
            models = catalog.get('models') or {}
        meta = models.get(chr_key) or {}
        opening_data = meta.get('opening') if isinstance(meta.get('opening'), dict) else None
        clips_hash = meta.get('clips')
        if clips_hash:
            dest_char = cache_dir / chr_key
            dest_char.mkdir(parents=True, exist_ok=True)
            try:
                raw = http_get(f'https://assets.warfarin.wiki/studio/{version}/data/{clips_hash}', timeout=25)
                (dest_char / 'clips.json').write_bytes(raw)
                entries = json.loads(raw)
            except (OSError, ValueError, TypeError):
                entries = []

    if menu_data is None:
        if not models:
            catalog, version = load_catalog(cache_dir)
            models = catalog.get('models') or {}
        meta = models.get(chr_key) or {}
        if opening_data is None and isinstance(meta.get('opening'), dict):
            opening_data = meta.get('opening')
        menu_hash = str(meta.get('menu') or '')
        if menu_hash:
            menu_data = fetch_and_cache_data_json(cache_dir / chr_key / 'menu.json', menu_hash, version, cache_dir)

    # Locate which clip files are already on disk across all clip roots
    local_clip_files: dict[str, Path] = {}
    for root in roots:
        cd = root / chr_key / 'clips'
        if cd.is_dir():
            for f in cd.iterdir():
                if f.is_file() and f.stat().st_size > 0:
                    local_clip_files.setdefault(f.name, f)
            if clips_dir is None:
                clips_dir = cd

    clips = []
    for c in entries:
        fname = str(c.get('file') or '')
        if not fname:
            continue
        item = {
            'file': fname,
            'name': str(c.get('name') or fname),
            'source': str(c.get('source') or ''),
            'duration': float(c.get('duration') or 0),
            'loop': bool(c.get('loop')),
            'bytes': int(c.get('bytes') or 0),
            'downloaded': fname in local_clip_files,
        }
        if isinstance(c.get('face'), dict):
            item['face'] = c['face']
        clips.append(item)

    if not models:
        catalog, version = load_catalog(cache_dir)
        models = catalog.get('models') or {}
    entry = models.get(chr_key) or {}

    manifest_keys = ('moves', 'deco', 'decoEffects', 'sounds', 'tracks', 'camera')
    loaded_manifests: dict[str, dict] = {}
    to_fetch: list[tuple[str, Path, str]] = []
    for key in manifest_keys:
        local = metadata.get(key)
        if isinstance(local, dict):
            loaded_manifests[key] = local
            continue
        mhash = str(entry.get(key) or '')
        if not mhash:
            loaded_manifests[key] = {}
            continue
        mpath = cache_dir / chr_key / (key + '.json')
        if mpath.is_file():
            loaded_manifests[key] = fetch_and_cache_data_json(mpath, mhash, version, cache_dir) or {}
        else:
            to_fetch.append((key, mpath, mhash))

    if to_fetch:
        with ThreadPoolExecutor(max_workers=min(6, len(to_fetch))) as pool:
            futs = {
                key: pool.submit(_fetch_and_cache_data_json, mpath, mhash, version, cache_dir)
                for key, mpath, mhash in to_fetch
            }
            for key, fut in futs.items():
                try:
                    loaded_manifests[key] = fut.result() or {}
                except (OSError, http.client.HTTPException, urllib.error.URLError, ValueError):
                    loaded_manifests[key] = {}

    moves = loaded_manifests['moves']
    deco = loaded_manifests['deco']
    fx = loaded_manifests['decoEffects']
    sounds = loaded_manifests['sounds']
    tracks = loaded_manifests['tracks']
    camera_data = loaded_manifests['camera']
    programs, featured = featured_motion(clips, menu_data or {}, moves, deco, fx, sounds, tracks)
    default_clip = '@overview' if '@overview' in programs else None
    if not default_clip:
        default_clip, fallback = _build_featured_groups(clips, menu_data, opening_data)
        featured = featured or fallback
    assets = [item for item in deco.get('items', []) if item.get('kind') in ('static', 'deco')] + fx.get('items', [])
    ids = {str(item['n']) for item in assets}
    links = {}
    for source in (deco, fx):
        hide_table = source.get('hide', {}) or {}
        for file, configs in source.get('clips', {}).items():
            hide_windows = hide_table.get(file, {}) if isinstance(hide_table, dict) else {}
            enabled = {}
            for n, cfg in configs.items():
                if n not in ids or not cfg.get('shows', True):
                    continue
                merged = dict(cfg)
                windows = hide_windows.get(n) or hide_windows.get(str(n))
                if windows:
                    merged['hide'] = windows
                enabled[n] = merged
            if enabled:
                links.setdefault(file, {}).update(enabled)
    descriptors = {str(it['n']): it for it in assets}
    primary = next((w for w in moves.get('weapons', []) if w.get('index') == 0), {})
    weapon_file = models.get(primary.get('weapon'), {}).get('model', {}).get('glb')
    if weapon_file and primary.get('fight'):
        descriptors['menu-weapon'] = dict(kind='static', assetKind='models', file=weapon_file,
                                           mount=primary['fight'], scale=primary.get('scale', 1))
        for state, definition in (menu_data or {}).get('states', {}).items():
            # Weapon.* states are the weapon showcase itself; *.FromWeapon are the
            # holstering transitions back to overview/equip/skill where the weapon
            # is still in hand at the start of the animation. Both need the prop.
            if (state.startswith('Weapon.') or state.endswith('.FromWeapon')) and definition.get('clip'):
                entry = dict(shows=True)
                if state.endswith('.FromWeapon'):
                    # The dissipate effect pinned to the weapon bone marks when the
                    # weapon should vanish mid-transition; without an end the prop
                    # stays visible for the whole clip instead of disappearing once
                    # the holstering move finishes.
                    fx_items = {str(it.get('n')): it for it in fx.get('items', [])}
                    fx_cues = (fx.get('clips') or {}).get(definition['clip'], {}) or {}
                    ends = [cue.get('end') for n, cue in fx_cues.items()
                            if str((fx_items.get(str(n)) or {}).get('mount') or '').startswith('wep')
                            and cue.get('end')]
                    if ends:
                        entry['end'] = max(ends)
                links.setdefault(definition['clip'], {})['menu-weapon'] = entry
    for row in moves.get('rows', []):
        for part in row.get('parts', []):
            for index, cue in enumerate((part.get('events') or {}).get('effects', [])):
                effect = moves.get('effects', {}).get(cue.get('effect'), {})
                if not effect.get('model') or cue.get('target', {}).get('type') not in (None, 'self'):
                    continue
                mount = cue.get('mountPoint') or ''
                name = f"{cue['effect']}:{mount}:{index}"
                descriptors[name] = dict(kind='particles', file=effect['model'], mount=mount,
                                         particles=effect.get('particles'), animation=effect.get('animation'),
                                         systems=effect.get('systems'))
    return {
        'sounds': sounds.get('clips', {}), 'tracks': tracks,
        'assets': descriptors, 'assetClips': links,
        'programs': programs, 'camera': camera_data.get('pages', {}),
        'deco': {f: next((cfg['file'] for it in deco.get('items', []) if it.get('kind') == 'deco'
                          and (cfg := configs.get(str(it.get('n')), {})).get('file') and cfg.get('shows', True)), None)
                 for f, configs in deco.get('clips', {}).items()},
        'potential': bool(entry.get('potential')),
        'characters': all_chars,
        'matched': chr_key,
        'clips': clips,
        'defaultClip': default_clip,
        'featured': featured,
        'clipsDir': clips_dir,
    }


def get_character_face_rig(data_root: Path, resource_root: Path | None, character_hint: str) -> dict:
    """Resolve and cache a character's bone-driven Warfarin facial expression rig JSON."""
    cache_dir = data_root / 'work' / 'warfarin-cache'
    roots = _clip_roots(data_root, resource_root)

    chr_key = resolve_character_key(character_hint)
    if not chr_key:
        catalog, version = load_catalog(cache_dir)
        models = catalog.get('models') or {}
        chr_key = resolve_character_key(character_hint, models)
    else:
        models = {}
        version = FALLBACK_VERSION

    if not chr_key:
        return {'matched': None, 'face': None}

    # Check local metadata.json or cached face.json first
    for root in roots:
        cdir = root / chr_key
        fjson = cdir / 'face.json'
        if fjson.is_file():
            try:
                data = json.loads(fjson.read_text(encoding='utf-8'))
                if isinstance(data, dict) and 'bones' in data and 'emotions' in data:
                    return {'matched': chr_key, 'face': data}
            except (OSError, ValueError):
                pass
        meta_file = cdir / 'metadata.json'
        if meta_file.is_file():
            try:
                meta = json.loads(meta_file.read_text(encoding='utf-8'))
                face = meta.get('face')
                if isinstance(face, dict) and 'bones' in face and 'emotions' in face:
                    return {'matched': chr_key, 'face': face}
            except (OSError, ValueError, TypeError):
                pass

    if not models:
        catalog, version = load_catalog(cache_dir)
        models = catalog.get('models') or {}
    entry = models.get(chr_key) or {}
    face_hash = str(entry.get('face') or '')
    if not face_hash:
        return {'matched': chr_key, 'face': None}

    face_data = fetch_and_cache_data_json(cache_dir / chr_key / 'face.json', face_hash, version, cache_dir)
    if isinstance(face_data, dict) and 'bones' in face_data and 'emotions' in face_data:
        return {'matched': chr_key, 'face': face_data}
    return {'matched': chr_key, 'face': None}


def get_character_deco_clip(
    data_root: Path,
    resource_root: Path | None,
    character_hint: str,
    clip_file: str,
) -> dict:
    """Resolve the deco/companion animation clip that Warfarin pairs with a character clip.

    The character catalog entry points to a compact deco manifest. That manifest
    is generic per character: item ``n`` identifies the companion GLB prop and
    ``clips[character_clip][n]`` identifies the matching companion animation.
    We use only the animation metadata here; the local game asset itself is
    reconstructed from the AnimeStudio-exported EFF package.
    """
    del resource_root  # clip cache lookup is handled by ensure_clip_downloaded
    cache_dir = data_root / 'work' / 'warfarin-cache'
    catalog, version = load_catalog(cache_dir)
    models = catalog.get('models') or {}
    chr_key = resolve_character_key(character_hint, models)
    if not chr_key or '/' in clip_file or '\\' in clip_file or '..' in clip_file:
        return {'matched': chr_key, 'clip': None}
    entry = models.get(chr_key) or {}
    deco_hash = str(entry.get('deco') or '')
    if not deco_hash:
        return {'matched': chr_key, 'clip': None}
    deco = fetch_and_cache_data_json(cache_dir / chr_key / 'deco.json', deco_hash, version, cache_dir)
    if not isinstance(deco, dict):
        return {'matched': chr_key, 'clip': None}
    item = next((it for it in deco.get('items') or [] if isinstance(it, dict) and it.get('kind') == 'deco' and it.get('file')), None)
    if not item:
        return {'matched': chr_key, 'clip': None}
    cfg = ((deco.get('clips') or {}).get(clip_file) or {}).get(str(item.get('n')))
    if not isinstance(cfg, dict) or cfg.get('shows') is False:
        return {'matched': chr_key, 'clip': None}
    out = {
        'matched': chr_key,
        'clip': {
            'file': str(cfg.get('file') or ''),
            'loop': bool(cfg.get('loop')),
            'item': int(item.get('n') or 0),
        },
    }
    return out


def ensure_clip_downloaded(
    data_root: Path,
    resource_root: Path | None,
    character_key: str,
    clip_file: str,
) -> Path:
    if not re.fullmatch(r'chr_[A-Za-z0-9_]+', character_key) or not re.fullmatch(r'[A-Za-z0-9_.-]+', clip_file) or '/' in clip_file or '\\' in clip_file or '..' in clip_file:
        raise ValueError('invalid character or clip filename')
    for root in _clip_roots(data_root, resource_root):
        candidate = root / character_key / 'clips' / clip_file
        if candidate.is_file() and candidate.stat().st_size > 0:
            return candidate
    cache_dir = data_root / 'work' / 'warfarin-cache'
    version = _discover_version(cache_dir)
    dest = cache_dir / character_key / 'clips' / clip_file
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = http_get(f'https://assets.warfarin.wiki/studio/{version}/clips/{clip_file}', timeout=60)
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 404) and version != FALLBACK_VERSION:
            # Refresh version once
            ver_file = cache_dir / 'studio_version.txt'
            ver_file.unlink(missing_ok=True)
            version = _discover_version(cache_dir)
            data = http_get(f'https://assets.warfarin.wiki/studio/{version}/clips/{clip_file}', timeout=60)
        else:
            raise
    write_cached(dest, data)
    return dest

# Backward-compatible aliases for callers/tests importing underscored helpers.
_http_get = http_get
_load_catalog = load_catalog
_write_cached = write_cached
_fetch_and_cache_data_json = fetch_and_cache_data_json
