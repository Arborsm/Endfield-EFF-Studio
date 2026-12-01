"""EFMI switch condition classification helpers.

EFMI draw conditions mix three kinds of terms:

* switch variables (``$shoe == 1``) that become EFF switch states,
* framework/runtime variables (``$mod_enabled``, ``$lod_level``, ``ps``) that
  EFF cannot express and that are therefore treated as guards,
* author constants that are declared but never written (for example ``$hb``),
  which are fixed at their default value.

The exporter needs the first group as switch-state requirements.  Dropping a
term because the expression was not a single simple comparison silently made
parts visible in every switch state (overlapping shoes/accessories).  The
helpers below parse the boolean expression, fold constants, and return
disjunctive-normal-form alternatives.
"""
import re


_RUNTIME_NON_TOGGLE_RE = re.compile(
    r'^\$(?:lod_level|pass|slot_pass|efmi_guard_\w+_pass|velo_\w+_pass|mod_enabled|object_detected|active\d*|gui_\w+|menu\w*|ssmtdrag_\w+|outfit_draw|hair_draw|face_skin_draw|window_\w+|hover\w*|hold\w*|drag|slot\w*|dt|ts|cpx|cpy|ww|wh|mx|my|ui_scale|ui_px|inputmode|nav\w*)$',
    re.IGNORECASE,
)
_VAR_RE = re.compile(r'\$[\\\w]+')
_COMPARE_RE = re.compile(r'(\$[\\\w]+)\s*(==|!=|>=|<=|>|<)\s*(-?\d+)')
_BARE_RE = re.compile(r'(!)?\s*(\$[\\\w]+)')

#: Sentinel returned when a condition can never be true.
FALSE = []


def _matching_close(text, start):
    depth = 0
    for index in range(start, len(text)):
        if text[index] == '(':
            depth += 1
        elif text[index] == ')':
            depth -= 1
            if depth == 0:
                return index
    return -1


def strip_outer_parens(text):
    """Remove redundant, fully-enclosing parentheses (``(($x == 1))`` -> ``$x == 1``)."""
    text = str(text or '').strip()
    while len(text) >= 2 and text[0] == '(' and _matching_close(text, 0) == len(text) - 1:
        text = text[1:-1].strip()
    return text


def split_top_level(text, separator):
    """Split on *separator* only outside parentheses."""
    parts = []
    depth = 0
    start = 0
    index = 0
    while index < len(text):
        char = text[index]
        if char == '(':
            depth += 1
        elif char == ')':
            depth = max(0, depth - 1)
        elif depth == 0 and text.startswith(separator, index):
            parts.append(text[start:index].strip())
            index += len(separator)
            start = index
            continue
        index += 1
    parts.append(text[start:].strip())
    return [part for part in parts if part]


def _merge_assignments(left, right):
    merged = dict(left)
    for variable, value in right:
        if variable in merged and merged[variable] != value:
            return None
        merged[variable] = value
    return sorted(merged.items())


def _cross(left, right):
    result = []
    for lhs in left:
        for rhs in right:
            merged = _merge_assignments(lhs, rhs)
            if merged is not None and merged not in result:
                result.append(merged)
    return result


def _alternatives_exclusive(alternatives):
    """True when no two alternatives can be true at the same time."""
    for index, first in enumerate(alternatives):
        left = dict(first)
        for second in alternatives[index + 1:]:
            right = dict(second)
            shared = left.keys() & right.keys()
            if not any(left[name] != right[name] for name in shared):
                return False
    return True


def _eval_static(atom, defaults, dynamic):
    """Evaluate an atom that only references author-constant variables."""
    names = _VAR_RE.findall(atom)
    if not names:
        return None
    for name in names:
        if name in dynamic or name not in defaults or _RUNTIME_NON_TOGGLE_RE.fullmatch(name):
            return None
    from studio.pipeline.efmi.expressions import eval_default_expression
    value = eval_default_expression(atom, defaults)
    return None if value is None else bool(value)


def _requirement(variable, value, switch_domains):
    domain = switch_domains.get(variable)
    if domain is not None and int(value) not in domain:
        return FALSE
    return [[(variable, int(value))]]


def _not_equal_alternatives(variable, value, switch_domains):
    domain = switch_domains.get(variable)
    if not domain:
        # Without a declared value domain a two-state toggle is the only safe guess.
        domain = [0, 1] if int(value) in (0, 1) else None
    if not domain:
        return None
    allowed = [item for item in domain if int(item) != int(value)]
    if not allowed:
        return FALSE
    return [[(variable, int(item))] for item in sorted(allowed)]


def combine_conditions(conditions):
    """Join one draw's condition stack so OR terms cannot swallow later AND terms.

    ``['vs == 202 || vs == 203', '$draw_x']`` must become
    ``(vs == 202 || vs == 203) && ($draw_x)``; a naive join would parse as
    ``vs == 202 || (vs == 203 && $draw_x)`` and the unknown runtime guard would
    hide the switch requirement (Bunny's boots/legs were drawn in every state).
    """
    terms = [str(condition).strip() for condition in conditions or () if str(condition).strip()]
    return ' && '.join(f'({term})' for term in terms)


def _alias_requirement(alias, truth, switch_domains):
    """Translate a boolean alias ``$alias = ($source == a) || ($source == b)``.

    ``alias[1]`` is one value or a list of allowed values; multi-value aliases
    stay on the original source switch so the real key still drives them.
    """
    if isinstance(alias, str) or not isinstance(alias, (list, tuple)) or not alias:
        return None
    head = alias[0]
    if head in ('draw_type', 'shader_pass', 'joint'):
        # Runtime/derived guards carry no user switch state in EFF.
        return None
    if len(alias) == 3:
        source, visible, states = str(alias[0]), list(alias[1] or ()), list(alias[2] or ())
        allowed = sorted({int(value) for value in (visible if truth else states if not visible else [v for v in states if v not in visible])})
        if not allowed:
            return FALSE
        return [[(source, value)] for value in allowed]
    if len(alias) != 2:
        return None
    source = str(head)
    raw = alias[1]
    values = [int(value) for value in raw] if isinstance(raw, (list, tuple, set)) else [int(raw)]
    if truth:
        alternatives = []
        for value in values:
            result = _requirement(source, value, switch_domains)
            if result is FALSE:
                continue
            if result is None:
                return None
            for alternative in result:
                if alternative not in alternatives:
                    alternatives.append(alternative)
        return alternatives or FALSE
    domain = switch_domains.get(source)
    if not domain:
        return None
    allowed = [value for value in domain if int(value) not in values]
    if not allowed:
        return FALSE
    return [[(source, int(value))] for value in sorted(allowed)]


def _atom_alternatives(atom, switch_domains, defaults, dynamic, toggle_aliases):
    atom = strip_outer_parens(atom)
    if not atom:
        return None
    negated = False
    while atom.startswith('!'):
        negated = not negated
        atom = strip_outer_parens(atom[1:].strip())
        if not atom:
            return None

    match = _COMPARE_RE.fullmatch(atom)
    if match:
        variable, operator, raw_value = match.group(1), match.group(2), int(match.group(3))
        if variable not in switch_domains and variable in toggle_aliases:
            truth = (operator == '==') == (raw_value != 0)
            return _alias_requirement(toggle_aliases.get(variable), truth != negated, switch_domains)
        if variable in switch_domains:
            if operator == '==':
                result = _requirement(variable, raw_value, switch_domains)
            elif operator == '!=':
                result = _not_equal_alternatives(variable, raw_value, switch_domains)
            else:
                result = None
            if negated and result is not None:
                result = _complement_single(result, switch_domains)
            return result
        static = _eval_static(atom, defaults, dynamic)
        if static is None:
            return None
        return None if static != negated else FALSE

    match = _BARE_RE.fullmatch(atom)
    if match:
        is_neg = bool(match.group(1)) != negated
        variable = match.group(2)
        if variable not in switch_domains and variable in toggle_aliases:
            return _alias_requirement(toggle_aliases.get(variable), not is_neg, switch_domains)
        if variable in switch_domains:
            if is_neg:
                if 0 in (switch_domains.get(variable) or []):
                    return _requirement(variable, 0, switch_domains)
                return None
            if 1 in (switch_domains.get(variable) or []):
                return _requirement(variable, 1, switch_domains)
            domain = switch_domains.get(variable) or []
            return _requirement(variable, domain[-1], switch_domains) if domain else None
        if variable in dynamic or variable not in defaults or _RUNTIME_NON_TOGGLE_RE.fullmatch(variable):
            return None
        value = int(defaults.get(variable, 0))
        static = (value == 0) if is_neg else (value != 0)
        return None if static else FALSE

    static = _eval_static(atom, defaults, dynamic)
    if static is None:
        return None
    return None if static != negated else FALSE


def _complement_single(alternatives, switch_domains):
    """Complement a single-variable restriction (``!($x == 1)`` -> ``$x != 1``)."""
    if alternatives is None or alternatives is FALSE:
        return alternatives
    variables = {variable for assignment in alternatives for variable, _ in assignment}
    if len(variables) != 1 or len(alternatives) != 1:
        return None
    variable = next(iter(variables))
    domain = switch_domains.get(variable) or []
    if not domain:
        return None
    allowed = [value for value in domain if value != alternatives[0][0][1]]
    if not allowed:
        return FALSE
    return [[(variable, int(value))] for value in sorted(allowed)]


def condition_alternatives(text, switch_domains, defaults=None, dynamic=None,
                           toggle_aliases=None):
    """Translate an EFMI visibility condition.

    Returns ``None`` when the condition has no switch-variable constraint (it is
    unconditional or only references runtime guards), ``FALSE`` when it can
    never be true, or a list of alternatives.  Each alternative is a sorted list
    of ``(variable, value)`` pairs that must all hold for the draw to be
    visible; multiple alternatives are a disjunction and must be represented as
    separate EFF parts.
    """
    defaults = dict(defaults or {})
    dynamic = set(dynamic or ())
    toggle_aliases = dict(toggle_aliases or {})
    switch_domains = {str(name): [int(value) for value in (values or [])]
                      for name, values in (switch_domains or {}).items()}
    text = strip_outer_parens(text or '')
    if not text:
        return None

    or_parts = split_top_level(text, '||')
    if len(or_parts) > 1:
        alternatives = []
        for part in or_parts:
            result = condition_alternatives(part, switch_domains, defaults, dynamic, toggle_aliases)
            if result is FALSE:
                continue
            if result is None:
                return None
            for alternative in result:
                if alternative not in alternatives:
                    alternatives.append(alternative)
        if not alternatives:
            return FALSE
        if not _alternatives_exclusive(alternatives):
            # Overlapping alternatives would duplicate geometry in EFF; keep the
            # part unconditionally visible instead of double-rendering it.
            print('CONDITION_OR_OVERLAP', text, alternatives)
            return None
        return alternatives

    and_parts = split_top_level(text, '&&')
    if len(and_parts) > 1:
        combinations = [[]]
        for part in and_parts:
            result = condition_alternatives(part, switch_domains, defaults, dynamic, toggle_aliases)
            if result is FALSE:
                return FALSE
            if result is None:
                continue
            combinations = _cross(combinations, result)
            if not combinations:
                return FALSE
        if not combinations:
            return FALSE
        if combinations == [[]]:
            return None
        return combinations

    return _atom_alternatives(text, switch_domains, defaults, dynamic, toggle_aliases)


def switch_condition_alternatives(obj, toggle_aliases, switch_domains=None, defaults=None,
                                  dynamic=None):
    """Return the switch requirements for one reconstructed object.

    ``None`` -> no switch condition, ``[]`` -> never visible, otherwise a list of
    DNF alternatives (each a list of ``(variable, value)`` pairs).
    """
    text = str(obj.get('efmi_conditions', '')).strip()
    if not text:
        return None
    return condition_alternatives(
        text,
        switch_domains or {},
        defaults=defaults or {},
        dynamic=dynamic or (),
        toggle_aliases=toggle_aliases or {},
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
    low = var_name.lower()
    # Auto-generated EFMIv1 static wrappers like `$draw_component_0_component_0_deffba8c_velo_sync`
    # or `$draw_component_1_db438d56` (no part suffix, single draw on component) are not outfit toggles.
    if low.endswith('_velo_sync'):
        return True
    if re.fullmatch(r'\$draw_(?:component_|c)\d+_(?:component_\d+_)?[0-9a-f]{8}(?:_\d{3})?', low):
        if len(objs_for_var) == 1 and comp_obj_counts.get(int(objs_for_var[0]['efmi_component']), 0) <= 1:
            return True
    return False


__all__ = [
    'FALSE',
    'combine_conditions',
    'condition_alternatives',
    'simple_swapkey_condition',
    'strip_outer_parens',
    'split_top_level',
    '_is_static_component_wrapper',
]
