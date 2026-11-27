"""Default-state visibility evaluation for EFMI draw conditions."""
from __future__ import annotations

import re
from typing import Iterable


def default_condition_visible(conditions: Iterable[str], defaults: dict[str, int]) -> bool:
    """Evaluate simple default-state visibility for EFMI draw conditions.

    Unknown variables, runtime render-pass guards (`$slot_pass`, `$efmi_guard_*_pass`,
    `$lod_level`, `vs`, `ps`), and non-simple expressions are treated as visible rather
    than guessed. Bare `$flag` means non-zero; `!$flag` means zero.
    """
    runtime_pass_var_re = re.compile(r'^\$(?:slot_pass|efmi_guard_\w+_pass|velo_\w+_pass|lod_level)$', re.IGNORECASE)

    def atom_visible(atom: str) -> bool | None:
        atom = atom.strip()
        neg = False
        if atom.startswith('!(') and atom.endswith(')'):
            neg = True
            atom = atom[2:-1].strip()
        m = re.fullmatch(r'(!)?(\$[\\\w]+)', atom)
        if m:
            var_name = m.group(2)
            if runtime_pass_var_re.fullmatch(var_name):
                return None
            value = defaults.get(var_name)
            if value is None:
                return None
            is_neg = bool(m.group(1)) ^ neg
            return (value == 0) if is_neg else (value != 0)
        m = re.fullmatch(r'(\$[\\\w]+)\s*(==|!=|>=|<=|>|<)\s*(-?\d+)', atom)
        if not m:
            return None
        var_name = m.group(1)
        if runtime_pass_var_re.fullmatch(var_name):
            return None
        value = defaults.get(var_name)
        if value is None:
            return None
        expected = int(m.group(3))
        res = {
            '==': value == expected,
            '!=': value != expected,
            '>=': value >= expected,
            '<=': value <= expected,
            '>': value > expected,
            '<': value < expected,
        }[m.group(2)]
        return (not res) if neg else res

    for condition in conditions:
        for atom in re.split(r'\s*&&\s*', condition):
            visible = atom_visible(atom)
            if visible is False:
                return False
    return True
