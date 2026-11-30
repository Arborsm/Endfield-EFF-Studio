import { describe, expect, it } from 'vitest';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { parseEffSkeleton, rebuildSkeleton } from '../src/viewer/skeleton';
import { decodeEffMesh } from '../src/viewer/effmesh';

const ROOT = 'E:/Arbor/efmi-to-eff-analysis';

function loadPackage(dir: string) {
    const meshDir = join(dir, 'meshes');
    const skelDir = join(dir, 'skeletons');
    const palettes: Array<{ bonePaths: string[]; bindposes: ArrayLike<number>[] }> = [];
    for (const file of readdirSync(meshDir)) {
        if (!file.endsWith('_lod0.mesh')) continue;
        const buf = readFileSync(join(meshDir, file));
        const mesh = decodeEffMesh(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength));
        if (mesh.bonePaths.length && mesh.bindposes.length) {
            palettes.push({ bonePaths: mesh.bonePaths, bindposes: mesh.bindposes });
        }
    }
    const rest: ReturnType<typeof parseEffSkeleton> = [];
    for (const file of readdirSync(skelDir)) {
        if (!file.endsWith('.skeleton')) continue;
        const buf = readFileSync(join(skelDir, file));
        rest.push(...parseEffSkeleton(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength)));
    }
    return { palettes, rest };
}

function boneMap(dir: string): Map<string, { p: number[]; q: number[] }> {
    const { palettes, rest } = loadPackage(dir);
    const rebuilt = rebuildSkeleton(palettes, rest, 'legacy-z-up');
    const out = new Map<string, { p: number[]; q: number[] }>();
    rebuilt.bones.forEach((bone, i) => {
        const path = [...rebuilt.indexByPath.entries()].find(([, v]) => v === i)?.[0] ?? bone.name;
        out.set(path, {
            p: [bone.position.x, bone.position.y, bone.position.z],
            q: [bone.quaternion.x, bone.quaternion.y, bone.quaternion.z, bone.quaternion.w],
        });
    });
    return out;
}

describe('npc vs characters package shape', () => {
    it('bone locals match after prefix normalisation', () => {
        const oldDir = join(ROOT, 'work/viewer-official/529c2c2e768639271d7a/chr_0025_ardelia_postmodel.eff');
        const newDir = join(ROOT, 'work/diff-inproc/assets/beyond/dynamicassets/gameplay/actors/postmodels/characters/chr_0025_ardelia_postmodel.eff');
        const a = boneMap(oldDir);
        const b = boneMap(newDir);
        const report: string[] = [];
        let mismatched = 0;
        for (const [path, v] of b) {
            const oldPath = 'chr_0025_ardelia_postmodel/' + path;
            const o = a.get(oldPath);
            if (!o) {
                report.push(`missing-in-old: ${path}`);
                mismatched++;
                continue;
            }
            const dp = Math.max(...v.p.map((x, i) => Math.abs(x - o.p[i])));
            const dq = Math.max(...v.q.map((x, i) => Math.abs(x - o.q[i])));
            if (dp > 1e-3 || dq > 1e-3) {
                mismatched++;
                if (report.length < 12) report.push(`${path} dp=${dp.toFixed(4)} dq=${dq.toFixed(4)} new.q=[${v.q.map((x) => x.toFixed(3))}] old.q=[${o.q.map((x) => x.toFixed(3))}]`);
            }
        }
        console.log('bones compared', b.size, 'mismatched', mismatched);
        console.log(report.join('\n'));
        expect(report.slice(0, 3)).toEqual([]);
    });
});
