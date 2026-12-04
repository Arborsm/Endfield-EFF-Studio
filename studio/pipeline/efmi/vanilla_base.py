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

__all__ = ['add_vanilla_base']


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
