"""EFF archive/directory import helpers."""
from __future__ import annotations

from studio.i18n import tr
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from studio.core.characters import list_characters
from studio.core.mod_library.scanner import _find_preview_in_dir, set_folder_inis_live

def _find_7z() -> str | None:
    for cand in (
        shutil.which('7z'),
        shutil.which('7za'),
        r'C:\Program Files\7-Zip\7z.exe',
        r'C:\Program Files (x86)\7-Zip\7z.exe',
    ):
        if cand and Path(cand).is_file():
            return str(cand)
    return None


def _unique_dest(parent: Path, name: str) -> Path:
    dst = parent / name
    if not dst.exists():
        return dst
    for n in range(2, 200):
        cand = parent / f'{name}_{n}'
        if not cand.exists():
            return cand
    raise RuntimeError(tr('library.errors.unique_dest', name=name))


def _assert_safe_member(target_dir: Path, member: str) -> None:
    dest = (target_dir / member).resolve()
    if target_dir.resolve() != dest and target_dir.resolve() not in dest.parents:
        raise RuntimeError(tr('library.errors.unsafe_archive_path', member=member))


def _extract_7z_py(archive_path: Path, target_dir: Path) -> bool:
    """Extract .7z with bundled py7zr (no 7-Zip install required). Returns
    False when the library is unavailable or rejects the archive so callers
    can fall back to an external 7z binary."""
    try:
        import py7zr
    except ImportError:
        return False
    try:
        with py7zr.SevenZipFile(archive_path) as zf:
            names = zf.getnames()
            for name in names:
                _assert_safe_member(target_dir, name)
            zf.extractall(path=target_dir)
    except RuntimeError:
        raise
    except Exception:
        return False
    return True


def _safe_extract_archive(archive_path: Path, target_dir: Path) -> None:
    ext = archive_path.suffix.lower()
    if ext == '.zip':
        with zipfile.ZipFile(archive_path) as zf:
            for member in zf.infolist():
                _assert_safe_member(target_dir, member.filename)
                zf.extract(member, target_dir)
        return
    if ext == '.7z' and _extract_7z_py(archive_path, target_dir):
        return
    seven_z = _find_7z()
    if seven_z and ext in ('.7z', '.rar', '.tar', '.gz'):
        cp = subprocess.run(
            [seven_z, 'x', '-y', f'-o{target_dir}', str(archive_path)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
        )
        if cp.returncode != 0:
            raise RuntimeError(tr('library.errors.sevenz_failed', code=cp.returncode, output=(cp.stdout or '')[-400:]))
        return
    raise RuntimeError(tr('library.errors.unsupported_archive', ext=ext))


def _discover_eff_packages_in_tree(base: Path) -> list[Path]:
    """Find EFF package root directories (directories containing mod.ini or mod.ini.off)."""
    roots: list[Path] = []
    for p in sorted(base.rglob('*')):
        if not p.is_file() or p.name.lower() not in ('mod.ini', 'mod.ini.off'):
            continue
        pkg_dir = p.parent
        # Verify it looks like an EFF package (Format 3 or target.path / [Mod]), not an EFMI mod
        try:
            txt = p.read_text(encoding='utf-8', errors='ignore')[:4096]
        except Exception:
            continue
        if '[Mod]' not in txt and 'target.path=' not in txt and 'format=' not in txt:
            continue
        if not any(r == pkg_dir or r in pkg_dir.parents for r in roots):
            roots.append(pkg_dir)
    return roots


def import_eff_source(src_path: Path, plugin_dir: Path, overwrite: bool = False) -> list[Path]:
    """Import an EFF mod folder or archive (.zip/.7z/.rar) into `<plugin_dir>/mod_library/`."""
    src = Path(src_path).resolve()
    lib_dir = (Path(plugin_dir).resolve() / 'mod_library')
    lib_dir.mkdir(parents=True, exist_ok=True)

    imported: list[Path] = []
    if src.is_file():
        with tempfile.TemporaryDirectory(prefix='eff_import_') as td:
            staging = Path(td)
            _safe_extract_archive(src, staging)
            pkgs = _discover_eff_packages_in_tree(staging)
            if not pkgs:
                raise RuntimeError(tr('library.errors.archive_no_eff', name=src.name))
            for pkg in pkgs:
                name = src.stem if pkg == staging else pkg.name
                dst = (lib_dir / name) if overwrite else _unique_dest(lib_dir, name)
                if overwrite and dst.exists():
                    shutil.rmtree(dst)
                shutil.copytree(pkg, dst)
                # Also grab sibling preview image if archive had preview beside single inner folder
                if not _find_preview_in_dir(dst) and pkg.parent != staging:
                    sib_prev = _find_preview_in_dir(pkg.parent)
                    if sib_prev:
                        shutil.copy2(sib_prev, dst / f'preview{sib_prev.suffix.lower()}')
                elif not _find_preview_in_dir(dst):
                    sib_prev = _find_preview_in_dir(staging)
                    if sib_prev:
                        shutil.copy2(sib_prev, dst / f'preview{sib_prev.suffix.lower()}')
                set_folder_inis_live(dst, make_live=False)
                imported.append(dst)
        return imported

    if src.is_dir():
        pkgs = _discover_eff_packages_in_tree(src)
        if not pkgs:
            raise RuntimeError(tr('library.errors.directory_no_eff', name=src.name))
        for pkg in pkgs:
            name = src.name if pkg == src else pkg.name
            dst = (lib_dir / name) if overwrite else _unique_dest(lib_dir, name)
            if overwrite and dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(pkg, dst)
            if not _find_preview_in_dir(dst) and pkg != src:
                sib_prev = _find_preview_in_dir(src)
                if sib_prev:
                    shutil.copy2(sib_prev, dst / f'preview{sib_prev.suffix.lower()}')
            set_folder_inis_live(dst, make_live=False)
            imported.append(dst)
        return imported

    raise RuntimeError(tr('library.errors.path_missing', path=src))
