"""Dependency resolution facade.

The implementation is split by responsibility into downloads/detection/installer
mixin modules. This module preserves the historical public API, including the
``DependencyResolver`` class, version constants, progress helpers, and CLI entry.
"""
from pathlib import Path

from studio.deps.constants import (  # noqa: F401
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
from studio.deps.progress import _ensure_utf8_stdio, emit_progress  # noqa: F401
from studio.deps.index import INDEX_PROGRESS_RE, run_index_update_streamed  # noqa: F401
from studio.deps.downloads import DownloadMixin
from studio.deps.detection import DetectionMixin
from studio.deps.blender import BlenderMixin
from studio.deps.addon import AddonMixin
from studio.deps.animestudio import AnimeStudioMixin
from studio.deps.index import IndexMixin
from studio.deps.runtime import RuntimeMixin
from studio.deps.switcher import SwitcherMixin
from studio.deps.bem_tools import BemToolsMixin
from studio.deps.eco_installers import EcoInstallersMixin


class DependencyResolver(
    DownloadMixin,
    DetectionMixin,
    BlenderMixin,
    AddonMixin,
    AnimeStudioMixin,
    IndexMixin,
    RuntimeMixin,
    SwitcherMixin,
    BemToolsMixin,
    EcoInstallersMixin,
):
    def __init__(self, root, interactive=True, assume_yes=False, allow_download=True):
        self.root = Path(root).resolve()
        self.interactive = interactive
        self.assume_yes = assume_yes
        self.allow_download = allow_download
        from studio.paths import resolve_deps_dir
        self.deps_dir = resolve_deps_dir(self.root)
        self.downloads = self.deps_dir / '_downloads'
    def log(self, message):
        print('[deps]', message, flush=True)
    def confirm(self, message, default=False):
        if self.assume_yes:
            self.log(message + ' (--yes)')
            return True
        if not self.interactive:
            return False
        suffix = '[Y/n]' if default else '[y/N]'
        try:
            answer = input(f'{message} {suffix} ').strip().lower()
        except EOFError:
            return False
        if not answer:
            return default
        return answer in ('y', 'yes', '是')
    def ask_path(self, message):
        if not self.interactive:
            return None
        try:
            answer = input(message + ' ').strip().strip('"')
        except EOFError:
            return None
        return Path(answer).expanduser() if answer else None


def _cli_main(argv=None):
    from studio.deps.cli import _cli_main as impl
    return impl(argv)


if __name__ == '__main__':
    raise SystemExit(_cli_main())
