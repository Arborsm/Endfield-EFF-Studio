"""Default variable and ProcessToggles alias extraction."""
from __future__ import annotations

import re

from studio.pipeline.efmi.expressions import apply_command_defaults  # noqa: F401  (used by moved block)
from studio.pipeline.efmi.model import IniSection



def _strip_outer_parens(text: str) -> str:
    text = str(text or '').strip()
    while len(text) >= 2 and text[0] == '(' and text[-1] == ')':
        depth = 0
        balanced = True
        for index, char in enumerate(text):
            if char == '(':
                depth += 1
            elif char == ')':
                depth -= 1
                if depth == 0 and index != len(text) - 1:
                    balanced = False
                    break
        if not balanced or depth != 0:
            break
        text = text[1:-1].strip()
    return text


def _single_variable_or_values(rhs: str):
    """Return ``(variable, [values])`` for ``($v == a) || ($v == b)`` chains.

    These aliases only mean "the source switch currently selects one of these
    values", so they must stay driven by the original key-swap variable.
    Turning them into a synthetic ``*_alt`` switch loses the value mapping and
    leaves the real key cycling only the sub-variants (Bunny's chest groups).
    """
    text = _strip_outer_parens(str(rhs or ''))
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
        elif depth == 0 and text.startswith('||', index):
            parts.append(text[start:index])
            index += 2
            start = index
            continue
        index += 1
    parts.append(text[start:])
    if len(parts) < 2:
        return None
    variable = None
    values = set()
    for part in parts:
        atom = _strip_outer_parens(part)
        match = re.fullmatch(r'(\$[\\\w]+)==(-?\d+)', atom)
        if not match:
            return None
        name, value = match.group(1), int(match.group(2))
        if variable is not None and name != variable:
            return None
        variable = name
        values.add(value)
    if variable is None or not values:
        return None
    return variable, sorted(values)

def collect_defaults_and_toggle_aliases(pre_kv: dict[str, str], sections: list[IniSection]) -> tuple[dict[str, int], dict[str, list]]:
    defaults: dict[str, int] = {}
    global_re = re.compile(r'global\s+(?:persist\s+)?(\$[\\\w]+)\s*=\s*(-?\d+)')
    for key, value in pre_kv.items():
        if key.startswith('global persist $') or key.startswith('global $'):
            name = key.rsplit(' ', 1)[-1]
            try:
                defaults[name] = int(float(value))
            except ValueError:
                pass
    for section in sections:
        if section.name != 'Constants':
            continue
        for raw in section.lines:
            stripped = raw.strip()
            # A commented-out declaration (`; global persist $UP = 1`) must not
            # become a default: the author disabled it on purpose, and the
            # variable's real initial value is 0 (d3dx semantics).
            if not stripped or stripped.startswith(';'):
                continue
            pm = global_re.match(stripped)
            if pm:
                defaults[pm.group(1)] = int(pm.group(2))
    apply_command_defaults(sections, 'CommandListProcessToggles', defaults)

    # Extract boolean toggle aliases (single-var AND compound &&/||/!=) from [CommandListProcessToggles]
    # e.g. `$FlJxMa0DgA = ($swapvar_toggle_5 == 0)` -> {'$FlJxMa0DgA': ['$swapvar_toggle_5', 0]}
    # and compound `$gHf6Z9x5AQ = ($swapvar_toggle_0 == -1) && ($swapvar_toggle_7 == -1)`
    # collapses all random-hash aliases sharing the same source vars into one clean switch variable.
    toggle_aliases: dict[str, list] = {}
    pt_sec = next((s for s in sections if s.name == 'CommandListProcessToggles'), None)
    if pt_sec is not None:
        alias_eq_re = re.compile(r'^(\$[\\\w]+)\s*=\s*\(?\s*(\$[\\\w]+)\s*==\s*(-?\d+)\s*\)?$')
        assign_re = re.compile(r'^(\$[\\\w]+)\s*=\s*(.+)$')
        cmp_re = re.compile(r'(\$[\\\w]+)\s*(==|!=)\s*(-?\d+)')

        def _eval_toggle_rhs(expr: str) -> bool | None:
            # Evaluate simple && / || combinations of ($var == N) and ($var != N) against defaults
            or_terms = [t.strip() for t in expr.split('||')]
            any_true = False
            for ot in or_terms:
                and_terms = [a.strip() for a in ot.split('&&')]
                all_true = True
                for at in and_terms:
                    at = at.strip('() ')
                    cm = cmp_re.fullmatch(at)
                    if not cm:
                        return None
                    vname, op, rhs_v = cm.group(1), cm.group(2), int(cm.group(3))
                    cur_v = int(defaults.get(vname, 0))
                    ok = (cur_v == rhs_v) if op == '==' else (cur_v != rhs_v)
                    if not ok:
                        all_true = False
                        break
                if all_true:
                    any_true = True
                    break
            return any_true

        compound_entries: list[tuple[str, tuple[str, ...], str, bool]] = []
        for raw in pt_sec.lines:
            s = raw.strip()
            if not s or s.startswith(';'):
                continue
            am = alias_eq_re.fullmatch(s)
            if am:
                alias_var, src_var, target_val = am.group(1), am.group(2), int(am.group(3))
                toggle_aliases[alias_var] = [src_var, target_val]
                defaults[alias_var] = 1 if int(defaults.get(src_var, 0)) == target_val else 0
                continue
            gm = assign_re.fullmatch(s)
            if gm:
                alias_var, rhs = gm.group(1), gm.group(2).strip()
                if ('&&' in rhs or '||' in rhs or '!=' in rhs) and '$' in rhs:
                    ev = _eval_toggle_rhs(rhs)
                    if ev is not None:
                        defaults[alias_var] = 1 if ev else 0
                        vars_used = tuple(sorted(set(re.findall(r'\$[\\\w]+', rhs))))
                        rhs_norm = re.sub(r'\s+', '', rhs)
                        single = _single_variable_or_values(rhs_norm)
                        if single is not None and len(vars_used) == 1 and single[0] == vars_used[0]:
                            # ($x == a) || ($x == b): keep $x with the allowed values.
                            toggle_aliases[alias_var] = [single[0], single[1]]
                        else:
                            compound_entries.append((alias_var, vars_used, rhs_norm, ev))

        # Group compound aliases by their involved source variables
        by_var_group: dict[tuple[str, ...], dict[str, tuple[list[str], bool]]] = {}
        for alias_var, vars_used, rhs_norm, ev in compound_entries:
            grp = by_var_group.setdefault(vars_used, {})
            entry = grp.setdefault(rhs_norm, ([], ev))
            entry[0].append(alias_var)

        for vars_used, expr_map in by_var_group.items():
            clean_parts = [re.sub(r'^swapvar_', '', v.lstrip('$').rsplit('\\', 1)[-1], flags=re.IGNORECASE) for v in vars_used]
            if len(vars_used) == 1:
                synth_var = f'$swapvar_{clean_parts[0]}_alt'
            else:
                synth_var = '$swapvar_' + '_x_'.join(clean_parts)
            if len(expr_map) >= 2:
                # Multiple mutually exclusive combinations -> single multi-state switch (0..K-1)
                default_state = 0
                for state_idx, (rhs_norm, (aliases, ev)) in enumerate(expr_map.items()):
                    if ev:
                        default_state = state_idx
                    for a in aliases:
                        toggle_aliases[a] = [synth_var, state_idx]
                defaults[synth_var] = default_state
            else:
                # Single compound condition -> single on/off switch (0/1)
                rhs_norm, (aliases, ev) = next(iter(expr_map.items()))
                for a in aliases:
                    toggle_aliases[a] = [synth_var, 1]
                defaults[synth_var] = 1 if ev else 0
    return defaults, toggle_aliases
