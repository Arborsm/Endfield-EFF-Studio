"""efmi.* methods: directory detection, scanning, inspect, conversion jobs."""
from __future__ import annotations

import re
import sys
from pathlib import Path

from studio.core.characters import auto_detect_character, load_mod_profile
from studio.core.mod_library.efmi_scan import detect_efmi_mods_dirs, scan_efmi_mods_dir
from studio.i18n import tr
from studio.server.context import ServerContext
from studio.server.rpc import invalid_params


def _cli_command(ctx: ServerContext) -> list[str]:
    if getattr(sys, 'frozen', False):
        exe_dir = Path(sys.executable).resolve().parent
        for name in ('efmi2eff-cli.exe', 'efmi-converter-cli.exe', 'efmi2eff-cli', 'efmi-converter-cli'):
            candidate = exe_dir / name
            if candidate.is_file():
                return [str(candidate)]
    return [sys.executable, str(ctx.resource_root / 'studio' / 'cli' / 'convert.py')]


def build_convert_command(ctx: ServerContext, opts: dict) -> list[str]:
    """Build the conversion CLI command. Mirrors the legacy GUI builder
    flag-for-flag; options arrive as structured JSON instead of widgets."""
    mod_dir = str(opts.get('modDir') or '').strip()
    if not mod_dir:
        raise invalid_params('efmi.convert requires "modDir"')
    cmd = [*_cli_command(ctx), '--mod', mod_dir, '--lods', str(opts.get('lods') or '0,1,2,3'), '--yes', '--non-interactive']
    if opts.get('character'):
        cmd += ['--character', str(opts['character'])]
    if opts.get('eff'):
        cmd += ['--eff', str(opts['eff'])]
    if opts.get('out'):
        cmd += ['--out', str(opts['out'])]
    install_dir = str(opts.get('installDir') or '').strip()
    if install_dir:
        cmd += ['--install', install_dir]
    settings = ctx.settings()
    blender = opts.get('blender') or settings.get('blender_path')
    game = opts.get('game') or settings.get('game_dir')
    if blender:
        cmd += ['--blender', str(blender)]
    if game:
        cmd += ['--game', str(game)]
    animestudio = opts.get('animestudio') or settings.get('animestudio_path')
    eff_addon = opts.get('eff_addon') or settings.get('eff_addon_path')
    if animestudio:
        cmd += ['--animestudio', str(animestudio)]
    if eff_addon:
        cmd += ['--eff-addon', str(eff_addon)]
    if opts.get('switches') is False:
        cmd.append('--no-switches')
    if opts.get('colors') is False:
        cmd.append('--no-colors')
    if opts.get('ttl') is False:
        cmd.append('--no-ttl')
    if str(opts.get('physics') or 'off') == 'inherit':
        cmd += ['--physics', 'inherit']
    if opts.get('audit'):
        cmd.append('--audit')
    max_tex = int(opts.get('maxTextureSize') or 0)
    if max_tex != 0:
        cmd += ['--max-texture-size', str(max_tex)]
    if opts.get('allowDownload') is False:
        cmd.append('--no-download')
    if opts.get('profile'):
        cmd += ['--profile', str(opts['profile'])]
    if opts.get('dryRun'):
        cmd.append('--dry-run')
    return cmd


def _clean_part_name(mesh_name: str, cid: int) -> str:
    name = re.sub(r'^Component\d+_', '', str(mesh_name or ''), flags=re.IGNORECASE)
    name = re.sub(r'^CommandList_Draw_', '', name, flags=re.IGNORECASE)
    name = re.sub(r'^[0-9a-f]{6,10}-\d+-[0-9._]*', '', name, flags=re.IGNORECASE)
    name = re.sub(r'^_+copy$|_copy$', '', name, flags=re.IGNORECASE)
    name = re.sub(r'\.\d+$', '', name).strip('_- ')
    if not name or name.lower() in ('copy', 'mesh', 'draw'):
        return tr('workers.inspect.component_fallback', cid=cid)
    return name[:22]


def inspect_mod(mod_dir: Path) -> dict:
    """Qt-free port of the legacy ModInspectWorker analysis."""
    import studio.pipeline.efmi.parser as recon
    from studio.core.effkeys import resolve_default_eff_keys

    parsed = recon.parse_mod(mod_dir)
    total_draws = sum(len(c.draws) for c in parsed.components.values())
    ttl_draws = sum(1 for c in parsed.components.values() for d in c.draws if d.ttl)

    color_vars: set[str] = set()
    var_parts: dict[str, list[str]] = {}
    var_has_ttl: dict[str, bool] = {}
    var_values_seen: dict[str, set[int]] = {}
    cond_var_re = re.compile(r'(\$\w+)\s*==\s*(-?\d+)')

    for cid, c in parsed.components.items():
        for d in c.draws:
            part = _clean_part_name(d.mesh_name, cid)
            for cb in d.color_bindings:
                var = str(cb.get('variable') or '')
                if var:
                    color_vars.add(var)
                    lst = var_parts.setdefault(var, [])
                    if part not in lst:
                        lst.append(part)
                    try:
                        var_values_seen.setdefault(var, set()).add(int(cb.get('value', 0)))
                    except Exception:
                        pass
            for cond in d.conditions:
                if 'efmittl' in cond.lower() or '$ttl_' in cond.lower():
                    continue
                for m in cond_var_re.finditer(cond):
                    var = m.group(1)
                    val = int(m.group(2))
                    lst = var_parts.setdefault(var, [])
                    if part not in lst:
                        lst.append(part)
                    if d.ttl:
                        var_has_ttl[var] = True
                    var_values_seen.setdefault(var, set()).add(val)

    switches: list[dict] = []
    seen_vars: set[str] = set()
    for var, meta in parsed.key_swaps.items():
        seen_vars.add(var)
        vals = [int(v) for v in (meta.get('values') or []) if isinstance(v, (int, float))]
        for v in sorted(var_values_seen.get(var, ())):
            if v not in vals:
                vals.append(v)
        if len(vals) < 2:
            vals = [0, 1]
        is_color = var in color_vars or 'color' in var.lower()
        parts = var_parts.get(var, [])
        hint_bits = []
        if is_color:
            hint_bits.append(tr('workers.inspect.color_levels', count=len(vals)))
        else:
            hint_bits.append(tr('workers.inspect.switch_levels', count=len(vals)))
        if var_has_ttl.get(var):
            hint_bits.append(tr('workers.inspect.ttl_transparent'))
        if parts:
            shown = ' / '.join(parts[:2]) + (tr('workers.inspect.parts_more', count=len(parts)) if len(parts) > 2 else '')
            hint_bits.append(shown)
        switches.append({
            'variable': var,
            'source_key': meta.get('key', ''),
            'values': vals,
            'default_val': int(parsed.defaults.get(var, vals[0] if vals else 0)),
            'is_color': is_color,
            'hint': ' · '.join(hint_bits),
        })

    for var in sorted(color_vars):
        if var not in seen_vars:
            vals = sorted(var_values_seen.get(var, {0, 1}))
            parts = var_parts.get(var, [])
            shown = ' / '.join(parts[:2]) if parts else ''
            switches.append({
                'variable': var,
                'source_key': '',
                'values': vals,
                'default_val': int(parsed.defaults.get(var, 0)),
                'is_color': True,
                'hint': tr('workers.inspect.color_levels', count=len(vals)) + (f' · {shown}' if shown else ''),
            })

    resolve_default_eff_keys(switches)
    det_char, det_reason = auto_detect_character(None, mod_dir, parsed=parsed)
    profile, profile_path = load_mod_profile(None, mod_dir)
    return {
        'ok': True,
        'ini_name': parsed.ini_path.name,
        'format': 'raw XXMI' if getattr(parsed, 'raw_xxmi', False) else 'EFMI',
        'components': len(parsed.components),
        'draws': total_draws,
        'ttl_draws': ttl_draws,
        'switches': switches,
        'color_vars': sorted(color_vars),
        'detected_character': det_char,
        'detected_reason': det_reason,
        'profile': profile,
        'profile_path': str(profile_path) if profile_path else '',
    }


def register(registry: dict) -> None:

    def efmi_detect_dirs(ctx: ServerContext, params):
        return {'dirs': detect_efmi_mods_dirs(ctx.data_root)}

    def efmi_scan(ctx: ServerContext, params):
        params = params if isinstance(params, dict) else {}
        base = params.get('dir')
        if not base:
            settings = ctx.settings()
            base = settings.get('efmi_mods_dir')
        if not base:
            base = str(ctx.data_root / 'inputs' / 'efmi-mods')
        mods = scan_efmi_mods_dir(Path(str(base)))
        root_id = ctx.roots.register_dynamic('efmi', str(base)) if Path(str(base)).is_dir() else None
        return {'dir': str(base), 'rootId': root_id, 'mods': mods}

    def efmi_inspect(ctx: ServerContext, params):
        mod_dir = (params or {}).get('modDir') if isinstance(params, dict) else None
        if not mod_dir:
            raise invalid_params('efmi.inspect requires "modDir"')
        mod_path = Path(str(mod_dir))
        if not mod_path.is_dir():
            raise invalid_params(f'mod directory not found: {mod_path}')
        with ctx.lock_for(f'inspect:{mod_path}'):
            try:
                result = inspect_mod(mod_path)
            except Exception as exc:
                return {'ok': False, 'error': str(exc), 'modDir': str(mod_path)}
        result['modDir'] = str(mod_path)
        # Expose the mod directory for preview images etc.
        root_id = ctx.register_dynamic_root('efmi', mod_path if _is_single_mod(result) else mod_path.parent)
        result['rootId'] = root_id
        return result

    def efmi_convert(ctx: ServerContext, params):
        if not isinstance(params, dict):
            raise invalid_params('efmi.convert expects an object')
        cmd = build_convert_command(ctx, params)
        if params.get('dryRun'):
            # Dry run: generate the exact command without spawning anything.
            return {'command': cmd, 'dryRun': True}
        label = Path(str(params.get('modDir') or 'mod')).name
        job = ctx.jobs.start('convert', cmd, cwd=ctx.resource_root, label=label)
        return {'jobId': job.id}

    def efmi_prepare_paths(ctx: ServerContext, params):
        """Classify and extract dropped/picked EFMI folders or archives, auto-detecting characters."""
        if not isinstance(params, dict) or not isinstance(params.get('paths'), list):
            raise invalid_params('efmi.preparePaths requires a "paths" list')
        from studio.core.mod_library.drop import classify_and_prepare_drop
        staging_root = ctx.data_root / 'work' / 'dropped-efmi'
        staging_root.mkdir(parents=True, exist_ok=True)
        items: list[dict] = []
        eff_paths: list[str] = []
        unknown: list[str] = []
        for raw in params['paths']:
            src = Path(str(raw))
            if not src.exists():
                unknown.append(str(raw))
                continue
            try:
                kind, targets = classify_and_prepare_drop(src, staging_root)
            except Exception as exc:  # noqa: BLE001 - per-path isolation
                unknown.append(f'{src.name} ({exc})')
                continue
            if kind == 'eff':
                eff_paths.extend(str(t) for t in (targets or [src]))
            elif kind == 'efmi':
                for mod_dir in targets:
                    dpath = Path(mod_dir)
                    try:
                        det, reason = auto_detect_character(None, dpath)
                    except Exception:
                        det, reason = None, ''
                    items.append({
                        'path': str(dpath),
                        'name': dpath.name,
                        'character': det or '',
                        'reason': reason or '',
                    })
            else:
                unknown.append(str(src))
        return {'items': items, 'effPaths': eff_paths, 'unknown': unknown}

    registry['efmi.detectDirs'] = efmi_detect_dirs
    registry['efmi.scan'] = efmi_scan
    registry['efmi.inspect'] = efmi_inspect
    registry['efmi.convert'] = efmi_convert
    registry['efmi.preparePaths'] = efmi_prepare_paths


def _is_single_mod(inspect_result: dict) -> bool:
    return bool(inspect_result.get('components'))
