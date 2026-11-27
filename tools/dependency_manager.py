"""Dependency resolution and optional download helpers for the converter CLI.

The resolver is deliberately conservative: it checks explicit paths, environment
variables, converter-local dependencies, and a small number of known install
locations.  Downloads always require confirmation unless --yes is supplied.
"""
from pathlib import Path
import hashlib, json, os, re, shutil, subprocess, sys, urllib.request, zipfile

BLENDER_VERSION = '5.2.5'
BLENDER_URL = f'https://download.blender.org/release/Blender5.2/blender-{BLENDER_VERSION}-windows-x64.zip'
BLENDER_SHA256 = '1fad54a676c3bb08fdcb5a2ae1eaaf02f8c492af02bd5ca292bcdbb28b6bb29a'
ANIMESTUDIO_VERSION = '1.9.7'
ANIMESTUDIO_URL = f'https://github.com/ssice-a/AnimeStudio/releases/download/v{ANIMESTUDIO_VERSION}/AnimeStudio_v{ANIMESTUDIO_VERSION}_net10.0-windows.zip'
ANIMESTUDIO_SHA256 = '3a217a3edc44bf73ba613225fff50c346e2f07fbac2da748516c768387042aa1'
EFF_ADDON_VERSION = '0.50.38'
EFF_ADDON_URL = f'https://github.com/ssice-a/EFF-blender/releases/download/v{EFF_ADDON_VERSION}/EFF_Blender_v{EFF_ADDON_VERSION}.zip'
EFF_ADDON_SHA256 = '7cc3f62b4860911d7c58279db5c03386d6da36816abe11c0ac9ebcd7b5373f39'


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
        with urllib.request.urlopen(url) as response, archive.open('wb') as out:
            total = int(response.headers.get('content-length') or 0)
            done = 0
            next_report = 50 * 1024 * 1024
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if done >= next_report:
                    if total:
                        self.log(f'{name} download {done / 1048576:.0f}/{total / 1048576:.0f} MB')
                    else:
                        self.log(f'{name} download {done / 1048576:.0f} MB')
                    next_report += 50 * 1024 * 1024
        actual = digest.hexdigest()
        if sha256 and actual.lower() != sha256.lower():
            archive.unlink(missing_ok=True)
            raise RuntimeError(f'{name} download sha256 mismatch: expected {sha256}, got {actual}')
        self.log(f'downloaded {archive} sha256={actual}')
        return archive

    @staticmethod
    def safe_extract(zip_path, target):
        target = Path(target).resolve()
        with zipfile.ZipFile(zip_path) as zf:
            for member in zf.infolist():
                dest = (target / member.filename).resolve()
                if target != dest and target not in dest.parents:
                    raise RuntimeError(f'unsafe zip member: {member.filename}')
            zf.extractall(target)

    def install_archive(self, name, archive, install_dir, marker_file):
        install_dir = Path(install_dir).resolve()
        staging = install_dir.parent / (install_dir.name + '.extracting')
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True, exist_ok=True)
        try:
            self.safe_extract(archive, staging)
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
