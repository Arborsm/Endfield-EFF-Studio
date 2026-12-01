"""Compare source panel selections with the variables in a conversion report."""
import argparse
import json
from pathlib import Path
import re

VAR = r'\$[\\\w]+'
ASSIGN = re.compile(rf'({VAR})\s*=\s*({VAR})', re.I)
CALL = re.compile(r'run\s*=\s*(commandlist[\w\\]+)', re.I)


def inspect_file(path, exported):
    """Trace same-file helpers that write a panel's temporary selection."""
    sections = []
    for number, raw in enumerate(path.read_text(encoding='utf-8-sig', errors='replace').splitlines(), 1):
        line = raw.partition(';')[0].strip().casefold()
        if line.startswith('[') and line.endswith(']'):
            sections.append((line[1:-1], []))
        elif sections and line:
            sections[-1][1].append((number, line))
    helpers = {}
    for name, lines in sections:
        if name.startswith('commandlist'):
            helpers.setdefault(name, []).append(lines)
    results = []
    for name, lines in sections:
        if not name.startswith('commandlist'):
            continue
        for i, (_, line) in enumerate(lines):
            assignment = ASSIGN.fullmatch(line)
            if not assignment:
                continue
            temporary, source = assignment.groups()
            if temporary == source:
                continue
            calls = []
            for number, following in lines[i + 1:]:
                write = ASSIGN.fullmatch(following)
                if write and write[1] == temporary:
                    break
                if write and write.groups() == (source, temporary):
                    if calls:
                        results.append(dict(section=name, write_line=number, variable=source,
                                            calls=calls, exported=source in exported))
                    break
                run = CALL.fullmatch(following)
                if run:
                    candidates = helpers.get(run[1], [])
                    if len(candidates) == 1 and any(
                        re.match(re.escape(temporary) + r'\s*=(?!=)', body)
                        for _, body in candidates[0]
                    ):
                        calls.append(number)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('conversion_report', type=Path)
    args = parser.parse_args()
    report = json.loads(args.conversion_report.read_text(encoding='utf-8-sig'))
    exported = {row['variable'].casefold() for row in report['switches']}
    rows = []
    for ini in sorted(args.source.rglob('*.ini')):
        rows.extend(dict(file=ini.relative_to(args.source).as_posix(), **row)
                    for row in inspect_file(ini, exported))
    print(json.dumps(rows, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
