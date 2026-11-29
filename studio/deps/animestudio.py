"""AnimeStudio installation and update logic."""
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


class AnimeStudioMixin:
    def resolve_animestudio(self, explicit=None):
        if explicit:
            if self.valid_animestudio(explicit):
                exe = self.animestudio_exe(explicit)
                self.log(f'AnimeStudio: {exe}')
                return exe
            raise RuntimeError(f'--animestudio is not AnimeStudio.GUI.exe or its directory: {explicit}')
        env = os.environ.get('EFMI_ANIMESTUDIO')
        candidates = [
            self.animestudio_exe(env) if env else None,
            self.root / 'dependencies' / 'animestudio' / 'AnimeStudio.GUI.exe',
            self.root / 'reference' / f'AnimeStudio_v{ANIMESTUDIO_VERSION}_net10.0-windows' / 'AnimeStudio.GUI.exe',
        ]
        for candidate in candidates:
            if self.valid_animestudio(candidate):
                exe = self.animestudio_exe(candidate)
                self.log(f'AnimeStudio: {exe}')
                return exe
        typed = self.ask_path(tr('deps.prompt.animestudio_path'))
        if typed and self.valid_animestudio(typed):
            return self.animestudio_exe(typed)
        archive = self.download('AnimeStudio', ANIMESTUDIO_URL, ANIMESTUDIO_SHA256)
        install = self.root / 'dependencies' / 'animestudio'
        self.install_archive('AnimeStudio', archive, install, 'AnimeStudio.GUI.exe')
        return (install / 'AnimeStudio.GUI.exe').resolve()
    def update_animestudio(self) -> tuple[Path, str]:
        emit_progress(stage='animestudio', name=tr('deps.progress.query_animestudio_latest'), percent=5)
        tag, asset_name, url = self.fetch_latest_github_asset('ssice-a/AnimeStudio', 'net10.0-windows.zip')
        archive = self.download(f'AnimeStudio {tag}', url, sha256=None)
        install_dir = self.root / 'dependencies' / 'animestudio'
        self.install_archive('AnimeStudio', archive, install_dir, 'AnimeStudio.GUI.exe')
        (install_dir / '.version.json').write_text(
            json.dumps({'tag': tag, 'asset': asset_name, 'installed_at': time.strftime('%Y-%m-%d %H:%M:%S')}, ensure_ascii=False, indent=2),
            encoding='utf-8',
        )
        emit_progress(stage='animestudio', name=tr('deps.progress.animestudio_updated', tag=tag), percent=100)
        return install_dir / 'AnimeStudio.GUI.exe', tag
