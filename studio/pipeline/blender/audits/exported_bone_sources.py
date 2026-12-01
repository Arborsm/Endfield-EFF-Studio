"""Validate exported Format 3 bone_sources against EFMI merged-slot donors.

Run inside the fully attached conversion scene:
blender -b scene.blend -noaudio --python studio/pipeline/blender/audits/exported_bone_sources.py -- <slot_map> <package_dir> <out_json>
"""
import bpy, sys, json, configparser, os, re
from pathlib import Path


def _deps_dir(fallback):
    try:
        from studio.paths import resolve_deps_dir
        return resolve_deps_dir(fallback)
    except Exception:
        return Path(fallback) / 'dependencies'

ROOT=Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from studio.paths import data_root as _data_root
try:
    from EFF_Blender import eiem_format
except Exception:
    _cands = []
    for _k in ('EFF_ADDON_DIR', 'EFF_ADDON'):
        _v = os.environ.get(_k, '').strip()
        if _v:
            _p = Path(_v)
            _cands.extend([_p, _p / 'EFF_Blender', _p / 'addons' / 'EFF_Blender'])
    _bus = os.environ.get('BLENDER_USER_SCRIPTS', '').strip()
    if _bus:
        _cands.append(Path(_bus) / 'addons' / 'EFF_Blender')
    _cands.extend([
        _deps_dir(_data_root()) / 'addon-scripts' / 'addons' / 'EFF_Blender',
        ROOT / 'addon-scripts' / 'addons' / 'EFF_Blender',
        ROOT / 'reference' / 'upstream' / 'EFF-blender',
    ])
    for _c in _cands:
        if (_c / 'eiem_format.py').is_file():
            sys.path.insert(0, str(_c.resolve()))
            break
    import eiem_format

argv=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
if len(argv)<3:
    raise SystemExit('usage: audit_exported_bone_sources.py -- <slot_map> <package_dir> <out_json>')
slot_map_path=Path(argv[0]).resolve(); package=Path(argv[1]).resolve(); out=Path(argv[2]).resolve()
slot_map=json.loads(slot_map_path.read_text(encoding='utf-8'))
components={int(k):v for k,v in slot_map['components'].items()}

def json_prop(owner,key,default):
    try: return json.loads(owner.get(key,''))
    except Exception: return default

def norm_donor(value):
    return (str(value[0]),str(value[1]),int(value[2]))

def norm_donors(values):
    donors=[]
    for value in values or []:
        if isinstance(value,(list,tuple)) and len(value)==3:
            donor=norm_donor(value)
            if donor[0] and donor[1] and donor[2]>=0 and donor not in donors:
                donors.append(donor)
    return donors

def find_official(token):
    matches=[o for o in bpy.data.objects if o.type=='MESH' and 'efmi_component' not in o and token.lower() in o.name.lower()]
    if len(matches)!=1:
        raise RuntimeError('official token %s candidates=%s'%(token,[o.name for o in matches]))
    return matches[0]

def slot_donor(off,local_index):
    candidates=json_prop(off,'eiem_bone_source_candidates_json',[])
    if isinstance(candidates,list) and 0<=local_index<len(candidates):
        donors=norm_donors(candidates[local_index])
        if donors: return donors[0]
    sources=json_prop(off,'eiem_bone_sources_json',[])
    if isinstance(sources,list) and 0<=local_index<len(sources):
        donors=norm_donors([sources[local_index]])
        if donors: return donors[0]
    target_path=str(off.data.get('eiem_target_path',off.data.get('eiem_source','')))
    target_asset=str(off.data.get('eiem_target_asset',off.data.get('eiem_asset',off.name)))
    return (target_path,target_asset,int(local_index)) if target_path and target_asset else None

slot_donors={}
slot_owner={}
slot_collisions=[]
for cid,entry in sorted(components.items()):
    off=find_official(Path(entry['mesh']).stem)
    for slot,info in entry.get('slots',{}).items():
        gs=str(slot)
        if gs in slot_owner:
            slot_collisions.append({'slot':int(slot),'first_component':slot_owner[gs],'second_component':cid})
        slot_owner[gs]=cid
        donor=slot_donor(off,int(info.get('local_index',0)))
        if donor: slot_donors[gs]=donor

cp=configparser.ConfigParser(interpolation=None); cp.optionxform=str; cp.read(package/'mod.ini',encoding='utf-8')
rows=[]; mismatches=[]
for obj in sorted([o for o in bpy.data.objects if o.type=='MESH' and 'efmi_component' in o],key=lambda o:o.name):
    section='Mesh_Part'+re.sub(r'[^A-Za-z0-9_.-]', '_', obj.name)
    if not cp.has_section(section) or not cp[section].get('path'):
        continue
    payload=eiem_format.read_format3_mesh_resource(package/cp[section]['path'])
    paths=payload.get('bone_paths') or []
    sources=[norm_donor(v) for v in payload.get('bone_sources') or []]
    index={path:i for i,path in enumerate(paths)}
    group_slots=json_prop(obj,'efmi_vertex_group_bone_slots_json',{})
    group_paths=json_prop(obj,'eiem_vertex_group_bone_paths_json',{})
    checked=0; bad=[]
    for group in obj.vertex_groups:
        path=group_paths.get(group.name)
        slot=str(group_slots.get(group.name,''))
        if not path or path not in index or slot not in slot_donors:
            continue
        checked+=1
        expected=slot_donors[slot]
        actual=sources[index[path]] if index[path]<len(sources) else None
        if actual!=expected:
            bad.append({'group':group.name,'slot':int(slot),'path':path,'expected':expected,'actual':actual})
    rows.append({'object':obj.name,'section':section,'exported_paths':len(paths),'checked_groups':checked,'mismatches':len(bad)})
    if bad:
        mismatches.append({'object':obj.name,'section':section,'bad':bad})
report={'package':str(package),'slot_map':str(slot_map_path),'slot_collisions':slot_collisions[:20],'objects':rows,'mismatch_objects':mismatches,'counts':{'objects':len(rows),'checked_groups':sum(r['checked_groups'] for r in rows),'mismatched_groups':sum(r['mismatches'] for r in rows)+len(slot_collisions),'mismatch_objects':len(mismatches)+(1 if slot_collisions else 0),'slot_collisions':len(slot_collisions)}}
out.parent.mkdir(parents=True,exist_ok=True)
out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print('BONE_SOURCE_AUDIT',report['counts'])
print('WROTE',out)
