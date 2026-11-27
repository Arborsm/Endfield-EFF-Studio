"""Initial TextureOverride component discovery."""
from __future__ import annotations

import re  # noqa: F401  (used by moved block)

from studio.pipeline.efmi.model import ComponentDef, IniSection


def discover_component_entrypoints(sections: list[IniSection]) -> tuple[dict[int, ComponentDef], dict[str, list[int]]]:
    components: dict[int, ComponentDef] = {}
    draw_section_to_cids: dict[str, list[int]] = {}
    comp_id_assign_re = re.compile(r'^\$\\EFMIv1\\component_id\s*=\s*(\d+)', re.IGNORECASE)
    callback_draw_re = re.compile(r'^CommandList\\EFMIv1\\Callback_Component_DrawCustom\s*=\s*(?:ref\s+)?(\S+)', re.IGNORECASE)

    for section in sections:
        cid: int | None = None
        m = re.fullmatch(r'TextureOverride_(?:EntryPoint_)?Component(\d+)(?:_LOD0)?', section.name)
        if m:
            cid = int(m.group(1))
            # Honor explicit $\EFMIv1\component_id = N when it differs from the section number
            # (e.g. EntryPoint_Component12 setting component_id = 11 for merged skeleton range 11).
            for raw in section.lines:
                cm = comp_id_assign_re.match(raw.strip())
                if cm:
                    cid = int(cm.group(1))
                    break
        else:
            m_lod0 = re.fullmatch(r'TextureOverride_EntryPoint_LOD0\.([0-9A-Fa-f]{8})_(\d+)_(\d+)', section.name)
            if m_lod0:
                for raw in section.lines:
                    cm = comp_id_assign_re.match(raw.strip())
                    if cm:
                        cid = int(cm.group(1))
                        break
        if cid is None:
            continue
        comp = components.setdefault(cid, ComponentDef(cid))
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
        for raw in section.lines:
            cbm = callback_draw_re.match(raw.strip())
            if cbm:
                lst = draw_section_to_cids.setdefault(cbm.group(1), [])
                if cid not in lst:
                    lst.append(cid)
            else:
                rm = re.match(r'^run\s*=\s*(CommandList_Draw_\S+)', raw.strip(), re.IGNORECASE)
                if rm:
                    lst = draw_section_to_cids.setdefault(rm.group(1), [])
                    if cid not in lst:
                        lst.append(cid)
    return components, draw_section_to_cids
