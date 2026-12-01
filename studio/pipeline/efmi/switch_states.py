"""State domain and initial value for an EFMI draw or colour switch."""


def intersect_switch_conditions(conditions):
    """Return allowed values by variable, or None for an unreachable variant."""
    allowed = {}
    spellings = {}
    for variable, values in conditions:
        variable = spellings.setdefault(variable.casefold(), variable)
        if isinstance(values, int):
            values = (values,)
        states = set(values)
        if variable in allowed:
            states.intersection_update(allowed[variable])
        if not states:
            return None
        allowed[variable] = states
    return {variable: tuple(sorted(states)) for variable, states in allowed.items()}


def switch_states(variable, declared, observed, defaults):
    values = list(dict.fromkeys(int(v) for v in declared if isinstance(v, (int, float))))
    seen = set(observed)
    for value in sorted(seen):
        if value not in values:
            values.append(value)
    if not values or values in ([0], [1]):
        values = [0, 1]
    elif len(values) == 1:
        values.append(values[0] + 1)
    fallback = 1 if 1 in seen and 0 not in seen else values[0]
    default = int(defaults.get(variable, fallback))
    return values, default if default in values else values[0]
