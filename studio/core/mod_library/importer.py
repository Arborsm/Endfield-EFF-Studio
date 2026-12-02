"""EFF archive/directory import helpers."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import zipfile

from studio.core.mod_library.scanner import find_preview_in_dir, set_folder_inis_live
from studio.i18n import tr

def find_7z() -> str | None:
    for cand in (
        shutil.which('7z'),
        shutil.which('7za'),
        r'C:\Program Files\7-Zip\7z.exe',
        r'C:\Program Files (x86)\7-Zip\7z.exe',
    ):
        if cand and Path(cand).is_file():
            return str(cand)
    return None


def unique_dest(parent: Path, name: str) -> Path:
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


def _dir_bytes(base: Path) -> int:
    total = 0
    stack = [base]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            try:
                                total += entry.stat(follow_symlinks=False).st_size
                            except OSError:
                                pass
                    except OSError:
                        pass
        except OSError:
            pass
    return total


def _poll_dir_growth(target_dir: Path, total_bytes: int, progress, stop: threading.Event) -> None:
    while not stop.wait(0.15):
        progress(_dir_bytes(target_dir), total_bytes)


def _extract_7z_py(archive_path: Path, target_dir: Path, progress=None) -> bool:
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
            total_bytes = 0
            if progress:
                try:
                    total_bytes = sum(i.uncompressed for i in zf.list() if not i.is_directory)
                except (OSError, AttributeError, TypeError, ValueError):
                    total_bytes = 0
            if progress and total_bytes:
                stop = threading.Event()
                watcher = threading.Thread(
                    target=_poll_dir_growth,
                    args=(target_dir, total_bytes, progress, stop),
                    daemon=True,
                )
                watcher.start()
                try:
                    zf.extractall(path=target_dir)
                finally:
                    stop.set()
                    watcher.join(timeout=2)
                progress(total_bytes, total_bytes)
            else:
                zf.extractall(path=target_dir)
    except RuntimeError:
        raise
    except Exception:  # noqa: BLE001 - Broad catch: fall back to external 7z binary
        return False
    return True


def safe_extract_archive(archive_path: Path, target_dir: Path, progress=None) -> None:
    """Extract an archive, optionally reporting byte-level progress as
    ``progress(done_bytes, total_bytes)`` (total 0 means unknown)."""
    ext = archive_path.suffix.lower()
    if ext == '.zip':
        with zipfile.ZipFile(archive_path) as zf:
            members = zf.infolist()
            total = sum(m.file_size for m in members)
            done = 0
            for member in members:
                _assert_safe_member(target_dir, member.filename)
                zf.extract(member, target_dir)
                done += member.file_size
                if progress:
                    progress(done, total)
        return
    if ext == '.7z' and _extract_7z_py(archive_path, target_dir, progress=progress):
        return
    seven_z = find_7z()
    if seven_z and ext in ('.7z', '.rar', '.tar', '.gz'):
        cp = subprocess.run(
            [seven_z, 'x', '-y', f'-o{target_dir}', str(archive_path)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
        )
        if cp.returncode != 0:
            raise RuntimeError(tr('library.errors.sevenz_failed', code=cp.returncode, output=(cp.stdout or '')[-400:]))
        return
    raise RuntimeError(tr('library.errors.unsupported_archive', ext=ext))


def discover_eff_packages_in_tree(base: Path) -> list[Path]:
    """Find EFF package root directories (directories containing mod.ini or mod.ini.off)."""
    roots: list[Path] = []
    for p in sorted(base.rglob('*')):
        if not p.is_file() or p.name.lower() not in ('mod.ini', 'mod.ini.off'):
            continue
        pkg_dir = p.parent
        # Verify it looks like an EFF package (Format 3 or target.path / [Mod]), not an EFMI mod
        try:
            txt = p.read_text(encoding='utf-8', errors='ignore')[:4096]
        except OSError:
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
            safe_extract_archive(src, staging)
            pkgs = discover_eff_packages_in_tree(staging)
            if not pkgs:
                raise RuntimeError(tr('library.errors.archive_no_eff', name=src.name))
            for pkg in pkgs:
                name = src.stem if pkg == staging else pkg.name
                dst = (lib_dir / name) if overwrite else unique_dest(lib_dir, name)
                if overwrite and dst.exists():
                    shutil.rmtree(dst)
                shutil.copytree(pkg, dst)
                # Also grab sibling preview image if archive had preview beside single inner folder
                if not find_preview_in_dir(dst) and pkg.parent != staging:
                    sib_prev = find_preview_in_dir(pkg.parent)
                    if sib_prev:
                        shutil.copy2(sib_prev, dst / f'preview{sib_prev.suffix.lower()}')
                elif not find_preview_in_dir(dst):
                    sib_prev = find_preview_in_dir(staging)
                    if sib_prev:
                        shutil.copy2(sib_prev, dst / f'preview{sib_prev.suffix.lower()}')
                set_folder_inis_live(dst, make_live=False)
                imported.append(dst)
        return imported

    if src.is_dir():
        pkgs = discover_eff_packages_in_tree(src)
        if not pkgs:
            raise RuntimeError(tr('library.errors.directory_no_eff', name=src.name))
        for pkg in pkgs:
            name = src.name if pkg == src else pkg.name
            dst = (lib_dir / name) if overwrite else unique_dest(lib_dir, name)
            if overwrite and dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(pkg, dst)
            if not find_preview_in_dir(dst) and pkg != src:
                sib_prev = find_preview_in_dir(src)
                if sib_prev:
                    shutil.copy2(sib_prev, dst / f'preview{sib_prev.suffix.lower()}')
            set_folder_inis_live(dst, make_live=False)
            imported.append(dst)
        return imported

    raise RuntimeError(tr('library.errors.path_missing', path=src))

_find_7z = find_7z
_unique_dest = unique_dest
_safe_extract_archive = safe_extract_archive
_discover_eff_packages_in_tree = discover_eff_packages_in_tree
