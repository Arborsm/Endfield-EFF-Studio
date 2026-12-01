"""Default variable and ProcessToggles alias extraction."""
from __future__ import annotations

import re
from itertools import product
from math import prod

from studio.pipeline.efmi.expressions import apply_command_defaults  # noqa: F401  (used by moved block)
from studio.pipeline.efmi.model import IniSection
from studio.pipeline.efmi.panel_cycles import panel_cycle_domains
from studio.pipeline.efmi.expressions import eval_default_expression


def _derived_flags(sections, domains, defaults):
    """Infer a reset flag's truth table when all writes depend on one finite selector."""
    records = {}
    for section in sections:
        if section.name.casefold() != 'present' and not section.name.casefold().startswith('commandlist'):
            continue
        stack = []
        for raw in section.lines:
            line = raw.partition(';')[0].strip()
            branch = re.fullmatch(r'(if|elif|else if)\s+(.+)', line, re.I)
            if branch:
                if branch[1].lower() == 'if':
                    stack.append([branch[2]])
                elif stack:
                    stack[-1].append(branch[2])
            elif line.lower() == 'else' and stack:
                stack[-1].append(None)
            elif line.lower() == 'endif' and stack:
                stack.pop()
            else:
                write = re.fullmatch(r'(\$[\\\w]+)\s*=\s*(.+)', line)
                if write:
                    records.setdefault(write[1], []).append((section, tuple(tuple(group) for group in stack), write[2]))
    for flag, writes in records.items():
        owner, context, initial = writes[0]
        present = owner.name.casefold() == 'present'
        if (context and not present) or initial not in ('0', '1') or len(writes) < 2 or flag in domains:
            continue
        if any(sec is not owner or rhs not in ('0', '1') for sec, _, rhs in writes):
            continue
        predicates = {p for _, groups, _ in writes for group in groups for p in group if p is not None}
        atom = r'\$[\\\w]+\s*(?:==|!=|<=|>=|<|>)\s*-?\d+'
        if not predicates or not all(re.fullmatch(rf'{atom}(?:\s*(?:&&|\|\|)\s*{atom})*', p) for p in predicates):
            continue
        sources = {name for p in predicates for name in re.findall(r'\$[\\\w]+', p)}
        if not sources or len(sources) > 3 or not sources.issubset(domains):
            continue
        axes = sorted(sources)
        states = [list(range(domains[name][0], domains[name][1] + 1)) for name in axes]
        if prod(map(len, states)) > 1024:
            continue
        names = {name: f'$state{i}' for i, name in enumerate(axes)}
        expressions = {p: re.sub(r'\$[\\\w]+', lambda m: names[m[0]], p) for p in predicates}
        visible = []
        default_state = tuple(defaults.get(name) for name in axes)
        complete = True
        for state in product(*states):
            values = dict(zip(names.values(), state))
            truth = {p: eval_default_expression(expr, values) for p, expr in expressions.items()}
            value = None if context else int(initial)
            for _, groups, rhs in (writes if context else writes[1:]):
                if all(not any(truth[p] for p in group[:-1]) and truth.get(group[-1], True) for group in groups):
                    value = int(rhs)
            if value is None:
                complete = False
            elif present and state == default_state:
                defaults[flag] = value
            if value:
                visible.append(state)
        if not complete or not visible:
            continue
        projections = [sorted({row[i] for row in visible}) for i in range(len(axes))]
        if set(product(*projections)) != set(visible):
            continue
        terms = [[name, selected, domain] for name, selected, domain in zip(axes, projections, states)
                 if selected != domain]
        if len(terms) == 1:
            yield flag, terms[0]
        elif terms:
            yield flag, ['joint', terms]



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
    defaults = {}
    number = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?'
    global_re = re.compile(rf'global\s+(?:persist\s+)?(\$[\\\w]+)\s*=\s*({number})', re.I)
    initializers = []
    declarations = [f'{key}={value}' for key, value in pre_kv.items()]
    for section in sections:
        if section.name.casefold() == 'constants':
            for raw in section.lines:
                line = raw.partition(';')[0].strip()
                declarations.append(line)
                run = re.fullmatch(r'(?:post\s+)?run\s*=\s*(CommandList\w+)', line, re.I)
                if run:
                    initializers.append(run[1])
    for raw in declarations:
        match = global_re.fullmatch(raw)
        if match:
            value = float(match[2])
            defaults[match[1]] = int(value) if value.is_integer() else value
    by_name = {s.name.casefold(): s for s in sections}
    for name in initializers:
        if source := by_name.get(name.casefold()):
            apply_command_defaults(sections, source.name, defaults)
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
    domains = panel_cycle_domains(sections)
    for flag, alias in _derived_flags(sections, domains, defaults):
        toggle_aliases.setdefault(flag, alias)
    for section in sections:
        if section.name.casefold() != 'commandlistprocesstoggles':
            continue
        for raw in section.lines:
            assignment = re.fullmatch(r'(\$[\\\w]+)\s*=\s*(.+)', raw.partition(';')[0].strip())
            if not assignment:
                continue
            alias, expr = assignment.groups()
            variables = set(re.findall(r'\$[\\\w]+', expr))
            if len(variables) != 1 or not variables.issubset(domains):
                continue
            variable = next(iter(variables))
            first, last = domains[variable]
            # Normalize namespace-qualified names for the scalar expression evaluator.
            predicate = re.sub(r'\$[\\\w]+', '$state', expr)
            states = list(range(first, last + 1))
            results = [eval_default_expression(predicate, {'$state': value}) for value in states]
            if not all(isinstance(result, bool) for result in results):
                continue
            visible = [value for value, result in zip(states, results) if result]
            if visible and len(visible) < len(states):
                toggle_aliases[alias] = [variable, visible, states]
                defaults[alias] = int(defaults.get(variable, first) in visible)
    # Generated draw flags declared but never written are static visibility guards.
    draw_flags = {name for name in defaults if name.casefold().startswith('$draw_component_')}
    writes = set()
    draw_type_flags = set()
    other_writes = set()
    for section in sections:
        for line in section.lines:
            match = re.match(r'^\s*(?:post\s+|pre\s+)?(\$[\\\w]+)\s*=(?!=)', line, re.I)
            if match:
                writes.add(match[1].casefold())
                rhs = line[match.end():].partition(';')[0].strip()
                if re.fullmatch(r'DRAW_TYPE\s*==\s*\d+', rhs, re.I):
                    draw_type_flags.add(match[1])
                elif rhs != '0' or section.name.casefold().startswith('key'):
                    other_writes.add(match[1].casefold())
    for name in sorted(draw_type_flags):
        if name.casefold() not in other_writes:
            toggle_aliases[name] = ['draw_type']
    for name in sorted(draw_flags):
        if name.casefold() not in writes:
            toggle_aliases[name] = []
    for section in sections:
        if not section.name.casefold().startswith('shaderoverride'):
            continue
        commands = [line.partition(';')[0].strip() for line in section.lines]
        for first, second in zip(commands, commands[1:]):
            assignment = re.fullmatch(r'(\$[\\\w]+)\s*=\s*1', first, re.I)
            if assignment and re.fullmatch(r'post\s+' + re.escape(assignment[1]) + r'\s*=\s*0', second, re.I):
                toggle_aliases.setdefault(assignment[1], ['shader_pass'])
    return defaults, toggle_aliases
