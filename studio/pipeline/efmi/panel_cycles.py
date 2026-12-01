"""Recover finite integer cycles from panel click handlers."""
import re
from studio.pipeline.efmi.component_scan import build_section_map, resolve_section_name


_WRAP = re.compile(
    r'^if\s+(?P<var>\$[\\\w]+)\s*==\s*(?P<last>-?\d+)\n'
    r'(?P=var)\s*=\s*(?P<first>-?\d+)\nelse\n'
    r'(?P=var)\s*=\s*(?P=var)\s*\+\s*1\nendif$',
    re.MULTILINE | re.IGNORECASE,
)


_VAR = r'\$[\\\w]+'


_POST_INCREMENT = re.compile(
    rf'^(?P<var>{_VAR})\s*=\s*(?P=var)\s*\+\s*1\n'
    r'if\s+(?P=var)\s*>\s*(?P<last>-?\d+)\n'
    r'(?P=var)\s*=\s*(?P<first>-?\d+)\nendif$', re.M | re.I,
)


def _explicit_cycles(body):
    branch = rf'(?:if|elif|else\s+if)\s+({_VAR})\s*==\s*(-?\d+)\n({_VAR})\s*=\s*(-?\d+)'
    pattern = rf'^if\s+{_VAR}\s*==\s*-?\d+\n{_VAR}\s*=\s*-?\d+\n(?:{branch}\n)*else\n({_VAR})\s*=\s*(-?\d+)\nendif$'
    for match in re.finditer(pattern, body, re.M | re.I):
        variable, fallback = match.groups()[-2:]
        edges = {}
        for tested, value, assigned, target in re.findall(branch, match[0], re.I):
            if tested.casefold() != variable.casefold() or assigned.casefold() != variable.casefold() or int(value) in edges:
                break
            edges[int(value)] = int(target)
        else:
            states = set(edges.values()) | {int(fallback)}
            untested = states - edges.keys()
            if len(untested) != 1 or states != set(edges) | untested or max(states) - min(states) + 1 != len(states):
                continue
            start, = untested
            edges[start] = int(fallback)
            visited = set()
            state = start
            while state not in visited:
                visited.add(state)
                state = edges[state]
            if state == start and visited == states:
                yield variable, (min(states), max(states))


def _commands(section):
    return [line for raw in section.lines if (line := raw.partition(';')[0].strip().casefold())]


def _grid_button(lines, choice):
    for line in lines:
        match = re.fullmatch(rf'local\s+({_VAR})\s*=\s*({_VAR})\s*\*\s*({_VAR})\s*\+\s*({_VAR})', line)
        if not match:
            continue
        index, row, width, column = map(re.escape, match.groups())
        if not any(re.fullmatch(rf'{re.escape(choice)}\s*=\s*{index}', item) for item in lines):
            continue
        rollover = (rf'^{column}\s*=\s*{column}\s*\+\s*1\nif\s+{column}\s*==\s*{width}\n'
                    rf'{column}\s*=\s*0\n{row}\s*=\s*{row}\s*\+\s*1\nendif$')
        if re.search(rollover, '\n'.join(lines), re.M):
            return match[2], match[4]


def _grid_domains(sections):
    index = build_section_map(sections)
    lookup = {key.casefold(): value for key, value in index.items()}
    move = re.compile(rf'({_VAR})\s*=\s*({_VAR})')
    for section in sections:
        if not section.name.casefold().startswith('commandlist'):
            continue
        lines = _commands(section)
        for start, line in enumerate(lines):
            assignment = move.fullmatch(line)
            if not assignment:
                continue
            choice, variable = assignment.groups()
            restore = re.compile(rf'{re.escape(variable)}\s*=\s*{re.escape(choice)}')
            stop = next((i for i in range(start + 1, len(lines)) if restore.fullmatch(lines[i])), None)
            if stop is None:
                continue
            calls = []
            for item in lines[start + 1:stop]:
                call = re.fullmatch(r'run\s*=\s*(\S+)', item)
                if call:
                    calls.append(call[1])
                elif not re.fullmatch(r'ps-t\d+\s*=\s*resource[\\\w]+', item):
                    break
            else:
                if len(calls) < 2 or len(set(calls)) != 1:
                    continue
                def local_target(name):
                    if section.namespace and '\\' not in name and name.startswith('commandlist'):
                        scoped = '\\'.join(('commandlist', section.namespace.casefold(), name[11:]))
                        if scoped in lookup:
                            return lookup[scoped]
                    return lookup.get(name) or resolve_section_name(index, name)
                button = local_target(calls[0])
                counters = _grid_button(_commands(button), choice) if button else None
                if not counters:
                    continue
                for item in lines[:start]:
                    init = re.fullmatch(r'run\s*=\s*(\S+)', item)
                    helper = local_target(init[1]) if init else None
                    if helper and all(any(re.fullmatch(rf'{re.escape(c)}\s*=\s*0', cmd)
                                          for cmd in _commands(helper)) for c in counters):
                        yield variable, (0, len(calls) - 1)
                        break


def panel_cycle_domains(sections):
    """Return consistent wrap/increment domains observed in executable INI lines."""
    sections = list(sections)
    bounds = {}
    for variable, domain in _grid_domains(sections):
        bounds.setdefault(variable, set()).add(domain)
    for section in sections:
        if not section.name.casefold().startswith(('commandlist', 'present')):
            continue
        lines = (line.partition(';')[0].strip() for line in section.lines)
        body = '\n'.join(line for line in lines if line)
        for match in re.finditer(r'^(\$[\\\w]+)\s*=\s*1\s*-\s*\1$', body, re.M | re.I):
            bounds.setdefault(match[1], set()).add((0, 1))
        for variable, domain in _explicit_cycles(body):
            bounds.setdefault(variable, set()).add(domain)
        for match in re.finditer(r'^(\$[\\\w]+)\s*=\s*\1\s*\+\s*1\s*\n\1\s*=\s*\1\s*%\s*(\d+)$', body, re.M | re.I):
            if int(match[2]) > 1:
                bounds.setdefault(match[1], set()).add((0, int(match[2]) - 1))
        for match in (*_WRAP.finditer(body), *_POST_INCREMENT.finditer(body)):
            first, last = int(match['first']), int(match['last'])
            if first < last:
                bounds.setdefault(match['var'], set()).add((first, last))
    # A local draw and a button in a sibling namespace can refer to the same
    # declared global. Only expose a short alias with a unique declaring owner.
    owners = {}
    for section in sections:
        if section.name.casefold() != 'constants':
            continue
        for raw in section.lines:
            decl = re.match(r'\s*global\s+(?:persist\s+)?\$(\w+)\b', raw, re.I)
            if decl:
                owners.setdefault(decl[1].casefold(), set()).add(section.namespace.casefold())
    for name, domains in list(bounds.items()):
        parts = name.casefold().split('\\')
        if len(parts) == 3 and parts[0] == '$' and owners.get(parts[2]) == {parts[1]}:
            bounds.setdefault('$' + parts[2], set()).update(domains)
    return {var: next(iter(options)) for var, options in sorted(bounds.items()) if len(options) == 1}
