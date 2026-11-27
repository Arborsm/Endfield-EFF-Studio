"""Serializable parse summaries used by audits and refactor baselines."""
from __future__ import annotations

import json
from pathlib import Path

from studio.pipeline.efmi.model import ParsedMod


def parsed_mod_summary(parsed: ParsedMod) -> dict:
    return {
        'root': str(parsed.root),
        'ini': str(parsed.ini_path),
        'defaults': parsed.defaults,
        'key_swaps': parsed.key_swaps,
        'components': {
            str(cid): {
                'hash': comp.hash,
                'match_index_count': comp.match_index_count,
                'resources': comp.resources,
                'texture_refs': comp.texture_refs,
                'draws': [
                    {
                        'mesh_name': d.mesh_name,
                        'count': d.count,
                        'first': d.first,
                        'triangles': d.triangle_count,
                        'conditions': d.conditions,
                        'commented_vertex_count': d.commented_vertex_count,
                        'ttl': d.ttl,
                    }
                    for d in comp.draws
                ],
            }
            for cid, comp in sorted(parsed.components.items())
        },
    }


def write_summary(parsed: ParsedMod, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(parsed_mod_summary(parsed), indent=2, ensure_ascii=False), encoding='utf-8')
