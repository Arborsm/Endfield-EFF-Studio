"""High-level in-process Endfield asset exporter built on pythonnet.

Replaces the PowerShell reflection scripts (export_npc_assets.ps1,
export_facility_assets.ps1) and the AnimeStudio.CLI subprocess boundary.
All operations run inside the backend python process: VFS reads, MonoBehaviour
typetree decoding, EFFMESH/EFFMAT payload writing and prefab package export.
"""
from __future__ import annotations

import json
from pathlib import Path
import threading
from typing import Any

from studio.core.animestudio_runtime import AnimeStudioRuntime, animestudio_runtime

_STATIC = None
_EXPORTER_CACHE: dict[str, EndfieldExporter] = {}
_EXPORTER_LOCK = threading.RLock()


def to_python(value: Any, depth: int = 0) -> Any:
    """Convert TypeTreeHelper OrderedDictionary trees into plain Python data."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if depth > 24:
        return None
    if hasattr(value, 'Keys'):
        return {str(key): to_python(value[key], depth + 1) for key in value.Keys}
    type_name = type(value).__name__
    if type_name in ('Byte[]',):
        return bytes(value)
    try:
        return [to_python(item, depth + 1) for item in value]
    except TypeError:
        return str(value)


_to_python = to_python


class EndfieldExporter:
    """Process-local facade over AnimeStudio's .NET export machinery."""

    def __init__(self, tool_dir: Path, game_dir: Path, workspace: Path) -> None:
        self.tool_dir = Path(tool_dir)
        self.game_dir = Path(game_dir)
        self.workspace = Path(workspace)
        self._lock = threading.RLock()
        self.runtime: AnimeStudioRuntime = animestudio_runtime(self.tool_dir)
        self.archive = self.runtime.open_vfs(self.game_dir)
        gui = self.runtime.gui_assembly
        from System.Reflection import BindingFlags
        static = BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public
        self._writer_type = gui.GetType('AnimeStudio.GUI.EiemPackageWriter', True)
        self._write_mesh = self._writer_type.GetMethod('WriteMeshPayload', static)
        self._write_texture = self._writer_type.GetMethod('WriteSourceTexturePng', static)
        self._prefab_command = gui.GetType('AnimeStudio.GUI.EndfieldPrefabPackageCommand', True)
        self._export_one = self._prefab_command.GetMethod('ExportOne', static)

    def archive_keys(self, prefix: str = '', suffix: str = '') -> list[str]:
        with self._lock:
            out: list[str] = []
            for raw_key in self.archive.Entries.Keys:
                key = str(raw_key)
                if prefix and not key.startswith(prefix):
                    continue
                if suffix and not key.endswith(suffix):
                    continue
                out.append(key)
            return out

    def read_vfs(self, vfs_path: str) -> bytes:
        with self._lock:
            return bytes(self.archive.ReadPayload(vfs_path))

    def extract_bundle(self, bundle: str) -> str:
        with self._lock:
            return self.archive.ExtractToCache(bundle, str(self.workspace))

    def load_bundle(self, bundle: str):
        with self._lock:
            manager = self.runtime.new_assets_manager()
            self.runtime.load_files(manager, [self.extract_bundle(bundle)])
            return manager

    @staticmethod
    def find_object(manager, path_id: int, kind: str | None = None):
        for assets in manager.assetsFileList:
            try:
                if assets.ObjectsDic.ContainsKey(path_id):
                    obj = assets.ObjectsDic[path_id]
                    if kind is None or type(obj).__name__ == kind:
                        return obj
            except Exception:  # noqa: BLE001 - Broad catch: CLR dictionary lookup failure
                continue
        return None

    def find_objects(self, manager, path_id: int, kind: str) -> list:
        out = []
        for assets in manager.assetsFileList:
            try:
                if assets.ObjectsDic.ContainsKey(path_id):
                    obj = assets.ObjectsDic[path_id]
                    if type(obj).__name__ == kind:
                        out.append(obj)
            except Exception:  # noqa: BLE001 - Broad catch: CLR dictionary lookup failure
                continue
        return out

    @staticmethod
    def object_to_dict(obj) -> dict:
        typed = obj.ToType()
        if typed is None:
            raise ValueError(f'no embedded typetree for {obj.m_Name}')
        return to_python(typed)

    def export_mesh_payload(
        self,
        mesh_obj,
        source: str,
        bone_paths: list[str],
        output: Path,
    ) -> None:
        from System import Array, String
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self._write_mesh.Invoke(
                None,
                [str(output), mesh_obj, source, Array[String](list(bone_paths))],
            )

    def export_texture_png(self, texture_obj, output: Path) -> None:
        from System.IO import File
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            stream = File.Create(str(output))
            try:
                self._write_texture.Invoke(None, [texture_obj, stream])
            finally:
                stream.Dispose()

    def export_prefab_package(self, prefab_path: str, package_dir: Path) -> None:
        with self._lock:
            self._export_one.Invoke(
                None,
                [self.archive, str(self.workspace), prefab_path, str(package_dir), None, None],
            )

    def serialize_object_json(self, obj) -> str:
        # Replicates CLI ExportJSONFile: JsonConvert.SerializeObject(item.Asset).
        with self._lock:
            import clr
            bin_dir = Path(self.tool_dir) / 'bin'
            if not (bin_dir / 'Newtonsoft.Json.dll').is_file():
                bin_dir = Path(self.tool_dir)
            try:
                clr.AddReference(str(bin_dir / 'Newtonsoft.Json.dll'))
            except Exception:  # noqa: BLE001 - Broad catch: CLR assembly already loaded or optional
                pass
            from Newtonsoft.Json import Formatting, JsonConvert, JsonSerializerSettings
            from Newtonsoft.Json.Converters import StringEnumConverter
            settings = JsonSerializerSettings()
            settings.Converters.Add(StringEnumConverter())
            return JsonConvert.SerializeObject(obj, Formatting.Indented, settings)


def extract_entries(exporter: EndfieldExporter, entries: list[dict], destination: Path) -> None:
    """In-process replacement for the PowerShell reflection export scripts.

    Entry kinds:
      VfsFile       {vfsPath, output}
      MonoBehaviour {name, bundle, output}
      Material      {name, bundle, output}
      Mesh          {pathId, source, bundle, output, boneMap[{hash,path}]}
      Texture2D     {pathId, source, bundle, output}
    """
    destination = Path(destination)
    for entry in entries:
        if entry.get('kind') != 'VfsFile':
            continue
        output = destination / entry['output']
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(exporter.read_vfs(str(entry['vfsPath'])))

    groups: dict[str, list[dict]] = {}
    for entry in entries:
        if entry.get('kind') == 'VfsFile':
            continue
        groups.setdefault(str(entry['bundle']), []).append(entry)

    for bundle, group in groups.items():
        manager = exporter.load_bundle(bundle)
        try:
            serialized = [item for item in group if item['kind'] in ('MonoBehaviour', 'Material')]
            binary = [item for item in group if item['kind'] not in ('MonoBehaviour', 'Material')]
            for entry in serialized:
                matches = []
                path_id = (
                    int(str(entry['pathId']))
                    if entry.get('pathId') not in (None, '')
                    else None
                )
                for assets in manager.assetsFileList:
                    try:
                        if path_id is not None and assets.ObjectsDic.ContainsKey(path_id):
                            obj = assets.ObjectsDic[path_id]
                            if type(obj).__name__ == entry['kind']:
                                matches.append(obj)
                            continue
                        if path_id is None:
                            for obj in assets.Objects:
                                if (
                                    type(obj).__name__ == entry['kind']
                                    and getattr(obj, 'm_Name', '') == entry['name']
                                ):
                                    matches.append(obj)
                    except Exception:  # noqa: BLE001 - Broad catch: CLR asset iteration failure
                        continue
                if len(matches) != 1:
                    raise ValueError(
                        f"Expected one serialized object for {entry['name']}, found {len(matches)}"
                    )
                output = destination / entry['output']
                output.parent.mkdir(parents=True, exist_ok=True)
                if entry['kind'] == 'Material':
                    output.write_text(exporter.serialize_object_json(matches[0]), encoding='utf-8')
                else:
                    data = exporter.object_to_dict(matches[0])
                    output.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
            for entry in binary:
                path_id = int(str(entry['pathId']))
                objects = exporter.find_objects(manager, path_id, entry['kind'])
                if len(objects) != 1:
                    raise ValueError(
                        f"Cannot uniquely resolve {entry['kind']} {path_id} in {bundle}"
                    )
                asset = objects[0]
                output = destination / entry['output']
                if entry['kind'] == 'Mesh':
                    table = {
                        str(int(row['hash']) & 0xFFFFFFFF): str(row['path'])
                        for row in entry.get('boneMap') or []
                    }
                    bone_paths = [
                        table.get(str(int(h) & 0xFFFFFFFF), '')
                        for h in asset.m_BoneNameHashes
                    ]
                    exporter.export_mesh_payload(asset, str(entry['source']), bone_paths, output)
                elif entry['kind'] == 'Texture2D':
                    exporter.export_texture_png(asset, output)
                else:
                    raise ValueError(f"Unsupported asset type {entry['kind']}")
        finally:
            try:
                manager.ClearLoadedAssets()
            except Exception:  # noqa: BLE001 - Broad catch: CLR cleanup should not mask errors
                pass


def is_exporter_cached(tool_dir: Path, game_dir: Path, workspace: Path) -> bool:
    key = f'{Path(tool_dir)}|{Path(game_dir)}|{Path(workspace)}'
    with _EXPORTER_LOCK:
        return key in _EXPORTER_CACHE


def endfield_exporter(tool_dir: Path, game_dir: Path, workspace: Path) -> EndfieldExporter:
    key = f'{Path(tool_dir)}|{Path(game_dir)}|{Path(workspace)}'
    with _EXPORTER_LOCK:
        exporter = _EXPORTER_CACHE.get(key)
        if exporter is None:
            exporter = EndfieldExporter(tool_dir, game_dir, workspace)
            _EXPORTER_CACHE[key] = exporter
        return exporter
