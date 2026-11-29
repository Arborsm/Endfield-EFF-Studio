"""viewer.* methods: Format-3 package description for the EFF viewer.

``viewer.describe`` parses mod.ini plus every mesh/material resource header
and returns a normalized package model. Geometry decoding stays in the
frontend — the backend only exposes byte ranges ({rootId, relativePath} plus
authorOffset/authorLength) so the webview can Range-read exactly the author
EFFMESH snapshot through studiofs.
"""
from __future__ import annotations

import re
from pathlib import Path

from studio.core.effres import EffresError, read_material_resource, read_mesh_resource_meta
from studio.server.context import ServerContext
from studio.server.rpc import invalid_params

_CONTROL_WORDS = {'if', 'elif', 'else', 'endif', 'ifdef', 'ifndef'}


def parse_package_ini(path: Path) -> dict[str, dict[str, str]]:
    """Parse a package ini with upstream-style conditional stripping.

    Sections inside `if`/`endif` control blocks are skipped (the viewer shows
    the unconditional package structure; expression evaluation happens in the
    frontend). Duplicate-key tolerant, case-preserving.
    """
    sections: dict[str, dict[str, str]] = {}
    cur: str | None = None
    conditional_depth = 0
    for raw in path.read_text(encoding='utf-8', errors='replace').splitlines():
        s = raw.strip()
        if not s or s.startswith(';'):
            continue
        word = s.split(None, 1)[0].lower() if ' ' in s or not s.startswith('[') else ''
        first = s.split(None, 1)[0].lower() if s else ''
        if first in ('if', 'ifdef', 'ifndef'):
            conditional_depth += 1
            continue
        if first == 'endif':
            conditional_depth = max(0, conditional_depth - 1)
            continue
        if first in ('elif', 'else'):
            continue
        if conditional_depth:
            continue
        m = re.fullmatch(r'\[(.+)\]', s)
        if m:
            cur = m.group(1)
            sections.setdefault(cur, {})
            continue
        if cur is not None and '=' in s:
            key, value = s.split('=', 1)
            sections[cur][key.strip()] = value.strip()
    return sections


def _parse_constants(fields: dict[str, str]) -> dict:
    constants = {}
    for raw_key, raw_value in fields.items():
        persist = False
        key = raw_key
        if key.lower().startswith('persist '):
            persist = True
            key = key.split(None, 1)[1].strip()
        if not key.startswith('$'):
            continue
        try:
            value: float | int = int(raw_value)
        except ValueError:
            try:
                value = float(raw_value)
            except ValueError:
                value = 0
        constants[key] = {'value': value, 'persist': persist}
    return constants


def _csv_ints(raw: str) -> list[int]:
    out = []
    for piece in raw.split(','):
        piece = piece.strip()
        if not piece:
            continue
        try:
            out.append(int(piece))
        except ValueError:
            pass
    return out


def describe_package(pkg_dir: Path) -> dict:
    pkg_dir = Path(pkg_dir).resolve()
    ini_path = pkg_dir / 'mod.ini'
    if not ini_path.is_file():
        raise invalid_params(f'mod.ini not found in {pkg_dir}')
    sections = parse_package_ini(ini_path)

    mod = sections.get('Mod', {})
    textures = {}
    materials = {}
    meshes = {}
    parts = {}
    replaces = {}
    key_switches = []
    shape_controls = []

    for section, fields in sections.items():
        if section.startswith('Texture'):
            textures[section] = {
                'dds': fields.get('dds', ''),
                'linear': fields.get('linear', 'true').lower() not in ('false', '0'),
                'filter': fields.get('filter', ''),
                'wrap': fields.get('wrap', ''),
                'aniso': fields.get('aniso', ''),
                'mipBias': fields.get('mip_bias', ''),
                'sourceAsset': fields.get('source.asset', ''),
            }
        elif section.startswith('Material'):
            bindings = {k[len('texture.'):]: v for k, v in fields.items() if k.startswith('texture.')}
            materials[section] = {
                'path': fields.get('path', ''),
                'sourcePath': fields.get('source.path', ''),
                'textureBindings': bindings,
            }
        elif section.startswith('Mesh_'):
            meshes[section] = {'path': fields.get('path', '')}
        elif section.startswith('Part'):
            parts[section[len('Part'):]] = {
                'mesh': fields.get('mesh', ''),
                'visible': fields.get('visible', ''),
                'materialSlot': fields.get('material_slot', ''),
                'material': fields.get('material', ''),
            }
        elif section.startswith('Replace'):
            replaces[section[len('Replace'):]] = {
                'targetAsset': fields.get('target.asset', ''),
                'targetPath': fields.get('target.path', ''),
                'parts': [p.strip() for p in fields.get('parts', '').split(',') if p.strip()],
                'handling': fields.get('handling', ''),
            }
        elif section.startswith('KeySwitch'):
            variable = ''
            values: list[int] = []
            for key, value in fields.items():
                if key.startswith('$'):
                    variable = key
                    values = _csv_ints(value)
            key_switches.append({
                'section': section,
                'key': fields.get('key', ''),
                'type': fields.get('type', 'cycle'),
                'variable': variable,
                'values': values,
                'label': fields.get('label', ''),
            })
        elif section.startswith('ShapeControl'):
            shape_controls.append({
                'section': section,
                'variable': next((k for k in fields if k.startswith('$')), ''),
                'label': fields.get('label', ''),
                'min': fields.get('min', '0'),
                'max': fields.get('max', '1'),
            })

    # Mesh resource metadata: envelope + payload ranges, no geometry decode.
    mesh_meta = {}
    for mesh_key, mesh_info in meshes.items():
        rel = mesh_info.get('path') or ''
        if not rel:
            continue
        mesh_path = (pkg_dir / rel).resolve()
        try:
            mesh_path.relative_to(pkg_dir)
        except ValueError:
            continue
        if not mesh_path.is_file():
            mesh_meta[mesh_key] = {'error': 'missing', 'path': rel}
            continue
        try:
            meta = read_mesh_resource_meta(mesh_path)
            mesh_meta[mesh_key] = {
                'path': rel,
                'part': meta.part,
                'vertexCount': meta.vertex_count,
                'indexCount': meta.index_count,
                'shapeNames': meta.shape_names,
                'boneCount': len(meta.bone_paths),
                'authorOffset': meta.author_offset,
                'authorLength': meta.author_bytes,
                'authorHash': meta.author_hash,
                'material': meta.material,
            }
        except EffresError as exc:
            mesh_meta[mesh_key] = {'error': str(exc)[:120], 'path': rel}

    # Material EFFMAT payloads are small — inline them so the frontend does
    # not need a second round-trip per material.
    material_payloads = {}
    for mat_key, mat_info in materials.items():
        rel = mat_info.get('path') or ''
        if not rel:
            continue
        mat_path = (pkg_dir / rel).resolve()
        try:
            mat_path.relative_to(pkg_dir)
        except ValueError:
            continue
        if not mat_path.is_file():
            continue
        try:
            material_payloads[mat_key] = read_material_resource(mat_path).effmat_text
        except EffresError:
            pass

    state_ini = None
    state_path = pkg_dir / 'state.ini'
    if state_path.is_file():
        try:
            state_ini = {
                key.strip(): value.strip()
                for key, value in (
                    line.split('=', 1)
                    for line in state_path.read_text(encoding='utf-8', errors='replace').splitlines()
                    if '=' in line and not line.strip().startswith((';', '['))
                )
            }
        except Exception:
            state_ini = None

    return {
        'id': mod.get('id', pkg_dir.name),
        'format': mod.get('format', ''),
        'keySwitchEnabled': mod.get('key_switch_enabled', '1').lower() not in ('0', 'false'),
        'constants': _parse_constants(sections.get('Constants', {})),
        'textures': textures,
        'materials': materials,
        'materialPayloads': material_payloads,
        'meshes': meshes,
        'meshMeta': mesh_meta,
        'parts': parts,
        'replaces': replaces,
        'keySwitches': key_switches,
        'shapeControls': shape_controls,
        'stateIni': state_ini,
    }


def register(registry: dict) -> None:

    def viewer_describe(ctx: ServerContext, params):
        if not isinstance(params, dict):
            raise invalid_params('viewer.describe expects an object')
        # Accept either an explicit package path or a library reference.
        raw_path = str(params.get('path') or '').strip()
        if raw_path:
            pkg_dir = Path(raw_path)
        else:
            folder = str(params.get('folder') or '')
            in_mods = bool(params.get('inMods', True))
            if not folder or '/' in folder or '\\' in folder:
                raise invalid_params('viewer.describe requires "path" or a simple "folder"')
            from studio.server.methods.library import _plugin_dir
            plugin = _plugin_dir(ctx, params)
            pkg_dir = plugin / ('mods' if in_mods else 'mod_library') / folder
        pkg_dir = pkg_dir.resolve()
        if not pkg_dir.is_dir():
            raise invalid_params(f'package directory not found: {pkg_dir}')
        model = describe_package(pkg_dir)
        # Expose the whole package as a dynamic root so the frontend can
        # Range-read mesh snapshots and texture payloads.
        root_id = ctx.register_dynamic_root('viewer-pkg', pkg_dir)
        model['rootId'] = root_id
        model['packageDir'] = str(pkg_dir)
        model['toonTextures'] = _resolve_toon_textures(ctx, model)
        return model

    def viewer_texture(ctx: ServerContext, params):
        """Transcode one package DDS to a cached PNG and return its fs ref.

        texconv handles every BCn flavor the game ships; the cache key ties
        the source path+size+mtime so a re-export invalidates stale PNGs.
        Transcoding is fast enough per-file (<200ms typical) that a sync
        worker-thread call beats job machinery here; the frontend lazy-loads
        textures individually anyway.
        """
        if not isinstance(params, dict):
            raise invalid_params('viewer.texture expects an object')
        pkg_dir_raw = str(params.get('packageDir') or '').strip()
        rel = str(params.get('dds') or '').strip()
        if not pkg_dir_raw or not rel:
            raise invalid_params('viewer.texture requires "packageDir" and "dds"')
        pkg_dir = Path(pkg_dir_raw).resolve()
        src = (pkg_dir / rel).resolve()
        try:
            src.relative_to(pkg_dir)
        except ValueError:
            raise invalid_params('dds path escapes the package')
        if not src.is_file():
            raise invalid_params(f'dds not found: {rel}')

        import hashlib
        stat = src.stat()
        key = hashlib.md5(f'{src}|{stat.st_size}|{int(stat.st_mtime)}'.encode('utf-8'), usedforsecurity=False).hexdigest()[:20]
        cache_dir = ctx.data_root / 'work' / 'viewer-tex'
        cache_dir.mkdir(parents=True, exist_ok=True)
        out = cache_dir / f'{key}.png'
        if not out.is_file():
            from studio.core.texture_optimizer import find_texconv
            texconv = find_texconv(ctx.data_root)
            if not texconv:
                raise invalid_params('texconv.exe not found; install shared tools from the deps page')
            import subprocess
            cp = subprocess.run(
                [str(texconv), '-o', str(cache_dir), '-ft', 'png', '-y', str(src)],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
            produced = cache_dir / (src.stem + '.png')
            if cp.returncode != 0 or not produced.is_file():
                raise invalid_params(f'texconv failed for {rel}: {cp.stdout.decode("utf-8", "replace")[-160:]}')
            produced.replace(out)
        root_id = ctx.register_dynamic_root('viewer-texcache', cache_dir)
        return {'rootId': root_id, 'relativePath': out.name, 'cached': True}

    def viewer_clips(ctx: ServerContext, params):
        """List Warfarin animation clips for a character.

        Warfarin clip .bin files are GLB containers (verified upstream); the
        frontend consumes them with GLTFLoader over studiofs. Character keys
        look like chr_0035_liino — the caller passes the character hint from
        the package's source assets and we match the key suffix.
        """
        if not isinstance(params, dict):
            raise invalid_params('viewer.clips expects an object')
        character = str(params.get('character') or '').strip().lower()
        root = ctx.resource_root / 'inputs' / 'warfarin'
        if not root.is_dir():
            return {'characters': [], 'clips': [], 'rootId': None}
        characters = sorted(p.name for p in root.iterdir() if p.is_dir() and (p / 'clips.json').is_file())
        if not character:
            return {'characters': characters, 'clips': [], 'rootId': None}
        match = next((c for c in characters if c.lower().endswith('_' + character) or character in c.lower()), None)
        if not match:
            return {'characters': characters, 'clips': [], 'rootId': None, 'matched': None}
        import json as jsonlib
        entries = jsonlib.loads((root / match / 'clips.json').read_text(encoding='utf-8'))
        clips_dir = root / match / 'clips'
        root_id = ctx.register_dynamic_root('warfarin-clips', clips_dir) if clips_dir.is_dir() else None
        clips = [
            {
                'file': c.get('file', ''),
                'name': c.get('name', ''),
                'source': c.get('source', ''),
                'duration': c.get('duration', 0),
                'loop': bool(c.get('loop')),
                'rootId': root_id,
            }
            for c in entries
        ]
        return {'characters': characters, 'matched': match, 'clips': clips, 'rootId': root_id}

    registry['viewer.describe'] = viewer_describe
    registry['viewer.texture'] = viewer_texture
    registry['viewer.clips'] = viewer_clips


def _parse_ini_sections(text: str) -> dict:
    sections: dict = {}
    current = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith('[') and stripped.endswith(']'):
            current = stripped[1:-1]
            sections.setdefault(current, {})
        elif current and '=' in stripped:
            key, _, value = stripped.partition('=')
            sections[current][key.strip()] = value.strip()
    return sections


def _resolve_toon_textures(ctx: ServerContext, model: dict) -> dict:
    """Map each material's toon texture slots (_DiffRampMap/_SDFLightmap/...) to
    character-source PNGs.

    Verified chain (2026-03): the EFFMAT payload embeds EFF_MATERIAL_IMPORT
    JSON whose m_TexEnvs array names each slot, while patch entries
    `{"field":"$.m_SavedProperties.m_TexEnvs[N].second.m_Texture","asset":NAME}`
    bind slot indices to asset names — and the asset name IS the PNG filename
    under `<chr>/textures/<asset>.png` in the character source. Ramp/SDF/LUT
    textures never ship inside export packages; they are game-common resources
    kept in inputs/eff-character-sources.
    """
    import json as _json
    import re as _re
    payloads = model.get('materialPayloads') or {}
    actor = ''
    for payload in payloads.values():
        m = _re.search(r'source=assets/beyond/arts/entity/actor/[^/]+/([^/]+)/', payload or '')
        if m:
            actor = m.group(1)
            break
    if not actor:
        return {}
    candidates = []
    roots = [ctx.data_root / 'inputs' / 'eff-character-sources']
    resource_root = getattr(ctx, 'resource_root', None)
    if resource_root:
        roots.append(Path(resource_root) / 'inputs' / 'eff-character-sources')
    for base in roots:
        if base.is_dir():
            candidates.extend(sorted(base.glob(f'chr_*_{actor}*_postmodel.eff')))
            candidates.extend(sorted(base.glob(f'chr_*_{actor}*.eff')))
    src_dir = next((c for c in candidates if (c / 'textures').is_dir()), None)
    if src_dir is None:
        return {}
    root_id = ctx.register_dynamic_root('viewer-charsrc', src_dir)
    interesting = {'_DiffRampMap', '_SpecRampMap', '_SDFLightmap', '_SDFMask', '_ShadowLutTex', '_HighlightMap', '_OutlineMask'}
    out: dict = {}
    for mat_key, payload in payloads.items():
        if not payload or 'EFF_MATERIAL_IMPORT' not in payload:
            continue
        m = _re.search(r';EFF_MATERIAL_IMPORT=(\{.*?\})\s*?$', payload, _re.S)
        if not m:
            continue
        try:
            doc = _json.loads(m.group(1))
        except ValueError:
            continue
        value = doc.get('value') or {}
        props = value.get('m_SavedProperties') or {}
        texenvs = props.get('m_TexEnvs') or []
        slot_names = {}
        for idx, env in enumerate(texenvs):
            first = env.get('first') if isinstance(env, dict) else None
            if isinstance(first, str):
                slot_names[idx] = first
        patches = doc.get('texturePatches') or doc.get('patches') or []
        # patches may live at top level under various key spellings; fall back
        # to scanning every list of dicts with a field/path/asset shape.
        if not patches:
            for v in doc.values():
                if isinstance(v, list) and v and isinstance(v[0], dict) and 'field' in v[0]:
                    patches = v
                    break
        slot_assets = {}
        for patch in patches:
            field = str(patch.get('field', ''))
            pm = _re.match(r'\$\.m_SavedProperties\.m_TexEnvs\[(\d+)\]\.second\.m_Texture', field)
            if pm and patch.get('asset'):
                slot_assets[int(pm.group(1))] = str(patch['asset'])
        slots: dict = {}
        for idx, asset in slot_assets.items():
            slot = slot_names.get(idx, '')
            if slot not in interesting:
                continue
            rel = f'textures/{asset}.png'
            if (src_dir / rel).is_file():
                slots[slot] = {'rootId': root_id, 'relativePath': rel, 'ref': asset}
        if slots:
            out[mat_key] = slots
    return out
