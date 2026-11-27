"""Dependency resolution and optional download helpers for the converter CLI.

The resolver is deliberately conservative: it checks explicit paths, environment
variables, converter-local dependencies, and a small number of known install
locations.  Downloads always require confirmation unless --yes is supplied.
"""
from pathlib import Path
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time, urllib.request, zipfile

BLENDER_VERSION = '5.2.5'
BLENDER_URL = f'https://download.blender.org/release/Blender5.2/blender-{BLENDER_VERSION}-windows-x64.zip'
BLENDER_SHA256 = '1fad54a676c3bb08fdcb5a2ae1eaaf02f8c492af02bd5ca292bcdbb28b6bb29a'
ANIMESTUDIO_VERSION = '1.9.7'
ANIMESTUDIO_URL = f'https://github.com/ssice-a/AnimeStudio/releases/download/v{ANIMESTUDIO_VERSION}/AnimeStudio_v{ANIMESTUDIO_VERSION}_net10.0-windows.zip'
ANIMESTUDIO_SHA256 = '3a217a3edc44bf73ba613225fff50c346e2f07fbac2da748516c768387042aa1'
EFF_ADDON_VERSION = '0.50.38'
EFF_ADDON_URL = f'https://github.com/ssice-a/EFF-blender/releases/download/v{EFF_ADDON_VERSION}/EFF_Blender_v{EFF_ADDON_VERSION}.zip'
EFF_ADDON_SHA256 = '7cc3f62b4860911d7c58279db5c03386d6da36816abe11c0ac9ebcd7b5373f39'


def _ensure_utf8_stdio():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            try:
                stream.reconfigure(encoding='utf-8', errors='replace')
            except Exception:
                pass


def emit_progress(**payload):
    # ensure_ascii=True keeps the JSON payload pure ASCII on the wire so Windows
    # pipe codepages can never corrupt Chinese text; json.loads restores Unicode.
    print('[PROGRESS] ' + json.dumps(payload, ensure_ascii=True), flush=True)


INDEX_PROGRESS_RE = re.compile(
    r'INDEX-PROGRESS\s+(\d+)/(\d+)\s+parsed=(\d+)\s+reused=(\d+)\s+removed=(\d+)'
)


def run_index_update_streamed(animestudio, game, ws, cwd, log_file=None):
    """Run AnimeStudio --update-eff-index and stream real-time INDEX-PROGRESS events."""
    cmd = [str(animestudio), '--update-eff-index', str(game), str(ws)]
    started = time.perf_counter()
    last_emit = 0.0
    emit_progress(stage='index', name='正在扫描游戏资产清单', percent=0, done=0, total=0, parsed=0, reused=0, removed=0)
    log_fh = None
    if log_file is not None:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        log_fh = Path(log_file).open('w', encoding='utf-8', errors='replace')
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='replace',
            bufsize=1,
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            if log_fh is not None:
                log_fh.write(line)
            m = INDEX_PROGRESS_RE.search(line)
            if m:
                done = int(m.group(1))
                total = int(m.group(2))
                parsed = int(m.group(3))
                reused = int(m.group(4))
                removed = int(m.group(5))
                now = time.perf_counter()
                if now - last_emit >= 0.25 or (total > 0 and done >= total):
                    elapsed = max(0.1, now - started)
                    rate = done / elapsed
                    eta_sec = int((total - done) / rate) if rate > 1.0 and total > done else 0
                    pct = int(done * 100 / total) if total > 0 else 0
                    emit_progress(
                        stage='index',
                        name='本地增量更新索引',
                        percent=pct,
                        done=done,
                        total=total,
                        parsed=parsed,
                        reused=reused,
                        removed=removed,
                        rate=round(rate, 1),
                        eta_sec=eta_sec,
                    )
                    last_emit = now
            else:
                print(line, end='', flush=True)
        return proc.wait()
    finally:
        if log_fh is not None:
            log_fh.close()


class DependencyResolver:
    def __init__(self, root, interactive=True, assume_yes=False, allow_download=True):
        self.root = Path(root).resolve()
        self.interactive = interactive
        self.assume_yes = assume_yes
        self.allow_download = allow_download
        self.downloads = self.root / 'dependencies' / '_downloads'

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

    def download(self, name, url, sha256=None):
        if not self.allow_download:
            raise RuntimeError(f'{name} missing and downloads are disabled (--no-download)')
        if not self.confirm(f'未找到 {name}。是否下载？\n  {url}', default=False):
            raise RuntimeError(f'{name} missing; download declined')
        self.downloads.mkdir(parents=True, exist_ok=True)
        archive = self.downloads / Path(url).name
        if archive.is_file() and sha256:
            digest = hashlib.sha256()
            with archive.open('rb') as existing:
                for block in iter(lambda: existing.read(1024 * 1024), b''):
                    digest.update(block)
            if digest.hexdigest().lower() == sha256.lower():
                self.log(f'reusing verified download {archive}')
                return archive
        self.log(f'downloading {name}: {url}')
        digest = hashlib.sha256()
        started = time.perf_counter()
        last_emit = 0.0
        req = urllib.request.Request(url, headers={'User-Agent': 'efmi-to-eff-converter/2.0'})
        with urllib.request.urlopen(req) as response, archive.open('wb') as out:
            total = int(response.headers.get('content-length') or 0)
            done = 0
            next_report = 25 * 1024 * 1024
            emit_progress(stage='download', name=name, done_mb=0.0, total_mb=round(total / 1048576, 1), percent=0, speed_mbps=0.0)
            while True:
                chunk = response.read(512 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                now = time.perf_counter()
                if now - last_emit >= 0.25 or (total and done >= total):
                    elapsed = max(0.05, now - started)
                    speed = (done / 1048576) / elapsed
                    pct = int(done * 100 / total) if total else -1
                    emit_progress(
                        stage='download',
                        name=name,
                        done_mb=round(done / 1048576, 1),
                        total_mb=round(total / 1048576, 1),
                        percent=pct,
                        speed_mbps=round(speed, 2),
                    )
                    last_emit = now
                if done >= next_report:
                    if total:
                        self.log(f'{name} download {done / 1048576:.1f}/{total / 1048576:.1f} MB')
                    else:
                        self.log(f'{name} download {done / 1048576:.1f} MB')
                    next_report += 25 * 1024 * 1024
        actual = digest.hexdigest()
        if sha256 and actual.lower() != sha256.lower():
            archive.unlink(missing_ok=True)
            raise RuntimeError(f'{name} download sha256 mismatch: expected {sha256}, got {actual}')
        emit_progress(stage='download_done', name=name, percent=100, sha256=actual)
        self.log(f'downloaded {archive} sha256={actual}')
        return archive

    @staticmethod
    def safe_extract(zip_path, target, name='archive'):
        target = Path(target).resolve()
        with zipfile.ZipFile(zip_path) as zf:
            members = zf.infolist()
            total = max(1, len(members))
            emit_progress(stage='extract', name=name, percent=0, files=total)
            last_emit = 0.0
            for idx, member in enumerate(members, 1):
                dest = (target / member.filename).resolve()
                if target != dest and target not in dest.parents:
                    raise RuntimeError(f'unsafe zip member: {member.filename}')
                zf.extract(member, target)
                now = time.perf_counter()
                if now - last_emit >= 0.2 or idx == total:
                    emit_progress(stage='extract', name=name, percent=int(idx * 100 / total), done_files=idx, total_files=total)
                    last_emit = now

    def install_archive(self, name, archive, install_dir, marker_file):
        install_dir = Path(install_dir).resolve()
        staging = install_dir.parent / (install_dir.name + '.extracting')
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True, exist_ok=True)
        try:
            self.safe_extract(archive, staging, name=name)
            if name == 'EFF_Blender':
                markers = [p for p in staging.rglob('__init__.py') if p.parent.name == 'EFF_Blender']
                if not markers:
                    raise RuntimeError(f'{name} archive does not contain EFF_Blender/__init__.py')
                source = markers[0].parent
                if install_dir.exists():
                    shutil.rmtree(install_dir)
                install_dir.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(source, install_dir)
            else:
                markers = list(staging.rglob(marker_file))
                if not markers:
                    raise RuntimeError(f'{name} archive does not contain {marker_file}')
                source = markers[0].parent
                if install_dir.exists():
                    shutil.rmtree(install_dir)
                install_dir.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(source, install_dir)
            self.log(f'installed {name} -> {install_dir}')
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        return install_dir

    @staticmethod
    def valid_blender(path):
        return path and Path(path).is_file() and Path(path).name.lower() == 'blender.exe'

    @staticmethod
    def blender_version(path):
        try:
            cp = subprocess.run([str(path), '--version'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding='utf-8', errors='replace', timeout=15)
        except Exception:
            return None
        match = re.search(r'Blender\s+(\d+)\.(\d+)\.(\d+)', cp.stdout or '')
        return tuple(int(x) for x in match.groups()) if match else None

    def usable_blender(self, path):
        if not self.valid_blender(path):
            return False
        version = self.blender_version(path)
        if version is None:
            self.log(f'ignoring Blender with unreadable version: {path}')
            return False
        if version[:2] != (5, 2):
            self.log(f'ignoring Blender {version}; need 5.2.x: {path}')
            return False
        return True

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
            self.root / 'dependencies' / 'blender' / 'blender.exe',
            self.root / 'blender' / 'blender.exe',
            Path('C:/Program Files/Blender Foundation/Blender 5.2/blender.exe'),
        ])
        for candidate in candidates:
            if self.usable_blender(candidate):
                self.log(f'Blender: {candidate}')
                return Path(candidate).resolve()

        typed = self.ask_path('未找到 Blender 5.2。请输入便携版 blender.exe 路径；直接回车则询问是否自动下载:')
        if typed:
            if typed.is_dir():
                typed = typed / 'blender.exe'
            if self.usable_blender(typed):
                return typed.resolve()
            self.log(f'路径无效或不是 Blender 5.2: {typed}')
        archive = self.download('Blender 5.2.5 portable', BLENDER_URL, BLENDER_SHA256)
        install = self.root / 'dependencies' / 'blender'
        self.install_archive('Blender', archive, install, 'blender.exe')
        return (install / 'blender.exe').resolve()

    @staticmethod
    def addon_parent(path):
        if not path:
            return None
        p = Path(path).expanduser()
        if p.name.lower() == 'eff_blender':
            p = p.parent
        return p

    @classmethod
    def valid_addon_parent(cls, path):
        p = cls.addon_parent(path)
        return bool(p and (p / 'EFF_Blender' / '__init__.py').is_file())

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
        typed = self.ask_path('未找到 EFF_Blender addon。请输入 EFF_Blender 目录或其 addons 父目录；直接回车则询问是否自动下载:')
        if typed and self.valid_addon_parent(typed):
            return self.addon_parent(typed).resolve()
        archive = self.download('EFF_Blender addon', EFF_ADDON_URL, EFF_ADDON_SHA256)
        addon_dir = self.root / 'dependencies' / 'addon-scripts' / 'addons' / 'EFF_Blender'
        self.install_archive('EFF_Blender', archive, addon_dir, '__init__.py')
        return addon_dir.parent.resolve()

    @staticmethod
    def valid_animestudio(path):
        if not path:
            return False
        p = Path(path).expanduser()
        if p.is_dir():
            p = p / 'AnimeStudio.GUI.exe'
        return p.is_file() and p.name.lower() == 'animestudio.gui.exe'

    @staticmethod
    def animestudio_exe(path):
        p = Path(path).expanduser()
        if p.is_dir():
            p = p / 'AnimeStudio.GUI.exe'
        return p.resolve()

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
            self.root / 'reference' / 'AnimeStudio_v1.9.7_net10.0-windows' / 'AnimeStudio.GUI.exe',
        ]
        for candidate in candidates:
            if self.valid_animestudio(candidate):
                exe = self.animestudio_exe(candidate)
                self.log(f'AnimeStudio: {exe}')
                return exe
        typed = self.ask_path('未找到 AnimeStudio。请输入 AnimeStudio.GUI.exe 或所在目录；直接回车则询问是否自动下载:')
        if typed and self.valid_animestudio(typed):
            return self.animestudio_exe(typed)
        archive = self.download('AnimeStudio', ANIMESTUDIO_URL, ANIMESTUDIO_SHA256)
        install = self.root / 'dependencies' / 'animestudio'
        self.install_archive('AnimeStudio', archive, install, 'AnimeStudio.GUI.exe')
        return (install / 'AnimeStudio.GUI.exe').resolve()

    @staticmethod
    def fetch_json(url):
        request = urllib.request.Request(url, headers={'User-Agent': 'efmi-to-eff-converter/1.0'})
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode('utf-8'))

    def find_eff_index_catalog(self):
        api = os.environ.get('EFMI_EFF_RELEASES_API') or 'https://api.github.com/repos/ssice-a/EFF/releases?per_page=10'
        try:
            releases = self.fetch_json(api)
        except Exception as exc:
            self.log(f'cannot check EFF index releases: {exc}')
            return None
        for release in releases:
            for asset in release.get('assets') or []:
                if asset.get('name') == 'eff-index-catalog.json' and asset.get('browser_download_url'):
                    return asset['browser_download_url']
        return None

    def download_prebuilt_eff_index(self, skip_versions=()):
        """Download the newest published Endfield index candidate.

        The caller still has to try importing it.  A mismatch is not an error here:
        game content changes frequently, and AnimeStudio validates the payload.
        """
        catalog_url = os.environ.get('EFF_INDEX_CATALOG') or self.find_eff_index_catalog()
        if not catalog_url:
            self.log('no published eff-index-catalog.json found in recent EFF releases')
            return None
        try:
            catalog = self.fetch_json(catalog_url)
        except Exception as exc:
            self.log(f'cannot read EFF index catalog: {exc}')
            return None
        indexes = catalog.get('Indexes') or catalog.get('indexes') or []
        if not indexes:
            self.log('EFF index catalog is empty')
            return None
        skipped = {str(value) for value in skip_versions}
        item = indexes[0]
        release = item.get('Release') or item.get('release') or {}
        url = item.get('Url') or item.get('url')
        sha = (release.get('Sha256') or release.get('sha256') or '').lower() or None
        version = release.get('Version') or release.get('version') or 'unknown'
        size_mb = (release.get('Bytes') or 0) / 1048576
        if str(version) in skipped:
            self.log(f'skipping previously rejected Endfield prebuilt index {version}')
            return None
        if not url:
            self.log('EFF index catalog entry has no download URL')
            return None
        archive = self.download(f'Endfield prebuilt index {version} ({size_mb:.0f} MB)', url, sha)
        return archive, version

    def eff_resource_root(self):
        configured = os.environ.get('EFF_RESOURCE_ROOT')
        if configured:
            return Path(configured).expanduser().resolve()
        local = os.environ.get('LOCALAPPDATA')
        if local:
            settings = Path(local) / 'EFF' / 'Resources' / 'settings.json'
            try:
                data = json.loads(settings.read_text(encoding='utf-8-sig'))
                value = data.get('resourceRoot')
                if isinstance(value, str) and value:
                    return Path(value).expanduser().resolve()
            except Exception:
                pass
        return (self.root / 'dependencies' / 'eff-resources').resolve()

    def find_eff_native_tools(self):
        override = os.environ.get('EFF_NATIVE_TOOLS_DIR')
        candidates = []
        if override:
            candidates.append(Path(override).expanduser())
        root = self.eff_resource_root()
        try:
            receipt = json.loads((root / 'tools' / 'current.json').read_text(encoding='utf-8-sig'))
            digest = receipt.get('sha256')
            if digest:
                candidates.append(root / 'tools' / digest)
        except Exception:
            pass
        required = ('eff_author_assets.dll', 'eff_author_core.dll', 'texconv.exe')
        for candidate in candidates:
            if candidate and all((candidate / 'nativepack' / name).is_file() for name in required):
                return candidate.resolve()
        return None

    @staticmethod
    def valid_game_dir(path):
        try:
            return bool(path and (Path(path) / 'Endfield.exe').is_file() and (Path(path) / 'Endfield_Data').is_dir())
        except OSError:
            return False

    @classmethod
    def detect_endfield_game_dirs(cls) -> list[tuple[str, Path]]:
        """Auto-detect Arknights: Endfield (both CN Hypergryph & Global GRYPHLINK/Epic) via
        Unity Player.log, Windows Registry, Epic manifests, and standard launcher paths.
        Returns deduplicated list of (source_label, resolved_game_dir).
        """
        found: list[tuple[str, Path]] = []
        seen: set[str] = set()

        def _add(label: str, cand: Path | str | None) -> None:
            if not cand:
                return
            try:
                p = Path(str(cand).strip().strip('"')).expanduser()
                if cls.valid_game_dir(p):
                    rp = p.resolve()
                    key = str(rp).lower()
                    if key not in seen:
                        seen.add(key)
                        found.append((label, rp))
            except OSError:
                pass

        def _expand_launcher_root(label: str, root_path: Path | str | None) -> None:
            if not root_path:
                return
            try:
                base = Path(str(root_path).strip().strip('"')).expanduser()
            except OSError:
                return
            if base.is_file():
                base = base.parent
            _add(label, base)
            games_dir = base / 'games'
            if games_dir.is_dir():
                for sub_name in ('Arknights Endfield', 'EndField Game', 'Endfield Game'):
                    _add(label, games_dir / sub_name)
                try:
                    for child in games_dir.iterdir():
                        if child.is_dir():
                            _add(label, child)
                except OSError:
                    pass

        # 1. Unity Player.log / Player-prev.log (most accurate: works for ANY custom drive/folder,
        #    sorted by modification time so the most recently played server comes first)
        userprofile = os.environ.get('USERPROFILE')
        if userprofile:
            locallow = Path(userprofile) / 'AppData' / 'LocalLow'
            log_entries: list[tuple[float, str, Path]] = []
            for vendor, region in (('Gryphline', '国际服'), ('Hypergryph', '国服')):
                for fname in ('Player.log', 'Player-prev.log'):
                    lf = locallow / vendor / 'Endfield' / fname
                    if lf.is_file():
                        try:
                            log_entries.append((lf.stat().st_mtime, f'{region} Player.log', lf))
                        except OSError:
                            pass
            log_entries.sort(key=lambda x: x[0], reverse=True)
            data_re = re.compile(r'([A-Za-z]:[/\\][^:\"\'\r\n<>|]+?)[/\\]Endfield_Data', re.IGNORECASE)
            for _mtime, label, lf in log_entries:
                try:
                    head = lf.read_text(encoding='utf-8', errors='ignore')[:16384]
                    for m in data_re.finditer(head):
                        _add(label, m.group(1))
                except OSError:
                    pass

        # 2. Windows Registry (both Global GRYPHLINK & CN Hypergryph Launcher + Uninstall entries)
        if os.name == 'nt':
            try:
                import winreg

                def _read_reg_str(hkey, val_name: str) -> str:
                    try:
                        val, _ = winreg.QueryValueEx(hkey, val_name)
                        return str(val).strip() if val else ''
                    except OSError:
                        return ''

                # 2a. HKCU\Software\{GRYPHLINK,Hypergryph}\Launcher\<hash>\install_path
                for vendor, label in (('GRYPHLINK', '注册表 国际服 GRYPHLINK'), ('Hypergryph', '注册表 国服 鹰角启动器')):
                    try:
                        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf'Software\{vendor}\Launcher') as lkey:
                            idx = 0
                            while True:
                                try:
                                    sub_name = winreg.EnumKey(lkey, idx)
                                    idx += 1
                                except OSError:
                                    break
                                try:
                                    with winreg.OpenKey(lkey, sub_name) as skey:
                                        for vn in ('install_path', 'InstallPath', 'game_install_path'):
                                            v = _read_reg_str(skey, vn)
                                            if v:
                                                _expand_launcher_root(label, v)
                                except OSError:
                                    pass
                    except OSError:
                        pass

                # 2b. HKCU\Software\{Hypergryph,Gryphline}\Endfield direct keys
                for vendor, label in (('Hypergryph', '注册表 国服 Endfield'), ('Gryphline', '注册表 国际服 Endfield')):
                    try:
                        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf'Software\{vendor}\Endfield') as ekey:
                            for vn in ('install_path', 'game_install_path', 'InstallPath', 'GamePath'):
                                v = _read_reg_str(ekey, vn)
                                if v:
                                    _expand_launcher_root(label, v)
                    except OSError:
                        pass

                # 2c. Standard Windows Uninstall registry entries (HKLM/HKCU, 64-bit & WOW6432Node)
                uninst_roots = [
                    (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'),
                    (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'),
                    (winreg.HKEY_CURRENT_USER, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'),
                ]
                name_re = re.compile(r'gryphlink|hypergryph|endfield|终末地|鹰角', re.IGNORECASE)
                for hive, sub in uninst_roots:
                    try:
                        with winreg.OpenKey(hive, sub) as ukey:
                            idx = 0
                            while True:
                                try:
                                    child_name = winreg.EnumKey(ukey, idx)
                                    idx += 1
                                except OSError:
                                    break
                                try:
                                    with winreg.OpenKey(ukey, child_name) as ckey:
                                        disp = _read_reg_str(ckey, 'DisplayName')
                                        loc = _read_reg_str(ckey, 'InstallLocation')
                                        if not (name_re.search(disp) or name_re.search(loc)):
                                            continue
                                        lbl = f'注册表卸载项 ({disp or child_name})'
                                        if loc:
                                            _expand_launcher_root(lbl, loc)
                                        icon = _read_reg_str(ckey, 'DisplayIcon').split(',')[0].strip()
                                        if icon:
                                            _expand_launcher_root(lbl, icon)
                                except OSError:
                                    pass
                    except OSError:
                        pass
            except Exception:
                pass

        # 3. Epic Games Store manifests
        prog_data = os.environ.get('PROGRAMDATA')
        if prog_data:
            manifests = Path(prog_data) / 'Epic' / 'EpicGamesLauncher' / 'Data' / 'Manifests'
            if manifests.is_dir():
                for item in manifests.glob('*.item'):
                    try:
                        mdata = json.loads(item.read_text(encoding='utf-8-sig', errors='ignore'))
                        iloc = mdata.get('InstallLocation')
                        if iloc:
                            _add('Epic Games', iloc)
                    except Exception:
                        pass

        # 4. Standard default installation folders across drives
        rel_templates = (
            'Program Files/GRYPHLINK/games/Arknights Endfield',
            'Program Files/GRYPHLINK/games/EndField Game',
            'Program Files/Hypergryph Launcher/games/EndField Game',
            'Program Files/Hypergryph Launcher/games/Endfield Game',
            'GRYPHLINK/games/Arknights Endfield',
            'GRYPHLINK/games/EndField Game',
            'Hypergryph Launcher/games/EndField Game',
            'Hypergryph Launcher/games/Endfield Game',
            'Games/GRYPHLINK/games/Arknights Endfield',
            'Games/GRYPHLINK/games/EndField Game',
            'Games/Hypergryph Launcher/games/EndField Game',
            'Games/Hypergryph Launcher/games/Endfield Game',
        )
        for drive in 'CDEFGHIJKLMNOPQRSTUVWXYZ':
            if not Path(f'{drive}:/').exists():
                continue
            for rel in rel_templates:
                _add('常见默认路径', Path(f'{drive}:/{rel}'))

        return found

    def resolve_game_dir(self, explicit=None, configured=None):
        candidates = []
        if explicit:
            candidates.append(('command line', Path(explicit).expanduser()))
        env = os.environ.get('EFMI_GAME')
        if env:
            candidates.append(('EFMI_GAME', Path(env).expanduser()))
        if configured:
            candidates.append(('character config', Path(configured).expanduser()))
        for source, candidate in candidates:
            if self.valid_game_dir(candidate):
                self.log(f'game directory ({source}): {candidate}')
                return Path(candidate).resolve()
        if explicit:
            raise RuntimeError(f'--game is not a valid Arknights Endfield directory: {explicit}')
        for source, candidate in self.detect_endfield_game_dirs():
            self.log(f'game directory ({source}): {candidate}')
            return candidate
        typed = self.ask_path('未找到游戏目录。请输入包含 Endfield.exe 的游戏目录:')
        if typed and self.valid_game_dir(typed):
            return typed.resolve()
        raise RuntimeError('game directory not found; pass --game or set EFMI_GAME')

    def probe_all(self, explicit_game=None, explicit_blender=None, explicit_addon=None, explicit_animestudio=None):
        """Fast non-downloading probe of every external dependency & asset index."""
        out = {}

        # Blender 5.2
        b_found = None
        b_ver = None
        env_b = os.environ.get('EFMI_BLENDER')
        for cand in (
            Path(explicit_blender).expanduser() if explicit_blender else None,
            Path(env_b).expanduser() if env_b else None,
            self.root / 'dependencies' / 'blender' / 'blender.exe',
            self.root / 'blender' / 'blender.exe',
            Path('C:/Program Files/Blender Foundation/Blender 5.2/blender.exe'),
        ):
            if cand and cand.is_dir():
                cand = cand / 'blender.exe'
            if self.valid_blender(cand):
                ver = self.blender_version(cand)
                if ver and ver[:2] == (5, 2):
                    b_found = str(cand.resolve())
                    b_ver = '.'.join(map(str, ver))
                    break
        out['blender'] = {
            'name': f'Blender {BLENDER_VERSION} Portable',
            'ok': bool(b_found),
            'version': b_ver or '',
            'path': b_found or '',
            'hint': f'v{b_ver}' if b_ver else f'未安装（可一键下载 {BLENDER_VERSION} 便携版，约 310 MB）',
            'installable': True,
        }

        # EFF_Blender addon
        a_found = None
        a_ver = ''
        env_a = os.environ.get('EFMI_EFF_ADDON')
        for cand in (
            self.addon_parent(explicit_addon) if explicit_addon else None,
            self.addon_parent(env_a) if env_a else None,
            self.root / 'dependencies' / 'addon-scripts' / 'addons',
            self.root / 'addon-scripts' / 'addons',
            Path(os.environ.get('APPDATA', '')) / 'Blender Foundation/Blender/5.2/scripts/addons',
        ):
            if self.valid_addon_parent(cand):
                ad = (cand / 'EFF_Blender').resolve()
                a_found = str(ad)
                vf = ad / '.version.json'
                if vf.is_file():
                    try:
                        a_ver = str(json.loads(vf.read_text(encoding='utf-8-sig')).get('tag') or '').lstrip('v')
                    except Exception:
                        pass
                if not a_ver:
                    init_py = ad / '__init__.py'
                    if init_py.is_file():
                        try:
                            m = re.search(r'"version"\s*:\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)', init_py.read_text(encoding='utf-8', errors='ignore')[:2048])
                            if m:
                                a_ver = f'{m.group(1)}.{m.group(2)}.{m.group(3)}'
                        except Exception:
                            pass
                if not a_ver:
                    a_ver = EFF_ADDON_VERSION
                break
        out['eff_addon'] = {
            'name': f'EFF_Blender 插件 v{a_ver or EFF_ADDON_VERSION}',
            'ok': bool(a_found),
            'version': a_ver if a_found else '',
            'path': a_found or '',
            'hint': f'已就绪 (v{a_ver})' if a_found else f'未安装（可一键下载最新版）',
            'installable': True,
        }

        # EFF Shared Native Tools
        native = self.find_eff_native_tools()
        out['shared_tools'] = {
            'name': 'EFF Shared Native Tools',
            'ok': bool(native),
            'version': '',
            'path': str(native) if native else '',
            'hint': '已就绪（eff_author_core / texconv）' if native else '未准备（依赖 Blender + EFF_Blender，可一键准备）',
            'installable': True,
        }

        # AnimeStudio
        as_found = None
        as_ver = ''
        env_as = os.environ.get('EFMI_ANIMESTUDIO')
        for cand in (
            self.animestudio_exe(explicit_animestudio) if explicit_animestudio else None,
            self.animestudio_exe(env_as) if env_as else None,
            self.root / 'dependencies' / 'animestudio' / 'AnimeStudio.GUI.exe',
            self.root / 'reference' / 'AnimeStudio_v1.9.7_net10.0-windows' / 'AnimeStudio.GUI.exe',
        ):
            if self.valid_animestudio(cand):
                exe_p = self.animestudio_exe(cand)
                as_found = str(exe_p)
                vf = exe_p.parent / '.version.json'
                if vf.is_file():
                    try:
                        as_ver = str(json.loads(vf.read_text(encoding='utf-8-sig')).get('tag') or '').lstrip('v')
                    except Exception:
                        pass
                if not as_ver:
                    m = re.search(r'v(\d+\.\d+\.\d+)', exe_p.parent.name, re.IGNORECASE)
                    as_ver = m.group(1) if m else ANIMESTUDIO_VERSION
                break
        out['animestudio'] = {
            'name': f'AnimeStudio v{as_ver or ANIMESTUDIO_VERSION}',
            'ok': bool(as_found),
            'version': as_ver if as_found else '',
            'path': as_found or '',
            'hint': f'已就绪 (v{as_ver} · 用于生成缺失的官方 .eff 源包)' if as_found else '未安装（生成新角色官方源时需要，可一键下载最新版）',
            'installable': True,
        }

        # Endfield asset index
        ws = (self.root / 'dependencies' / 'animestudio-workspace').resolve()
        idx_file = ws / 'index' / 'endfield_assets.eidx'
        manifest_file = ws / 'index' / 'endfield-index-manifest.json'
        idx_ok = idx_file.is_file()
        idx_mb = round(idx_file.stat().st_size / 1048576, 1) if idx_ok else 0.0
        idx_detail = ''
        if idx_ok and manifest_file.is_file():
            try:
                mf = json.loads(manifest_file.read_text(encoding='utf-8-sig'))
                bundles = int(mf.get('BundleCount') or 0)
                assets = int(mf.get('AssetCount') or 0)
                created = str(mf.get('CreatedUtc') or '')[:10]
                bits = [f'{idx_mb} MB']
                if bundles:
                    bits.append(f'{bundles:,} Bundles')
                if assets:
                    bits.append(f'{assets:,} 资产')
                if created:
                    bits.append(f'更新于 {created}')
                idx_detail = ' · '.join(bits)
            except Exception:
                idx_detail = f'{idx_mb} MB'
        out['eff_index'] = {
            'name': 'Endfield 资产索引 (eidx)',
            'ok': idx_ok,
            'version': '',
            'path': str(idx_file) if idx_ok else str(ws),
            'hint': f'已缓存（{idx_detail}）' if idx_ok else '尚未构建（可下载云端预建索引，或直接本地增量构建）',
            'installable': True,
        }

        # Game directory (explicit -> EFMI_GAME -> Player.log / Registry / Epic / default paths)
        g_found = None
        g_source = ''
        env_g = os.environ.get('EFMI_GAME')
        for lbl, cand in (
            ('手动指定', Path(explicit_game).expanduser() if explicit_game else None),
            ('EFMI_GAME', Path(env_g).expanduser() if env_g else None),
        ):
            if self.valid_game_dir(cand):
                g_found = str(cand.resolve())
                g_source = lbl
                break
        detected_games = self.detect_endfield_game_dirs()
        if not g_found and detected_games:
            g_source, g_path = detected_games[0]
            g_found = str(g_path)
        extra_cnt = sum(1 for _, p in detected_games if str(p).lower() != (g_found or '').lower())
        if g_found:
            g_hint = f'来源：{g_source}' + (f'（另检测到 {extra_cnt} 个其他区服安装，可点“指定路径”切换）' if extra_cnt else '')
        else:
            g_hint = '未在注册表、Player.log 或默认安装路径找到，请手动指定 Endfield.exe 所在目录'
        out['game_dir'] = {
            'name': '终末地游戏目录 (Endfield.exe)',
            'ok': bool(g_found),
            'version': '',
            'path': g_found or '',
            'mods_dir': str((Path(g_found) / 'plugin' / 'mods').resolve()) if g_found else '',
            'library_dir': str((Path(g_found) / 'plugin' / 'mod_library').resolve()) if g_found else '',
            'detected_games': [{'source': s, 'path': str(p)} for s, p in detected_games],
            'hint': g_hint,
            'installable': False,
        }

        # EFF Runtime framework (eff.dll + proxy loader inside game dir)
        eff_installed = False
        eff_ver = ''
        eff_path = ''
        eff_hint = ''
        if g_found:
            gpath = Path(g_found)
            eff_dll = gpath / 'plugin' / 'eff.dll'
            proxy_d3d = gpath / 'd3dcompiler_47.dll'
            ver_file = gpath / 'plugin' / '.eff-runtime-version.json'
            if eff_dll.is_file():
                eff_installed = True
                eff_path = str(eff_dll.resolve())
                if ver_file.is_file():
                    try:
                        eff_ver = str(json.loads(ver_file.read_text(encoding='utf-8-sig')).get('tag') or '')
                    except Exception:
                        pass
                if not eff_ver:
                    log_f = gpath / 'plugin' / 'eff_log.txt'
                    if log_f.is_file():
                        try:
                            head = log_f.read_text(encoding='utf-8', errors='ignore')[:4096]
                            m = re.search(r'\b(v?\d+\.\d+\.\d+)\b', head)
                            if m:
                                eff_ver = m.group(1) if m.group(1).startswith('v') else 'v' + m.group(1)
                        except Exception:
                            pass
                has_proxy = proxy_d3d.is_file() and proxy_d3d.stat().st_size < 1024 * 1024
                ver_txt = f' {eff_ver}' if eff_ver else ''
                proxy_txt = '加载代理正常' if has_proxy else '注意：d3dcompiler_47.dll 似非 EFF 代理，建议点击更新修复'
                eff_hint = f'已安装{ver_txt}（{proxy_txt} · 可随时检查并更新到 GitHub 最新版）'
            else:
                eff_path = str((gpath / 'plugin').resolve())
                eff_hint = '未安装（点击“安装 / 更新”自动从 GitHub ssice-a/EFF 拉取最新版，保留 eff.ini 与 mods）'
        else:
            eff_hint = '请先指定终末地游戏目录（Endfield.exe），随后即可一键安装/更新 EFF 框架'
        out['eff_runtime'] = {
            'name': 'EFF 运行时框架 (eff.dll)',
            'ok': eff_installed,
            'installed': eff_installed,
            'version': eff_ver,
            'path': eff_path,
            'hint': eff_hint,
            'installable': bool(g_found),
        }

        # Bundled in-game EFF Mod Switcher plugin
        bundled_dll = self.find_bundled_switcher_dll()
        bundled_icons = self.find_bundled_character_icons()
        sw_installed = False
        sw_up_to_date = False
        sw_path = ''
        sw_hint = ''
        if g_found:
            plugin_dir = Path(g_found) / 'plugin'
            dst_dll = plugin_dir / 'eff_mod_switcher.dll'
            dst_icons = plugin_dir / 'eff_mod_switcher_icons'
            icon_cnt = len(list(dst_icons.glob('*.png'))) if dst_icons.is_dir() else 0
            if dst_dll.is_file():
                sw_installed = True
                sw_path = str(dst_dll.resolve())
                if bundled_dll and self._file_sha256(dst_dll) == self._file_sha256(bundled_dll):
                    sw_up_to_date = True
                    sw_hint = f'已安装最新版（{icon_cnt} 个角色头像 · 游戏内按 F9 呼出）'
                elif bundled_dll:
                    sw_hint = f'检测到已安装旧版（点击“安装 / 更新”升级至 Studio 内置最新版，头像 {icon_cnt} 个）'
                else:
                    sw_hint = f'已安装（{icon_cnt} 个角色头像 · 游戏内按 F9 呼出）'
            else:
                sw_path = str(plugin_dir.resolve())
                if bundled_dll:
                    bundled_cnt = len(list(bundled_icons.glob('*.png'))) if bundled_icons else 0
                    sw_hint = f'未安装（内置 DLL + {bundled_cnt} 个角色头像，点击一键安装到游戏 plugin 目录）'
                else:
                    sw_hint = '未找到内置 eff_mod_switcher.dll（请先运行 plugins/eff-mod-switcher/build.bat 编译）'
        else:
            sw_hint = '请先指定终末地游戏目录（Endfield.exe），随后即可一键安装'
        out['eff_switcher'] = {
            'name': 'EFF Mod Switcher 游戏内角色切换器',
            'ok': sw_installed and (sw_up_to_date or not bundled_dll),
            'installed': sw_installed,
            'needs_update': sw_installed and bool(bundled_dll) and not sw_up_to_date,
            'version': '1.0.0' if sw_up_to_date else ('旧版' if sw_installed else ''),
            'path': sw_path,
            'bundled_dll': str(bundled_dll) if bundled_dll else '',
            'hint': sw_hint,
            'installable': bool(bundled_dll and g_found),
        }
        return out

    @staticmethod
    def _file_sha256(path: Path) -> str:
        h = hashlib.sha256()
        with Path(path).open('rb') as fh:
            for chunk in iter(lambda: fh.read(256 * 1024), b''):
                h.update(chunk)
        return h.hexdigest()

    def find_bundled_switcher_dll(self) -> Path | None:
        for cand in (
            self.root / 'plugins' / 'eff-mod-switcher' / 'bin' / 'eff_mod_switcher.dll',
            self.root / 'plugins' / 'eff-mod-switcher' / 'eff_mod_switcher.dll',
            self.root / 'plugins' / 'eff_mod_switcher.dll',
        ):
            if cand.is_file():
                return cand.resolve()
        return None

    def find_bundled_character_icons(self) -> Path | None:
        for cand in (
            self.root / 'assets' / 'character_icons',
            self.root / 'plugins' / 'eff-mod-switcher' / 'icons',
        ):
            if cand.is_dir() and any(cand.glob('*.png')):
                return cand.resolve()
        return None

    def fetch_latest_github_asset(self, repo: str, suffix: str) -> tuple[str, str, str]:
        """Return (tag_name, asset_name, download_url) for latest GitHub release asset matching suffix."""
        api_url = f'https://api.github.com/repos/{repo}/releases/latest'
        req = urllib.request.Request(
            api_url,
            headers={'User-Agent': 'Endfield-EFF-Studio/1.0.0', 'Accept': 'application/vnd.github+json'},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode('utf-8', errors='replace'))
        tag = str(data.get('tag_name') or '').strip()
        for asset in data.get('assets') or []:
            name = str(asset.get('name') or '')
            url = str(asset.get('browser_download_url') or '')
            if name.lower().endswith(suffix.lower()) and url:
                return tag or 'latest', name, url
        raise RuntimeError(f'GitHub {repo} 最新 Release 中未找到 *{suffix} 资产')

    def update_eff_addon(self) -> tuple[Path, str]:
        emit_progress(stage='addon', name='正在查询 ssice-a/EFF-blender 最新版本', percent=5)
        tag, asset_name, url = self.fetch_latest_github_asset('ssice-a/EFF-blender', '.zip')
        archive = self.download(f'EFF_Blender {tag}', url, sha256=None)
        install_dir = self.root / 'dependencies' / 'addon-scripts' / 'addons' / 'EFF_Blender'
        self.install_archive('EFF_Blender', archive, install_dir, '__init__.py')
        (install_dir / '.version.json').write_text(
            json.dumps({'tag': tag, 'asset': asset_name, 'installed_at': time.strftime('%Y-%m-%d %H:%M:%S')}, ensure_ascii=False, indent=2),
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
        emit_progress(stage='addon', name=f'EFF_Blender {tag} 更新完成', percent=100)
        return install_dir, tag

    def update_animestudio(self) -> tuple[Path, str]:
        emit_progress(stage='animestudio', name='正在查询 ssice-a/AnimeStudio 最新版本', percent=5)
        tag, asset_name, url = self.fetch_latest_github_asset('ssice-a/AnimeStudio', 'net10.0-windows.zip')
        archive = self.download(f'AnimeStudio {tag}', url, sha256=None)
        install_dir = self.root / 'dependencies' / 'animestudio'
        self.install_archive('AnimeStudio', archive, install_dir, 'AnimeStudio.GUI.exe')
        (install_dir / '.version.json').write_text(
            json.dumps({'tag': tag, 'asset': asset_name, 'installed_at': time.strftime('%Y-%m-%d %H:%M:%S')}, ensure_ascii=False, indent=2),
            encoding='utf-8',
        )
        emit_progress(stage='animestudio', name=f'AnimeStudio {tag} 更新完成', percent=100)
        return install_dir / 'AnimeStudio.GUI.exe', tag

    def fetch_latest_eff_release(self) -> tuple[str, str, str]:
        return self.fetch_latest_github_asset('ssice-a/EFF', '_dll.zip')

    def install_eff_runtime(self, explicit_game=None) -> tuple[Path, str]:
        game_dir = self.resolve_game_dir(explicit_game)
        emit_progress(stage='eff_runtime', name='正在查询 ssice-a/EFF 最新版本', percent=5)
        tag, asset_name, url = self.fetch_latest_eff_release()
        self.log(f'latest EFF release: {tag} ({asset_name})')
        archive = self.download(f'EFF {tag}', url, sha256=None)

        staging = (self.downloads / f'eff_runtime_{tag}.extracting').resolve()
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True, exist_ok=True)
        try:
            self.safe_extract(archive, staging, name=f'EFF {tag}')
            eff_dll_hits = [p for p in staging.rglob('eff.dll') if p.is_file()]
            if not eff_dll_hits:
                raise RuntimeError(f'{asset_name} 中未找到 eff.dll')
            eff_dll_src = eff_dll_hits[0]
            # Locate package root (parent of plugin/ when structured as plugin/eff.dll)
            pkg_root = eff_dll_src.parent.parent if eff_dll_src.parent.name.lower() == 'plugin' else eff_dll_src.parent

            # Backup original Microsoft d3dcompiler_47.dll (>1 MB) once before replacing with proxy
            orig_d3d = game_dir / 'd3dcompiler_47.dll'
            bak_d3d = game_dir / 'd3dcompiler_47.dll.bak'
            if orig_d3d.is_file() and not bak_d3d.is_file() and orig_d3d.stat().st_size > 1024 * 1024:
                shutil.copy2(orig_d3d, bak_d3d)
                self.log(f'backed up original d3dcompiler_47.dll -> {bak_d3d}')

            emit_progress(stage='eff_runtime', name=f'正在部署 EFF {tag} 到游戏目录', percent=85)
            plugin_dir = game_dir / 'plugin'
            plugin_dir.mkdir(parents=True, exist_ok=True)
            (plugin_dir / 'mods').mkdir(parents=True, exist_ok=True)
            (plugin_dir / 'mod_library').mkdir(parents=True, exist_ok=True)

            copied = []
            for src in pkg_root.rglob('*'):
                if not src.is_file():
                    continue
                rel = src.relative_to(pkg_root)
                dst = game_dir / rel
                # Preserve user's existing eff.ini and mods/state.ini on update
                if rel.as_posix().lower() == 'plugin/eff.ini' and dst.is_file():
                    self.log('preserving existing plugin/eff.ini')
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copy2(src, dst)
                    copied.append(rel.as_posix())
                except PermissionError as exc:
                    raise RuntimeError(f'无法写入 {rel.as_posix()}（文件被占用）。请先关闭终末地游戏后再安装或更新 EFF。') from exc

            ver_meta = plugin_dir / '.eff-runtime-version.json'
            ver_meta.write_text(json.dumps({
                'tag': tag,
                'asset': asset_name,
                'installed_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                'files': copied,
            }, ensure_ascii=False, indent=2), encoding='utf-8')
            emit_progress(stage='eff_runtime', name=f'EFF {tag} 安装/更新完成', percent=100)
            self.log(f'installed EFF {tag} -> {game_dir} ({len(copied)} files)')
            return plugin_dir / 'eff.dll', tag
        finally:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)

    def uninstall_eff_runtime(self, explicit_game=None) -> bool:
        game_dir = self.resolve_game_dir(explicit_game)
        plugin_dir = game_dir / 'plugin'
        emit_progress(stage='eff_runtime', name='正在卸载 EFF 运行时框架（保留 mods 与配置）', percent=50)
        removed = False
        for rel in ('plugin/eff.dll', 'plugin/package-protocol.json', 'plugin/.eff-runtime-version.json'):
            p = game_dir / rel
            if p.is_file():
                try:
                    p.unlink()
                    removed = True
                except PermissionError as exc:
                    raise RuntimeError(f'无法删除 {rel}（文件被占用）。请先关闭终末地游戏后再卸载。') from exc
        # Restore original d3dcompiler_47.dll if backup exists
        orig_d3d = game_dir / 'd3dcompiler_47.dll'
        bak_d3d = game_dir / 'd3dcompiler_47.dll.bak'
        if bak_d3d.is_file():
            try:
                if orig_d3d.is_file():
                    orig_d3d.unlink()
                shutil.move(str(bak_d3d), str(orig_d3d))
                removed = True
            except PermissionError as exc:
                raise RuntimeError('无法恢复 d3dcompiler_47.dll（文件被占用）。请先关闭终末地游戏。') from exc
        # Remove small proxy vulkan-1.dll if present
        vk = game_dir / 'vulkan-1.dll'
        if vk.is_file() and vk.stat().st_size < 1024 * 1024:
            try:
                vk.unlink()
            except PermissionError:
                pass
        emit_progress(stage='eff_runtime', name='已卸载 EFF 框架（plugin/mods 与 mod_library 已保留）', percent=100)
        return removed

    def install_eff_switcher(self, explicit_game=None) -> Path:
        bundled_dll = self.find_bundled_switcher_dll()
        if not bundled_dll:
            raise RuntimeError('未找到内置 eff_mod_switcher.dll，请先编译插件或使用完整发行包')
        game_dir = self.resolve_game_dir(explicit_game)
        plugin_dir = (game_dir / 'plugin').resolve()
        plugin_dir.mkdir(parents=True, exist_ok=True)
        (plugin_dir / 'mods').mkdir(parents=True, exist_ok=True)
        (plugin_dir / 'mod_library').mkdir(parents=True, exist_ok=True)

        emit_progress(stage='switcher', name='正在安装 eff_mod_switcher.dll', percent=25)
        dst_dll = plugin_dir / 'eff_mod_switcher.dll'
        try:
            shutil.copy2(bundled_dll, dst_dll)
        except PermissionError as exc:
            raise RuntimeError('无法覆盖 eff_mod_switcher.dll（文件被占用）。请先关闭正在运行的终末地游戏后再安装或更新。') from exc

        icons_src = self.find_bundled_character_icons()
        copied_icons = 0
        if icons_src:
            emit_progress(stage='switcher', name='正在同步角色头像图标', percent=65)
            icons_dst = plugin_dir / 'eff_mod_switcher_icons'
            icons_dst.mkdir(parents=True, exist_ok=True)
            for png in icons_src.glob('*.png'):
                shutil.copy2(png, icons_dst / png.name)
                copied_icons += 1

        ini_dst = plugin_dir / 'eff_mod_switcher.ini'
        if not ini_dst.is_file():
            ini_dst.write_text(
                '; EFF Mod 角色切换器配置\r\n'
                '; 同角色互斥：每个角色最多一个生效 Mod。生效 Mod 在 plugin\\mods\\，备用库在 plugin\\mod_library\\\r\n'
                '[gui]\r\n'
                '; 游戏内呼出/收起面板热键（默认 F9，支持 F1-F24 / HOME / END / PAGEUP / PAGEDOWN）\r\n'
                'toggle_key=F9\r\n',
                encoding='utf-8',
            )

        emit_progress(stage='switcher', name=f'EFF Mod Switcher 安装完成（含 {copied_icons} 个角色头像）', percent=100)
        self.log(f'installed eff_mod_switcher.dll -> {dst_dll} (icons={copied_icons})')
        return dst_dll

    def uninstall_eff_switcher(self, explicit_game=None) -> bool:
        game_dir = self.resolve_game_dir(explicit_game)
        plugin_dir = (game_dir / 'plugin').resolve()
        dst_dll = plugin_dir / 'eff_mod_switcher.dll'
        emit_progress(stage='switcher', name='正在卸载 eff_mod_switcher.dll', percent=50)
        if dst_dll.is_file():
            try:
                dst_dll.unlink()
            except PermissionError as exc:
                raise RuntimeError('无法删除 eff_mod_switcher.dll（文件被占用）。请先关闭正在运行的终末地游戏后再卸载。') from exc
            self.log(f'uninstalled {dst_dll} (mods/ and mod_library/ preserved)')
            emit_progress(stage='switcher', name='已卸载 eff_mod_switcher.dll（Mod 库已保留）', percent=100)
            return True
        emit_progress(stage='switcher', name='未检测到已安装的 eff_mod_switcher.dll', percent=100)
        return False


def _cli_main(argv=None):
    _ensure_utf8_stdio()
    ap = argparse.ArgumentParser(description='Probe or install converter dependencies with structured progress')
    ap.add_argument('--action', required=True, choices=[
        'probe', 'install-blender', 'install-addon', 'update-addon',
        'install-animestudio', 'update-animestudio',
        'install-shared-tools', 'download-index', 'update-index', 'import-index',
        'install-eff-runtime', 'uninstall-eff-runtime',
        'install-switcher', 'uninstall-switcher',
    ])
    ap.add_argument('--game', help='Arknights Endfield game directory')
    ap.add_argument('--blender', help='Explicit Blender 5.2 path')
    ap.add_argument('--eff-addon', help='Explicit EFF_Blender addon path')
    ap.add_argument('--animestudio', help='Explicit AnimeStudio path')
    ap.add_argument('--index-file', help='Local .effindex.gz archive path for import-index')
    ap.add_argument('--yes', action='store_true')
    args = ap.parse_args(argv)

    if getattr(sys, 'frozen', False):
        exe_dir = Path(sys.executable).resolve().parent
        root = exe_dir if (exe_dir / 'tools').is_dir() else Path(__file__).resolve().parents[1]
    else:
        root = Path(__file__).resolve().parents[1]
    resolver = DependencyResolver(root, interactive=not args.yes, assume_yes=args.yes, allow_download=True)

    if args.action == 'probe':
        print(json.dumps(resolver.probe_all(args.game, args.blender, args.eff_addon, args.animestudio), ensure_ascii=False, indent=2))
        return 0
    if args.action == 'install-blender':
        path = resolver.resolve_blender(args.blender)
        print('READY blender', path, flush=True)
        return 0
    if args.action == 'install-addon':
        path = resolver.resolve_eff_addon(args.eff_addon)
        print('READY eff_addon', path, flush=True)
        return 0
    if args.action == 'update-addon':
        path, tag = resolver.update_eff_addon()
        print('READY eff_addon', tag, path, flush=True)
        return 0
    if args.action == 'install-animestudio':
        path = resolver.resolve_animestudio(args.animestudio)
        print('READY animestudio', path, flush=True)
        return 0
    if args.action == 'update-animestudio':
        path, tag = resolver.update_animestudio()
        print('READY animestudio', tag, path, flush=True)
        return 0
    if args.action == 'install-shared-tools':
        blender = resolver.resolve_blender(args.blender)
        addon_parent = resolver.resolve_eff_addon(args.eff_addon)
        os.environ['BLENDER_USER_SCRIPTS'] = str(addon_parent.parent if addon_parent.name.lower() == 'addons' else addon_parent)
        os.environ['EFF_RESOURCE_ROOT'] = str(resolver.eff_resource_root())
        emit_progress(stage='shared_tools', name='正在准备 EFF Shared Native Tools', percent=-1)
        cmd = [str(blender), '-b', '--factory-startup', '-noaudio', '--python', str(root / 'tools' / 'prepare_eff_shared_tools.py')]
        cp = subprocess.run(cmd, cwd=root)
        if cp.returncode:
            raise SystemExit(cp.returncode)
        emit_progress(stage='shared_tools', name='EFF Shared Native Tools 已就绪', percent=100)
        print('READY shared_tools', resolver.find_eff_native_tools(), flush=True)
        return 0
    if args.action == 'download-index':
        animestudio = resolver.resolve_animestudio(args.animestudio)
        game = resolver.resolve_game_dir(args.game)
        ws = (root / 'dependencies' / 'animestudio-workspace').resolve()
        ws.mkdir(parents=True, exist_ok=True)
        emit_progress(stage='index', name='正在查询 GitHub 预建索引目录', percent=-1)
        dl = resolver.download_prebuilt_eff_index()
        if not dl:
            raise SystemExit('未找到可用的云端预建索引，请改用“本地增量更新”')
        archive, version = dl
        emit_progress(stage='index', name=f'正在校验并导入预建索引 {version}', percent=-1)
        cp = subprocess.run(
            [str(animestudio), '--import-eff-index', str(game), str(ws), str(archive)],
            cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
        )
        if cp.stdout:
            print(cp.stdout, end='', flush=True)
        if cp.returncode:
            if 'does not match the installed game content' in (cp.stdout or ''):
                print('WARNING 云端预建索引与当前游戏版本不匹配，自动回退为本地增量更新…', flush=True)
                rc = run_index_update_streamed(animestudio, game, ws, root)
                if rc:
                    raise SystemExit(rc)
            else:
                raise SystemExit(cp.returncode)
        emit_progress(stage='index', name='Endfield 资产索引已就绪', percent=100)
        print('READY eff_index', ws / 'index' / 'endfield_assets.eidx', flush=True)
        return 0
    if args.action == 'import-index':
        if not args.index_file or not Path(args.index_file).is_file():
            raise SystemExit('请指定有效的本地索引包 (.effindex.gz)')
        animestudio = resolver.resolve_animestudio(args.animestudio)
        game = resolver.resolve_game_dir(args.game)
        ws = (root / 'dependencies' / 'animestudio-workspace').resolve()
        ws.mkdir(parents=True, exist_ok=True)
        emit_progress(stage='index', name=f'正在导入本地索引包 {Path(args.index_file).name}', percent=-1)
        cp = subprocess.run(
            [str(animestudio), '--import-eff-index', str(game), str(ws), str(Path(args.index_file).resolve())],
            cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
        )
        if cp.stdout:
            print(cp.stdout, end='', flush=True)
        if cp.returncode:
            raise SystemExit(cp.returncode)
        emit_progress(stage='index', name='本地索引包导入完成', percent=100)
        print('READY eff_index', ws / 'index' / 'endfield_assets.eidx', flush=True)
        return 0
    if args.action == 'update-index':
        animestudio = resolver.resolve_animestudio(args.animestudio)
        game = resolver.resolve_game_dir(args.game)
        ws = (root / 'dependencies' / 'animestudio-workspace').resolve()
        ws.mkdir(parents=True, exist_ok=True)
        idx_file = ws / 'index' / 'endfield_assets.eidx'
        rc = run_index_update_streamed(animestudio, game, ws, root)
        if rc:
            raise SystemExit(rc)
        emit_progress(stage='index', name='Endfield 资产索引更新完成', percent=100)
        print('READY eff_index', idx_file, flush=True)
        return 0
    if args.action == 'install-eff-runtime':
        dst, tag = resolver.install_eff_runtime(args.game)
        print('READY eff_runtime', tag, dst, flush=True)
        return 0
    if args.action == 'uninstall-eff-runtime':
        resolver.uninstall_eff_runtime(args.game)
        print('UNINSTALLED eff_runtime', flush=True)
        return 0
    if args.action == 'install-switcher':
        dst = resolver.install_eff_switcher(args.game)
        print('READY eff_switcher', dst, flush=True)
        return 0
    if args.action == 'uninstall-switcher':
        resolver.uninstall_eff_switcher(args.game)
        print('UNINSTALLED eff_switcher', flush=True)
        return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(_cli_main())
