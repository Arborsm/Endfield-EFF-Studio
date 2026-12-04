"""Canonical switch-state domain, condition intersection, and default visibility.

Consolidates EFMI switch variable domain/initial-value resolution and
pass-through draw default-visibility checks used across the EFMI/BEM pipelines
and viewer bridges.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
import re

from studio.pipeline.efmi.expressions import eval_condition_default

_VARIABLE_RE = re.compile(r'\$(\w+)')

__all__ = [
    'condition_variables',
    'intersect_switch_conditions',
    'pass_through_visible',
    'switch_states',
    'visible_at_defaults',
]


def condition_variables(conditions: Iterable[str] | None) -> set[str]:
    """Return the ``$variable`` names referenced by ``conditions``.

    Args:
        conditions: Optional iterable of raw INI condition expressions.

    Returns:
        Set of ``$``-prefixed variable names appearing in the expressions.
    """
    found: set[str] = set()
    for condition in conditions or ():
        for name in _VARIABLE_RE.findall(str(condition)):
            found.add('$' + name)
    return found


def visible_at_defaults(
    conditions: Iterable[str] | None,
    defaults: Mapping[str, int],
    switch_variables: Iterable[str] | None = None,
) -> bool:
    """Return True when no switch condition blocks a draw at default values.

    Conditions that only reference framework/runtime variables (not a key-swap
    variable) are ignored because their INI default says nothing about runtime
    reachability.

    Args:
        conditions: Active condition expressions for a single draw.
        defaults: Declared INI variable defaults keyed by ``$variable``.
        switch_variables: Known key-swap variable names.

    Returns:
        True if the draw can run at default switch values, False otherwise.
    """
    known = set(switch_variables or ())
    if not known:
        return True
    for condition in conditions or ():
        variables = condition_variables([condition])
        # Conditions that mix runtime/framework variables (e.g.
        # `$mask && $mod_enabled`) cannot be judged from INI defaults; stay
        # conservative and keep the draw.
        if not variables or not variables <= known:
            continue
        if eval_condition_default(str(condition), dict(defaults)) is False:
            return False
    return True


def pass_through_visible(
    condition_stacks: Iterable[Iterable[str]] | None,
    defaults: Mapping[str, int],
    switch_variables: Iterable[str] | None = None,
) -> bool:
    """Return True when at least one pass-through draw runs at default values.

    Several EFMI patterns depend on runtime toggle variables without owning an
    author mesh: ``drawindexed = INDEX_COUNT, FIRST_INDEX, FIRST_VERTEX`` inside
    ``if $mask == 1`` redraws the native renderer. EFF can only hide a native
    renderer unconditionally (``[Replace] handling=skip``), so the converter
    reproduces the default state when every pass-through draw is blocked.

    Args:
        condition_stacks: Active condition stack for each placeholder draw
            (``[]`` for an unconditional ``draw = from_caller``).
        defaults: Declared INI variable defaults keyed by ``$variable``.
        switch_variables: Known key-swap variable names.

    Returns:
        True if no placeholder stacks exist or at least one stack is visible at
        default switch values.
    """
    stacks = list(condition_stacks or ())
    if not stacks:
        return True
    return any(
        visible_at_defaults(stack, defaults, switch_variables)
        for stack in stacks
    )


def intersect_switch_conditions(
    conditions: Iterable[tuple[str, int | Iterable[int]]],
) -> dict[str, tuple[int, ...]] | None:
    """Intersect per-variable switch state constraints for an object variant.

    Args:
        conditions: Pairs of ``(variable, allowed_value_or_values)``. Variable
            lookup is case-insensitive while preserving the first seen spelling.

    Returns:
        Mapping from canonical variable name to sorted tuple of allowed state
        integers, or ``None`` if any variable's intersection is empty
        (unreachable variant).
    """
    allowed: dict[str, set[int]] = {}
    spellings: dict[str, str] = {}
    for variable, values in conditions:
        variable = spellings.setdefault(variable.casefold(), variable)
        if isinstance(values, int):
            state_iter: Iterable[int] = (values,)
        else:
            state_iter = values
        states = set(state_iter)
        if variable in allowed:
            states.intersection_update(allowed[variable])
        if not states:
            return None
        allowed[variable] = states
    return {
        variable: tuple(sorted(states)) for variable, states in allowed.items()
    }


def switch_states(
    variable: str,
    declared: Iterable[int | float],
    observed: Iterable[int],
    defaults: Mapping[str, int],
) -> tuple[list[int], int]:
    """Resolve the ordered state domain and initial default for a switch.

    Preserves explicit ``[Key*]`` cycle order before appending additional
    observed draw/colour states, expands single-state booleans to ``[0, 1]`` or
    ``[v, v + 1]``, and falls back to ``1`` when only state ``1`` is observed
    without an explicit default.

    Args:
        variable: Switch variable name (e.g. ``'$coat'``).
        declared: Cycle values declared in ``[Key*]`` sections.
        observed: State values observed across draw/material conditions.
        defaults: Declared INI variable defaults keyed by ``$variable``.

    Returns:
        Tuple of ``(ordered_values, default_value)``.
    """
    values = list(
        dict.fromkeys(int(v) for v in declared if isinstance(v, (int, float)))
    )
    seen = set(observed)
    for value in sorted(seen):
        if value not in values:
            values.append(value)
    if not values or values in ([0], [1]):
        values = [0, 1]
    elif len(values) == 1:
        values.append(values[0] + 1)
    fallback = 1 if 1 in seen and 0 not in seen else values[0]
    default_raw = defaults.get(variable)
    if default_raw is None and '\\' in variable:
        # Machine-rewritten persist variables commonly keep only the leaf
        # `$foo = 1` declaration while runtime conditions use the full
        # `$\Namespace\...\foo` spelling.
        default_raw = defaults.get('$' + variable.rsplit('\\', 1)[-1])
    if default_raw is None:
        variable_cf = variable.casefold()
        leaf_cf = (
            ('$' + variable.rsplit('\\', 1)[-1]).casefold()
            if '\\' in variable
            else ''
        )
        for key, value in defaults.items():
            key_cf = str(key).casefold()
            if key_cf == variable_cf or (leaf_cf and key_cf == leaf_cf):
                default_raw = value
                break
    default = int(default_raw) if default_raw is not None else fallback
    return values, default if default in values else values[0]
