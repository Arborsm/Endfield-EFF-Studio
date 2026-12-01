"""Blender portable installation and resolution."""
from pathlib import Path
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time, urllib.request, zipfile

from studio import platform_compat as pc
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
        native_builds = []
        if explicit:
            explicit = self.blender_exe(explicit)
            if self.usable_blender(explicit):
                if not self.export_capable_blender(explicit):
                    raise RuntimeError(pc.export_backend_error(explicit))
                self.log(f'Blender: {explicit}')
                return explicit.resolve()
            if self.valid_blender(explicit) and not self.export_capable_blender(explicit):
                raise RuntimeError(pc.export_backend_error(explicit))
            raise RuntimeError(f'--blender is not a valid Blender 5.2 executable: {explicit}')
        candidates.extend(pc.blender_candidates(self.deps_dir, self.root))
        for candidate in candidates:
            if self.usable_blender(candidate):
                if not self.export_capable_blender(candidate):
                    # A native build validates fine but cannot load the EFF author DLLs.
                    native_builds.append(candidate)
                    continue
                self.log(f'Blender: {candidate}')
                return Path(candidate).resolve()
            if candidate and self.valid_blender(candidate) and not self.export_capable_blender(candidate):
                native_builds.append(candidate)
        if native_builds:
            raise RuntimeError(pc.export_backend_error(native_builds[0]))

        typed = self.ask_path(tr('deps.prompt.blender_path'))
        if typed:
            typed = self.blender_exe(typed)
            if self.usable_blender(typed):
                if not self.export_capable_blender(typed):
                    raise RuntimeError(pc.export_backend_error(typed))
                return typed.resolve()
            self.log(tr('deps.errors.invalid_blender_path', path=typed))
        if not pc.NATIVE_WINDOWS and pc.find_wine() is None:
            raise pc.WineUnavailableError(
                'the conversion pipeline runs Blender through Wine on this host, but Wine was not found.\n'
                f'Install Wine (for example "sudo apt install wine64") or point {pc.WINE_ENV} at a Wine binary.'
            )
        archive = self.download('Blender 5.2.5 portable', BLENDER_URL, BLENDER_SHA256)
        install = self.deps_dir / 'blender'
        self.install_archive('Blender', archive, install, 'blender.exe')
        installed = (install / 'blender.exe').resolve()
        _ver, missing, python_error = self.validate_blender(installed)
        if missing or python_error:
            detail = ', '.join(missing) if missing else str(python_error)
            raise RuntimeError(tr('deps.errors.incomplete_blender_install', path=installed, detail=detail))
        return installed
