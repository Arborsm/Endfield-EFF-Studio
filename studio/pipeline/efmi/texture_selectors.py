"""Evaluate one finite EFMI texture-selection branch before shader dispatch."""
import re


def compute_bindings_at_run(lines, target, scalar_values, *, initial=None, require_untinted=False,
                            resolve_helper=None, parameters=None, at_dispatch=False):
    """Snapshot compute textures at the first active call to a specific shader."""
    values = {name.casefold(): value for name, value in scalar_values.items()}
    slots = dict(initial or {})
    snapshots = []
    tint_modes = {}
    branches = []
    active = True

    def condition(expr):
        match = re.fullmatch(r'(\$[\\\w]+)\s*(==|!=)\s*(-?\d+)', expr, re.I)
        if not match or match[1].casefold() not in values:
            raise ValueError('unresolved compute branch: ' + expr)
        equal = values[match[1].casefold()] == int(match[3])
        return equal if match[2] == '==' else not equal

    def replay_lines():
        stack = [(iter(lines), None, 0)]
        while stack:
            iterator, owner, depth = stack[-1]
            raw = next(iterator, None)
            if raw is None:
                if len(branches) != depth:
                    raise ValueError('unterminated compute condition')
                stack.pop()
                continue
            call = re.fullmatch(r'run\s*=\s*(\S+)', raw.partition(';')[0].strip(), re.I)
            if active and call and resolve_helper and (at_dispatch or call[1].casefold() != target.casefold()):
                helper = resolve_helper(owner, call[1])
                if helper is None or any(helper is frame[1] for frame in stack):
                    raise ValueError('unresolved or recursive compute helper: ' + call[1])
                stack.append((iter(helper.lines), helper, len(branches)))
                continue
            if at_dispatch and active and re.match(r'^\s*dispatch\s*=', raw, re.I):
                if owner is None or not any(frame[1] is dispatch_shader for frame in stack):
                    raise ValueError('unexpected compute dispatch')
                yield 'run = ' + target
                continue
            yield raw

    dispatch_shader = resolve_helper(None, target) if at_dispatch and resolve_helper else None
    if at_dispatch and dispatch_shader is None:
        raise ValueError('unresolved dispatch shader: ' + target)
    for raw in replay_lines():
        line = raw.partition(';')[0].strip()
        branch = re.fullmatch(r'(if|elif|else\s+if)\s+(.+)', line, re.I)
        if branch and branch[1].casefold() == 'if':
            parent = active
            active = parent and condition(branch[2])
            branches.append((parent, active, False))
        elif branch or line.casefold() == 'else':
            if not branches or branches[-1][2]:
                raise ValueError('unexpected compute branch: ' + line)
            parent, taken, _ = branches[-1]
            active = parent and not taken and (branch is None or condition(branch[2]))
            branches[-1] = parent, taken or active, branch is None
        elif line.casefold() == 'endif':
            if not branches:
                raise ValueError('unmatched compute endif')
            active = branches.pop()[0]
        elif active:
            assignment = re.fullmatch(r'(cs-[tu]\d+)\s*=\s*(.+)', line, re.I)
            call = re.fullmatch(r'run\s*=\s*(\S+)', line, re.I)
            parameter = re.fullmatch(r'([xyzw]\d+)\s*=\s*(.+)', line, re.I)
            if parameter and (require_untinted or parameters is not None):
                name = parameter[1].casefold()
                rhs = parameter[2].casefold()
                try:
                    mode = float(rhs)
                except ValueError:
                    mode = values.get(rhs)
                if parameters is not None:
                    parameters[name] = mode
                if require_untinted and name.startswith('w'):
                    tint_modes[name] = mode
            elif assignment:
                slot, source = assignment.groups()
                binding = re.fullmatch(r'(?:(?:ref|reference)\s+)?(Resource[\\\w]+|null)', source, re.I)
                if not binding:
                    raise ValueError('unsupported compute binding: ' + line)
                if binding[1].casefold() == 'null':
                    slots.pop(slot.casefold(), None)
                else:
                    slots[slot.casefold()] = binding[1]
            elif call:
                if call[1].casefold() != target.casefold():
                    raise ValueError('unresolved compute helper: ' + call[1])
                if any(mode != 0 for mode in tint_modes.values()):
                    raise ValueError('active or unresolved compute tint mode')
                snapshots.append(slots.copy())
                # The callee may clear or rebind slots before a subsequent call.
                break
    else:
        if branches:
            raise ValueError('unterminated compute condition')
    return snapshots


def texture_slot_choices(lines, variable, values, slot, *, initial=None):
    """Resolve a flat if/elif/else selector for each requested integer state."""
    choices = dict.fromkeys(values, initial)
    condition = re.compile(re.escape(variable) + r'\s*==\s*(-?\d+)', re.I)
    binding = re.compile(re.escape(slot) + r'\s*=\s*(?:(?:ref|reference)\s+)?(Resource[\w\\]+|null)', re.I)
    assignment = re.compile(re.escape(slot) + r'\s*=', re.I)
    active = set(choices)
    remaining = None
    saw_else = False
    for raw in lines:
        line = raw.partition(';')[0].strip()
        branch = re.fullmatch(r'(if|elif|else\s+if)\s+(.+)', line, re.I)
        if branch:
            if branch[1].lower() == 'if':
                if remaining is not None:
                    raise ValueError('nested texture selector')
                remaining = set(choices)
                saw_else = False
            elif remaining is None or saw_else:
                raise ValueError('unexpected elif in texture selector')
            test = condition.fullmatch(branch[2].strip())
            if not test:
                raise ValueError('unsupported texture selector condition: ' + branch[2])
            active = remaining.intersection((int(test[1]),))
            remaining -= active
        elif line.lower() == 'else':
            if remaining is None or saw_else:
                raise ValueError('unexpected else in texture selector')
            saw_else = True
            active = remaining.copy()
        elif line.lower() == 'endif':
            if remaining is None:
                raise ValueError('unmatched endif in texture selector')
            remaining = None
            active = set(choices)
        elif assignment.match(line):
            match = binding.fullmatch(line)
            if not match:
                raise ValueError('unsupported texture binding: ' + line)
            resource = match[1] if match[1].lower() != 'null' else None
            for value in active:
                choices[value] = resource
    if remaining is not None:
        raise ValueError('unterminated texture selector')
    return choices
