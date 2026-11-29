"""Blender portable installation and resolution."""
from pathlib import Path
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time, urllib.request, zipfile

from studio.paths import app_root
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


class BlenderMixin:
    def resolve_blender(self, explicit=None):
        candidates = []
        if explicit:
            explicit = Path(explicit).expanduser()
            if explicit.is_dir():
                explicit = explicit / 'blender.exe'
            if self.usable_blender(explicit):
                self.log(f'Blender: {explicit}')
                return explicit.resolve()
            raise RuntimeError(f'--blender is not a valid Blender 5.2 blender.exe: {explicit}')
        env = os.environ.get('EFMI_BLENDER')
        candidates.extend([
            Path(env).expanduser() if env else None,
            self.deps_dir / 'blender' / 'blender.exe',
            self.root / 'blender' / 'blender.exe',
            Path('C:/Program Files/Blender Foundation/Blender 5.2/blender.exe'),
        ])
        for candidate in candidates:
            if self.usable_blender(candidate):
                self.log(f'Blender: {candidate}')
                return Path(candidate).resolve()

        typed = self.ask_path(tr('deps.prompt.blender_path'))
        if typed:
            if typed.is_dir():
                typed = typed / 'blender.exe'
            if self.usable_blender(typed):
                return typed.resolve()
            self.log(tr('deps.errors.invalid_blender_path', path=typed))
        archive = self.download('Blender 5.2.5 portable', BLENDER_URL, BLENDER_SHA256)
        install = self.deps_dir / 'blender'
        self.install_archive('Blender', archive, install, 'blender.exe')
        installed = (install / 'blender.exe').resolve()
        missing = self.blender_missing_support_files(installed)
        python_error = None if missing else self.blender_python_error(installed)
        if missing or python_error:
            detail = ', '.join(missing) if missing else str(python_error)
            raise RuntimeError(tr('deps.errors.incomplete_blender_install', path=installed, detail=detail))
        return installed
