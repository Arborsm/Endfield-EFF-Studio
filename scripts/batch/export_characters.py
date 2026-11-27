from pathlib import Path
import json, subprocess, shutil, sys, time, traceback

ROOT=Path(__file__).resolve().parents[2]
AS=ROOT/'reference/AnimeStudio_v1.9.7_net10.0-windows/AnimeStudio.GUI.exe'
GAME=Path('E:/Games/GRYPHLINK/games/Arknights Endfield')
WORKSPACE=ROOT/'work/animestudio-workspace'
OUTROOT=ROOT/'inputs/eff-character-sources'
LOGROOT=OUTROOT/'_logs'
STAGING=OUTROOT/'_staging'
LIST=ROOT/'outputs/reports/character-postmodel-prefabs.json'

def main():
    data=json.loads(LIST.read_text(encoding='utf-8'))
    prefabs=data['base']
    OUTROOT.mkdir(parents=True,exist_ok=True)
    LOGROOT.mkdir(parents=True,exist_ok=True)
    STAGING.mkdir(parents=True,exist_ok=True)
    results=[]
    start=time.time()
    for i,prefab in enumerate(prefabs,1):
        stem=Path(prefab).stem
        target=OUTROOT/(stem+'.eff')
        log=LOGROOT/(stem+'.log')
        if (target/'mod.ini').exists():
            print(f'[{i}/{len(prefabs)}] SKIP {stem}',flush=True)
            results.append({'prefab':prefab,'target':str(target),'result':'skipped-existing'})
            continue
        tempout=STAGING/stem
        if tempout.exists(): shutil.rmtree(tempout)
        tempout.mkdir(parents=True,exist_ok=True)
        expected=tempout/'assets/beyond/dynamicassets/gameplay/actors/postmodels/characters'/(stem+'.eff')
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
    skip=sum(1 for x in results if x['result']=='skipped-existing')
    fail=len(results)-ok-skip
    print(f'DONE ok={ok} skipped={skip} failed={fail} elapsed={time.time()-start:.1f}s',flush=True)
    return 0 if fail==0 else 1
if __name__=='__main__': sys.exit(main())
