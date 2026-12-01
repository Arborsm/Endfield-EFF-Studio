"""Default-state visibility evaluation for EFMI draw conditions."""
from __future__ import annotations

import ast
import re
from typing import Iterable


_RUNTIME_VAR_RE = re.compile(
    r'^\$(?:slot_pass|efmi_guard_\w+_pass|velo_\w+_pass|lod_level|mod_enabled|object_detected)$',
    re.IGNORECASE,
)


def _three_valued(expr: str, defaults: dict[str, int], dynamic: set[str]) -> bool | None:
    """Evaluate a condition with ``True``/``False``/``None`` (unknown) semantics."""
    source = re.sub(r'\$(\w+)', lambda match: 'v_' + match.group(1), expr)
    source = source.replace('&&', ' and ').replace('||', ' or ')
    source = re.sub(r'(?<![=!<>])!(?!=)', ' not ', source)
    try:
        tree = ast.parse(source, mode='eval')
    except SyntaxError:
        return None

    def variable_value(name: str):
        if name in dynamic or _RUNTIME_VAR_RE.fullmatch(name):
            return None
        return defaults.get(name)

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant):
            return node.value if isinstance(node.value, (int, float, bool)) else None
        if isinstance(node, ast.Name):
            if not node.id.startswith('v_'):
                return None  # `ps` / `vs` render-pass predicates
            return variable_value('$' + node.id[2:])
        if isinstance(node, ast.UnaryOp):
            value = walk(node.operand)
            if value is None:
                return None
            if isinstance(node.op, ast.Not):
                return not value
            if isinstance(node.op, ast.USub):
                return -value
            if isinstance(node.op, ast.UAdd):
                return +value
            return None
        if isinstance(node, ast.BoolOp):
            values = [walk(value) for value in node.values]
            if isinstance(node.op, ast.And):
                if any(value is False for value in values):
                    return False
                return True if all(value is True for value in values) else None
            if any(value is True for value in values):
                return True
            return False if all(value is False for value in values) else None
        if isinstance(node, ast.BinOp):
            left, right = walk(node.left), walk(node.right)
            if left is None or right is None:
                return None
            operations = {ast.Add: lambda: left + right, ast.Sub: lambda: left - right,
                          ast.Mult: lambda: left * right, ast.Div: lambda: left / right,
                          ast.Mod: lambda: left % right}
            operation = operations.get(type(node.op))
            return operation() if operation else None
        if isinstance(node, ast.Compare):
            left = walk(node.left)
            if left is None:
                return None
            for operator, comparator in zip(node.ops, node.comparators):
                right = walk(comparator)
                if right is None:
                    return None
                if isinstance(operator, ast.Eq):
                    ok = left == right
                elif isinstance(operator, ast.NotEq):
                    ok = left != right
                elif isinstance(operator, ast.Lt):
                    ok = left < right
                elif isinstance(operator, ast.LtE):
                    ok = left <= right
                elif isinstance(operator, ast.Gt):
                    ok = left > right
                elif isinstance(operator, ast.GtE):
                    ok = left >= right
                else:
                    return None
                if not ok:
                    return False
                left = right
            return True
        return None

    return walk(tree)


def default_condition_visible(conditions: Iterable[str], defaults: dict[str, int],
                              dynamic: set[str] | None = None) -> bool:
    """Evaluate default-state visibility for EFMI draw conditions.

    Runtime pass guards (`$lod_level`, `ps`/`vs`), variables written by command
    lists, and undeclared variables are treated as unknown rather than guessed;
    a condition is only reported invisible when it is definitely false.
    """
    dynamic = set(dynamic or ())
    for condition in conditions:
        state = _three_valued(str(condition), defaults, dynamic)
        if state is False:
            return False
    return True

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


def collect_dynamic_variables(sections) -> set[str]:
    """Return ``$variables`` written by command lists (runtime state)."""
    dynamic: set[str] = set()
    for section in sections:
        name = str(getattr(section, 'name', '') or '').lower()
        # Key/KeySwap value lists (`$x = 0,1`) are declarations, not writes.
        if name.startswith('key') or name.startswith('keyswap'):
            continue
        for raw in getattr(section, 'lines', ()) or ():
            stripped = str(raw).strip()
            if not stripped or stripped.startswith(';'):
                continue
            match = re.match(r'(\$[\\\w]+)\s*=\s*', stripped)
            if match:
                dynamic.add(match.group(1))
    return dynamic
