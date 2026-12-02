"""Playable rows from the character menu controller and authored combat timelines."""
from __future__ import annotations


def featured_motion(
    clips,
    menu,
    moves,
    deco,
    effects=None,
    sounds=None,
    tracks=None,
):
    files = {c['file']: c for c in clips}
    states = menu.get('states', {})
    rows = {}
    by_group = {}
    effects, sounds, tracks = effects or {}, sounds or {}, tracks or {}

    def catalog_bytes(parts, key):
        # The reference lists complete downloadable assets in decimal MB, including
        # optional full-resolution textures and one available Chinese voice variant.
        assets = {part['file']: files[part['file']]['bytes'] for part in parts}
        audio = {}
        for index, part in enumerate(parts):
            file = part['file']
            for manifest in (deco, effects):
                configs = manifest.get('clips', {}).get(file, {})
                for item in manifest.get('items', []):
                    cfg = configs.get(str(item['n']))
                    if not cfg or not cfg.get('shows', True):
                        continue
                    model = item.get('file')
                    refs = [
                        model,
                        cfg.get('file'),
                        item.get('particles'),
                        *manifest.get('images', {}).get(model, []),
                    ]
                    for asset in filter(None, refs):
                        assets[asset] = manifest.get('bytes', {}).get(asset, 0)
            track = (
                tracks.get('rows', {}).get(key, {}).get('parts', {}).get(str(index))
                or tracks.get('clips', {}).get(file, {})
            )
            versions = [v['file'] for v in track.get('versions', [])]
            if versions:
                variant = max(versions, key=lambda v: tracks.get('bytes', {}).get(v, 0))
                audio[variant] = tracks.get('bytes', {}).get(variant, 0)
            for event in part.get('sounds', sounds.get('clips', {}).get(file, [])):
                choices = event.get('voice', {}).get('languages', {}).get('CN', [])
                candidates = [a for choice in choices for a in choice.get('sounds', [])]
                if candidates:
                    sizes = (
                        sounds.get('bytes', {})
                        if file in sounds.get('clips', {})
                        else moves.get('bytes', {})
                    )
                    variant = max(candidates, key=lambda v: sizes.get(v, 0))
                    audio[variant] = sizes.get(variant, 0)
            for name in part.get('effectCues', {}):
                effect = moves.get('effects', {}).get(name.split(':')[0], {})
                for asset in (
                    effect.get('model'),
                    effect.get('particles'),
                    (effect.get('animation') or {}).get('file'),
                ):
                    if asset:
                        assets[asset] = moves.get('bytes', {}).get(asset, 0)
        return sum(assets.values()) + sum(audio.values())

    def segment(file, at=0, offset=0, speed=1, length=None, fade=0, camera=None):
        return {
            'file': file,
            'at': at,
            'offset': offset,
            'speed': speed,
            'fade': fade,
            'length': length if length is not None else files[file]['duration'],
            'camera': camera or [],
        }

    def row(group, key, label, parts, loop=False, routes=None):
        if not parts:
            return
        prefixed = '@' + key
        rows[prefixed] = {
            'parts': parts,
            'loop': loop,
            'loopTail': loop and group != 'battle' and len(parts) > 1,
            'routes': routes or {},
        }
        by_group.setdefault(group, []).append(
            {
                'id': key,
                'file': prefixed,
                'name': label,
                'labelKey': 'viewer.motion.' + key,
                'bytes': catalog_bytes(parts, key),
                'downloaded': all(files[p['file']]['downloaded'] for p in parts),
                'source': group,
            }
        )

    def chain(state):
        parts, visited = [], set()
        at = offset = fade = 0
        while state in states and state not in visited:
            visited.add(state)
            st = states[state]
            f = st.get('clip')
            end = st.get('exit') or {}
            if f in files:
                length = st.get('length') or files[f]['duration']
                parts.append(segment(f, at, offset, length=max(0.001, length - offset), fade=fade))
                at += max(0.001, (end.get('at') or length) - offset)
            state = end.get('to')
            offset = end.get('offset') or 0
            fade = end.get('fade') or 0
        return parts

    menus = [
        ('overview', '总览', 'Overview.FromOveview'),
        ('weapon', '武器', 'Weapon.FromOverview'),
        ('equip', '装备', 'Equip.FromOverview'),
        ('skill', '天赋阵列', 'Skill.FromOverview'),
        ('upgrade', '升级', 'Upgrade.FromOverview'),
        ('preview', '预览', 'Relax.FromOverview'),
        ('special1', '特殊动作 1', 'Relax.SP1'),
        ('special2', '特殊动作 2', 'Relax.SP2'),
        ('react', '互动反应', 'Relax.React'),
    ]
    for i in range(2, 6):
        menus.append((f'formation{i - 1}', f'编队姿势 {i - 1}', f'Formation.Slot{i}'))
    for key, label, state in menus:
        prefix = state.partition('.')[0]
        routes = {
            s.partition('.From')[2].lower(): chain(s)
            for s in states
            if s.startswith(prefix + '.From')
        }
        page_ids = {'overview': 0, 'weapon': 1, 'equip': 2, 'skill': 3, 'upgrade': 5}
        if key in page_ids:
            for previous, source_id in page_ids.items():

                def select(a, b, cut=False):
                    params = {'Qisp': True, 'Q0yk': a, 'Qjyi': b, 'Q82n': cut}
                    return next(
                        (
                            edge['to']
                            for edge in menu.get('any', [])
                            if edge.get('when')
                            and all(params.get(k) == v for k, v in edge['when'].items())
                        ),
                        None,
                    )

                dest_id = page_ids[key]
                direct = chain(select(source_id, dest_id))
                if direct:
                    routes[previous] = direct
                elif (
                    source_id != 0
                    and (outgoing := chain(select(source_id, 0)))
                    and (incoming := chain(select(0, dest_id)))
                ):
                    # The intermediate page hands off when its transition reaches idle.
                    routes[previous] = outgoing[:-1] + [
                        dict(p, at=p['at'] + outgoing[-1]['at']) for p in incoming
                    ]
                elif cut := chain(select(source_id, dest_id, True)):
                    routes[previous] = cut
        row(
            'menu',
            key,
            label,
            chain(state),
            True,
            routes if key in ('overview', 'weapon', 'equip', 'skill', 'upgrade') else None,
        )
    labels = {
        'draw': '拔出武器',
        'stance': '战斗待机',
        'finisher': '重击',
        'dive': '下落攻击',
        'skill': '战技',
        'combo': '连携技',
        'ultimate': '终结技',
        'hit': '受击',
        'heavyHit': '重受击',
        'launched': '击飞',
        'stunned': '眩晕',
        'defeat': '倒地',
        'dash': '连续冲刺',
        'jump': '跳跃',
    }
    singles = [
        ('idle', '待机', '_idle_loop'),
        ('relax', '放松', '_relax_loop'),
        ('walk', '行走', '_walk_loop'),
        ('run', '奔跑', '_run_loop'),
        ('sprint', '疾跑', '_sprint_loop'),
        ('sit', '坐下', '_interact_sit_start'),
        ('sitSpecial', '特殊坐下', '_interact_sit_sp'),
        ('photo', '拍照动作', '_interact_camera_01'),
        ('gift', '收到礼物', '_interact_receive_gift'),
    ]
    for key, label, suffix in singles:
        c = next(
            (
                c
                for c in clips
                if c['name'].lower().endswith(suffix)
                and 'dialog' not in c['name']
                and '_ui_' not in c['name']
            ),
            None,
        )
        if c:
            parts = [segment(c['file'])]
            loop = c['loop']
            if key == 'relax':
                start = next(
                    (x for x in clips if x['name'].lower().endswith('_idle_to_relax')),
                    None,
                )
                if start:
                    handover = moves.get('idles', {}).get('relax', {})
                    parts = [
                        segment(start['file']),
                        segment(
                            c['file'],
                            at=start['duration'] * handover.get('exit', 0.9132),
                            fade=handover.get('fade', 0.6739),
                        ),
                    ]
            elif key == 'sit':
                idle = next(
                    (x for x in clips if x['name'].lower().endswith('_interact_sit_loop')),
                    None,
                )
                if idle:
                    parts.append(segment(idle['file'], at=c['duration']))
                    loop = True
            row('move', key, label, parts, loop)
    for r in moves.get('rows', []):
        kind, key = r['id'], r['key']
        if kind == 'stance':
            continue
        label = labels.get(kind, key)
        if kind == 'attack':
            label = '普通攻击 ' + str(r.get('swing', 0) + 1)
        if kind == 'dodge':
            label = '向后闪避' if 'back' in key else '后撤步' if 'normal' in key else '闪避'
        parts = [
            segment(
                p['clip'],
                p['at'],
                p['offset'],
                p['speed'],
                p['length'],
                p.get('fade', 0),
                p.get('events', {}).get('camera'),
            )
            for p in r.get('parts', [])
            if p.get('clip') in files
        ]
        for part, source in zip(parts, (p for p in r.get('parts', []) if p.get('clip') in files)):
            events = source.get('events') or {}
            part['sounds'] = events.get('sounds', [])
            part['effectCues'] = {}
            for index, cue in enumerate(events.get('effects', [])):
                if cue.get('effect') not in moves.get('effects', {}) or cue.get('target', {}).get(
                    'type'
                ) not in (None, 'self'):
                    continue
                asset = f"{cue['effect']}:{cue.get('mountPoint', '')}:{index}"
                part['effectCues'][asset] = {
                    k: cue[k]
                    for k in ('start', 'end', 'offset', 'spawnPose', 'rootPath')
                    if k in cue
                }
        row('move' if kind in ('dash', 'jump') else 'battle', key, label, parts, r.get('loop', False))
    move_order = [
        'idle',
        'relax',
        'walk',
        'run',
        'sprint',
        'jump',
        'dash',
        'sit',
        'sitSpecial',
        'photo',
        'gift',
    ]

    def move_rank(item):
        key = item['id']
        return next(
            (i for i, prefix in enumerate(move_order) if key == prefix or key.startswith(prefix + '_')),
            len(move_order),
        )

    by_group.get('move', []).sort(key=move_rank)
    by_group.get('battle', []).sort(key=lambda item: item['id'] != 'to_fight')
    groups = [
        {'id': g, 'labelKey': 'viewer.anim.group.' + g, 'items': by_group[g]}
        for g in ('menu', 'move', 'battle')
        if g in by_group
    ]
    return rows, groups
