"""Multi-module update checker for Endfield EFF Studio.

Checks GitHub Releases for:
  1. Endfield EFF Studio itself (Arborsm/Endfield-EFF-Studio)
  2. EFF Runtime framework (ssice-a/EFF)
  3. EFF_Blender addon (ssice-a/EFF-blender)
  4. AnimeStudio (ssice-a/AnimeStudio)
  5. Bundled EFF Mod Switcher DLL (local SHA-256 comparison against installed plugin)

Uses concurrent requests with short timeouts and a disk cache so network issues
never block the UI or exhaust GitHub unauthenticated rate limits.
"""
from __future__ import annotations

import concurrent.futures
import json
import re
import time
import urllib.request
from pathlib import Path
from typing import Any

from studio.deps.resolver import ANIMESTUDIO_VERSION, EFF_ADDON_VERSION
from studio.i18n import tr
from studio.version import APP_NAME, APP_VERSION, GITHUB_REPO, SWITCHER_VERSION

CACHE_TTL_SECONDS = 900  # 15 minutes disk cache for automatic checks


def parse_version_tuple(raw: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r'\d+', str(raw or ''))]
    return tuple(nums) if nums else (0,)


def is_newer_version(local_ver: str, remote_ver: str) -> bool:
    if not remote_ver or not local_ver:
        return False
    lt = parse_version_tuple(local_ver)
    rt = parse_version_tuple(remote_ver)
    n = max(len(lt), len(rt))
    lt_pad = lt + (0,) * (n - len(lt))
    rt_pad = rt + (0,) * (n - len(rt))
    return rt_pad > lt_pad


def _fetch_latest_github_release(repo: str, timeout: float = 10.0) -> dict[str, Any]:
    url = f'https://api.github.com/repos/{repo}/releases/latest'
    req = urllib.request.Request(
        url,
        headers={
            'User-Agent': f'Endfield-EFF-Studio/{APP_VERSION}',
            'Accept': 'application/vnd.github+json',
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode('utf-8', errors='replace'))
    tag = str(data.get('tag_name') or '').strip()
    html_url = str(data.get('html_url') or f'https://github.com/{repo}/releases/latest').strip()
    body = str(data.get('body') or '').strip()
    pub = str(data.get('published_at') or '')[:10]
    return {
        'ok': bool(tag),
        'repo': repo,
        'tag': tag,
        'url': html_url,
        'published_at': pub,
        'notes': body[:6000],
        'error': '',
    }


def _load_cache(cache_path: Path) -> dict[str, Any]:
    try:
        if cache_path.is_file():
            return json.loads(cache_path.read_text(encoding='utf-8-sig'))
    except Exception:
        pass
    return {}


def _save_cache(cache_path: Path, data: dict[str, Any]) -> None:
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    except Exception:
        pass


def check_all_updates(
    root: Path,
    env_info: dict[str, dict[str, Any]] | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Return structured update report for Studio + EFF runtime + Switcher + EFF_Blender + AnimeStudio."""
    env = env_info or {}
    cache_path = Path(root) / 'work' / 'update-cache.json'
    cached = _load_cache(cache_path)
    now = time.time()

    repos = {
        'studio': GITHUB_REPO,
        'eff_runtime': 'ssice-a/EFF',
        'eff_addon': 'ssice-a/EFF-blender',
        'animestudio': 'ssice-a/AnimeStudio',
    }

    remote_results: dict[str, dict[str, Any]] = {}
    to_fetch: dict[str, str] = {}
    for key, repo in repos.items():
        c_entry = (cached.get('repos') or {}).get(key)
        if not force and c_entry and c_entry.get('ok') and (now - float(cached.get('checked_at') or 0)) < CACHE_TTL_SECONDS:
            remote_results[key] = c_entry
        else:
            to_fetch[key] = repo

    if to_fetch:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            futs = {ex.submit(_fetch_latest_github_release, repo): key for key, repo in to_fetch.items()}
            for fut, key in futs.items():
                try:
                    remote_results[key] = fut.result()
                except Exception as exc:
                    old = (cached.get('repos') or {}).get(key)
                    if old and old.get('ok'):
                        remote_results[key] = dict(old, stale=True, error=str(exc))
                    else:
                        remote_results[key] = {
                            'ok': False,
                            'repo': to_fetch[key],
                            'tag': '',
                            'url': f'https://github.com/{to_fetch[key]}/releases',
                            'published_at': '',
                            'notes': '',
                            'error': str(exc),
                        }
        if any(v.get('ok') for v in remote_results.values()):
            _save_cache(cache_path, {'checked_at': now, 'repos': remote_results})

    modules: list[dict[str, Any]] = []

    # 1. Studio itself
    st_rem = remote_results.get('studio') or {}
    st_tag = st_rem.get('tag') or ''
    st_has = bool(st_rem.get('ok') and is_newer_version(APP_VERSION, st_tag))
    modules.append({
        'key': 'studio',
        'name': tr('updates.name.studio', app_name=APP_NAME),
        'local_version': f'v{APP_VERSION}',
        'remote_version': st_tag or tr('updates.status.check_failed'),
        'has_update': st_has,
        'can_in_app_update': False,
        'action': '',
        'url': st_rem.get('url') or f'https://github.com/{GITHUB_REPO}/releases',
        'notes': st_rem.get('notes') or '',
        'published_at': st_rem.get('published_at') or '',
        'status_text': tr('updates.status.update_available', version=st_tag) if st_has else (tr('updates.status.latest') if st_rem.get('ok') else tr('updates.status.network_failed')),
        'error': st_rem.get('error') or '',
    })

    # 2. EFF Runtime (eff.dll)
    rt_info = env.get('eff_runtime') or {}
    rt_local = str(rt_info.get('version') or '')
    rt_installed = bool(rt_info.get('installed'))
    rt_rem = remote_results.get('eff_runtime') or {}
    rt_tag = rt_rem.get('tag') or ''
    rt_has = bool(rt_installed and rt_rem.get('ok') and rt_local and is_newer_version(rt_local, rt_tag))
    if not rt_installed:
        rt_status = tr('updates.status.not_installed_latest', version=rt_tag) if rt_tag else tr('updates.status.not_installed')
    elif rt_has:
        rt_status = tr('updates.status.update_available', version=rt_tag)
    elif not rt_local and rt_tag:
        rt_status = tr('updates.status.installed_remote_latest', version=rt_tag)
    else:
        rt_status = tr('updates.status.latest') if rt_rem.get('ok') else tr('updates.status.network_failed')
    modules.append({
        'key': 'eff_runtime',
        'name': tr('updates.name.eff_runtime'),
        'local_version': rt_local or (tr('updates.status.installed') if rt_installed else tr('updates.status.not_installed')),
        'remote_version': rt_tag or '-',
        'has_update': rt_has,
        'can_in_app_update': bool(env.get('game_dir', {}).get('ok')),
        'action': 'install-eff-runtime',
        'url': rt_rem.get('url') or 'https://github.com/ssice-a/EFF/releases',
        'notes': rt_rem.get('notes') or '',
        'published_at': rt_rem.get('published_at') or '',
        'status_text': rt_status,
        'error': rt_rem.get('error') or '',
    })

    # 3. Bundled EFF Mod Switcher DLL (local SHA-256 compare)
    sw_info = env.get('eff_switcher') or {}
    sw_needs = bool(sw_info.get('needs_update'))
    sw_installed = bool(sw_info.get('installed'))
    modules.append({
        'key': 'eff_switcher',
        'name': tr('updates.name.eff_switcher'),
        'local_version': f'v{SWITCHER_VERSION}' if (sw_installed and not sw_needs) else (tr('updates.status.old_version') if sw_installed else tr('updates.status.not_installed')),
        'remote_version': tr('updates.version.bundled', version=SWITCHER_VERSION),
        'has_update': sw_needs,
        'can_in_app_update': bool(sw_info.get('installable')),
        'action': 'install-switcher',
        'url': f'https://github.com/{GITHUB_REPO}/releases',
        'notes': tr('updates.notes.switcher_update') if sw_needs else '',
        'published_at': '',
        'status_text': tr('updates.status.bundled_update_available') if sw_needs else (tr('updates.status.bundled_latest') if sw_installed else tr('updates.status.not_installed_game')),
        'error': '',
    })

    # 4. EFF_Blender addon
    ad_info = env.get('eff_addon') or {}
    ad_local = str(ad_info.get('version') or (EFF_ADDON_VERSION if ad_info.get('ok') else ''))
    ad_rem = remote_results.get('eff_addon') or {}
    ad_tag = ad_rem.get('tag') or ''
    ad_has = bool(ad_local and ad_rem.get('ok') and is_newer_version(ad_local, ad_tag))
    modules.append({
        'key': 'eff_addon',
        'name': tr('updates.name.eff_addon'),
        'local_version': f'v{ad_local}' if ad_local else tr('updates.status.not_installed'),
        'remote_version': ad_tag or '-',
        'has_update': ad_has,
        'can_in_app_update': True,
        'action': 'update-addon',
        'url': ad_rem.get('url') or 'https://github.com/ssice-a/EFF-blender/releases',
        'notes': ad_rem.get('notes') or '',
        'published_at': ad_rem.get('published_at') or '',
        'status_text': tr('updates.status.upstream_update_available', version=ad_tag) if ad_has else (tr('updates.status.latest_short') if ad_rem.get('ok') else tr('updates.status.network_failed')),
        'error': ad_rem.get('error') or '',
    })

    # 5. AnimeStudio
    as_info = env.get('animestudio') or {}
    as_local = str(as_info.get('version') or (ANIMESTUDIO_VERSION if as_info.get('ok') else ''))
    as_rem = remote_results.get('animestudio') or {}
    as_tag = as_rem.get('tag') or ''
    as_has = bool(as_local and as_rem.get('ok') and is_newer_version(as_local, as_tag))
    modules.append({
        'key': 'animestudio',
        'name': tr('updates.name.animestudio'),
        'local_version': f'v{as_local}' if as_local else tr('updates.status.not_installed'),
        'remote_version': as_tag or '-',
        'has_update': as_has,
        'can_in_app_update': True,
        'action': 'update-animestudio',
        'url': as_rem.get('url') or 'https://github.com/ssice-a/AnimeStudio/releases',
        'notes': as_rem.get('notes') or '',
        'published_at': as_rem.get('published_at') or '',
        'status_text': tr('updates.status.upstream_update_available', version=as_tag) if as_has else (tr('updates.status.latest_short') if as_rem.get('ok') else tr('updates.status.network_failed')),
        'error': as_rem.get('error') or '',
    })

    updates = [m for m in modules if m['has_update']]
    return {
        'checked_at': time.strftime('%H:%M:%S'),
        'modules': modules,
        'updates': updates,
        'update_count': len(updates),
    }
