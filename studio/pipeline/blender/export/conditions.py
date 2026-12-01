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
    r'^\$(?:lod_level|slot_pass|efmi_guard_\w+_pass|velo_\w+_pass|mod_enabled|object_detected|active\d*|gui_\w+|menu\w*|ssmtdrag_\w+|outfit_draw|hair_draw|face_skin_draw|window_\w+|hover\w*|hold\w*|drag|slot\w*|dt|ts|cpx|cpy|ww|wh|mx|my|ui_scale|ui_px|inputmode|nav\w*)$',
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
    if not isinstance(alias, (list, tuple)) or len(alias) != 2:
        return None
    source = str(alias[0])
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


def simple_swapkey_condition(obj, toggle_aliases, switch_domains=None, defaults=None,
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


def _is_static_component_wrapper(var_name, objs_for_var, comp_obj_counts, key_swaps):
    if var_name in key_swaps:
        return False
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
