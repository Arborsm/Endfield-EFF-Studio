from pathlib import Path
import json, subprocess, shutil, sys, time, traceback

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from studio.core.source_versions import write_source_info, source_stale_reason
from studio.deps.constants import ANIMESTUDIO_VERSION
from studio.paths import resolve_deps_dir

DEPS=resolve_deps_dir(ROOT)
AS=DEPS/'animestudio/AnimeStudio.GUI.exe'
GAME=Path('E:/Games/GRYPHLINK/games/Arknights Endfield')
WORKSPACE=DEPS/'animestudio-workspace'
OUTROOT=ROOT/'inputs/eff-character-sources'
LOGROOT=OUTROOT/'_logs'
STAGING=OUTROOT/'_staging'
LIST=ROOT/'outputs/reports/character-postmodel-prefabs.json'
MANIFEST=OUTROOT/'.sources-manifest.json'


def prefab_for_stem(stem):
    folder='abilityentities' if stem.startswith('abilityentity_') else 'characters'
    return f'assets/beyond/dynamicassets/gameplay/actors/postmodels/{folder}/{stem}.prefab'


def build_prefab_list():
    """Union of the curated character list (when present) and every existing
    local .eff dir, so full rebuilds cover companions such as ardelia_sheep."""
    entries={}
    if LIST.is_file():
        try:
            data=json.loads(LIST.read_text(encoding='utf-8'))
            for prefab in data.get('base') or []:
                entries[Path(prefab).stem]=prefab
        except Exception:
            pass
    if OUTROOT.is_dir():
        for eff_dir in sorted(OUTROOT.glob('*.eff')):
            if eff_dir.is_dir():
                entries.setdefault(eff_dir.name[:-len('.eff')], prefab_for_stem(eff_dir.name[:-len('.eff')]))
    return [(entries[stem], stem) for stem in sorted(entries)]


def main():
    force='--force' in sys.argv
    prefabs=build_prefab_list()
    OUTROOT.mkdir(parents=True,exist_ok=True)
    LOGROOT.mkdir(parents=True,exist_ok=True)
    STAGING.mkdir(parents=True,exist_ok=True)
    results=[]
    start=time.time()
    for i,(prefab,stem) in enumerate(prefabs,1):
        target=OUTROOT/(stem+'.eff')
        log=LOGROOT/(stem+'.log')
        if (target/'mod.ini').exists() and not force:
            reason=source_stale_reason(target)
            if not reason:
                print(f'[{i}/{len(prefabs)}] SKIP {stem} (current v{ANIMESTUDIO_VERSION})',flush=True)
                results.append({'prefab':prefab,'target':str(target),'result':'skipped-current'})
                continue
            print(f'[{i}/{len(prefabs)}] STALE {stem} ({reason}) -> rebuild',flush=True)
        tempout=STAGING/stem
        if tempout.exists(): shutil.rmtree(tempout)
        tempout.mkdir(parents=True,exist_ok=True)
        expected=tempout/'assets/beyond/dynamicassets/gameplay/actors/postmodels'/('abilityentities' if stem.startswith('abilityentity_') else 'characters')/(stem+'.eff')
        cmd=[str(AS),'--export-eff-prefab',str(GAME),str(WORKSPACE),prefab,str(tempout)]
        print(f'[{i}/{len(prefabs)}] EXPORT {stem}',flush=True)
        t=time.time()
        try:
            with log.open('w',encoding='utf-8',errors='replace') as lf:
                cp=subprocess.run(cmd,stdout=lf,stderr=subprocess.STDOUT,timeout=420)
            if cp.returncode!=0 or not (expected/'mod.ini').exists():
                detail=log.read_text(encoding='utf-8',errors='replace')[-2000:] if log.exists() else ''
                print(f'[{i}/{len(prefabs)}] FAIL {stem} code={cp.returncode}',flush=True)
                results.append({'prefab':prefab,'target':str(target),'result':'failed','code':cp.returncode,'detail':detail})
            else:
                if target.exists(): shutil.rmtree(target)
                shutil.move(str(expected),str(target))
                write_source_info(target, prefab)
                size=sum(p.stat().st_size for p in target.rglob('*') if p.is_file())/1024/1024
                print(f'[{i}/{len(prefabs)}] OK {stem} {size:.1f}MB {time.time()-t:.1f}s',flush=True)
                results.append({'prefab':prefab,'target':str(target),'result':'success','seconds':time.time()-t,'size_mb':size})
        except Exception as e:
            print(f'[{i}/{len(prefabs)}] ERROR {stem}: {e}',flush=True)
            results.append({'prefab':prefab,'target':str(target),'result':'error','error':repr(e),'traceback':traceback.format_exc()})
        finally:
            if tempout.exists(): shutil.rmtree(tempout)
        (OUTROOT/'export-results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    ok=sum(1 for x in results if x['result']=='success')
    skip=sum(1 for x in results if x['result'] in ('skipped-current','skipped-existing'))
    fail=len(results)-ok-skip
    manifest={
        'format':'EFF_CHARACTER_SOURCES_MANIFEST/1',
        'animestudio_version':ANIMESTUDIO_VERSION,
        'generated_at':time.strftime('%Y-%m-%d %H:%M:%S'),
        'total':len(results),'success':ok,'skipped':skip,'failed':fail,
        'packages':[Path(x['target']).name for x in results if x['result'] in ('success','skipped-current','skipped-existing')],
    }
    MANIFEST.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'DONE ok={ok} skipped={skip} failed={fail} elapsed={time.time()-start:.1f}s',flush=True)
    return 0 if fail==0 else 1
if __name__=='__main__': sys.exit(main())
