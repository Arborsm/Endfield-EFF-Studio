"""Re-add the official body renderer as a base Part.

EFMI replaces the *draw calls* a mod issues and leaves everything else to the
official renderer, so a transplant mod that only draws its own pieces (leotard,
stockings, arms) still shows the official bare skin underneath.  EFF replaces the
whole target renderer instead: once a ``[Replace]`` lists author Parts, the
official submeshes are gone and any region the mod never draws (typically the
thighs of a leotard outfit) becomes a hole.

This stage restores the official mesh as an always-visible base Part drawn
*before* the author Parts, using the author's default material so the skin
texture still matches.  It is limited to body renderers (``*_body_0N_lod0``);
face/hair/eyebrow renderers are re-drawn by the author with the official
geometry, so a base there would only z-fight.
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

_SECTION_RE = re.compile(r'^\[([^\]]+)\]$')
_DEFAULT_ASSET_MARKERS = ('_body_01_lod0',)

__all__ = ['add_vanilla_base', 'fill_body_gap_with_variant']


@dataclass
class _Section:
    name: str
    lines: list[str] = field(default_factory=list)


def _read_ini(path: Path) -> tuple[list[str], list[_Section], bool]:
    raw = path.read_bytes().decode('utf-8-sig', errors='replace')
    crlf = '\r\n' in raw
    header: list[str] = []
    sections: list[_Section] = []
    current: _Section | None = None
    for line in raw.split('\n'):
        text = line.rstrip('\r')
        match = _SECTION_RE.fullmatch(text.strip())
        if match:
            current = _Section(match.group(1))
            sections.append(current)
        elif current is None:
            header.append(text)
        else:
            current.lines.append(text)
    return header, sections, crlf


def _write_ini(path: Path, header: list[str], sections: list[_Section], crlf: bool) -> None:
    parts: list[str] = list(header)
    for section in sections:
        parts.append(f'[{section.name}]')
        parts.extend(section.lines)
    while parts and parts[-1] == '':
        parts.pop()
    newline = '\r\n' if crlf else '\n'
    path.write_text(newline.join(parts) + newline, encoding='utf-8')


def _kv(section: _Section, key: str) -> str:
    prefix = f'{key}='
    for line in section.lines:
        if line.strip().startswith(prefix):
            return line.strip()[len(prefix):].strip()
    return ''


def _set_kv(section: _Section, key: str, value: str) -> None:
    prefix = f'{key}='
    for index, line in enumerate(section.lines):
        if line.strip().startswith(prefix):
            section.lines[index] = f'{key}={value}'
            return
    section.lines.append(f'{key}={value}')


def _official_mesh_section(sections: list[_Section], mesh_name: str) -> _Section | None:
    for section in sections:
        if Path(_kv(section, 'path')).name == mesh_name:
            return section
    return None


def _default_material(
    sections: dict[str, _Section], part_names: list[str]
) -> str:
    """Material of an always-visible author Part, else of any authored Part."""
    fallback = ''
    for name in part_names:
        part = sections.get(name)
        if part is None:
            continue
        material = _kv(part, 'material')
        if not material:
            continue
        if (_kv(part, 'visible') or '1').strip() == '1':
            return material
        fallback = fallback or material
    return fallback



def _read_mesh_bounds(
    path: Path, mesh_reader=None
) -> tuple[float, float, int] | None:
    """Return the ``z`` range of a raw EFFMESH or an author ``.effres`` mesh."""
    if path.suffix.lower() == '.mesh':
        try:
            raw = path.read_bytes()
        except OSError:
            return None
        if not raw.startswith(b'EFFMESH\x00'):
            return None
        import struct

        position = len(b'EFFMESH\x00') + 4
        for _ in range(3):
            size, position = _read_varint(raw, position)
            position += size
        position += 4  # vertex count
        count = struct.unpack_from('<i', raw, position)[0]
        position += 4
        if count <= 0 or position + count * 4 > len(raw):
            return None
        values = struct.unpack_from(f'<{count}f', raw, position)
        heights = values[2::3]
        if not heights:
            return None
        position += count * 4
        for _ in range(11):  # normals, tangents, colors, eight UV slots
            size = struct.unpack_from('<i', raw, position)[0]
            position += 4 + max(0, size) * 4
        indices = struct.unpack_from('<i', raw, position)[0] if position + 4 <= len(raw) else 0
        return min(heights), max(heights), max(0, indices) // 3
    if mesh_reader is None:
        try:
            from EFF_Blender import eiem_format as _module

            mesh_reader = _module.read_format3_mesh_resource
        except Exception:  # noqa: BLE001 - Blender add-on unavailable (host tests)
            return None
    try:
        payload = mesh_reader(path)
    except Exception:  # noqa: BLE001 - any unreadable resource is simply skipped
        return None
    heights = (payload.get('vertices') or [])[2::3]
    if not heights:
        return None
    triangles = len(payload.get('indices') or []) // 3
    return min(heights), max(heights), triangles


def _read_varint(buf: bytes, position: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        byte = buf[position]
        position += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, position
        shift += 7

def fill_body_gap_with_variant(
    package: Path,
    base_target_marker: str = _DEFAULT_ASSET_MARKERS[0],
    mesh_reader=None,
) -> list[dict]:
    """Reuse the mod's own variant geometry where the official body base is short.

    The official body mesh usually stops mid-thigh, while a transplant mod only
    draws its leg variant for some switch states; the band below the base edge is
    then a hole at every other state.  The mod's own widest gated Part that spans
    the base edge is a perfect filler: same skin material, same skeleton.  It is
    added as a complement-gated copy, so it never draws together with its source.
    """
    package = Path(package)
    mod_ini = package / 'mod.ini'
    if not mod_ini.is_file():
        return []
    header, sections, crlf = _read_ini(mod_ini)
    by_name = {section.name: section for section in sections}
    used_names = set(by_name)
    reports: list[dict] = []
    for replace in [section for section in sections if section.name.startswith('Replace')]:
        asset = _kv(replace, 'target.asset')
        if not asset or base_target_marker not in asset:
            continue
        base_part = next(
            (name for name in (_kv(replace, 'parts') or '').split(',')
             if name.strip().startswith('PartVanilla')), None,
        )
        if not base_part:
            continue
        base_section = by_name.get(base_part.strip())
        if base_section is None:
            continue
        base_mesh = by_name.get(_kv(base_section, 'mesh'))
        if base_mesh is None:
            continue
        base_bounds = _read_mesh_bounds(
            package / _kv(base_mesh, 'path'), mesh_reader
        )
        if base_bounds is None:
            continue
        base_bottom = base_bounds[0]
        base_material = _kv(base_section, 'material')
        base_asset = ''
        if base_material and base_material in by_name:
            base_asset = _kv(by_name[base_material], 'source.asset')
        best: tuple[int, str, str, str] | None = None
        for name in (_kv(replace, 'parts') or '').split(','):
            name = name.strip()
            if not name or name == base_part.strip() or not name.startswith('Part'):
                continue
            part = by_name.get(name)
            if part is None or not _kv(part, 'material'):
                continue
            visible = _kv(part, 'visible')
            if not visible or visible.strip() == '1':
                continue
            mesh = by_name.get(_kv(part, 'mesh'))
            if mesh is None:
                continue
            bounds = _read_mesh_bounds(package / _kv(mesh, 'path'), mesh_reader)
            if bounds is None:
                continue
            if bounds[0] >= base_bottom - 0.01 or bounds[1] <= base_bottom + 0.02:
                continue
            material_name = _kv(part, 'material')
            if base_asset and material_name in by_name:
                if _kv(by_name[material_name], 'source.asset') != base_asset:
                    continue
            # The biggest skin piece spanning the base edge is the mod's own
            # replacement for the uncovered band (masks/trims lose on triangles).
            score = (bounds[2], base_bottom - bounds[0], bounds[1] - bounds[0])
            if best is None or score > best[0]:
                best = (score, name, _kv(part, 'mesh'), material_name)
        if best is None:
            continue
        _score, source_part, mesh_name, material = best
        serial = len(reports)
        name = f'PartGapFill_{serial}'
        while name in used_names:
            serial += 1
            name = f'PartGapFill_{serial}'
        source_visible = _kv(by_name[source_part], 'visible')
        sections.append(_Section(name, [
            f'mesh={mesh_name}',
            f'visible=!({source_visible})',
            'material_slot=0',
            f'material={material}',
        ]))
        used_names.add(name)
        parts = [
            item.strip()
            for item in (_kv(replace, 'parts') or '').split(',')
            if item.strip()
        ]
        parts.append(name)
        _set_kv(replace, 'parts', ','.join(parts))
        reports.append({
            'target': asset,
            'part': name,
            'source_part': source_part,
            'material': material,
        })
    if reports:
        _write_ini(mod_ini, header, sections, crlf)
    return reports

def add_vanilla_base(
    package: Path,
    official_package: Path,
    asset_markers: tuple[str, ...] = _DEFAULT_ASSET_MARKERS,
) -> list[dict]:
    """Insert an official-mesh base Part into body ``[Replace]`` sections.

    Args:
        package: Exported EFF package (``mod.ini`` already written).
        official_package: Official source package that holds ``meshes/*.mesh``.
        asset_markers: Target-asset suffixes that should receive the base Part.

    Returns:
        One report dict per patched target; empty when nothing applies.
    """
    package = Path(package)
    official_package = Path(official_package)
    mod_ini = package / 'mod.ini'
    if not mod_ini.is_file() or not (official_package / 'mod.ini').is_file():
        return []
    if not asset_markers:
        return []

    header, sections, crlf = _read_ini(mod_ini)
    _off_header, official_sections, _off_crlf = _read_ini(official_package / 'mod.ini')
    by_name = {section.name: section for section in sections}
    used_names = set(by_name)
    reports: list[dict] = []

    for replace in [section for section in sections if section.name.startswith('Replace')]:
        asset = _kv(replace, 'target.asset')
        if not asset or not any(marker in asset for marker in asset_markers):
            continue
        official_mesh = official_package / 'meshes' / f'{asset}.mesh'
        if not official_mesh.is_file():
            continue
        relative_mesh = f'meshes/{asset}.mesh'
        destination = package / relative_mesh
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.is_file():
            shutil.copyfile(official_mesh, destination)

        serial = len(reports)
        mesh_section_name = f'MeshVanillaBase_{serial}'
        while mesh_section_name in used_names:
            serial += 1
            mesh_section_name = f'MeshVanillaBase_{serial}'
        mesh_lines = [f'path={relative_mesh}']
        source_section = _official_mesh_section(official_sections, f'{asset}.mesh')
        if source_section is not None:
            for key in ('source', 'asset'):
                value = _kv(source_section, key)
                if value:
                    mesh_lines.append(f'{key}={value}')
        sections.append(_Section(mesh_section_name, mesh_lines))
        used_names.add(mesh_section_name)

        part_names = [
            item.strip()
            for item in (_kv(replace, 'parts') or '').split(',')
            if item.strip()
        ]
        part_section_name = f'PartVanillaBase_{serial}'
        while part_section_name in used_names:
            serial += 1
            part_section_name = f'PartVanillaBase_{serial}'
        part_lines = [f'mesh={mesh_section_name}', 'visible=1', 'material_slot=0']
        material = _default_material(by_name, part_names)
        if material:
            part_lines.append(f'material={material}')
        sections.append(_Section(part_section_name, part_lines))
        used_names.add(part_section_name)

        _set_kv(replace, 'parts', ','.join([part_section_name, *part_names]))
        reports.append({
            'target': asset,
            'part': part_section_name,
            'material': material,
            'torn_off_material': not bool(material),
        })

    if reports:
        _write_ini(mod_ini, header, sections, crlf)
    return reports
