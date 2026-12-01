"""EFMI switch condition classification helpers."""
import re


_RUNTIME_NON_TOGGLE_RE=re.compile(
    r'^\$(?:lod_level|pass|slot_pass|efmi_guard_\w+_pass|velo_\w+_pass|mod_enabled|object_detected|active\d*|gui_\w+|menu\w*|ssmtdrag_\w+|outfit_draw|hair_draw|face_skin_draw|window_\w+|hover\w*|hold\w*|drag|slot\w*|dt|ts|cpx|cpy|ww|wh|mx|my|ui_scale|ui_px|inputmode|nav\w*)$',
    re.IGNORECASE,
)

# EFMI framework internal state guards (e.g. `$\EFMIv1\merged_skeleton_connected`,
# `$\EFMIv1\merged_skeleton_initialized`, `$\EFMIv1\enable_mods`, etc.) that are never
# user-facing toggles unless explicitly bound in [Key*].
_EFMI_FRAMEWORK_GUARD_RE = re.compile(
    r'^\$\\efmiv\d+\\(?:enable_mods|merged_skeleton_\w+|initialized|connected|active|mod_enabled)$',
    re.IGNORECASE,
)


def _is_efmi_framework_guard_var(var_name: str, key_swaps=None) -> bool:
    low = str(var_name or '').strip().lower()
    if key_swaps and (var_name in key_swaps or any(str(k).lower() == low for k in key_swaps)):
        return False
    if _EFMI_FRAMEWORK_GUARD_RE.fullmatch(low):
        return True
    if low.endswith('\\merged_skeleton_connected') or low.endswith('\\merged_skeleton_initialized'):
        return True
    return False


def _is_non_user_guard(expr: str, toggle_aliases, key_swaps=None) -> bool:
    low = expr.strip().lower()
    if not low:
        return True
    render_flag = re.fullmatch(r'!?\(?\s*(\$[\\\w]+)(?:\s*(?:==\s*[01]|!=\s*0))?\s*\)?', expr.strip())
    if render_flag:
        var = render_flag[1]
        if toggle_aliases.get(var) == ['draw_type']:
            return True
        if _is_efmi_framework_guard_var(var, key_swaps):
            return True
    if re.fullmatch(r'\$\\efmiv\d+\\enable_mods|\$\\efmiv\d+\\version\s*>=\s*\d+(?:\.\d+)?', low):
        return True
    if re.fullmatch(r'\(\s*draw_type\s*==\s*\d+(?:\s*\|\|\s*draw_type\s*==\s*\d+)*\s*\)', low):
        return True
    guard = re.fullmatch(r'\(?\s*(\$[\\\w]+)\s*==\s*[01]\s*\)?', expr.strip())
    if guard and toggle_aliases.get(guard[1]) == ['shader_pass']:
        return True
    if '\\efmittl\\' in low or '$ttl_' in low:
        return True
    if re.search(r'(?:\bvs\b|\bps\b|\$pass\b|\$slot_pass\b|\$efmi_guard_\w+_pass\b|\$velo_\w+_pass\b|\$lod_level\b)', low):
        return True
    return False


def simple_swapkey_condition(obj, toggle_aliases, key_swaps=None):
    text=str(obj.get('efmi_conditions','')).strip()
    if not text: return None
    parts=[p.strip() for p in text.split('&&') if p.strip()]
    user_parts=[p for p in parts if not _is_non_user_guard(p, toggle_aliases, key_swaps)]
    if len(user_parts)!=1: return None
    expr=user_parts[0].strip()
    neg=False
    if expr.startswith('!(') and expr.endswith(')'):
        neg=True
        expr=expr[2:-1].strip()
    elif expr.startswith('(') and expr.endswith(')'):
        expr=expr[1:-1].strip()
    if '||' in expr and not neg:
        alternatives = [re.fullmatch(r'(\$[\\\w]+)\s*==\s*(-?\d+)', term.strip())
                        for term in expr.split('||')]
        if all(alternatives):
            var = alternatives[0][1]
            if (all(term[1].casefold() == var.casefold() for term in alternatives)
                    and not _RUNTIME_NON_TOGGLE_RE.fullmatch(var)):
                return var, tuple(sorted({int(term[2]) for term in alternatives}))
    m=re.fullmatch(r'(\$[\\\w]+)\s*(==|!=)\s*(-?\d+)',expr)
    if m:
        var,op,val=m.group(1),m.group(2),int(m.group(3))
        if _RUNTIME_NON_TOGGLE_RE.fullmatch(var): return None
        alias = toggle_aliases.get(var)
        if alias and len(alias) == 3 and val in (0, 1):
            source, visible, states = alias
            enabled = bool(val) ^ (op == '!=') ^ neg
            return source, tuple(state for state in states if (state in visible) == enabled)
        if (op=='==' and not neg) or (op=='!=' and neg):
            return var,val
        domain = (key_swaps or {}).get(var, {}).get('values', ())
        if domain:
            return var, tuple(value for value in domain if value != val)
        if val in (0,1):
            return var,(1-val)
        return None
    m_bool=re.fullmatch(r'(!)?(\$[\\\w]+)',expr)
    if m_bool:
        is_neg=bool(m_bool.group(1)) ^ neg
        var=m_bool.group(2)
        if _RUNTIME_NON_TOGGLE_RE.fullmatch(var): return None
        if var in toggle_aliases:
            alias=toggle_aliases[var]
            if alias == []:
                return None
            if isinstance(alias,(list,tuple)) and len(alias)==3:
                variable, visible, domain = alias
                values = tuple(value for value in domain if (value in visible) != is_neg)
                return str(variable),values
            if not is_neg and isinstance(alias,(list,tuple)) and len(alias)==2:
                return str(alias[0]),int(alias[1])
        return var,(0 if is_neg else 1)
    return None


def draw_switch_conditions(obj, toggle_aliases, key_swaps=None):
    """Recognize a conjunction of independent, parenthesized switch predicates."""
    text = str(obj.get('efmi_conditions', '')).strip()
    joined = []
    remaining = []
    for term in text.split('&&'):
        match = re.fullmatch(r'\s*(\$[\\\w]+)(?:\s*==\s*1)?\s*', term)
        alias = toggle_aliases.get(match[1]) if match else None
        if alias and alias[0] == 'joint':
            joined.extend((name, tuple(values)) for name, values, _ in alias[1])
        else:
            remaining.append(term)
    if joined:
        user_remaining = [
            t for t in remaining
            if t.strip() and not _is_non_user_guard(t.strip(), toggle_aliases, key_swaps)
        ]
        if not user_remaining:
            return joined
        other = draw_switch_conditions({'efmi_conditions': '&&'.join(user_remaining)}, toggle_aliases, key_swaps)
        return joined + other if other else []
    single = simple_swapkey_condition(obj, toggle_aliases, key_swaps)
    if single:
        return [single]
    terms = [t.strip() for t in re.split(r'\s*&&\s*', text) if t.strip() and not _is_non_user_guard(t.strip(), toggle_aliases, key_swaps)]
    if len(terms) < 2:
        return []
    result = []
    for term in terms:
        if '||' in term and not (term.startswith('(') and term.endswith(')')):
            return []
        if term.count('(') != term.count(')'):
            return []
        condition = simple_swapkey_condition({'efmi_conditions': term}, toggle_aliases, key_swaps)
        if not condition:
            return []
        result.append(condition)
    return result


def _is_static_component_wrapper(var_name, objs_for_var, comp_obj_counts, key_swaps):
    if var_name in key_swaps:
        return False
    if _is_efmi_framework_guard_var(var_name, key_swaps):
        return True
    low=var_name.lower()
    # Auto-generated EFMIv1 static wrappers like `$draw_component_0_component_0_deffba8c_velo_sync`
    # or `$draw_component_1_db438d56` (no part suffix, single draw on component) are not outfit toggles.
    if low.endswith('_velo_sync'):
        return True
    if re.fullmatch(r'\$draw_(?:component_|c)\d+_(?:component_\d+_)?[0-9a-f]{8}(?:_\d{3})?', low):
        if len(objs_for_var)==1 and comp_obj_counts.get(int(objs_for_var[0]['efmi_component']),0)<=1:
            return True
    return False
