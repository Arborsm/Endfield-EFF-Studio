"""File-backed KatFXMatcap Clear/Set material bindings at indexed draw sites."""
import re
from dataclasses import dataclass, field, replace
from itertools import product

from studio.pipeline.efmi.component_scan import resolve_section_name


@dataclass
class MaterialSelection:
    condition: str
    textures: dict[str, str]

    variants: list[tuple[str, dict]] = field(default_factory=list)

    def draws(self, draw):
        selected = replace(draw, texture_refs={**draw.texture_refs, **self.textures})
        if self.variants:
            return [replace(selected, conditions=[*draw.conditions, guard],
                            texture_refs={**selected.texture_refs, **changes})
                    for guard, changes in self.variants]
        if not self.condition:
            return [selected]
        return [
            replace(selected, conditions=[*draw.conditions, self.condition]),
            replace(draw, conditions=[*draw.conditions, f'!({self.condition})']),
        ]


def _read_setter(section, resources):
    lines = [line for raw in section.lines if (line := raw.partition(';')[0].strip())]
    clear = r'run\s*=\s*CommandList\\KatFXMatcap\\Clear'
    commit = r'run\s*=\s*CommandList\\KatFXMatcap\\Set'
    if not lines or not re.fullmatch(clear, lines[0], re.I):
        return None
    body = lines[1:]
    condition = ''
    if body and body[-1].casefold() == 'endif':
        guard = re.fullmatch(r'if\s+(!?\$[\\\w]+)', body[0], re.I)
        if not guard:
            return None
        condition = guard[1]
        body = body[1:-1]
    if not body or not re.fullmatch(commit, body[-1], re.I):
        return None
    textures = {}
    kinds = {'diffuse': 'Diffuse', 'normalmap': 'NormalMap', 'lightmap': 'LightMap'}
    for line in body[:-1]:
        bind = re.fullmatch(r'Resource\\KatFXMatcap\\(Diffuse|NormalMap|LightMap)\s*=\s*(?:ref(?:erence)?\s+)?(Resource[\\\w]+)', line, re.I)
        if not bind:
            return None
        resource = resources.get(bind[2])
        if resource is None or not resource.normalized_filename:
            return None
        textures[kinds[bind[1].casefold()]] = bind[2]
    return MaterialSelection(condition, textures) if textures else None


def guarded_texture_draw_sites(sections, resources):
    """Follow per-draw aliases consumed by guarded TextureOverride.this writes."""
    aliases = {}
    roles = {'diffuse': 'Diffuse', 'normal': 'NormalMap', 'normalmap': 'NormalMap',
             'lightmap': 'LightMap', 'parameters': 'LightMap'}
    for section in sections:
        if not section.name.casefold().startswith('textureoverride'):
            continue
        lines = [raw.partition(';')[0].strip() for raw in section.lines]
        commands = [line for line in lines if line and not re.match(r'(hash|match_priority)\s*=', line, re.I)]
        if len(commands) != 3 or commands[2].casefold() != 'endif':
            continue
        guard = re.fullmatch(r'if\s+(\$\w+)', commands[0], re.I)
        alias = re.fullmatch(r'this\s*=\s*ref(?:erence)?\s+(Resource\w+)', commands[1], re.I)
        if guard and alias:
            name = alias[1].casefold()
            role = next((value for key, value in roles.items() if name.endswith(key)), None)
            if role:
                aliases[name] = (guard[1].casefold(), role)
    sites = {}
    if not aliases:
        return sites
    for section in sections:
        selected, flags, committed = {}, {}, {}
        for i, raw in enumerate(section.lines):
            line = raw.partition(';')[0].strip()
            if not line:
                continue
            if re.fullmatch(r'run\s*=\s*CommandList\\EFMIv1\\OverrideTextures', line, re.I):
                committed = {role: selected[name] for name, (flag, role) in aliases.items()
                             if flags.get(flag) and name in selected}
            elif re.match(r'drawindexed(?:instanced)?\s*=', line, re.I):
                if committed:
                    sites[id(section), i] = MaterialSelection('', committed)
            elif re.match(r'(?:if\s|elif\s|else\b|endif\b|run\s*=)', line, re.I):
                selected, flags, committed = {}, {}, {}
            else:
                lhs, sep, rhs = line.partition('=')
                name = lhs.strip().casefold()
                if not sep:
                    continue
                if name.startswith('$'):
                    flags[name] = rhs.strip() == '1'
                elif name in aliases:
                    selected.pop(name, None)
                    source = re.fullmatch(r'ref(?:erence)?\s+(Resource\w+)', rhs.strip(), re.I)
                    if source and source[1] in resources and resources[source[1]].normalized_filename:
                        selected[name] = source[1]
    return sites


def committed_alias_sites(sections, section_map, resources, defaults, key_swaps):
    """Follow staged texture aliases through a commit helper into a pixel shader."""
    transfers = {}
    active_aliases = set()
    roles = {'diffuse': 'Diffuse', 'lightmap': 'LightMap', 'normalmap': 'NormalMap', 'materialmask': 'Mask'}
    for section in sections:
        copies = {}
        sampled = set()
        for raw in section.lines:
            line = raw.partition(';')[0].strip()
            copy = re.fullmatch(r'(Resource\w+)\s*=\s*ref(?:erence)?\s+(Resource\w+)', line, re.I)
            if copy:
                copies[copy[1].casefold()] = copy[2].casefold()
            call = re.fullmatch(r'run\s*=\s*(CommandList\S+)', line, re.I)
            target = resolve_section_name(section_map, call[1]) if call else None
            if target and copies:
                for statement in target.lines:
                    bind = re.fullmatch(r'ps-t\d+\s*=\s*(?:ref(?:erence)?\s+)?(Resource\w+)',
                                        statement.partition(';')[0].strip(), re.I)
                    if bind:
                        sampled.add(bind[1].casefold())
        mapping = {copies[dest]: role for dest in sorted(sampled & copies.keys())
                   for suffix, role in roles.items() if copies[dest].endswith(suffix)}
        if mapping:
            transfers[id(section)] = mapping
            active_aliases.update(sampled & copies.keys())
    sites = {}
    if not transfers:
        return sites
    declared = {key.casefold(): key for key in defaults}
    for section in sections:
        pending = {}
        stack = []
        committed = None
        for i, raw in enumerate(section.lines):
            line = raw.partition(';')[0].strip()
            branch = re.fullmatch(r'(if|elif|else if)\s+(.+)', line, re.I)
            if branch:
                if branch[1].casefold() == 'if':
                    stack.append(branch[2])
                elif stack:
                    stack[-1] = branch[2]
                continue
            if line.casefold() == 'else' and stack:
                stack[-1] = ''
            elif line.casefold() == 'endif' and stack:
                stack.pop()
            assign = re.fullmatch(r'(Resource\w+)\s*=\s*ref(?:erence)?\s+(Resource\w+)', line, re.I)
            if assign and assign[2] in resources and resources[assign[2]].normalized_filename:
                pending.setdefault(assign[1].casefold(), []).append((tuple(stack), assign[2]))
            call = re.fullmatch(r'run\s*=\s*(CommandList\S+)', line, re.I)
            if call:
                target = resolve_section_name(section_map, call[1])
                mapping = transfers.get(id(target), {})
                if not mapping:
                    if target:
                        cleared = {match[1].casefold() for raw_target in target.lines
                                   if (match := re.fullmatch(r'(Resource\w+)\s*=\s*null',
                                                            raw_target.partition(';')[0].strip(), re.I))}
                        if cleared & active_aliases:
                            committed = None
                        for name in cleared:
                            pending.pop(name, None)
                    continue
                textures, variants = {}, {}
                axes = set()
                for alias, role in mapping.items():
                    for guards, resource in pending.get(alias, []):
                        if not guards:
                            textures[role] = resource
                        elif len(guards) == 1:
                            check = re.fullmatch(r'(\$\w+)\s*==\s*(-?\d+)', guards[0])
                            if check and check[1].casefold() in declared:
                                variable = declared[check[1].casefold()]
                                value = int(check[2])
                                axes.add(variable)
                                variants.setdefault((variable, value), {})[role] = resource
                branches = []
                if len(axes) == 1:
                    branches = [(f'{variable} == {value}', changes)
                                for (variable, value), changes in sorted(variants.items())]
                    fallback = ' && '.join(f'{variable} != {value}' for variable, value in sorted(variants))
                    axis = next(iter(axes))
                    domain = set(key_swaps.get(axis, {}).get('values', []))
                    if not domain or domain.difference(value for _, value in variants):
                        branches.append((fallback, {}))
                committed = MaterialSelection('', textures, branches) if textures or branches else None
                pending.clear()
            elif committed and re.match(r'drawindexed(?:instanced)?\s*=', line, re.I):
                sites[id(section), i] = committed
    return sites


def _delegated_material(section, section_map, resources):
    lines = [line.partition(';')[0].strip() for line in section.lines]
    lines = [line for line in lines if line]
    if not lines or not re.fullmatch(r'run\s*=\s*CommandList\\KatFXMatcap\\Clear', lines[0], re.I):
        return None
    staged, textures = {}, {}
    roles = {'resourced': 'Diffuse', 'resourcen': 'NormalMap', 'resourcel': 'LightMap'}
    for line in lines[1:]:
        if re.match(r'(?:if|elif|else|endif)\b', line, re.I):
            return None
        assign = re.fullmatch(r'(Resource[DNL])\s*=\s*ref\s+(Resource\w+)', line, re.I)
        if assign:
            resource = resources.get(assign[2])
            if not resource or not resource.normalized_filename:
                return None
            staged[assign[1].casefold()] = assign[2]
        call = re.fullmatch(r'run\s*=\s*(CommandList\S+)', line, re.I)
        target = resolve_section_name(section_map, call[1]) if call else None
        if not target:
            continue
        for raw in target.lines:
            statement = raw.partition(';')[0].strip()
            if re.match(r'(?:if|elif|else|endif)\b', statement, re.I):
                break
            slot = re.fullmatch(r'ps-t\d+\s*=\s*(?:ref\s+)?(Resource[DNL])', statement, re.I)
            if slot and slot[1].casefold() in staged:
                alias = slot[1].casefold()
                textures[roles[alias]] = staged[alias]
    return MaterialSelection('', textures) if textures else None


def direct_sampler_sites(sections, section_map, resources, key_swaps):
    """Trace named material inputs sampled directly by a binding command."""
    roles = {'diffuse': 'Diffuse', 'normalmap': 'NormalMap', 'lightmap': 'LightMap'}
    sampled = {}
    cleared = {}
    for section in sections:
        for raw in section.lines:
            statement = raw.partition(';')[0].strip()
            bind = re.fullmatch(r'ps-t\d+\s*=\s*(?:ref(?:erence)?\s+)?(Resource\w+)', statement, re.I)
            if bind:
                alias = bind[1].casefold()
                for suffix, role in roles.items():
                    if alias.endswith(suffix):
                        sampled.setdefault(id(section), {})[alias] = role
            reset = re.fullmatch(r'(Resource\w+)\s*=\s*null', statement, re.I)
            if reset:
                cleared.setdefault(id(section), set()).add(reset[1].casefold())
    if not sampled:
        return {}
    aliases = {alias for mapping in sampled.values() for alias in mapping}
    variables = {v.casefold(): v for v in key_swaps}
    sites = {}
    for section in sections:
        pending, stack, current = {}, [], None
        for index, raw in enumerate(section.lines):
            line = raw.partition(';')[0].strip()
            branch = re.fullmatch(r'(if|elif|else if)\s+(.+)', line, re.I)
            if branch:
                if branch[1].lower() == 'if':
                    stack.append([])
                if stack:
                    stack[-1].append(branch[2])
                continue
            if line.lower() == 'else' and stack:
                stack[-1].append(None)
                continue
            if line.lower() == 'endif' and stack:
                stack.pop()
                continue
            assign = re.fullmatch(r'(Resource\w+)\s*=\s*ref(?:erence)?\s+(Resource\w+)', line, re.I)
            if assign and assign[1].casefold() in aliases:
                resource = resources.get(assign[2])
                if resource and resource.normalized_filename:
                    pending.setdefault(assign[1].casefold(), []).append(
                        (tuple(tuple(frame) for frame in stack), assign[2]))
                continue
            call = re.fullmatch(r'run\s*=\s*(CommandList\S+)', line, re.I)
            if call:
                target = resolve_section_name(section_map, call[1])
                resets = cleared.get(id(target), set()) & aliases
                for alias in resets:
                    pending.pop(alias, None)
                if resets:
                    current = None
                mapping = sampled.get(id(target))
                if mapping:
                    current = _sample_material_choices(mapping, pending, variables, key_swaps)
            elif current and re.match(r'drawindexed(?:instanced)?\s*=', line, re.I):
                sites[id(section), index] = current
    return sites


def _sample_material_choices(mapping, pending, variables, switches):
    assignments, axes = [], set()
    for alias, role in mapping.items():
        for frames, resource in pending.get(alias, ()):
            checks, used = [], set()
            for frame in frames:
                for index, condition in enumerate(frame):
                    if condition is None:
                        continue
                    terms = []
                    for expression in condition.split('&&'):
                        term = re.fullmatch(r'\s*(\$\w+)\s*==\s*(-?\d+)\s*', expression)
                        if not term or term[1].casefold() not in variables:
                            break
                        variable = variables[term[1].casefold()]
                        terms.append((variable, int(term[2])))
                        used.add(variable)
                    else:
                        checks.append((terms, index == len(frame) - 1))
                        continue
                    break
                else:
                    continue
                break
            else:
                axes.update(used)
                assignments.append((role, resource, checks))
    if not assignments:
        return None
    names = sorted(axes)
    variants = []
    for values in product(*(switches[name]['values'] for name in names)):
        state = dict(zip(names, values))
        textures = {}
        for role, resource, checks in assignments:
            if all(all(state[name] == value for name, value in terms) == expected
                   for terms, expected in checks):
                textures[role] = resource
        if not names:
            return MaterialSelection('', textures)
        guard = ' && '.join(f'{name} == {state[name]}' for name in names)
        variants.append((guard, textures))
    return MaterialSelection('', {}, variants)


def material_draw_sites(sections, section_map, resources, defaults, key_swaps):
    setters = {id(s): selection for s in sections if s.name.casefold().startswith('commandlist')
               and (selection := _read_setter(s, resources) or _delegated_material(s, section_map, resources))}
    sites = guarded_texture_draw_sites(sections, resources)
    sites.update(direct_sampler_sites(sections, section_map, resources, key_swaps))
    sites.update(committed_alias_sites(sections, section_map, resources, defaults, key_swaps))
    if not setters:
        return sites
    for section in sections:
        current = None
        branches = []
        for index, raw in enumerate(section.lines):
            line = raw.partition(';')[0].strip()
            if not line:
                continue
            branch = re.fullmatch(r'(if|elif|else if)\s+(.+)', line, re.I)
            if branch and branch[1].casefold() == 'if':
                branches.append((current, [branch[2]], []))
                continue
            if branches and (branch or line.casefold() == 'else'):
                initial, guards, exits = branches[-1]
                exits.append(current)
                guards.append(branch[2] if branch else None)
                current = initial
                continue
            if branches and line.casefold() == 'endif':
                initial, guards, exits = branches.pop()
                exits.append(current)
                if guards[-1] is not None:
                    guards.append(None)
                    exits.append(initial)
                current = _merge_material_branches(guards, exits)
                continue
            if re.match(r'^drawindexed(?:instanced)?\s*=', line, re.I):
                if current:
                    sites[id(section), index] = current
                continue
            call = re.fullmatch(r'run\s*=\s*(CommandList\S+)', line, re.I)
            if not call:
                continue
            target = resolve_section_name(section_map, call[1]) if call else None
            current = setters.get(id(target))
    return sites


def _merge_material_branches(guards, exits):
    if all(selection == exits[0] for selection in exits):
        return exits[0]
    excluded = []
    variants = []
    for guard, selection in zip(guards, exits):
        terms = [*excluded, *([f'({guard})'] if guard else [])]
        changes = [('', {})]
        if selection:
            changes = [(extra, {**selection.textures, **overrides})
                       for extra, overrides in selection.variants] or [('', selection.textures)]
            if selection.condition:
                changes = [(selection.condition, selection.textures),
                           (f'!({selection.condition})', {})]
        for extra, textures in changes:
            predicates = [*terms, *([f'({extra})'] if extra else [])]
            variants.append((' && '.join(predicates), textures))
        if guard:
            excluded.append(f'!({guard})')
    return MaterialSelection('', {}, variants)
