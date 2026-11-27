"""EFMI switch condition classification helpers."""
import re


_RUNTIME_NON_TOGGLE_RE=re.compile(
    r'^\$(?:lod_level|slot_pass|efmi_guard_\w+_pass|velo_\w+_pass|mod_enabled|object_detected|active\d*|gui_\w+|menu\w*|ssmtdrag_\w+|outfit_draw|hair_draw|face_skin_draw|window_\w+|hover\w*|hold\w*|drag|slot\w*|dt|ts|cpx|cpy|ww|wh|mx|my|ui_scale|ui_px|inputmode|nav\w*)$',
    re.IGNORECASE,
)


def simple_swapkey_condition(obj, toggle_aliases):
    text=str(obj.get('efmi_conditions','')).strip()
    if not text: return None
    parts=[p.strip() for p in text.split('&&') if p.strip()]
    def _is_non_user_guard(expr):
        low=expr.lower()
        if '\\efmittl\\' in low or '$ttl_' in low:
            return True
        if re.search(r'(?:\bvs\b|\bps\b|\$slot_pass\b|\$efmi_guard_\w+_pass\b|\$velo_\w+_pass\b|\$lod_level\b)', low):
            return True
        return False
    user_parts=[p for p in parts if not _is_non_user_guard(p)]
    if len(user_parts)!=1: return None
    expr=user_parts[0].strip()
    neg=False
    if expr.startswith('!(') and expr.endswith(')'):
        neg=True
        expr=expr[2:-1].strip()
    elif expr.startswith('(') and expr.endswith(')'):
        expr=expr[1:-1].strip()
    m=re.fullmatch(r'(\$[\\\w]+)\s*(==|!=)\s*(-?\d+)',expr)
    if m:
        var,op,val=m.group(1),m.group(2),int(m.group(3))
        if _RUNTIME_NON_TOGGLE_RE.fullmatch(var): return None
        if (op=='==' and not neg) or (op=='!=' and neg):
            return var,val
        if val in (0,1):
            return var,(1-val)
        return None
    m_bool=re.fullmatch(r'(!)?(\$[\\\w]+)',expr)
    if m_bool:
        is_neg=bool(m_bool.group(1)) ^ neg
        var=m_bool.group(2)
        if _RUNTIME_NON_TOGGLE_RE.fullmatch(var): return None
        if not is_neg and var in toggle_aliases:
            alias=toggle_aliases[var]
            if isinstance(alias,(list,tuple)) and len(alias)==2:
                return str(alias[0]),int(alias[1])
        return var,(0 if is_neg else 1)
    return None


def _is_static_component_wrapper(var_name, objs_for_var, comp_obj_counts, key_swaps):
    if var_name in key_swaps:
        return False
    low=var_name.lower()
    # Auto-generated EFMIv1 static wrappers like `$draw_component_0_component_0_deffba8c_velo_sync`
    # or `$draw_component_1_db438d56` (no part suffix, single draw on component) are not outfit toggles.
    if low.endswith('_velo_sync'):
        return True
    if re.fullmatch(r'\$draw_(?:component_|c)\d+_(?:component_\d+_)?[0-9a-f]{8}(?:_\d{3})?', low):
        if len(objs_for_var)==1 and comp_obj_counts.get(int(objs_for_var[0]['efmi_component']),0)<=1:
            return True
    return False
