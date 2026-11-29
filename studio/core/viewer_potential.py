"""Extract billboard emitters and their embedded image from the potential manifest."""
import json
import re
import struct
from pathlib import Path

from .warfarin_clips import _load_catalog, _fetch_and_cache_data_json, _http_get, _write_cached, resolve_character_key


def potential_emitters(data_root: Path, character: str):
    cache = data_root / 'work' / 'warfarin-cache'
    catalog, version = _load_catalog(cache)
    key = resolve_character_key(character, catalog.get('models', {}))
    source = catalog.get('models', {}).get(key, {}).get('potential')
    if not source:
        return [], None
    directory = cache / key / 'potential'
    manifest = _fetch_and_cache_data_json(directory/'manifest.json',source,version,cache) or {}
    menu = manifest.get('menu') or {}
    emitters = []
    for item in menu.get('items', []):
        fx = menu.get('effects', {}).get(item.get('effect'), {})
        model, particles = fx.get('model',''),fx.get('particles','')
        if not re.fullmatch(r'[0-9a-f]+\.bin',model) or not re.fullmatch(r'[0-9a-f]+\.json',particles):
            continue
        particle_data = _fetch_and_cache_data_json(directory/particles,particles,version,cache) or {}
        dest = directory/model
        if not dest.is_file():
            _write_cached(dest, _http_get(f'https://assets.warfarin.wiki/studio/{version}/effects/{model}'))
        raw = dest.read_bytes()
        n = struct.unpack_from('<I',raw,12)[0]
        gltf = json.loads(raw[20:20+n])
        images = [im for im in gltf.get('images',[]) if 'bufferView' in im]
        image = next((im for im in images if 'star' in im.get('name','').lower()),images[-1] if images else None)
        sprite = None
        if image:
            view = gltf['bufferViews'][image['bufferView']]
            offset = 28+n+view.get('byteOffset',0)
            sprite = model[:-4]+'.webp'
            if not (directory/sprite).exists():
                _write_cached(directory/sprite, raw[offset:offset+view['byteLength']])
        for sys in particle_data.get('systems',[]):
            node = gltf['nodes'][sys['node']]
            mods = sys.get('modules',{})
            init = sys.get('initial',{})
            life = init.get('Q3n9',{})
            emitters.append(dict(mount=item.get('mountPoint'), position=node.get('translation',[0,0,0]),
                rotation=node.get('rotation',[0,0,0,1]), rate=mods.get('Q334',{}).get('Qrse',{}).get('c',1),
                lifetime=[life.get('min',life.get('c',1)),life.get('max',life.get('c',1))],
                radius=mods.get('Q3ft',{}).get('radius',{}).get('value',0.05),
                size=init.get('Q9ld',{}).get('min',0.01),sprite=sprite,
                alpha=mods.get('Q57w',{}).get('gradient',{}).get('max',{}).get('a',[]),
                scale=mods.get('Qt08',{}).get('curve',{})))
    return emitters,directory
