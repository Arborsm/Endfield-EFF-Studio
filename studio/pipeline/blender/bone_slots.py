from pathlib import Path
import sys, json, re, os


def _deps_dir(fallback):
    try:
        from studio.paths import resolve_deps_dir
        return resolve_deps_dir(fallback)
    except Exception:
        return Path(fallback) / 'dependencies'

ROOT=Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from studio.paths import data_root as _data_root

def _add_eiem_format_paths():
    candidates = []
    for env_key in ('EFF_ADDON_DIR', 'EFF_ADDON'):
        val = os.environ.get(env_key, '').strip()
        if val:
            p = Path(val)
            candidates.extend([p, p / 'EFF_Blender', p / 'addons' / 'EFF_Blender'])
    bus = os.environ.get('BLENDER_USER_SCRIPTS', '').strip()
    if bus:
        candidates.append(Path(bus) / 'addons' / 'EFF_Blender')
    candidates.extend([
        _deps_dir(_data_root()) / 'addon-scripts' / 'addons' / 'EFF_Blender',
        ROOT / 'addon-scripts' / 'addons' / 'EFF_Blender',
        ROOT / 'reference' / 'upstream' / 'EFF-blender',
    ])
    appdata = os.environ.get('APPDATA', '').strip()
    if appdata:
        bf = Path(appdata) / 'Blender Foundation' / 'Blender'
        if bf.is_dir():
            for ver_dir in sorted(bf.iterdir(), reverse=True):
                candidates.append(ver_dir / 'scripts' / 'addons' / 'EFF_Blender')
    for cand in candidates:
        if (cand / 'eiem_format.py').is_file():
            s = str(cand.resolve())
            if s not in sys.path:
                sys.path.insert(0, s)
            return

_add_eiem_format_paths()
import eiem_format
import studio.pipeline.efmi.parser as emr
from studio.pipeline.efmi.switch_state import condition_variables, pass_through_visible

argv=sys.argv[1:]
if len(argv) >= 3:
    MOD=Path(argv[0]); PKG=Path(argv[1]); OUT=Path(argv[2])
else:
    MOD=ROOT/'inputs/efmi-mods/zhuangfangyi-summer-1.1'
    PKG=ROOT/'inputs/eff-character-sources/chr_0030_zhuangfy_postmodel.eff'
    OUT=ROOT/'outputs/reports/merged-skeleton-bone-slot-map.json'

parsed=emr.parse_mod(MOD)

def parse_merged_skeleton_ranges(parsed):
    sec=parsed.section('CommandListInitializeMergedSkeleton')
    if not sec:
        return {}
    cid=None; out={}
    assign_re=re.compile(r'^\$(\w+)\s*=\s*(\d+)$')
    off_re=re.compile(r'^\$Pool_MergedSkeleton_Component_VertexGroupOffsets\[\$?(\w+)\]\s*=\s*(\d+)')
    cnt_re=re.compile(r'^\$Pool_MergedSkeleton_Component_VertexGroupCounts\[\$?(\w+)\]\s*=\s*(\d+)')
    for raw in sec.lines:
        s=raw.strip()
        m=assign_re.match(s)
        if m and m.group(1) in ('component_id','cmp_id'):
            cid=int(m.group(2)); continue
        # Index may be a literal component id `[0]` (hand-authored inis) or a
        # `$component_id` variable resolved via the tracked assignment.
        m=off_re.match(s)
        if m:
            idx=int(m.group(1)) if m.group(1).isdigit() else cid
            if idx is not None:
                out.setdefault(idx,{})['offset']=int(m.group(2))
            continue
        m=cnt_re.match(s)
        if m:
            idx=int(m.group(1)) if m.group(1).isdigit() else cid
            if idx is not None:
                out.setdefault(idx,{})['count']=int(m.group(2))
            continue
    return {cid:(v['offset'],v['count']) for cid,v in out.items() if 'offset' in v and 'count' in v}

ranges=parse_merged_skeleton_ranges(parsed)
lod_token_re=re.compile(r'_lod(\d+)',re.IGNORECASE)
boss_target = PKG.name.casefold() == 'eny_0134_jsspsi_postmodel.eff'
from studio.pipeline.efmi.boss_palettes import boss_palette_plan, index_hash
meshes=[]
for p in sorted((PKG/'meshes').glob('*_lod*.mesh')):
    lm=lod_token_re.search(p.stem)
    lod=int(lm.group(1)) if lm else 0
    m=eiem_format.read_mesh(p)
    meshes.append({'file':p.name,'path':p,'name':m['name'],'lod':lod,'index_count':m['index_count'],
                   'index_hash':index_hash(m['indices']) if boss_target and lod == 0 else None,
                   'vertex_count':m['vertex_count'],'submeshes':m['submeshes'],
                   'bone_paths':m['bone_paths'],'bone_index_paths':m['bone_index_paths']})

def match_mesh(comp):
    # Mods that only ship LOD1+/LOD2+ entry points still bind against the official
    # package's per-LOD meshes; prefer lower LODs, whole-mesh matches before submeshes.
    want=comp.match_index_count
    for lod in range(5):
        exact=[m for m in meshes if m['lod']==lod and m['index_count']==want]
        if exact:
            return exact[0],None,0 if len(exact[0]['submeshes'])==1 else None
    for lod in range(5):
        subs=[]
        for m in meshes:
            if m['lod']!=lod:
                continue
            for index,sub in enumerate(m['submeshes']):
                _topo,start,count,base,firstv,vcount=sub
                if count==want:
                    subs.append((m,sub,index))
        if subs: return subs[0]
    return None,None,None

result={'mod_root':str(MOD),'source_package':str(PKG),'has_merged_skeleton':bool(getattr(parsed,'has_merged_skeleton',bool(ranges))),'components':{},'total_slots':0,'warnings':[]}
from studio.pipeline.efmi.texture_hash import resolve_texture_sections
result['texture_sections'], result['texture_variants'], texture_warnings = resolve_texture_sections(parsed, PKG)
result['warnings'].extend(texture_warnings)
if ranges:
    range_items=[(cid,ranges[cid][0],ranges[cid][1]) for cid in sorted(ranges)]
    next_extra_off=max((off+cnt for _,off,cnt in range_items),default=0)
    next_extra_off=((next_extra_off//4096)+1)*4096
    for cid,comp in sorted(parsed.components.items()):
        if cid not in ranges and not comp.draws and not getattr(comp,'cpu_posed',False):
            range_items.append((cid,next_extra_off,None))
            next_extra_off+=4096
else:
    range_items=[(cid,comp.bone_index_offset,None) for cid,comp in sorted(parsed.components.items()) ]
boss_maps = boss_palette_plan(parsed, meshes) if boss_target else {}
if boss_maps:
    range_items = []
    offset = 0
    for cid, (target, _) in sorted(boss_maps.items()):
        count = len(target['bone_paths'])
        range_items.append((cid, offset, count))
        offset += count
    result['boss_mesh_scale'] = parsed.defaults['$si_boss_mesh_scale']
seen_global_slots={}
for cid,off,count in range_items:
    comp=parsed.components.get(cid)
    if comp is None:
        result['warnings'].append(f'component {cid}: merged skeleton range has no entry point')
        continue
    mesh,sub,material_slot=(boss_maps[cid][0], None, 0) if boss_maps else match_mesh(comp)
    if mesh is None:
        result['warnings'].append(f'component {cid}: no official mesh matches index count {comp.match_index_count}')
        continue
    if material_slot is None:
        result['warnings'].append(f'component {cid}: official mesh has multiple submeshes but no exact submesh match')
        material_slot=0
    paths=mesh['bone_paths'] or mesh['bone_index_paths'] or []
    if count is None:
        count=len(paths)
    if len(paths)<count:
        result['warnings'].append(f'component {cid}: official palette {len(paths)} shorter than merged range {count}')
    palette=paths[:count]
    textures={}
    for kind,resource_name in comp.texture_refs.items():
        resource=parsed.resources.get(resource_name)
        if resource and resource.normalized_filename:
            textures[kind]={'resource':resource_name,'path':resource.normalized_filename}
    pass_stacks=[list(stack) for stack in getattr(comp,'pass_through_conditions',())]
    switch_vars=set(getattr(parsed,'key_swaps',{}) or {})
    used_vars=set()
    for draw in comp.draws:
        used_vars |= condition_variables(draw.conditions)
    for stack in pass_stacks:
        used_vars |= condition_variables(stack)
    entry={
        'offset':off,'count':count,'mesh':mesh['file'],'matched_lod':mesh['lod'],
        'official_name':mesh['name'],
        'official_vertex_count':mesh['vertex_count'],'official_index_count':mesh['index_count'],
        'official_submeshes':mesh.get('submeshes',[]),
        'matched_submesh':sub,'material_slot':material_slot,
        'textures':textures,
        'cpu_posed':bool(getattr(comp,'cpu_posed',False)),
        'pass_through_conditions':pass_stacks,
        'pass_through_visible':pass_through_visible(
            pass_stacks, getattr(parsed,'defaults',{}) or {}, switch_vars,
        ),
        'switch_variables':sorted(used_vars),
        'texture_only_passthrough':comp.texture_only_passthrough,
        'vanilla_fallback_conditions':list(getattr(comp,'vanilla_fallback_conditions',()) or []),
        'palette_count':len(paths),'palette_matches_count':len(paths)==count,
        'slots':{}
    }
    for local,path in enumerate(palette):
        gs=str(off+local)
        if gs in seen_global_slots:
            raise RuntimeError(f'bone slot collision: global slot {gs} claimed by both Component {seen_global_slots[gs]} and Component {cid}')
        seen_global_slots[gs]=cid
        entry['slots'][gs]={'local_index':local,'path':path,'leaf':path.rsplit('/',1)[-1] or 'root'}
    result['components'][str(cid)]=entry

if boss_maps:
    # Rows reference global author slots. Donors in different components may
    # use different compact palette indices for the same skeleton path.
    shared = {}
    for cid, (_, matrix) in sorted(boss_maps.items()):
        entry = result['components'][str(cid)]
        local = {}
        for row in matrix:
            slots = [[entry['offset'] + i, float(weight)] for i, weight in enumerate(row[1:]) if weight > 0]
            local[str(int(row[0]))] = slots
            shared.setdefault(str(int(row[0])), slots)
        entry['boss_rows'] = local
    result['boss_shared_rows'] = shared

# A mod may override several LOD tiers of the same official mesh (e.g. separate
# LOD1/LOD2 draw entry points). Our pipeline re-emits one object at every LOD, so
# keeping higher-LOD duplicates would double-cover the same family. Drop
# components that matched a higher-LOD file of the same mesh family.
family_re=re.compile(r'_lod\d+$',re.IGNORECASE)
families={}
for cid,entry in result['components'].items():
    fam=family_re.sub('',Path(entry['mesh']).stem)
    families.setdefault(fam,[]).append((int(cid),entry))
for fam,members in families.items():
    distinct_lods={e['matched_lod'] for _cid,e in members}
    if len(members)<2 or len(distinct_lods)<2:
        continue
    best=min(distinct_lods)
    for cid,entry in members:
        if entry['matched_lod']>best:
            result['warnings'].append(
                f"component {cid}: dropped duplicate LOD{entry['matched_lod']} replacement for mesh family {fam} (lod{best} tier kept)")
            del result['components'][str(cid)]

result['total_slots']=max(
    (int(slot) + 1 for entry in result['components'].values() for slot in entry['slots']),
    default=0,
)
OUT.parent.mkdir(parents=True,exist_ok=True)
OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print('wrote',OUT)
for cid,e in result['components'].items():
    print(cid,e['offset'],e['count'],e['mesh'],'palette',e['palette_count'],'match',e['palette_matches_count'],'sub',e['matched_submesh'])
for w in result['warnings']:
    print('WARNING',w)
