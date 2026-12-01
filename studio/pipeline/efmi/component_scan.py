"""Initial TextureOverride component discovery."""
from __future__ import annotations

import re  # noqa: F401  (used by moved block)

from studio.pipeline.efmi.model import ComponentDef, IniSection


def build_section_map(sections: list[IniSection]) -> dict[str, IniSection]:
    result = {}
    for section in sections:
        result[section.name] = section
        match = re.fullmatch(r'(CommandList|CustomShader)([^\\]+)', section.name, re.I)
        if section.namespace and match:
            qualified = '\\'.join((match[1], section.namespace, match[2]))
            result[qualified.casefold()] = section
    return result


def resolve_section_name(section_map: dict[str, IniSection], name: str) -> IniSection | None:
    """Resolve a run/ref target, including namespaced forms.

    3dmigoto qualifies cross-ini references as `CommandList\\<namespace>\\<Rest>`;
    the target section itself is declared as `[CommandList<Rest>]` (no namespace in
    the header). KatTheDev-style frameworks rely on this indirection for all draws.
    """
    sec = section_map.get(name)
    if sec is not None:
        return sec
    if '\\' not in name:
        return None
    qualified = section_map.get(name.casefold())
    if qualified is not None:
        return qualified
    parts = [p for p in name.split('\\') if p]
    if len(parts) >= 2:
        tail = parts[-1]
        for candidate in ((parts[0] + tail), tail, ''.join(parts)):
            sec = section_map.get(candidate)
            if sec is not None:
                return sec
        matches = [s for key, s in section_map.items()
                   if '\\' not in key and key.lower().endswith(tail.lower())]
        if len(matches) == 1:
            return matches[0]
    return None


def discover_component_entrypoints(sections: list[IniSection]) -> tuple[dict[int, ComponentDef], dict[str, list[int]]]:
    components: dict[int, ComponentDef] = {}
    draw_section_to_cids: dict[str, list[int]] = {}
    comp_id_assign_re = re.compile(r'^\$\\EFMIv1\\component_id\s*=\s*(\d+)', re.IGNORECASE)
    draw_comp_id_re = re.compile(r'^\$draw_component_id\s*=\s*(\d+)', re.IGNORECASE)
    callback_draw_re = re.compile(r'^CommandList\\EFMIv1\\Callback_Component_DrawCustom\s*=\s*(?:ref\s+)?(\S+)', re.IGNORECASE)
    post_run_re = re.compile(r'^post\s+run\s*=\s*(\S+)', re.IGNORECASE)
    cmdlist_ref_re = re.compile(r'^(CommandList\w*)\s*=\s*(?:ref|reference)\s+(\S+)', re.IGNORECASE)
    run_line_re = re.compile(r'^run\s*=\s*(\S+)', re.IGNORECASE)
    lod_entry_re = re.compile(r'TextureOverride_EntryPoint_LOD(\d+)\.([0-9A-Fa-f]{8})_(\d+)(?:_\d+)?', re.IGNORECASE)
    entry_name_re = re.compile(r'TextureOverrideEntry\d+(?:_\d+)?', re.IGNORECASE)
    numbered_name_re = re.compile(r'TextureOverride\d+', re.IGNORECASE)
    draw_probe_re = re.compile(r'drawindexed', re.IGNORECASE)
    section_map = build_section_map(sections)

    def cid_from_assigns(section: IniSection) -> int | None:
        for raw in section.lines:
            cm = comp_id_assign_re.match(raw.strip())
            if cm:
                return int(cm.group(1))
        for raw in section.lines:
            cm = draw_comp_id_re.match(raw.strip())
            if cm:
                return int(cm.group(1))
        return None

    def has_draw_lines(sec: IniSection) -> bool:
        return any(draw_probe_re.search(raw) for raw in sec.lines)

    def register_draw_sections(section: IniSection, cid: int, var_refs: dict[str, str] | None = None, depth: int = 0) -> None:
        """Map draw sections referenced by this entry point to the component id."""
        for raw in section.lines:
            cbm = callback_draw_re.match(raw.strip())
            target_name = cbm.group(1) if cbm else None
            if target_name is None:
                rm = re.match(r'^run\s*=\s*(CommandList_Draw_\S+)', raw.strip(), re.IGNORECASE)
                if rm:
                    target_name = rm.group(1)
            if target_name is None:
                continue
            if var_refs:
                target_name = var_refs.get(target_name, target_name)
            # Dynamic-dispatch mods (e.g. `Callback_Component_DrawCustom = ref CommandList451`
            # where CommandList451 only does `run = CommandList450`, a variable bound per
            # component). Resolve one level of run-indirection to the concrete draw section.
            target_sec = resolve_section_name(section_map, target_name)
            binds_geometry = target_sec is not None and any(
                re.match(r'^\s*(?:ib|vb\d+)\s*=', line, re.I) for line in target_sec.lines
            )
            if target_sec is not None and depth < 3 and not has_draw_lines(target_sec) and not binds_geometry:
                run_targets = [run_line_re.match(r.strip()) for r in target_sec.lines]
                run_targets = [m.group(1) for m in run_targets if m]
                resolved_any = False
                for resolved in run_targets:
                    resolved = (var_refs or {}).get(resolved, resolved)
                    resolved_sec = resolve_section_name(section_map, resolved)
                    if resolved_sec is not None and resolved_sec is not target_sec:
                        register_draw_sections_inlined(resolved_sec, resolved_sec.name, cid, depth + 1)
                        resolved_any = True
                if resolved_any:
                    continue
            lst = draw_section_to_cids.setdefault(target_name, [])
            if cid not in lst:
                lst.append(cid)

    def register_draw_sections_inlined(sec: IniSection, name: str, cid: int, depth: int) -> None:
        if has_draw_lines(sec):
            lst = draw_section_to_cids.setdefault(name, [])
            if cid not in lst:
                lst.append(cid)
            return
        if depth >= 3:
            return
        for raw in sec.lines:
            rm = run_line_re.match(raw.strip())
            if not rm:
                continue
            target = resolve_section_name(section_map, rm.group(1))
            if target is not None and target is not sec:
                register_draw_sections_inlined(target, target.name, cid, depth + 1)

    cid_tier: dict[int, int] = {}

    for section in sections:
        cid: int | None = None
        tier = 0
        m = re.fullmatch(r'TextureOverride_(?:EntryPoint_)?Component(\d+)(_LOD0)?', section.name)
        if m:
            cid = int(m.group(1))
            # The unsuffixed section is the high-detail entry (its match_index_count
            # consistently equals the official LOD0 mesh across mods), while the
            # misleadingly-named `_LOD0` suffix marks the reduced-LOD entry point
            # (lower counts, `$lod_detected = 1`). Treat the suffix as a lower tier so
            # its hash/match values never overwrite the high-detail entry; otherwise
            # bone_slots binds the reduced official LOD palette instead of LOD0.
            if m.group(2):
                tier = 1
            # Honor explicit $\EFMIv1\component_id = N when it differs from the section number
            # (e.g. EntryPoint_Component12 setting component_id = 11 for merged skeleton range 11).
            assigned = cid_from_assigns(section)
            if assigned is not None:
                cid = assigned
        else:
            m_lod = lod_entry_re.fullmatch(section.name)
            if m_lod:
                # LOD entry points use $draw_component_id (or component_id) instead of the
                # section number. Mods that only ship LOD1+/LOD2+ tiers are converted via the
                # best available tier; index-count matching picks the matching official LOD.
                tier = int(m_lod.group(1))
                cid = cid_from_assigns(section)
            elif entry_name_re.fullmatch(section.name):
                # `TextureOverrideEntry<tier>_<idx>` (hand-authored EFMI wrapper): several tier
                # groups may share one component_id as LOD0/LOD1 geometry variants. Keep the
                # lowest tier's draws and match info; the pipeline re-emits it at every LOD.
                m_entry = re.fullmatch(r'TextureOverrideEntry(\d+)(?:_\d+)?', section.name)
                tier = int(m_entry.group(1)) if m_entry else 0
                cid = cid_from_assigns(section)
            elif numbered_name_re.fullmatch(section.name):
                # `TextureOverride<N>` + `post run = CommandListD<N>`: dynamic-dispatch EFMI
                # where the real component setup lives in a post-execution command list.
                for raw in section.lines:
                    pm = post_run_re.match(raw.strip())
                    if not pm:
                        continue
                    post_sec = section_map.get(pm.group(1))
                    if post_sec is None:
                        continue
                    post_cid = cid_from_assigns(post_sec)
                    if post_cid is None:
                        continue
                    var_refs = {}
                    for praw in post_sec.lines:
                        vm = cmdlist_ref_re.match(praw.strip())
                        if vm:
                            var_refs[vm.group(1)] = vm.group(2)
                    comp = components.setdefault(post_cid, ComponentDef(post_cid))
                    incoming_mc = None
                    if 'match_index_count' in section.kv:
                        try:
                            incoming_mc = int(section.kv['match_index_count'])
                        except ValueError:
                            incoming_mc = None
                    # Dynamic-dispatch mods list LOD0 and LOD1+ as separate numbered
                    # TextureOverride<N> entries targeting the same component_id.
                    # Keep the highest-detail (largest match_index_count) entry so
                    # LOD1 never clobbers LOD0's hash/index-count fingerprint.
                    if comp.match_index_count is not None and incoming_mc is not None and incoming_mc < comp.match_index_count:
                        cid = None
                        continue
                    comp.hash = section.kv.get('hash') or comp.hash
                    for attr, key in [
                        ('match_index_count', 'match_index_count'),
                        ('match_first_index', 'match_first_index'),
                        ('match_first_vertex', 'match_first_vertex'),
                    ]:
                        if key in section.kv:
                            try:
                                setattr(comp, attr, int(section.kv[key]))
                            except ValueError:
                                pass
                    register_draw_sections(post_sec, post_cid, var_refs)
                    cid = None  # handled above; skip the generic registration below
                continue
        if cid is None:
            continue
        previous_tier = cid_tier.get(cid)
        if previous_tier is not None and tier > previous_tier:
            continue  # higher-LOD tier of an already-discovered component
        cid_tier[cid] = tier
        comp = components.setdefault(cid, ComponentDef(cid))
        commands = [line.partition(';')[0].strip().casefold() for line in section.lines]
        runs = [line.split('=', 1)[1].strip() for line in commands
                if re.match(r'^(?:(?:pre|post)\s+)?run\s*=', line)]
        texture_only = all(
            run == r'commandlist\efmiv1\overridetextures'
            or run.startswith('commandlist\\rabbitfx\\')
            for run in runs
        )
        intercepts_geometry = any(re.match(
            r'^(?:(?:pre|post)\s+)?(?:handling|draw\w*|ib|vb\d+)\s*=', line
        ) for line in commands) or any(
            re.fullmatch(r'this\s*=\s*null', line) for line in commands
        )
        passthrough = texture_only and not intercepts_geometry
        if previous_tier is None or tier < previous_tier:
            comp.texture_only_passthrough = passthrough
        else:
            comp.texture_only_passthrough &= passthrough
        comp.hash = section.kv.get('hash') or comp.hash
        for attr, key in [
            ('match_index_count', 'match_index_count'),
            ('match_first_index', 'match_first_index'),
            ('match_first_vertex', 'match_first_vertex'),
        ]:
            if key in section.kv:
                try:
                    setattr(comp, attr, int(section.kv[key]))
                except ValueError:
                    pass
        register_draw_sections(section, cid)
    return components, draw_section_to_cids
