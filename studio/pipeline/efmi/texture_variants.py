"""Turn EFMI texture-resource selectors into EFF material/part variants.

Some EFMI mods bind a whole texture per key-swap value:

    [TextureOverride_Texture2]
    hash = 7b37ece8
    if $acc == 0
    this = Resource_Texture2
    elif $acc == 1
    this = Resource_Texture2_2
    ...
    endif

EFF has no global texture replacement, so the equivalent is: one material
clone (and one Part clone) per selector value, gated by the exported switch.
The texture selectors are resolved before the Blender export
(``texture_hash.resolve_texture_sections``); this module edits the finished
``mod.ini`` because the Blender-side material override path only carries one
image per property.
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from studio.core.effkeys import validate_eff_key
from studio.pipeline.efmi.keymap import normalize_key_token, split_key_chord

RESERVED_KEYS = {
    'F9', 'F10', 'F11', 'F12', 'INSERT', 'INS', 'HOME', 'END', 'ESCAPE', 'ESC',
    'PRINTSCREEN', 'ALT+F4',
}
FALLBACK_KEYS = (
    [f'CTRL+SHIFT+{i}' for i in range(1, 10)]
    + [f'CTRL+ALT+{i}' for i in range(1, 10)]
    + [f'CTRL+SHIFT+{c}' for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ']
    + [f'CTRL+ALT+{c}' for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ']
    + [f'ALT+{i}' for i in range(1, 10)]
    + [f'F{i}' for i in range(4, 9)]
)


@dataclass
class Section:
    name: str
    lines: list[str] = field(default_factory=list)


def _read_sections(path: Path) -> tuple[list[str], list[Section]]:
    header: list[str] = []
    sections: list[Section] = []
    current: Section | None = None
    for raw in path.read_text(encoding='utf-8-sig').splitlines():
        match = re.fullmatch(r'\[([^\]]+)\]', raw.strip())
        if match:
            current = Section(match.group(1))
            sections.append(current)
        elif current is None:
            header.append(raw)
        else:
            current.lines.append(raw)
    return header, sections


def _write_sections(path: Path, header: list[str], sections: list[Section]) -> None:
    out = list(header)
    for section in sections:
        out.append(f'[{section.name}]')
        out.extend(section.lines)
    text = '\n'.join(out).rstrip('\n') + '\n'
    path.write_text(text, encoding='utf-8')


def _section(sections: list[Section], name: str) -> Section | None:
    for section in sections:
        if section.name == name:
            return section
    return None


def _kv(section: Section, key: str) -> str | None:
    for line in section.lines:
        match = re.fullmatch(re.escape(key) + r'\s*=\s*(.*)', line.strip())
        if match:
            return match.group(1).strip()
    return None


def _set_kv(section: Section, key: str, value: str) -> None:
    pattern = re.compile(r'^' + re.escape(key) + r'\s*=')
    for index, line in enumerate(section.lines):
        if pattern.match(line.strip()):
            section.lines[index] = f'{key}={value}'
            return
    section.lines.append(f'{key}={value}')


def _official_texture_sources(package: Path) -> dict[str, dict[str, str]]:
    """Map official Texture section -> its game logical source + sampling."""
    result: dict[str, dict[str, str]] = {}
    ini = package / 'mod.ini'
    if not ini.is_file():
        return result
    try:
        _header, sections = _read_sections(ini)
    except OSError:
        return result
    for section in sections:
        if not section.name.startswith('Texture'):
            continue
        source = _kv(section, 'source') or _kv(section, 'source.path')
        asset = _kv(section, 'name') or _kv(section, 'source.asset')
        if not source or not asset:
            continue
        result[section.name] = {
            'source': source, 'asset': asset,
            'linear': _kv(section, 'linear') or 'false',
            'filter': _kv(section, 'filter') or '1',
            'wrap': _kv(section, 'wrap') or '0',
            'aniso': _kv(section, 'aniso') or '1',
            'mip_bias': _kv(section, 'mip_bias') or '0.0',
        }
    return result


def _official_material_textures(package: Path) -> dict[str, dict[str, str]]:
    """material name -> {texture property: texture section}"""
    result: dict[str, dict[str, str]] = {}
    materials = package / 'materials'
    if not materials.is_dir():
        return result
    for path in sorted(materials.glob('*.mat')):
        name = ''
        props: dict[str, str] = {}
        try:
            text = path.read_text(encoding='utf-8-sig')
        except OSError:
            continue
        for line in text.splitlines():
            if line.startswith('name='):
                name = line.split('=', 1)[1].strip()
            elif line.startswith('texture.') and '=' in line:
                prop, value = line.split('=', 1)
                props[prop.strip()] = value.strip()
        if name:
            result[name] = props
    return result


def _section_asset(section_name: str) -> str:
    """``TextureT_actor_azrila_cloth_01_D_4`` -> ``T_actor_azrila_cloth_01_D``."""
    asset = section_name[7:] if section_name.lower().startswith('texture') else section_name
    return re.sub(r'_\d+$', '', asset)


def _sanitize(text: str) -> str:
    cleaned = re.sub(r'[^A-Za-z0-9_]+', '_', text).strip('_')
    return cleaned or 'Variant'


def _unique_name(base: str, used: set[str], limit: int = 60) -> str:
    """Truncate to ``limit`` characters and disambiguate against ``used``."""
    candidate = base[:limit]
    serial = 2
    while candidate in used:
        suffix = f'__{serial}'
        candidate = base[:limit - len(suffix)] + suffix
        serial += 1
    used.add(candidate)
    return candidate


def _visible_expression(current: str, switch: str, value: int) -> str:
    term = f'(${switch} == {value})'
    current = (current or '').strip()
    if not current or current == '1':
        return term
    return f'(({current}) && {term})'


def _allocate_key(raw_key: str, used: set[str]) -> str:
    modifiers, key = split_key_chord(raw_key)
    candidate = '+'.join(modifiers + [key]) if key else ''
    valid = validate_eff_key(candidate) if candidate else None
    if valid and valid not in used and valid.upper() not in RESERVED_KEYS:
        used.add(valid)
        return valid
    for fallback in FALLBACK_KEYS:
        if fallback not in used and fallback.upper() not in RESERVED_KEYS:
            used.add(fallback)
            return fallback
    raise RuntimeError('no available EFF fallback switch key')


def apply_texture_variants(package: Path, variants: list[dict], official_package: Path,
                           mod_root: Path) -> list[dict]:
    """Clone materials/parts in ``package/mod.ini`` for every texture selector."""
    if not variants:
        return []
    mod_ini = package / 'mod.ini'
    if not mod_ini.is_file():
        return []
    header, sections = _read_sections(mod_ini)
    official = _official_material_textures(official_package)
    official_textures = _official_texture_sources(official_package)
    if not official:
        return []
    textures_dir = package / 'textures'
    textures_dir.mkdir(exist_ok=True)

    used_switches: set[str] = set()
    for section in sections:
        for line in section.lines:
            match = re.search(r'\$switch(?:_(\d+))?', line)
            if match:
                used_switches.add(match.group(1) or '1')
    numbers = [1] + [int(n) for n in used_switches if n.isdigit()]
    next_number = max(numbers) + 1
    used_keys = {str(_kv(section, 'key') or '').strip() for section in sections
                 if section.name.startswith('KeySwitch')} - {''}
    used_sections = {section.name for section in sections}
    replacements = [section for section in sections if section.name.startswith('Replace')]
    constants = _section(sections, 'Constants')
    reports: list[dict] = []

    for variant in variants:
        section_name = str(variant.get('section') or '')
        variable = str(variant.get('variable') or '')
        values = [int(v) for v in (variant.get('values') or [])]
        default = int(variant.get('default', values[0] if values else 0))
        choices = {int(k): str(v) for k, v in (variant.get('choices') or {}).items()}
        if len(values) < 2:
            continue
        affected = [(name, props) for name, props in official.items()
                    if any(value == section_name for value in props.values())]
        if not affected:
            continue
        switch = '$switch' if next_number == 1 else f'$switch_{next_number}'
        next_number += 1
        key = _allocate_key(str(variant.get('key') or ''), used_keys)
        label = variable.lstrip('$')
        # Existing materials using a candidate official material.
        candidates = {}
        for material in sections:
            if not material.name.startswith('Material') or '__' in material.name:
                continue
            asset = _kv(material, 'source.asset') or ''
            for official_name, props in affected:
                if asset == official_name:
                    prop = next((name for name, value in props.items() if value == section_name), None)
                    if prop:
                        candidates[material.name] = (prop, material)
        if not candidates:
            continue
        texture_sections: dict[int, str] = {}
        for value in values:
            rel = choices.get(value)
            if not rel:
                continue
            source = (mod_root / rel).resolve()
            if not source.is_file():
                reports.append({'variable': variable, 'value': value, 'warning': f'missing texture {rel}'})
                continue
            target_name = f'Texture{_sanitize(Path(rel).stem)}'
            shutil.copyfile(source, textures_dir / f'{_sanitize(Path(rel).stem)}.dds')
            template = official_textures.get(section_name) or {}
            if _section(sections, target_name) is None:
                lines = [f'dds=textures/{_sanitize(Path(rel).stem)}.dds']
                if template:
                    lines += [f"source.path={template['source']}", f"source.asset={template['asset']}",
                              f"linear={template['linear']}", f"filter={template['filter']}",
                              f"wrap={template['wrap']}", f"aniso={template['aniso']}",
                              f"mip_bias={template['mip_bias']}"]
                sections.append(Section(target_name, lines))
            texture_sections[value] = target_name
        if not texture_sections:
            continue
        value_materials: dict[tuple[str, int], str] = {}
        for value, texture_section in sorted(texture_sections.items()):
            for material_name, (prop, material) in candidates.items():
                clone_name = _unique_name(f'{material_name}__{_sanitize(label)}{value}', used_sections, 60)
                clone = Section(clone_name, list(material.lines))
                _set_kv(clone, prop, texture_section)
                sections.append(clone)
                value_materials[(material_name, value)] = clone_name
        # Clone parts that reference a candidate material.
        additions: dict[str, list[str]] = {}
        for part in [s for s in sections if s.name.startswith('Part')]:
            material = _kv(part, 'material') or ''
            if material not in candidates:
                continue
            original_visible = _kv(part, 'visible') or '1'
            base = next((v for v in sorted(texture_sections) if v == default), None)
            if base is None:
                base = sorted(texture_sections)[0]
            _set_kv(part, 'material', value_materials.get((material, base), material))
            _set_kv(part, 'visible', _visible_expression(original_visible, switch.lstrip('$'), base))
            for value in sorted(texture_sections):
                if value == base:
                    continue
                clone_name = _unique_name(f'{part.name}__{_sanitize(label)}{value}', used_sections, 60)
                clone = Section(clone_name, list(part.lines))
                _set_kv(clone, 'material', value_materials[(material, value)])
                _set_kv(clone, 'visible', _visible_expression(original_visible, switch.lstrip('$'), value))
                sections.append(clone)
                additions.setdefault(part.name, []).append(clone_name)
        if not additions:
            continue
        # Register the new parts on the Replace that owns the base parts.
        for replace in replacements:
            parts = _kv(replace, 'parts') or ''
            names = [item.strip() for item in parts.split(',') if item.strip()]
            extra = [name for base, clones in additions.items() if base in names for name in clones]
            if extra:
                _set_kv(replace, 'parts', ','.join(names + extra))
        # KeySwitch + Constants.
        ordered = [default] + [value for value in sorted(texture_sections) if value != default]
        used = _section(sections, 'CommandListProcessToggles')
        indices = [int(m.group(1)) for s in sections if s.name.startswith('KeySwitch')
                   for m in [re.fullmatch(r'KeySwitch(\d+)', s.name)] if m]
        sections.append(Section(f'KeySwitch{max(indices or [0]) + 1}', [
            f'key={key}', 'type=cycle', f'{switch}={",".join(str(v) for v in ordered)}',
            f'label={label}',
        ]))
        if constants is not None:
            constants.lines.append(f'persist {switch}={default}')
        reports.append({'variable': variable, 'switch': switch, 'key': key,
                        'materials': len(candidates), 'parts': sum(len(v) for v in additions.values()),
                        'values': sorted(texture_sections)})
    if not reports:
        return []
    _write_sections(mod_ini, header, sections)
    return reports
