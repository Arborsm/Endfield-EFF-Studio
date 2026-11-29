"""EFF_Blender addon installation and update logic."""
from pathlib import Path
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time, urllib.request, zipfile

from studio.paths import app_root
from studio.deps.progress import emit_progress
from studio.i18n import tr
from studio.deps.constants import (
    ANIMESTUDIO_SHA256,
    ANIMESTUDIO_URL,
    ANIMESTUDIO_VERSION,
    BLENDER_SHA256,
    BLENDER_URL,
    BLENDER_VERSION,
    EFF_ADDON_SHA256,
    EFF_ADDON_URL,
    EFF_ADDON_VERSION,
)


class AddonMixin:
    def resolve_eff_addon(self, explicit=None):
        if explicit:
            p = self.addon_parent(explicit)
            if self.valid_addon_parent(p):
                self.log(f'EFF_Blender addon: {p}')
                return p.resolve()
            raise RuntimeError(f'--eff-addon is not an EFF_Blender addon directory or parent: {explicit}')
        env = os.environ.get('EFMI_EFF_ADDON')
        candidates = [
            self.addon_parent(env) if env else None,
            self.root / 'dependencies' / 'addon-scripts' / 'addons',
            self.root / 'addon-scripts' / 'addons',
            Path(os.environ.get('APPDATA', '')) / 'Blender Foundation/Blender/5.2/scripts/addons',
        ]
        for candidate in candidates:
            if self.valid_addon_parent(candidate):
                self.log(f'EFF_Blender addon: {candidate}')
                return Path(candidate).resolve()
        typed = self.ask_path(tr('deps.prompt.eff_addon_path'))
        if typed and self.valid_addon_parent(typed):
            return self.addon_parent(typed).resolve()
        feed = self.fetch_continuous_eff_addon()
        revision = str(feed['revision'])
        tag = 'v' + '.'.join(str(int(x)) for x in feed['version'])
        archive = self.download(f'EFF_Blender {tag} continuous {revision[:8]}', str(feed['url']), sha256=str(feed['sha256']))
        addon_dir = self.root / 'dependencies' / 'addon-scripts' / 'addons' / 'EFF_Blender'
        self.install_archive('EFF_Blender', archive, addon_dir, '__init__.py')
        (addon_dir / '.version.json').write_text(
            json.dumps({'tag': tag, 'revision': revision, 'channel': 'continuous', 'asset': Path(str(feed['url'])).name, 'installed_at': time.strftime('%Y-%m-%d %H:%M:%S')}, ensure_ascii=False, indent=2),
            encoding='utf-8',
        )
        return addon_dir.parent.resolve()
    def fetch_continuous_eff_addon(self) -> dict:
        """Return the upstream continuous-main feed used by the addon itself."""
        release = self.fetch_json('https://api.github.com/repos/ssice-a/EFF-blender/releases/tags/continuous')
        assets = [a for a in release.get('assets') or [] if a.get('name') == 'eff-blender-update.json']
        if release.get('draft') or len(assets) != 1:
            raise RuntimeError('EFF_Blender continuous update feed is not ready')
        feed = self.fetch_json(str(assets[0].get('browser_download_url') or ''))
        revision = str(feed.get('revision') or '')
        sha256 = str(feed.get('sha256') or '')
        url = str(feed.get('url') or '')
        version = feed.get('version')
        if (feed.get('format') != 'EFF_BLENDER_UPDATE/1' or not re.fullmatch(r'[0-9a-f]{40}', revision)
                or not re.fullmatch(r'[0-9a-f]{64}', sha256)
                or not isinstance(version, list) or len(version) != 3
                or url != 'https://github.com/ssice-a/EFF-blender/releases/download/continuous/EFF_Blender_main-' + revision + '.zip'):
            raise RuntimeError('EFF_Blender continuous update feed is invalid')
        return feed

    def update_eff_addon(self) -> tuple[Path, str]:
        emit_progress(stage='addon', name=tr('deps.progress.query_eff_addon_latest'), percent=5)
        feed = self.fetch_continuous_eff_addon()
        revision = str(feed['revision'])
        tag = 'v' + '.'.join(str(int(x)) for x in feed['version'])
        asset_name = Path(str(feed['url'])).name
        archive = self.download(f'EFF_Blender {tag} continuous {revision[:8]}', str(feed['url']), sha256=str(feed['sha256']))
        install_dir = self.root / 'dependencies' / 'addon-scripts' / 'addons' / 'EFF_Blender'
        self.install_archive('EFF_Blender', archive, install_dir, '__init__.py')
        (install_dir / '.version.json').write_text(
            json.dumps({'tag': tag, 'revision': revision, 'channel': 'continuous', 'asset': asset_name, 'installed_at': time.strftime('%Y-%m-%d %H:%M:%S')}, ensure_ascii=False, indent=2),
            encoding='utf-8',
        )
        # Also mirror into Blender 5.2 AppData addons dir if already installed there so Blender uses the updated version
        appdata_addon = Path(os.environ.get('APPDATA', '')) / 'Blender Foundation/Blender/5.2/scripts/addons/EFF_Blender'
        if appdata_addon.is_dir():
            try:
                shutil.rmtree(appdata_addon)
                shutil.copytree(install_dir, appdata_addon)
                self.log(f'mirrored EFF_Blender {tag} -> {appdata_addon}')
            except Exception as exc:
                self.log(f'warning: could not mirror EFF_Blender to AppData: {exc}')
        emit_progress(stage='addon', name=tr('deps.progress.eff_addon_updated', tag=tag), percent=100)
        return install_dir, tag
