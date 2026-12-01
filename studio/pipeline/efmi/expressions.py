"""Small, safe EFMI expression evaluators used for default-state analysis."""
from __future__ import annotations

import ast
import re

from studio.pipeline.efmi.model import IniSection


def eval_default_expression(expr: str, values: dict[str, int]) -> int | bool | None:
    """Evaluate an EFMI scalar expression using default variable values."""
    source = re.sub(r'\$(\w+)', lambda m: f'v_{m.group(1)}', expr)
    source = source.replace('&&', ' and ').replace('||', ' or ')
    source = re.sub(r'(?<![=!<>])!(?!=)', ' not ', source)
    try:
        # `!` at the start expands to a leading space, which is an
        # IndentationError in eval mode — strip before parsing.
        tree = ast.parse(source.strip(), mode='eval')
    except SyntaxError:
        return None

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant):
            return node.value if isinstance(node.value, (int, float, bool)) else None
        if isinstance(node, ast.Name):
            if node.id.startswith('v_'):
                return values.get('$' + node.id[2:], 0)
            return values.get('$' + node.id, 0)
        if isinstance(node, ast.UnaryOp):
            value = walk(node.operand)
            if value is None:
                return None
            if isinstance(node.op, ast.Not):
                return not bool(value)
            if isinstance(node.op, ast.USub):
                return -value
            if isinstance(node.op, ast.UAdd):
                return +value
            return None
        if isinstance(node, ast.BoolOp):
            vals = [walk(v) for v in node.values]
            if any(v is None for v in vals):
                return None
            return all(vals) if isinstance(node.op, ast.And) else any(vals)
        if isinstance(node, ast.BinOp):
            left, right = walk(node.left), walk(node.right)
            if left is None or right is None:
                return None
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                return left / right
            if isinstance(node.op, ast.Mod):
                return left % right
            return None
        if isinstance(node, ast.Compare):
            left = walk(node.left)
            if left is None:
                return None
            for op, comparator in zip(node.ops, node.comparators):
                right = walk(comparator)
                if right is None:
                    return None
                ok = (
                    left == right if isinstance(op, ast.Eq) else
                    left != right if isinstance(op, ast.NotEq) else
                    left < right if isinstance(op, ast.Lt) else
                    left <= right if isinstance(op, ast.LtE) else
                    left > right if isinstance(op, ast.Gt) else
                    left >= right if isinstance(op, ast.GtE) else
                    None
                )
                if ok is None or not ok:
                    return ok
                left = right
            return True
        return None

    return walk(tree)


def eval_condition_default(expr: str, values: dict[str, int]) -> bool | None:
    """Boolean-context variant of :func:`eval_default_expression`.

    Bare variables evaluate to their numeric default (``0``/``1``/…), so a
    plain ``if $mask`` returns an ``int`` rather than a ``bool``.  In a boolean
    context any non-zero value means the condition holds; ``None`` stays
    ``None`` (the expression could not be evaluated statically).
    """
    value = eval_default_expression(expr, values)
    return None if value is None else bool(value)


def apply_command_defaults(sections: list[IniSection], section_name: str, defaults: dict[str, int]) -> None:
    """Apply simple variable assignments in a command section for default state."""
    section = next((s for s in sections if s.name == section_name), None)
    if section is None:
        return
    frames: list[dict[str, bool]] = []
    active = True
    for raw in section.lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith(';'):
            continue
        if stripped.startswith('if '):
            parent = active
            condition = eval_default_expression(stripped[3:].strip(), defaults)
            current = parent and bool(condition)
            frames.append({'parent': parent, 'taken': current})
            active = current
            continue
        if stripped.startswith('elif ') and frames:
            frame = frames[-1]
            condition = eval_default_expression(stripped[5:].strip(), defaults)
            active = frame['parent'] and not frame['taken'] and bool(condition)
            frame['taken'] = frame['taken'] or active
            continue
        if stripped == 'else' and frames:
            frame = frames[-1]
            active = frame['parent'] and not frame['taken']
            frame['taken'] = True
            continue
        if stripped.startswith('endif') and frames:
            active = frames.pop()['parent']
            continue
        if not active or stripped.startswith('post '):
            continue
        assign = re.fullmatch(r'(\$\w+)\s*=\s*(.+)', stripped)
        if assign:
            value = eval_default_expression(assign.group(2), defaults)
            if value is not None:
                try:
                    defaults[assign.group(1)] = int(value) if float(value).is_integer() else value
                except (TypeError, ValueError, OverflowError):
                    pass
