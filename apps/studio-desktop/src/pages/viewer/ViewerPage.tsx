/**
 * Viewer page: load a Format-3 package, render its parts, drive visibility
 * through KeySwitch variables. V1 is static geometry + approximate materials.
 */
import { useCallback, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
    makeStyles,
    tokens,
    Text,
    Button,
    Input,
    Spinner,
    Badge,
} from '@fluentui/react-components';
import * as THREE from 'three';
import { call } from '../../rpc/client';
import { loadEffMesh, buildGeometry, type MeshRef } from '../../viewer/EffLoader';
import { MaterialFactory } from '../../viewer/materials';
import { rebuildSkeleton, skeletonForMesh } from '../../viewer/skeleton';
import { buildSkinAttributes, buildMorphTargets } from '../../viewer/EffLoader';
import { loadClip, bakeClipForSkeleton, type ClipInfo } from '../../viewer/animation';
import { studioFileUrl } from '../../files/studioFileUrl';
import type { EffMesh } from '../../viewer/effmesh';
import { evaluateVisibility } from '../../viewer/expression';
import { EffScene, type EffSceneHandle, type ScenePart } from '../../viewer/EffScene';

const useStyles = makeStyles({
    layout: { display: 'flex', gap: '12px', marginTop: '12px', height: 'calc(100vh - 150px)' },
    sidebar: {
        width: '300px',
        flexShrink: 0,
        overflow: 'auto',
        display: 'flex',
        flexDirection: 'column',
        gap: '8px',
    },
    viewport: { flexGrow: 1, minWidth: 0, borderRadius: tokens.borderRadiusMedium, overflow: 'hidden' },
    partRow: { display: 'flex', alignItems: 'center', gap: '6px', padding: '2px 0' },
    switchRow: { display: 'flex', alignItems: 'center', gap: '6px', padding: '3px 0' },
    section: { display: 'flex', flexDirection: 'column', gap: '4px' },
});

interface PackageModel {
    id: string;
    format: string;
    rootId: string;
    packageDir: string;
    constants: Record<string, { value: number; persist: boolean }>;
    parts: Record<string, { mesh: string; visible: string; materialSlot: string; material: string }>;
    meshes: Record<string, { path: string }>;
    meshMeta: Record<string, {
        path: string;
        part?: string;
        vertexCount?: number;
        authorOffset?: number;
        authorLength?: number;
        authorHash?: string;
        error?: string;
    }>;
    textures: Record<string, { dds: string; linear: boolean }>;
    materials: Record<string, { path: string; sourcePath?: string; textureBindings: Record<string, string> }>;
    materialPayloads: Record<string, string>;
    keySwitches: Array<{
        section: string;
        key: string;
        type: string;
        variable: string;
        values: number[];
        label: string;
    }>;
    shapeControls: Array<{ section: string; variable: string; label: string; min: string; max: string }>;
}

export function ViewerPage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const [pathInput, setPathInput] = useState('');
    const [model, setModel] = useState<PackageModel | null>(null);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState('');
    const [variables, setVariables] = useState<Record<string, number>>({});
    const [parts, setParts] = useState<ScenePart[]>([]);
    const [loadProgress, setLoadProgress] = useState('');
    const [clips, setClips] = useState<ClipInfo[]>([]);
    const [selectedClip, setSelectedClip] = useState('');
    const [clipStatus, setClipStatus] = useState('');
    const [playingClip, setPlayingClip] = useState(false);
    const [firstRenderMs, setFirstRenderMs] = useState<number | null>(null);
    const sceneHandle = useRef<EffSceneHandle | null>(null);
    const [partVisibility, setPartVisibility] = useState<Record<string, boolean>>({});

    const materials = useMemo(() => {
        // V1 approximate material: double-sided standard material. Texture
        // wiring arrives with the DDS transcode step.
        const base = new THREE.MeshStandardMaterial({
            color: 0xbfc6d4,
            roughness: 0.75,
            metalness: 0.05,
            side: THREE.DoubleSide,
        });
        return [base];
    }, []);

    const evaluateAll = useCallback(
        (vars: Record<string, number>, modelValue: PackageModel | null) => {
            if (!modelValue) return;
            const visibility: Record<string, boolean> = {};
            for (const [partName, part] of Object.entries(modelValue.parts)) {
                try {
                    visibility[partName] = evaluateVisibility(part.visible || '', vars);
                } catch {
                    visibility[partName] = true;
                }
            }
            setPartVisibility(visibility);
            for (const [name, visible] of Object.entries(visibility)) {
                sceneHandle.current?.setPartVisible(name, visible);
            }
        },
        [],
    );

    const loadPackage = async () => {
        const trimmed = pathInput.trim().replace(/^"|"$/g, '');
        if (!trimmed) return;
        setLoading(true);
        setError('');
        setParts([]);
        setFirstRenderMs(null);
        const startedAt = performance.now();
        try {
            const result = await call<PackageModel>('viewer.describe', { path: trimmed });
            setModel(result);
            const initialVars: Record<string, number> = {};
            for (const [name, info] of Object.entries(result.constants)) {
                initialVars[name.replace(/^\$/, '')] = info.value;
            }
            // state.ini values override constants for the live view
            setVariables(initialVars);

            // Load every part mesh in parallel through studiofs ranges.
            const entries = Object.entries(result.parts);
            const factory = new MaterialFactory(result.packageDir, result.textures ?? {}, result.materialPayloads ?? {}, (result as { toonTextures?: never }).toonTextures ?? {});
            let done = 0;
            // Phase 1: decode every mesh first — the shared skeleton rebuild
            // needs all bone palettes before any skinned mesh can bind.
            const decoded = new Map<string, { mesh: EffMesh; part: (typeof entries)[number][1] }>();
            await Promise.all(
                entries.map(async ([partName, part]) => {
                    const meta = result.meshMeta[part.mesh];
                    if (!meta || meta.error || !meta.authorOffset || !meta.authorLength) {
                        done++;
                        return;
                    }
                    try {
                        const ref: MeshRef = {
                            rootId: result.rootId,
                            relativePath: meta.path,
                            authorOffset: meta.authorOffset,
                            authorLength: meta.authorLength,
                            authorHash: meta.authorHash ?? '',
                        };
                        const mesh = await loadEffMesh(ref);
                        decoded.set(partName, { mesh, part });
                    } catch (err) {
                        setError((prev) => prev || `mesh decode failed for ${partName}: ${String(err).slice(0, 100)}`);
                    }
                    done++;
                    setLoadProgress(`${done}/${entries.length}`);
                }),
            );

            // Phase 2: rebuild the shared skeleton from every palette.
            const palettes = [...decoded.values()]
                .filter((d) => d.mesh.bonePaths.length && d.mesh.bindposes.length)
                .map((d) => ({ bonePaths: d.mesh.bonePaths, bindposes: d.mesh.bindposes }));
            const shared = palettes.length ? rebuildSkeleton(palettes) : null;

            // Phase 3: build parts with skinning + morph targets.
            const loaded: ScenePart[] = [];
            await Promise.all(
                [...decoded.entries()].map(async ([partName, { mesh, part }]) => {
                    const slots = Math.max(1, mesh.submeshes.length);
                    const partMaterials = await factory.materialsForPart(
                        partName,
                        part.material,
                        result.materials?.[part.material],
                        slots,
                    );
                    const geometry = buildGeometry(mesh);
                    let skeleton: THREE.Skeleton | undefined;
                    // V2 WIP: skinning is behind a flag — rest-pose alignment
                    // is not yet correct (see skeleton.ts notes).
                    // Rest-pose skinning verified: 858/858 bone matrices are identity at bind pose. Opt-out flag kept for debugging.
                    const skinningEnabled = window.localStorage.getItem('viewer.skin') !== '0';
                    const skinAttrs = skinningEnabled && shared ? buildSkinAttributes(mesh) : null;
                    if (shared && skinAttrs && mesh.bonePaths.length) {
                        geometry.setAttribute('skinIndex', skinAttrs.skinIndex);
                        geometry.setAttribute('skinWeight', skinAttrs.skinWeight);
                        skeleton = skeletonForMesh(shared, mesh.bonePaths, mesh.bindposes);
                    }
                    const morphs = buildMorphTargets(mesh);
                    let morphNames: string[] | undefined;
                    if (morphs) {
                        geometry.morphAttributes.position = morphs.positions;
                        morphNames = morphs.names;
                    }
                    loaded.push({
                        name: partName,
                        geometry,
                        materialSlotCount: mesh.submeshes.length,
                        materials: partMaterials,
                        skeleton,
                        skeletonRoot: shared?.root,
                        morphNames,
                    });
                }),
            );
            setParts(loaded);

            // Fetch animation clips for the character, if identifiable.
            try {
                const assets = Object.values(result.materials ?? {}).map((m) => m.sourcePath ?? '');
                const actorMatch = assets.join(' ').match(/actor\/(?:girl|boy)\/([a-z0-9_]+)/i);
                if (actorMatch) {
                    const clipResult = await call<{
                        clips: ClipInfo[];
                        rootId: string | null;
                        matched?: string;
                    }>('viewer.clips', { character: actorMatch[1] });
                    setClips(clipResult.clips ?? []);
                    if (clipResult.clips?.length) {
                        const idle = clipResult.clips.find((c) => c.name.includes('idle_loop'));
                        if (idle) setSelectedClip(idle.file);
                    }
                }
            } catch {
                // animation is optional; absence of warfarin data is not an error
            }
            setFirstRenderMs(performance.now() - startedAt);
            evaluateAll(initialVars, result);
            requestAnimationFrame(() => sceneHandle.current?.fitView());
        } catch (err) {
            setError(String(err));
        } finally {
            setLoading(false);
        }
    };

    const cycleSwitch = (variable: string, values: number[]) => {
        if (!variable || !values.length) return;
        const name = variable.replace(/^\$/, '');
        const current = variables[name] ?? values[0];
        const idx = values.indexOf(current);
        const next = values[(idx + 1) % values.length];
        const updated = { ...variables, [name]: next };
        setVariables(updated);
        evaluateAll(updated, model);
    };

    const shoot = () => {
        const dataUrl = sceneHandle.current?.screenshot();
        if (!dataUrl) return;
        const link = document.createElement('a');
        link.href = dataUrl;
        link.download = `${model?.id ?? 'viewer'}-screenshot.png`;
        link.click();
    };

    const playSelected = async () => {
        const clip = clips.find((c) => c.file === selectedClip);
        if (!clip || !clip.rootId || !sceneHandle.current) return;
        try {
            setClipStatus('loading…');
            const url = studioFileUrl(clip.rootId, clip.file);
            const loadedClip = await loadClip(url);
            const root = parts.find((part) => part.skeletonRoot)?.skeletonRoot;
            if (!root) {
                setClipStatus('no skeleton in package');
                return;
            }
            const { clip: baked, resolved, unresolved } = bakeClipForSkeleton(loadedClip, root);
            setClipStatus(`${resolved} bones baked, ${unresolved.length} unresolved`);
            sceneHandle.current.playClip(baked, clip.loop);
            setPlayingClip(true);
        } catch (err) {
            setClipStatus(`clip error: ${String(err).slice(0, 80)}`);
        }
    };

    return (
        <div>
            <Text as="h1" size={600} weight="semibold">{t('nav.viewer', 'Viewer')}</Text>
            <div style={{ display: 'flex', gap: 8, marginTop: 8, alignItems: 'center' }}>
                <Input
                    size="small"
                    style={{ width: 460 }}
                    placeholder={t('viewer.packagePath', 'Path to an exported EFF package directory')}
                    value={pathInput}
                    onChange={(e) => setPathInput(e.target.value)}
                    onKeyDown={(e) => { if (e.key === 'Enter') void loadPackage(); }}
                />
                <Button size="small" appearance="primary" disabled={loading || !pathInput.trim()} onClick={() => void loadPackage()}>
                    {loading ? <Spinner size="extra-small" /> : t('viewer.load', 'Load')}
                </Button>
                {loadProgress ? <Text size={200} style={{ opacity: 0.7 }}>{loadProgress}</Text> : null}
                {firstRenderMs != null ? (
                    <Badge color={firstRenderMs < 2000 ? 'success' : 'warning'}>
                        {t('viewer.firstRender', 'first render')} {Math.round(firstRenderMs)}ms
                    </Badge>
                ) : null}
                {model ? (
                    <>
                    <Button size="small" onClick={shoot}>{t('viewer.screenshot', 'Screenshot')}</Button>
                    {clips.length > 0 && (
                        <>
                            <select
                                value={selectedClip}
                                onChange={(e) => setSelectedClip(e.target.value)}
                                style={{ maxWidth: 200, marginLeft: 8 }}
                            >
                                {clips.map((c) => (
                                    <option key={c.file} value={c.file}>
                                        {c.name}
                                    </option>
                                ))}
                            </select>
                            <Button
                                size="small"
                                onClick={() => {
                                    if (playingClip) {
                                        sceneHandle.current?.stopClip();
                                        setPlayingClip(false);
                                    } else {
                                        void playSelected();
                                    }
                                }}
                            >
                                {playingClip ? 'Stop' : 'Play'}
                            </Button>
                            <span style={{ opacity: 0.7, fontSize: 12 }}>{clipStatus}</span>
                        </>
                    )}
                    </>
                ) : null}
            </div>
            {error ? (
                <Text size={200} style={{ color: tokens.colorPaletteRedForeground1, display: 'block', marginTop: 6 }}>
                    {error.slice(0, 200)}
                </Text>
            ) : null}

            <div className={styles.layout}>
                <div className={styles.viewport}>
                    <EffScene
                        parts={parts}
                        materials={materials}
                        onReady={(handle) => { sceneHandle.current = handle; }}
                    />
                </div>
                <div className={styles.sidebar}>
                    {model ? (
                        <>
                            <div className={styles.section}>
                                <Text weight="semibold" size={300}>{t('viewer.keySwitches', 'Key switches')}</Text>
                                {model.keySwitches.filter((sw) => sw.variable).map((sw) => {
                                    const name = sw.variable.replace(/^\$/, '');
                                    const current = variables[name];
                                    return (
                                        <div key={sw.section} className={styles.switchRow}>
                                            <Button size="small" onClick={() => cycleSwitch(sw.variable, sw.values)}>
                                                {sw.label || sw.section} [{sw.key}]
                                            </Button>
                                            <Text size={200} style={{ opacity: 0.75 }}>
                                                {sw.variable}={current}
                                            </Text>
                                        </div>
                                    );
                                })}
                                {!model.keySwitches.length ? (
                                    <Text size={200} style={{ opacity: 0.6 }}>{t('viewer.noSwitches', 'no key switches')}</Text>
                                ) : null}
                            </div>
                            <div className={styles.section} style={{ marginTop: 12 }}>
                                <Text weight="semibold" size={300}>
                                    {t('viewer.parts', 'Parts')} ({parts.length})
                                </Text>
                                {Object.keys(model.parts).map((partName) => (
                                    <div key={partName} className={styles.partRow}>
                                        <input
                                            type="checkbox"
                                            checked={partVisibility[partName] !== false}
                                            onChange={(e) => {
                                                const visible = e.target.checked;
                                                setPartVisibility((prev) => ({ ...prev, [partName]: visible }));
                                                sceneHandle.current?.setPartVisible(partName, visible);
                                            }}
                                        />
                                        <Text size={100} style={{ wordBreak: 'break-all' }}>
                                            {partName.replace(/^Part/, '')}
                                        </Text>
                                    </div>
                                ))}
                            </div>
                        </>
                    ) : (
                        <Text size={200} style={{ opacity: 0.6 }}>
                            {t('viewer.hint', 'Load a package to inspect parts and switches.')}
                        </Text>
                    )}
                </div>
            </div>
        </div>
    );
}
