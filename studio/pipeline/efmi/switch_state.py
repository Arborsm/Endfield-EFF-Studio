"""Default-state analysis for EFMI switch variables.

Several EFMI patterns depend on runtime toggle variables without owning an
author mesh: ``drawindexed = INDEX_COUNT, FIRST_INDEX, FIRST_VERTEX`` inside
``if $mask == 1`` redraws the *native* renderer. EFF can only hide a native
renderer unconditionally (``[Replace] handling=skip``), so the converter must at
least reproduce the default state: when every pass-through draw of a component
is blocked by a switch variable's default value, the component is hidden in the
source mod too.
"""
from __future__ import annotations

import re
from typing import Iterable

from studio.pipeline.efmi.expressions import eval_default_expression

_VARIABLE_RE = re.compile(r'\$(\w+)')


def condition_variables(conditions: Iterable[str] | None) -> set[str]:
    """Return the ``$variable`` names referenced by *conditions*."""
    found: set[str] = set()
    for condition in conditions or ():
        for name in _VARIABLE_RE.findall(str(condition)):
            found.add('$' + name)
    return found


def visible_at_defaults(conditions: Iterable[str] | None, defaults: dict[str, int],
                        switch_variables: Iterable[str] | None = None) -> bool:
    """True when no *switch* condition blocks this draw at default values.

    Conditions that only reference framework/runtime variables (not a key-swap
    variable) are ignored: their default value says nothing about reachability.
    """
    known = set(switch_variables or ())
    if not known:
        return True
    for condition in conditions or ():
        variables = condition_variables([condition])
        # Conditions that mix runtime/framework variables (e.g. `$mask && $mod_enabled`)
        # cannot be judged from INI defaults; stay conservative and keep the draw.
        if not variables or not variables <= known:
            continue
        if eval_default_expression(str(condition), defaults) is False:
            return False
    return True


def pass_through_visible(condition_stacks: Iterable[Iterable[str]] | None,
                         defaults: dict[str, int],
                         switch_variables: Iterable[str] | None = None) -> bool:
    """True when at least one pass-through draw can run at default values.

    ``condition_stacks`` holds the active condition stack for each placeholder
    draw (``[]`` for an unconditional ``draw = from_caller``).
    """
    stacks = list(condition_stacks or ())
    if not stacks:
        return True
    return any(visible_at_defaults(stack, defaults, switch_variables) for stack in stacks)
