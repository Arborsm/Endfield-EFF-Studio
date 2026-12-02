"""Expand EFMI variables derived from another switch into that switch.

Some mods keep a small KeySwap selector (``$arm_style``) and derive a larger
set of draw-facing values from it in ``[Present]``::

    if $arm_style == 0 || $arm_style == 4
      $swapvar_shoubi = 3
    elif $arm_style == 1
      $swapvar_shoubi = -1
    elif $arm_style == 2
      $swapvar_shoubi = 1
    else
      $swapvar_shoubi = 2
    endif
    $gilberta_gloves = ($arm_style == 4)

The draws only mention ``$swapvar_shoubi``/``$gilberta_gloves``.  If those
derived names are treated as independent toggles, their conditions cannot be
mapped back to the real key and all variants become permanently visible.  This
module builds a piecewise map from the controller to the derived value and
rewrites draw conditions into the controller's values before the switch/export
pass runs.
"""
from __future__ import annotations

from pathlib import Path
import re

from studio.pipeline.efmi.model import IniSection

_VAR = r'\$[\\\w]+'
_ASSIGN_RE = re.compile(rf'^({_VAR})\s*=\s*(.+)$')
_INT_RE = re.compile(r'-?\d+')
_SENTINEL = -2147483648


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


def _split_or(text: str) -> list[str]:
    text = _strip_outer_parens(text)
    parts: list[str] = []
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
    return [part.strip() for part in parts if part.strip()]


def _predicate_values(text: str) -> tuple[str, list[int]] | None:
    """Parse ``($v == a) || ($v == b)`` into ``('$v', [a, b])``."""
    variable = None
    values: set[int] = set()
    for part in _split_or(text):
        match = re.fullmatch(rf'({_VAR})\s*==\s*(-?\d+)', _strip_outer_parens(part))
        if not match:
            return None
        name, value = match.group(1), int(match.group(2))
        if variable is not None and name.casefold() != variable.casefold():
            return None
        variable = name
        values.add(value)
    if variable is None or not values:
        return None
    return variable, sorted(values)


def _boolean_assignment(rhs: str) -> tuple[str, str, int] | None:
    match = re.fullmatch(
        rf'\(?\s*({_VAR})\s*(==|!=)\s*(-?\d+)\s*\)?',
        _strip_outer_parens(rhs),
    )
    if not match:
        return None
    return match.group(1), match.group(2), int(match.group(3))


def _domain(name: str, key_swaps: dict) -> list[int]:
    info = (key_swaps or {}).get(name) or {}
    values = []
    for value in info.get('values') or ():
        try:
            values.append(int(value))
        except (TypeError, ValueError):
            pass
    return sorted(set(values))


def collect_derived_aliases(sections: list[IniSection], defaults: dict, key_swaps: dict) -> dict[str, dict]:
    """Return ``derived -> {controller, domain, values}`` piecewise maps."""
    present = next((section for section in sections if section.name.casefold() == 'present'), None)
    if present is None:
        return {}

    frames: list[dict] = []
    writes: dict[str, list[tuple[tuple, str]]] = {}
    for raw in present.lines:
        line = raw.partition(';')[0].strip()
        if not line:
            continue
        branch = re.fullmatch(r'(if|elif|else\s+if)\s+(.+)', line, re.I)
        if branch:
            predicate = branch[2].strip()
            if branch[1].casefold() == 'if':
                frames.append({'predicate': predicate, 'prior': []})
            elif frames:
                frames[-1]['prior'].append(frames[-1]['predicate'])
                frames[-1]['predicate'] = predicate
            continue
        if line.casefold() == 'else' and frames:
            frames[-1]['prior'].append(frames[-1]['predicate'])
            frames[-1]['predicate'] = None
            continue
        if line.casefold() == 'endif':
            if frames:
                frames.pop()
            continue
        assignment = _ASSIGN_RE.fullmatch(line)
        if not assignment:
            continue
        context = tuple((frame['predicate'], tuple(frame['prior'])) for frame in frames)
        writes.setdefault(assignment[1], []).append((context, assignment[2].strip()))

    aliases: dict[str, dict] = {}
    for variable, entries in writes.items():
        if not entries:
            continue
        # Top-level boolean aliases: `$gloves = ($arm_style == 4)`.
        if all(not context for context, _rhs in entries):
            parsed_boolean = _boolean_assignment(entries[0][1])
            if parsed_boolean is None:
                continue
            controller, operator, raw_value = parsed_boolean
            domain = _domain(controller, key_swaps)
            if not domain:
                continue
            true_values = [value for value in domain if (value == raw_value) == (operator == '==')]
            false_values = [value for value in domain if value not in true_values]
            aliases[variable] = {
                'controller': controller,
                'domain': domain,
                'default': defaults.get(variable, 0),
                'values': {1: true_values, 0: false_values},
            }
            continue

        # Piecewise integer aliases from a single top-level if/elif/else chain.
        if any(len(context) != 1 for context, _rhs in entries):
            continue
        controller = None
        target_map: dict[int, set[int]] = {}
        covers: set[int] = set()
        for context, rhs in entries:
            if not _INT_RE.fullmatch(rhs):
                target_map = {}
                break
            predicate, prior = context[0]
            if predicate is None:
                parsed = None
                tested: list[int] = []
                if controller is None:
                    # `else` alone cannot identify the controller; wait for a
                    # predicate-bearing branch, then resolve the union below.
                    pass
                else:
                    tested_values: set[int] = set()
                    for prior_text in prior:
                        prior_pred = _predicate_values(prior_text)
                        if prior_pred is None or prior_pred[0].casefold() != controller.casefold():
                            tested_values = set()
                            break
                        tested_values.update(prior_pred[1])
                    tested = sorted(tested_values)
                if controller is not None:
                    allowed = [value for value in _domain(controller, key_swaps) if value not in tested]
                else:
                    allowed = []
            else:
                parsed = _predicate_values(predicate)
                if parsed is None:
                    target_map = {}
                    break
                name, allowed_values = parsed
                if controller is not None and name.casefold() != controller.casefold():
                    target_map = {}
                    break
                controller = controller or name
                excluded: set[int] = set()
                for prior_text in prior:
                    prior_pred = _predicate_values(prior_text)
                    if prior_pred is None or prior_pred[0].casefold() != controller.casefold():
                        excluded = set()
                        break
                    excluded.update(prior_pred[1])
                allowed = [value for value in allowed_values if value not in excluded]
            if controller is None or not _domain(controller, key_swaps):
                target_map = {}
                break
            target = int(rhs)
            target_map.setdefault(target, set()).update(allowed)
            covers.update(allowed)
        if not target_map or controller is None:
            continue
        domain = _domain(controller, key_swaps)
        if set(covers) != set(domain):
            continue
        if any(not values for values in target_map.values()):
            continue
        # Reject overlapping targets: the source branch chain should be exclusive.
        seen: set[int] = set()
        for values in target_map.values():
            if seen & set(values):
                target_map = {}
                break
            seen.update(values)
        if not target_map:
            continue
        aliases[variable] = {
            'controller': controller,
            'domain': domain,
            'default': defaults.get(variable, 0),
            'values': {value: sorted(items) for value, items in sorted(target_map.items())},
        }
    return aliases


def _or_expression(controller: str, values: list[int]) -> str:
    if not values:
        return f'({controller} == {_SENTINEL})'
    return '(' + ' || '.join(f'{controller} == {value}' for value in values) + ')'


def expand_derived_conditions(text: str, aliases: dict[str, dict]) -> str:
    """Rewrite derived-variable atoms into controller-variable predicates."""
    if not text or not aliases:
        return text
    names = sorted(aliases, key=len, reverse=True)
    pattern = re.compile(
        r'(?<![\\\w])(' + '|'.join(re.escape(name) for name in names) + r')'
        r'(?:\s*(==|!=)\s*(-?\d+))?'
    )

    def replace(match: re.Match) -> str:
        variable = match.group(1)
        info = aliases.get(variable)
        if not info:
            return match.group(0)
        controller = info['controller']
        domain = list(info.get('domain') or ())
        values = info.get('values') or {}
        operator = match.group(2)
        if operator is None:
            truthy = values.get(1, [])
            return _or_expression(controller, list(truthy))
        target = int(match.group(3))
        selected = values.get(target)
        if operator == '==':
            if selected is None:
                # The derived variable's initial value can be a base/fallback
                # state that the controller never selects after [Present] runs.
                # Its draws still carry the unmodified donor geometry; hiding
                # them makes arms/cuffs disappear (Gilberta's shoubi==0 parts).
                if target == info.get('default'):
                    return _or_expression(controller, domain)
                return _or_expression(controller, [])
            return _or_expression(controller, list(selected))
        remaining = [value for value in domain if value not in (selected or [])]
        return _or_expression(controller, remaining)

    return pattern.sub(replace, text)


def expand_component_derived_conditions(components: dict, aliases: dict[str, dict]) -> int:
    """Rewrite draw/pass-through conditions in place; return changed count."""
    if not aliases:
        return 0
    changed = 0
    for component in components.values():
        for draw in component.draws:
            rewritten = [expand_derived_conditions(condition, aliases) for condition in draw.conditions]
            if rewritten != draw.conditions:
                draw.conditions = rewritten
                changed += 1
        if component.pass_through_conditions:
            rewritten_stacks = [
                tuple(expand_derived_conditions(condition, aliases) for condition in stack)
                for stack in component.pass_through_conditions
            ]
            if rewritten_stacks != component.pass_through_conditions:
                component.pass_through_conditions = rewritten_stacks
                changed += 1
        if component.vanilla_fallback_conditions:
            rewritten_fallbacks = [
                expand_derived_conditions(condition, aliases)
                for condition in component.vanilla_fallback_conditions
            ]
            if rewritten_fallbacks != component.vanilla_fallback_conditions:
                component.vanilla_fallback_conditions = rewritten_fallbacks
                changed += 1
    return changed
