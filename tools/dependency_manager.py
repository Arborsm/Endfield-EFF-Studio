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
        return bool(path and (Path(path) / 'Endfield.exe').is_file() and (Path(path) / 'Endfield_Data').is_dir())

    def resolve_game_dir(self, explicit=None, configured=None):
        candidates = []
        if explicit:
            candidates.append(('command line', Path(explicit).expanduser()))
        env = os.environ.get('EFMI_GAME')
        if env:
            candidates.append(('EFMI_GAME', Path(env).expanduser()))
        if configured:
            candidates.append(('character config', Path(configured).expanduser()))
        for drive in 'CDEFGHIJKLMNOPQRSTUVWXYZ':
            candidates.append(('common install', Path(f'{drive}:/Games/GRYPHLINK/games/Arknights Endfield')))
        for source, candidate in candidates:
            if self.valid_game_dir(candidate):
                self.log(f'game directory ({source}): {candidate}')
                return Path(candidate).resolve()
        if explicit:
            raise RuntimeError(f'--game is not a valid Arknights Endfield directory: {explicit}')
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
        env_a = os.environ.get('EFMI_EFF_ADDON')
        for cand in (
            self.addon_parent(explicit_addon) if explicit_addon else None,
            self.addon_parent(env_a) if env_a else None,
            self.root / 'dependencies' / 'addon-scripts' / 'addons',
            self.root / 'addon-scripts' / 'addons',
            Path(os.environ.get('APPDATA', '')) / 'Blender Foundation/Blender/5.2/scripts/addons',
        ):
            if self.valid_addon_parent(cand):
                a_found = str((cand / 'EFF_Blender').resolve())
                break
        out['eff_addon'] = {
            'name': f'EFF_Blender 插件 v{EFF_ADDON_VERSION}',
            'ok': bool(a_found),
            'version': EFF_ADDON_VERSION if a_found else '',
            'path': a_found or '',
            'hint': '已就绪' if a_found else f'未安装（可一键下载 v{EFF_ADDON_VERSION}）',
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
        env_as = os.environ.get('EFMI_ANIMESTUDIO')
        for cand in (
            self.animestudio_exe(explicit_animestudio) if explicit_animestudio else None,
            self.animestudio_exe(env_as) if env_as else None,
            self.root / 'dependencies' / 'animestudio' / 'AnimeStudio.GUI.exe',
            self.root / 'reference' / 'AnimeStudio_v1.9.7_net10.0-windows' / 'AnimeStudio.GUI.exe',
        ):
            if self.valid_animestudio(cand):
                as_found = str(self.animestudio_exe(cand))
                break
        out['animestudio'] = {
            'name': f'AnimeStudio v{ANIMESTUDIO_VERSION}',
            'ok': bool(as_found),
            'version': ANIMESTUDIO_VERSION if as_found else '',
            'path': as_found or '',
            'hint': '已就绪（用于生成缺失的官方 .eff 源包）' if as_found else f'未安装（生成新角色官方源时需要，可一键下载）',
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

        # Game directory
        g_found = None
        env_g = os.environ.get('EFMI_GAME')
        g_cands = [
            Path(explicit_game).expanduser() if explicit_game else None,
            Path(env_g).expanduser() if env_g else None,
        ] + [Path(f'{d}:/Games/GRYPHLINK/games/Arknights Endfield') for d in 'CDEFGHIJKLMNOPQRSTUVWXYZ']
        for cand in g_cands:
            if self.valid_game_dir(cand):
                g_found = str(cand.resolve())
                break
        out['game_dir'] = {
            'name': '终末地游戏目录 (Endfield.exe)',
            'ok': bool(g_found),
            'version': '',
            'path': g_found or '',
            'mods_dir': str((Path(g_found) / 'plugin' / 'mods').resolve()) if g_found else '',
            'hint': g_found or '未在常见 GRYPHLINK 路径找到，请手动指定',
            'installable': False,
        }
        return out


def _cli_main():
    _ensure_utf8_stdio()
    ap = argparse.ArgumentParser(description='Probe or install converter dependencies with structured progress')
    ap.add_argument('--action', required=True, choices=[
        'probe', 'install-blender', 'install-addon', 'install-animestudio',
        'install-shared-tools', 'download-index', 'update-index', 'import-index',
    ])
    ap.add_argument('--game', help='Arknights Endfield game directory')
    ap.add_argument('--blender', help='Explicit Blender 5.2 path')
    ap.add_argument('--eff-addon', help='Explicit EFF_Blender addon path')
    ap.add_argument('--animestudio', help='Explicit AnimeStudio path')
    ap.add_argument('--index-file', help='Local .effindex.gz archive path for import-index')
    ap.add_argument('--yes', action='store_true')
    args = ap.parse_args()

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
    if args.action == 'install-animestudio':
        path = resolver.resolve_animestudio(args.animestudio)
        print('READY animestudio', path, flush=True)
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
    return 0


if __name__ == '__main__':
    raise SystemExit(_cli_main())
