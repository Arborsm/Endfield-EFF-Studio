/**
 * Warfarin + Nahida full-bleed EFF 3D Studio Viewer:
 * - Studio cyclorama backdrop + directional shadow map + floor rings + contact shadow
 * - Top-left Package Picker + monospace Perf HUD
 * - Top-right quick bar + frameless fullscreen exit bar
 * - Right context-sensitive frosted panel (Nahida 2-col switch grid + component tree + full Warfarin shading)
 * - Bottom-center Playback scrubber pill + 7-tab Warfarin Dock Bar
 * - Bottom-right Light-Yaw & FOV vertical frosted sliders
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { FluentProvider, Spinner, Text } from '@fluentui/react-components';
import { getCurrentWebviewWindow } from '@tauri-apps/api/webviewWindow';
import * as THREE from 'three';
import { call } from '../../rpc/client';
import { studioDarkTheme, studioLightTheme } from '../../theme';
import { useAppStore } from '../../stores/appStore';
import { loadEffMesh, buildGeometry, buildSkinAttributes, buildMorphTargets, type MeshRef } from '../../viewer/EffLoader';
import { MaterialFactory } from '../../viewer/materials';
import {
    DEFAULT_SHADING_CONFIG,
    measureEfmiFaceAxes,
    type EffShadingConfig,
} from '../../viewer/effToonMaterial';
import { resolveCharacterLighting } from '../../viewer/data/efmiLighting';
import type { WarfarinFaceRigData } from '../../viewer/faceRig';
import { parseEffSkeleton, rebuildSkeleton, skeletonForMesh } from '../../viewer/skeleton';
import { loadClip, bakeClipForSkeleton, fillMissingSameRigRestTracks, type ClipInfo, type PlaybackState } from '../../viewer/animation';
import { studioFileUrl } from '../../files/studioFileUrl';
import type { EffMesh } from '../../viewer/effmesh';
import { evaluateVisibility } from '../../viewer/expression';
import { EffScene, type EffSceneHandle, type PerfStats, type ScenePart } from '../../viewer/EffScene';
import {
    ActivityIcon,
    BulbIcon,
    CameraIcon,
    ChevronDownIcon,
    EyeIcon,
    EyeOffIcon,
    FilmIcon,
    FolderIcon,
    HomeIcon,
    ImageIcon,
    LockIcon,
    MaximizeIcon,
    MinimizeIcon,
    MoonIcon,
    PaletteIcon,
    PauseIcon,
    PlayIcon,
    RepeatIcon,
    RotateCcwIcon,
    SkipNextIcon,
    SkipPrevIcon,
    SlidersIcon,
    SmileIcon,
    SunIcon,
    UnlockIcon,
    VideoIcon,
    ViewerIcon,
    WireframeIcon,
} from '../../components/Icons';
import { PackagePickerModal, PackageSelectorContent } from './PackagePickerModal';
import { ViewerPanels } from './ViewerPanels';
import {
    BACKDROP_PRESETS,
    type FeaturedClipGroup,
    type PackageModel,
    type TogglePreset,
    type ViewerPackageItem,
    type ViewerTab,
} from './types';

function formatTime(sec: number): string {
    if (!Number.isFinite(sec) || sec < 0) return '0:00.0';
    const mins = Math.floor(sec / 60);
    const rem = sec % 60;
    const whole = Math.floor(rem);
    const tenths = Math.floor((rem - whole) * 10);
    return `${mins}:${String(whole).padStart(2, '0')}.${tenths}`;
}

export function ViewerPage() {
    const { t } = useTranslation();
    const viewerTarget = useAppStore((s) => s.viewerTarget);
    const setViewerTarget = useAppStore((s) => s.setViewerTarget);
    const viewerFullscreen = useAppStore((s) => s.viewerFullscreen);
    const setViewerFullscreen = useAppStore((s) => s.setViewerFullscreen);

    const [pathInput, setPathInput] = useState('');
    const [model, setModel] = useState<PackageModel | null>(null);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState('');
    const [variables, setVariables] = useState<Record<string, number>>({});
    const [parts, setParts] = useState<ScenePart[]>([]);
    const [savingStateIni, setSavingStateIni] = useState(false);
    const [presets, setPresets] = useState<TogglePreset[]>([]);
    const [partVisibility, setPartVisibility] = useState<Record<string, boolean>>({});
    const [loadProgress, setLoadProgress] = useState('');
    const [firstRenderMs, setFirstRenderMs] = useState<number | null>(null);

    const [packages, setPackages] = useState<ViewerPackageItem[]>([]);
    const [loadingPackages, setLoadingPackages] = useState(false);
    const [pickerOpen, setPickerOpen] = useState(false);
    const [dragOver, setDragOver] = useState(false);

    const [clips, setClips] = useState<ClipInfo[]>([]);
    const [featuredClips, setFeaturedClips] = useState<FeaturedClipGroup[]>([]);
    const [autoPlayDefaultClip, setAutoPlayDefaultClip] = useState<boolean>(() => {
        try {
            return window.localStorage.getItem('viewer.autoPlayDefaultClip') !== '0';
        } catch {
            return true;
        }
    });
    const [matchedCharacter, setMatchedCharacter] = useState('');
    const [selectedClip, setSelectedClip] = useState('');
    const [loadingClipFile, setLoadingClipFile] = useState('');
    const [clipStatus, setClipStatus] = useState('');
    const [playback, setPlayback] = useState<PlaybackState>({
        active: false,
        playing: false,
        paused: false,
        currentTime: 0,
        duration: 0,
        timeScale: 1,
        loop: true,
    });

    const [faceEmotionNames, setFaceEmotionNames] = useState<string[]>([]);
    const [selectedExpression, setSelectedExpression] = useState<string | null>(null);
    const [autoBlink, setAutoBlink] = useState(true);
    const [followClipFace, setFollowClipFace] = useState(true);
    const [morphValues, setMorphValues] = useState<Record<string, number>>({});
    const [activeTab, setActiveTab] = useState<ViewerTab | null>(null);
    const [showHud, setShowHud] = useState(true);
    const [showPerf, setShowPerf] = useState(true);
    const [perfStats, setPerfStats] = useState<PerfStats | null>(null);

    const [backdropId, setBackdropId] = useState<string>('studio-light');
    const [customBg, setCustomBg] = useState<string>('#242938');
    const [showFloorRings, setShowFloorRings] = useState(true);
    const [showGroundShadow, setShowGroundShadow] = useState(true);
    const [showGrid, setShowGrid] = useState(false);

    const [shading, setShading] = useState<EffShadingConfig>({ ...DEFAULT_SHADING_CONFIG });
    const [fov, setFov] = useState(22);
    const [turntable, setTurntable] = useState(false);
    const [turntableSpeed, setTurntableSpeed] = useState(0.6);
    const [cameraLocked, setCameraLocked] = useState(false);

    const sceneHandle = useRef<EffSceneHandle | null>(null);

    const fallbackMaterials = useMemo(() => {
        const base = new THREE.MeshStandardMaterial({
            color: 0xbfc6d4,
            roughness: 0.75,
            metalness: 0.05,
            side: THREE.DoubleSide,
        });
        return [base];
    }, []);

    const activeBackdrop = useMemo(() => {
        if (backdropId === 'custom') {
            return { css: customBg, studioLight: false };
        }
        const preset = BACKDROP_PRESETS.find((b) => b.id === backdropId) ?? BACKDROP_PRESETS[0];
        return { css: preset.css, studioLight: preset.studioLight };
    }, [backdropId, customBg]);

    const darkGlass = !activeBackdrop.studioLight;

    const refreshPackages = useCallback(() => {
        setLoadingPackages(true);
        call<{ packages: ViewerPackageItem[] }>('viewer.listPackages', {})
            .then((res) => setPackages(res.packages ?? []))
            .catch(() => setPackages([]))
            .finally(() => setLoadingPackages(false));
    }, []);

    useEffect(() => {
        refreshPackages();
    }, [refreshPackages]);

    useEffect(() => {
        return () => setViewerFullscreen(false);
    }, [setViewerFullscreen]);

    useEffect(() => {
        sceneHandle.current?.setShadingConfig(shading);
    }, [shading]);

    useEffect(() => {
        sceneHandle.current?.setStageOptions({
            studioLight: activeBackdrop.studioLight,
            showFloorRings,
            showGroundShadow,
            showGrid,
            backgroundCss: activeBackdrop.css,
        });
    }, [activeBackdrop, showFloorRings, showGroundShadow, showGrid]);

    useEffect(() => {
        sceneHandle.current?.setFov(fov);
    }, [fov]);

    useEffect(() => {
        sceneHandle.current?.setTurntable(turntable, turntableSpeed);
    }, [turntable, turntableSpeed]);

    useEffect(() => {
        sceneHandle.current?.setCameraLocked(cameraLocked);
    }, [cameraLocked]);

    useEffect(() => {
        sceneHandle.current?.setExpression(selectedExpression);
    }, [selectedExpression]);

    useEffect(() => {
        sceneHandle.current?.setAutoBlink(autoBlink);
    }, [autoBlink]);

    useEffect(() => {
        sceneHandle.current?.setFollowClipFace(followClipFace);
    }, [followClipFace]);

    const evaluateAll = useCallback((vars: Record<string, number>, modelValue: PackageModel | null) => {
        if (!modelValue) return;
        const visibility: Record<string, boolean> = {};
        for (const [partName, part] of Object.entries(modelValue.parts)) {
            if (!part.visible) {
                visibility[partName] = part.defaultVisible !== false;
                continue;
            }
            try {
                visibility[partName] = evaluateVisibility(part.visible, vars);
            } catch {
                visibility[partName] = true;
            }
        }
        setPartVisibility(visibility);
        for (const [name, visible] of Object.entries(visibility)) {
            sceneHandle.current?.setPartVisible(name, visible);
        }
    }, []);

    const loadPresetsForPackage = useCallback((pkgId: string) => {
        try {
            const raw = window.localStorage.getItem(`viewer.presets.${pkgId}`);
            const parsed = raw ? JSON.parse(raw) : [];
            setPresets(Array.isArray(parsed) ? parsed : []);
        } catch {
            setPresets([]);
        }
    }, []);

    const persistPresets = useCallback((pkgId: string, next: TogglePreset[]) => {
        setPresets(next);
        try {
            window.localStorage.setItem(`viewer.presets.${pkgId}`, JSON.stringify(next));
        } catch {
            // ignore storage quota errors
        }
    }, []);

    const loadPackage = useCallback(
        async (describeParams: { path?: string; folder?: string; inMods?: boolean }, texSizeOverride?: number) => {
            setLoading(true);
            setError('');
            setParts([]);
            setClips([]);
            setFeaturedClips([]);
            setMatchedCharacter('');
            setSelectedClip('');
            setClipStatus('');
            setFaceEmotionNames([]);
            setSelectedExpression(null);
            setMorphValues({});
            setFirstRenderMs(null);
            setPickerOpen(false);
            sceneHandle.current?.setFaceRigData(null);
            sceneHandle.current?.setClipFaceAnim(null);
            const startedAt = performance.now();
            const texLimit = texSizeOverride ?? shading.maxTextureSize;
            try {
                const result = await call<PackageModel>('viewer.describe', describeParams);
                setModel(result);
                if (result.packageDir) setPathInput(result.packageDir);
                loadPresetsForPackage(result.id);

                const initialVars: Record<string, number> = {};
                for (const [name, info] of Object.entries(result.constants)) {
                    initialVars[name.replace(/^\$/, '')] = info.value;
                }
                if (result.stateIni) {
                    for (const [k, rawVal] of Object.entries(result.stateIni)) {
                        const num = Number(rawVal);
                        if (Number.isFinite(num)) initialVars[k.replace(/^\$/, '')] = num;
                    }
                }
                setVariables(initialVars);

                const charLight = resolveCharacterLighting(result.actor);
                const nextShading: EffShadingConfig = {
                    ...shading,
                    maxTextureSize: texLimit,
                    lightYaw: charLight.yaw,
                    lightPitch: charLight.pitch,
                    ambient: charLight.ambient,
                    strength: charLight.strength,
                };
                setShading(nextShading);

                const packageModels = [result, ...(result.companions ?? [])];
                const factories = packageModels.map(
                    (pkg) =>
                        new MaterialFactory(
                            pkg.packageDir,
                            pkg.textures ?? {},
                            pkg.materialPayloads ?? {},
                            pkg.toonTextures ?? {},
                            pkg.actor || result.actor || '',
                            pkg.materialProps ?? {},
                            pkg.texCacheDir ?? '',
                            pkg.texCacheRootId ?? '',
                            texLimit,
                            pkg.rootId ?? '',
                        ),
                );
                type PartEntry = PackageModel['parts'][string];
                type DecodedPart = {
                    mesh: EffMesh;
                    part: PartEntry;
                    pkg: PackageModel;
                    packageIndex: number;
                    factory: MaterialFactory;
                };
                let done = 0;
                const decoded = new Map<string, DecodedPart>();
                const meshJobs = packageModels.flatMap((pkg, packageIndex) =>
                    Object.entries(pkg.parts).map(([partName, part]) => ({ pkg, packageIndex, partName, part })),
                );
                await Promise.all(
                    meshJobs.map(async ({ pkg, packageIndex, partName, part }) => {
                        const meta = pkg.meshMeta[part.mesh];
                        if (!meta || meta.error || meta.authorOffset === undefined || !meta.authorLength) {
                            done++;
                            return;
                        }
                        try {
                            const ref: MeshRef = {
                                rootId: pkg.rootId,
                                relativePath: meta.path,
                                authorOffset: meta.authorOffset,
                                authorLength: meta.authorLength,
                                authorHash: meta.authorHash ?? '',
                            };
                            const mesh = await loadEffMesh(ref);
                            const loadedName = packageIndex === 0 ? partName : `companion${packageIndex - 1}_${partName}`;
                            decoded.set(loadedName, { mesh, part, pkg, packageIndex, factory: factories[packageIndex] });
                        } catch (err) {
                            setError((prev) => prev || `mesh decode failed for ${partName}: ${String(err).slice(0, 100)}`);
                        }
                        done++;
                        setLoadProgress(`${done}/${meshJobs.length}`);
                    }),
                );

                const skeletonRestGroups = await Promise.all(
                    packageModels.map(async (pkg) => {
                        const entries = Object.values(pkg.skeletons ?? {}).filter((item) => item.path);
                        if (!entries.length || !pkg.rootId) return [];
                        const groups = await Promise.all(entries.map(async (entry) => {
                            try {
                                const response = await fetch(studioFileUrl(pkg.rootId!, entry.path));
                                if (!response.ok) return [];
                                return parseEffSkeleton(await response.arrayBuffer());
                            } catch {
                                return [];
                            }
                        }));
                        return groups.flat();
                    }),
                );
                // Character and companion packages must not share one skeleton:
                // several rigs reuse detail bone names such as `L_ear_01_jnt`,
                // and three.js name-based animation binding cannot disambiguate
                // them in a merged hierarchy. Build one independent skeleton per
                // package instead.
                const packageSkeletons = new Map<number, NonNullable<ReturnType<typeof rebuildSkeleton>>>();
                packageModels.forEach((_pkg, packageIndex) => {
                    const palettes = [...decoded.values()]
                        .filter((d) => d.packageIndex === packageIndex && d.mesh.bonePaths.length && d.mesh.bindposes.length)
                        .map((d) => ({ bonePaths: d.mesh.bonePaths, bindposes: d.mesh.bindposes }));
                    const rebuilt = palettes.length
                        ? rebuildSkeleton(palettes, skeletonRestGroups[packageIndex] ?? [], packageIndex > 0 ? 'mirror-x' : 'legacy-z-up')
                        : null;
                    if (rebuilt) packageSkeletons.set(packageIndex, rebuilt);
                });

                const loaded: ScenePart[] = [];
                await Promise.all(
                    [...decoded.entries()].map(async ([partName, { mesh, part, pkg, packageIndex, factory }]) => {
                        const slots = Math.max(1, mesh.submeshes.length);
                        let partMaterials: THREE.Material[];
                        if (part.materials && part.materials.length > 1) {
                            const perSlot: THREE.Material[] = [];
                            for (let sIdx = 0; sIdx < slots; sIdx++) {
                                const mk = part.materials[sIdx] ?? part.material;
                                const arr = await factory.materialsForPart(
                                    `${partName}_slot${sIdx}`,
                                    mk,
                                    pkg.materials?.[mk],
                                    1,
                                );
                                perSlot.push(arr[0]);
                            }
                            partMaterials = perSlot;
                        } else {
                            partMaterials = await factory.materialsForPart(
                                partName,
                                part.material,
                                pkg.materials?.[part.material],
                                slots,
                            );
                        }
                        const geometry = buildGeometry(mesh, packageIndex > 0 ? 'mirror-x' : 'legacy-z-up');
                        const shared = packageSkeletons.get(packageIndex) ?? null;
                        let skeleton: THREE.Skeleton | undefined;
                        const skinningEnabled = window.localStorage.getItem('viewer.skin') !== '0';
                        const skinAttrs = skinningEnabled && shared ? buildSkinAttributes(mesh) : null;
                        if (shared && skinAttrs && mesh.bonePaths.length) {
                            geometry.setAttribute('skinIndex', skinAttrs.skinIndex);
                            geometry.setAttribute('skinWeight', skinAttrs.skinWeight);
                            skeleton = skeletonForMesh(shared, mesh.bonePaths, mesh.bindposes, packageIndex > 0 ? 'mirror-x' : 'legacy-z-up');
                        }
                        for (const mat of partMaterials) {
                            const shaderMat = mat as THREE.ShaderMaterial;
                            if (shaderMat.uniforms?.roleFace?.value === 1) {
                                const axes = measureEfmiFaceAxes(geometry);
                                if (axes) {
                                    shaderMat.uniforms.faceForward.value.copy(axes.forward);
                                    shaderMat.uniforms.faceRight.value.copy(axes.right);
                                }
                            }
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
                            packageIndex,
                            morphNames,
                            defaultVisible: part.defaultVisible,
                        });
                    }),
                );
                setParts(loaded);

                const actorHint =
                    result.actor ||
                    Object.values(result.materials ?? {})
                        .map((m) => m.sourcePath ?? '')
                        .join(' ')
                        .match(/actor\/[^/]+\/([a-z0-9_]+)/i)?.[1] ||
                    '';
                if (actorHint) {
                    const shouldAutoPlay = window.localStorage.getItem('viewer.autoPlayDefaultClip') !== '0';
                    void Promise.all([
                        call<{
                            matched?: string;
                            clips: ClipInfo[];
                            defaultClip?: string | null;
                            featured?: FeaturedClipGroup[];
                            rootId: string | null;
                        }>('viewer.clips', { character: actorHint }).catch(() => null),
                        call<{ matched?: string; face?: WarfarinFaceRigData | null }>('viewer.faceRig', {
                            character: actorHint,
                        }).catch(() => null),
                    ]).then(([clipResult, faceResult]) => {
                        if (faceResult?.face) {
                            setFaceEmotionNames(Object.keys(faceResult.face.emotions ?? {}));
                            sceneHandle.current?.setFaceRigData(faceResult.face);
                            sceneHandle.current?.setAutoBlink(true);
                            sceneHandle.current?.setFollowClipFace(true);
                        }
                        if (clipResult) {
                            const fetched = clipResult.clips ?? [];
                            setClips(fetched);
                            setFeaturedClips(clipResult.featured ?? []);
                            const matched = clipResult.matched ?? actorHint;
                            setMatchedCharacter(matched);
                            if (fetched.length) {
                                const defFile = clipResult.defaultClip;
                                const initialClip =
                                    (defFile && fetched.find((c) => c.file === defFile)) ||
                                    fetched.find((c) => c.name.includes('overview_loop')) ||
                                    fetched.find((c) => c.name.includes('idle_loop')) ||
                                    fetched[0];
                                setSelectedClip(initialClip.file);
                                const characterRoot = packageSkeletons.get(0)?.root;
                                if (shouldAutoPlay && characterRoot) {
                                    void playClipFileRef.current?.(initialClip.file, fetched, matched, characterRoot);
                                }
                            }
                        }
                    });
                }

                setFirstRenderMs(performance.now() - startedAt);
                setActiveTab((cur) => cur ?? 'model');
                evaluateAll(initialVars, result);
                requestAnimationFrame(() => {
                    sceneHandle.current?.setShadingConfig(nextShading);
                    sceneHandle.current?.fitView();
                });
            } catch (err) {
                setError(String(err));
            } finally {
                setLoading(false);
            }
        },
        [evaluateAll, loadPresetsForPackage, shading],
    );

    const pickFolder = useCallback(async () => {
        try {
            const res = await call<{ path: string }>('app.pickDirectory', {
                title: t('viewer.pickerTitle', '选择 EFF 模组包'),
            });
            if (res.path) {
                void loadPackage({ path: res.path });
            }
        } catch (err) {
            setError(String(err));
        }
    }, [loadPackage, t]);

    useEffect(() => {
        if (typeof window === 'undefined' || !('__TAURI_INTERNALS__' in window)) return;
        let unlisten: (() => void) | undefined;
        try {
            getCurrentWebviewWindow()
                .onDragDropEvent((event) => {
                    if (event.payload.type === 'over') setDragOver(true);
                    else if (event.payload.type === 'leave') setDragOver(false);
                    else if (event.payload.type === 'drop') {
                        setDragOver(false);
                        const first = event.payload.paths?.[0];
                        if (first) void loadPackage({ path: first });
                    }
                })
                .then((fn) => {
                    unlisten = fn;
                })
                .catch(() => undefined);
        } catch {
            // Non-Tauri context
        }
        return () => {
            unlisten?.();
        };
    }, [loadPackage]);

    useEffect(() => {
        if (!viewerTarget) return;
        const target = viewerTarget;
        setViewerTarget(null);
        void loadPackage(
            target.path ? { path: target.path } : { folder: target.folder, inMods: target.inMods ?? true },
        );
    }, [viewerTarget, setViewerTarget, loadPackage]);

    const playClipFile = useCallback(
        async (
            clipFile: string,
            clipsOverride?: ClipInfo[],
            characterOverride?: string,
            skeletonRootOverride?: THREE.Bone | null,
        ) => {
            const clipList = clipsOverride ?? clips;
            const clip = clipList.find((c) => c.file === clipFile);
            if (!clip || !sceneHandle.current) return;
            setSelectedClip(clipFile);
            setLoadingClipFile(clipFile);
            try {
                let rootId = clip.rootId;
                let relPath = clip.file;
                if (!clip.downloaded || !rootId) {
                    setClipStatus(t('viewer.fetchingClip', '正在按需获取动作数据…'));
                    const dl = await call<{ rootId: string; relativePath: string }>('viewer.fetchClip', {
                        character: characterOverride || matchedCharacter || model?.actor || '',
                        file: clip.file,
                    });
                    rootId = dl.rootId;
                    relPath = dl.relativePath;
                    setClips((prev) =>
                        prev.map((c) => (c.file === clipFile ? { ...c, rootId, downloaded: true } : c)),
                    );
                    setFeaturedClips((prev) =>
                        prev.map((grp) => ({
                            ...grp,
                            items: grp.items.map((it) =>
                                it.file === clipFile ? { ...it, downloaded: true } : it,
                            ),
                        })),
                    );
                }
                if (!rootId) return;
                setClipStatus(t('viewer.loadingClip', '正在烘焙骨骼动作…'));
                const url = studioFileUrl(rootId, relPath);
                const loadedClip = await loadClip(url);
                const root = skeletonRootOverride ?? parts.find((part) => (part.packageIndex ?? 0) === 0 && part.skeletonRoot)?.skeletonRoot;
                if (!root) {
                    setClipStatus(t('viewer.noSkeleton', '该包不含骨架'));
                    return;
                }
                const { clip: baked, resolved, unresolved } = bakeClipForSkeleton(loadedClip, root);
                setClipStatus(`${resolved} bones baked (${unresolved.length} aux)`);
                sceneHandle.current.playClip(baked, clip.loop);
                sceneHandle.current.setClipFaceAnim(clip.face?.anim ?? null);
                const companionCharacter = characterOverride || matchedCharacter || model?.actor || '';
                const companionRequest = ++companionRequestRef.current;
                void (async () => {
                    const deco = await call<{
                        clip?: { file?: string; loop?: boolean; rootId?: string; relativePath?: string } | null;
                    }>('viewer.decoClip', { character: companionCharacter, file: clip.file });
                    if (companionRequest !== companionRequestRef.current || !sceneHandle.current) return;
                    const companion = deco?.clip;
                    if (!companion?.rootId || !companion.relativePath) {
                        sceneHandle.current.setCompanionClip(null);
                        return;
                    }
                    const loadedCompanion = await loadClip(studioFileUrl(companion.rootId, companion.relativePath));
                    if (companionRequest === companionRequestRef.current) {
                        const companionRoot = parts.find((part) => (part.packageIndex ?? 0) > 0 && part.skeletonRoot)?.skeletonRoot;
                        if (!companionRoot) {
                            sceneHandle.current.setCompanionClip(null);
                            return;
                        }
                        sceneHandle.current.setCompanionClip(fillMissingSameRigRestTracks(loadedCompanion.clip, companionRoot), companion.loop !== false);
                    }
                })().catch(() => {
                    if (companionRequest === companionRequestRef.current) sceneHandle.current?.setCompanionClip(null);
                });
            } catch (err) {
                setClipStatus(`clip error: ${String(err).slice(0, 80)}`);
            } finally {
                setLoadingClipFile('');
            }
        },
        [clips, matchedCharacter, model?.actor, parts, t],
    );
    const playClipFileRef = useRef(playClipFile);
    playClipFileRef.current = playClipFile;
    const companionRequestRef = useRef(0);

    const stepClip = (dir: -1 | 1) => {
        if (!clips.length) return;
        const idx = clips.findIndex((c) => c.file === selectedClip);
        const nextIdx = idx < 0 ? 0 : (idx + dir + clips.length) % clips.length;
        void playClipFile(clips[nextIdx].file);
    };

    const cycleSpeed = () => {
        const speeds = [0.25, 0.5, 1, 1.5, 2];
        const idx = speeds.indexOf(playback.timeScale);
        const next = speeds[(idx + 1) % speeds.length];
        sceneHandle.current?.setTimeScale(next);
    };

    const setVariableValue = useCallback(
        (variable: string, value: number) => {
            const name = variable.replace(/^\$/, '');
            const updated = { ...variables, [name]: value };
            setVariables(updated);
            evaluateAll(updated, model);
        },
        [evaluateAll, model, variables],
    );

    const previewVariable = useCallback(
        (variable: string | null, value?: number) => {
            if (!model) return;
            if (!variable || value === undefined) {
                evaluateAll(variables, model);
                return;
            }
            const name = variable.replace(/^\$/, '');
            evaluateAll({ ...variables, [name]: value }, model);
        },
        [evaluateAll, model, variables],
    );

    const resetVariables = () => {
        if (!model) return;
        const initialVars: Record<string, number> = {};
        for (const [name, info] of Object.entries(model.constants)) {
            initialVars[name.replace(/^\$/, '')] = info.value;
        }
        setVariables(initialVars);
        evaluateAll(initialVars, model);
    };

    const saveStateIni = async () => {
        if (!model) return;
        setSavingStateIni(true);
        try {
            await call('viewer.saveState', { packageDir: model.packageDir, variables });
        } catch (err) {
            setError(String(err));
        } finally {
            setSavingStateIni(false);
        }
    };

    const shoot = (scale: 1 | 2 = 1) => {
        const dataUrl = sceneHandle.current?.screenshot(activeBackdrop.css, scale);
        if (!dataUrl) return;
        const link = document.createElement('a');
        link.href = dataUrl;
        link.download = `${model?.id ?? 'viewer'}${scale === 2 ? '-2x' : ''}.png`;
        link.click();
    };

    const morphNames = useMemo(() => {
        const names = new Set<string>();
        for (const p of parts) {
            for (const n of p.morphNames ?? []) names.add(n);
        }
        return [...names];
    }, [parts]);

    const patchShading = (patch: Partial<EffShadingConfig>) => {
        setShading((prev) => ({ ...prev, ...patch }));
    };

    const pillCls = darkGlass ? 'wf-glass-dark' : 'wf-glass';

    const DOCK_TABS: Array<{ id: ViewerTab; labelKey: string; fb: string; Icon: typeof FilmIcon }> = [
        { id: 'animation', labelKey: 'viewer.dock.animation', fb: '动画', Icon: FilmIcon },
        { id: 'model', labelKey: 'viewer.dock.model', fb: '模型', Icon: ViewerIcon },
        { id: 'backdrop', labelKey: 'viewer.dock.backdrop', fb: '背景', Icon: ImageIcon },
        { id: 'expression', labelKey: 'viewer.dock.expression', fb: '表情', Icon: SmileIcon },
        { id: 'shading', labelKey: 'viewer.dock.shading', fb: '着色', Icon: PaletteIcon },
        { id: 'lighting', labelKey: 'viewer.dock.lighting', fb: '环境光', Icon: BulbIcon },
        { id: 'camera', labelKey: 'viewer.dock.camera', fb: '摄影', Icon: VideoIcon },
    ];

    return (
        <div
            style={{
                position: 'relative',
                width: '100%',
                height: '100%',
                overflow: 'hidden',
                background: activeBackdrop.css,
            }}
        >
            <EffScene
                parts={parts}
                materials={fallbackMaterials}
                onReady={(handle) => {
                    sceneHandle.current = handle;
                }}
                onStats={setPerfStats}
                onPlayback={setPlayback}
            />

            <FluentProvider
                theme={activeBackdrop.studioLight ? studioLightTheme : studioDarkTheme}
                style={{
                    position: 'absolute',
                    inset: 0,
                    pointerEvents: 'none',
                    background: 'transparent',
                }}
            >
                {!model && !loading ? (
                    <div
                        style={{
                            position: 'absolute',
                            inset: 0,
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            padding: 24,
                            pointerEvents: 'none',
                        }}
                    >
                        <div
                            className={pillCls}
                            style={{
                                pointerEvents: 'auto',
                                width: 'min(740px, 100%)',
                                borderRadius: 16,
                                padding: '20px 22px',
                                display: 'flex',
                                flexDirection: 'column',
                                gap: 12,
                            }}
                        >
                            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                                <ViewerIcon size={22} />
                                <Text size={500} weight="semibold">
                                    Warfarin · EFF 3D Studio
                                </Text>
                            </div>
                            <Text size={200} style={{ opacity: 0.75 }}>
                                {t('viewer.welcomeHint', '从已安装或已导出的 EFF 模组包中选择，或点击「选择文件夹…」/直接拖入模组文件夹开始预览。')}
                            </Text>

                            <PackageSelectorContent
                                darkGlass={darkGlass}
                                packages={packages}
                                loadingPackages={loadingPackages}
                                pathInput={pathInput}
                                onPathInputChange={setPathInput}
                                onLoadPath={(p) => void loadPackage({ path: p.trim() })}
                                onLoadPackageItem={(item) =>
                                    void loadPackage(
                                        item.folderName
                                            ? { folder: item.folderName, inMods: item.inMods ?? true }
                                            : { path: item.path },
                                    )
                                }
                                onPickFolder={() => void pickFolder()}
                                onRefreshPackages={refreshPackages}
                                maxGridHeight={270}
                            />

                            {error ? (
                                <Text size={200} style={{ color: '#EF4444' }}>
                                    {error.slice(0, 200)}
                                </Text>
                            ) : null}
                        </div>
                    </div>
                ) : null}

                {dragOver ? (
                    <div
                        style={{
                            position: 'absolute',
                            inset: 12,
                            borderRadius: 16,
                            border: '2.5px dashed #2563EB',
                            backgroundColor: 'rgba(37, 99, 235, 0.12)',
                            zIndex: 50,
                            pointerEvents: 'none',
                        }}
                    />
                ) : null}

                {loading ? (
                    <div
                        style={{
                            position: 'absolute',
                            inset: 0,
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            pointerEvents: 'none',
                            zIndex: 30,
                        }}
                    >
                        <div className={pillCls} style={{ borderRadius: 12, padding: '12px 18px', display: 'flex', alignItems: 'center', gap: 10 }}>
                            <Spinner size="small" />
                            <Text size={200}>
                                {t('viewer.loadingPkg', '正在加载 EFF 资源…')} {loadProgress}
                            </Text>
                        </div>
                    </div>
                ) : null}

                {showHud ? (
                    <div style={{ position: 'absolute', top: 14, left: 14, zIndex: 20, display: 'flex', flexDirection: 'column', gap: 8, alignItems: 'flex-start', pointerEvents: 'auto' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                            <button
                                type="button"
                                className={pillCls}
                                onClick={() => setPickerOpen(true)}
                                title={t('viewer.pickerTitle', '选择 EFF 模组包')}
                                style={{ width: 34, height: 34, borderRadius: 10, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', cursor: 'pointer' }}
                            >
                                <HomeIcon size={16} />
                            </button>
                            <button
                                type="button"
                                className={pillCls}
                                onClick={() => void pickFolder()}
                                title={t('viewer.pickFolder', '选择文件夹…')}
                                style={{ width: 34, height: 34, borderRadius: 10, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', cursor: 'pointer' }}
                            >
                                <FolderIcon size={15} />
                            </button>
                            {model ? (
                                <button
                                    type="button"
                                    className={pillCls}
                                    onClick={() => setPickerOpen(true)}
                                    title={t('viewer.switchPkg', '切换模组')}
                                    style={{ borderRadius: 10, padding: '6px 11px', fontSize: 12, fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}
                                >
                                    <span>{model.id}</span>
                                    <ChevronDownIcon size={13} />
                                </button>
                            ) : null}
                        </div>

                        {showPerf && perfStats ? (
                            <div
                                className={pillCls}
                                style={{
                                    borderRadius: 12,
                                    padding: '9px 12px',
                                    fontFamily: 'Consolas, "Cascadia Mono", monospace',
                                    fontSize: 11,
                                    lineHeight: 1.5,
                                    minWidth: 218,
                                }}
                            >
                                <div style={{ display: 'grid', gridTemplateColumns: '64px 1fr', gap: '0 8px' }}>
                                    <span style={{ opacity: 0.6 }}>frame</span>
                                    <span>
                                        {perfStats.frameAvgMs.toFixed(1)} avg · {perfStats.frameP95Ms.toFixed(1)} p95 ms
                                    </span>
                                    <span style={{ opacity: 0.6 }}>fps</span>
                                    <span>{perfStats.fps}</span>
                                    <span style={{ opacity: 0.6 }}>draws</span>
                                    <span>
                                        {perfStats.drawCalls} · {(perfStats.triangles / 1000).toFixed(1)} k tris
                                    </span>
                                    <span style={{ opacity: 0.6 }}>memory</span>
                                    <span>
                                        {perfStats.geometries} geo · {perfStats.textures} tex · {perfStats.programs} prog
                                    </span>
                                    <span style={{ opacity: 0.6 }}>canvas</span>
                                    <span>
                                        {perfStats.width}×{perfStats.height} @{perfStats.dpr.toFixed(1)}x
                                    </span>
                                    <span style={{ opacity: 0.6 }}>load</span>
                                    <span>{firstRenderMs != null ? `${(firstRenderMs / 1000).toFixed(2)} s` : '—'}</span>
                                </div>
                            </div>
                        ) : null}
                    </div>
                ) : null}

                <div
                    className={pillCls}
                    style={{
                        position: 'absolute',
                        top: 14,
                        right: 16,
                        zIndex: 25,
                        borderRadius: 12,
                        padding: '4px 6px',
                        display: 'flex',
                        alignItems: 'center',
                        gap: 2,
                        pointerEvents: 'auto',
                    }}
                >
                    <button type="button" className="wf-icon-btn" onClick={() => setShowHud((v) => !v)} title={showHud ? t('viewer.hideHud', '隐藏 HUD') : t('viewer.showHud', '显示 HUD')}>
                        {showHud ? <EyeIcon size={15} /> : <EyeOffIcon size={15} />}
                    </button>
                    <button type="button" className="wf-icon-btn" onClick={() => setShowPerf((v) => !v)} title={t('viewer.togglePerf', '性能统计')} style={{ color: showPerf ? '#2563EB' : undefined }}>
                        <ActivityIcon size={15} />
                    </button>
                    <button type="button" className="wf-icon-btn" onClick={() => shoot(1)} title={t('viewer.screenshot', '截图')}>
                        <CameraIcon size={15} />
                    </button>
                    <button type="button" className="wf-icon-btn" onClick={() => setViewerFullscreen(!viewerFullscreen)} title={viewerFullscreen ? t('viewer.exitFullscreen', '退出全屏') : t('viewer.fullscreen', '沉浸全屏')}>
                        {viewerFullscreen ? <MinimizeIcon size={15} /> : <MaximizeIcon size={15} />}
                    </button>
                    <button type="button" className="wf-icon-btn" onClick={() => setBackdropId((id) => (id === 'studio-light' ? 'studio-dark' : 'studio-light'))} title={t('viewer.toggleStudioTheme', '切换浅/深摄影棚')}>
                        {activeBackdrop.studioLight ? <MoonIcon size={15} /> : <SunIcon size={15} />}
                    </button>
                </div>

                {showHud && activeTab ? (
                    <ViewerPanels
                        activeTab={activeTab}
                        darkGlass={darkGlass}
                        model={model}
                        variables={variables}
                        partVisibility={partVisibility}
                        onSetVariable={setVariableValue}
                        onPreviewVariable={previewVariable}
                        onResetVariables={resetVariables}
                        onSaveStateIni={() => void saveStateIni()}
                        savingStateIni={savingStateIni}
                        presets={presets}
                        onSavePreset={(name) => {
                            if (!model) return;
                            persistPresets(model.id, [...presets, { id: String(Date.now()), name, vars: { ...variables } }]);
                        }}
                        onApplyPreset={(pr) => {
                            const next = { ...variables, ...pr.vars };
                            setVariables(next);
                            evaluateAll(next, model);
                        }}
                        onDeletePreset={(id) => {
                            if (model) persistPresets(model.id, presets.filter((p) => p.id !== id));
                        }}
                        onTogglePart={(partName, visible) => {
                            setPartVisibility((prev) => ({ ...prev, [partName]: visible }));
                            sceneHandle.current?.setPartVisible(partName, visible);
                        }}
                        onShowAllParts={(visible) => {
                            if (!model) return;
                            const next: Record<string, boolean> = {};
                            for (const p of Object.keys(model.parts)) {
                                next[p] = visible;
                                sceneHandle.current?.setPartVisible(p, visible);
                            }
                            setPartVisibility(next);
                        }}
                        onOpenPicker={() => setPickerOpen(true)}
                        onPickFolder={() => void pickFolder()}
                        clips={clips}
                        featuredGroups={featuredClips}
                        autoPlayDefaultClip={autoPlayDefaultClip}
                        onToggleAutoPlayDefaultClip={(val) => {
                            setAutoPlayDefaultClip(val);
                            try {
                                window.localStorage.setItem('viewer.autoPlayDefaultClip', val ? '1' : '0');
                            } catch {
                                // ignore storage errors
                            }
                        }}
                        matchedCharacter={matchedCharacter}
                        selectedClip={selectedClip}
                        loadingClipFile={loadingClipFile}
                        clipStatus={clipStatus}
                        onSelectAndPlayClip={(f) => void playClipFile(f)}
                        onStopClip={() => {
                            sceneHandle.current?.stopClip();
                            sceneHandle.current?.setClipFaceAnim(null);
                        }}
                        faceEmotionNames={faceEmotionNames}
                        selectedExpression={selectedExpression}
                        onSelectExpression={setSelectedExpression}
                        autoBlink={autoBlink}
                        onToggleAutoBlink={setAutoBlink}
                        followClipFace={followClipFace}
                        onToggleFollowClipFace={setFollowClipFace}
                        morphNames={morphNames}
                        morphValues={morphValues}
                        onChangeMorph={(name, val) => {
                            setMorphValues((prev) => ({ ...prev, [name]: val }));
                            sceneHandle.current?.setMorphInfluence(name, val);
                        }}
                        onResetMorphs={() => {
                            setMorphValues({});
                            sceneHandle.current?.resetMorphs();
                        }}
                        backdropId={backdropId}
                        customBg={customBg}
                        showFloorRings={showFloorRings}
                        showGroundShadow={showGroundShadow}
                        showGrid={showGrid}
                        onSelectBackdrop={setBackdropId}
                        onCustomBgChange={(c) => {
                            setCustomBg(c);
                            setBackdropId('custom');
                        }}
                        onToggleFloorRings={setShowFloorRings}
                        onToggleGroundShadow={setShowGroundShadow}
                        onToggleGrid={setShowGrid}
                        shading={shading}
                        onChangeShading={patchShading}
                        onResetShading={() => setShading({ ...DEFAULT_SHADING_CONFIG })}
                        onChangeMaxTexSize={(maxSize) => {
                            patchShading({ maxTextureSize: maxSize });
                            if (model) void loadPackage({ path: model.packageDir }, maxSize);
                        }}
                        fov={fov}
                        onChangeFov={setFov}
                        turntable={turntable}
                        turntableSpeed={turntableSpeed}
                        onToggleTurntable={setTurntable}
                        onChangeTurntableSpeed={setTurntableSpeed}
                        cameraLocked={cameraLocked}
                        onToggleCameraLock={setCameraLocked}
                        onCameraPreset={(preset) => sceneHandle.current?.setCameraPreset(preset)}
                        onFitView={() => sceneHandle.current?.fitView()}
                        onScreenshotHiRes={() => shoot(2)}
                        onClose={() => setActiveTab(null)}
                    />
                ) : null}

                {showHud ? (
                    <div className={pillCls} style={{ position: 'absolute', bottom: 16, left: 14, zIndex: 20, borderRadius: 11, padding: '4px 5px', display: 'flex', alignItems: 'center', gap: 2, pointerEvents: 'auto' }}>
                        <button type="button" className="wf-icon-btn" onClick={() => setPickerOpen(true)} title={t('viewer.switchPkg', '切换模组')}>
                            <SlidersIcon size={15} />
                        </button>
                        <button type="button" className="wf-icon-btn" onClick={() => sceneHandle.current?.fitView()} title={t('viewer.dock.resetView', '重置视角')}>
                            <RotateCcwIcon size={15} />
                        </button>
                        <button type="button" className="wf-icon-btn" onClick={() => patchShading({ wireframe: !shading.wireframe })} title={t('viewer.shading.wireframe', '网格线框')} style={{ color: shading.wireframe ? '#2563EB' : undefined }}>
                            <WireframeIcon size={15} />
                        </button>
                        <button type="button" className="wf-icon-btn" onClick={() => shoot(1)} title={t('viewer.screenshot', '截图')}>
                            <CameraIcon size={15} />
                        </button>
                    </div>
                ) : null}

                {showHud ? (
                    <div
                        style={{
                            position: 'absolute',
                            bottom: 14,
                            left: '50%',
                            transform: 'translateX(-50%)',
                            zIndex: 22,
                            display: 'flex',
                            flexDirection: 'column',
                            alignItems: 'center',
                            gap: 8,
                            maxWidth: 'calc(100% - 260px)',
                            pointerEvents: 'auto',
                        }}
                    >
                        {clips.length > 0 ? (
                            <div className={pillCls} style={{ borderRadius: 12, padding: '5px 12px', display: 'flex', alignItems: 'center', gap: 8, width: 'min(520px, 90vw)' }}>
                                <button type="button" className="wf-icon-btn" onClick={() => stepClip(-1)} title="Previous">
                                    <SkipPrevIcon size={13} />
                                </button>
                                <button
                                    type="button"
                                    className="wf-icon-btn"
                                    onClick={() => {
                                        if (!playback.active) void playClipFile(selectedClip || clips[0].file);
                                        else sceneHandle.current?.togglePause();
                                    }}
                                    title={playback.playing ? 'Pause' : 'Play'}
                                >
                                    {playback.playing ? <PauseIcon size={13} /> : <PlayIcon size={13} />}
                                </button>
                                <button type="button" className="wf-icon-btn" onClick={() => stepClip(1)} title="Next">
                                    <SkipNextIcon size={13} />
                                </button>
                                <button type="button" className="wf-icon-btn" onClick={cycleSpeed} style={{ width: 34, fontSize: 11, fontWeight: 700, fontFamily: 'Consolas, monospace' }} title="Speed">
                                    {playback.timeScale}x
                                </button>
                                <input
                                    type="range"
                                    className="wf-range"
                                    style={{ flex: 1 }}
                                    min={0}
                                    max={Math.max(0.01, playback.duration || clips.find((c) => c.file === selectedClip)?.duration || 1)}
                                    step={0.01}
                                    value={playback.currentTime}
                                    onChange={(e) => sceneHandle.current?.seekClip(Number(e.target.value))}
                                />
                                <span style={{ fontSize: 11, fontFamily: 'Consolas, monospace', opacity: 0.78, whiteSpace: 'nowrap' }}>
                                    {formatTime(playback.currentTime)} /{' '}
                                    {formatTime(playback.duration || clips.find((c) => c.file === selectedClip)?.duration || 0)}
                                </span>
                                <button type="button" className="wf-icon-btn" onClick={() => sceneHandle.current?.setLoop(!playback.loop)} style={{ color: playback.loop ? '#2563EB' : undefined }} title="Loop">
                                    <RepeatIcon size={13} />
                                </button>
                            </div>
                        ) : null}

                        <div className={pillCls} style={{ borderRadius: 14, padding: '5px 8px', display: 'flex', alignItems: 'center', gap: 2 }}>
                            {DOCK_TABS.map(({ id, labelKey, fb, Icon }) => {
                                const active = activeTab === id;
                                return (
                                    <button
                                        key={id}
                                        type="button"
                                        className="wf-dock-btn"
                                        onClick={() => setActiveTab((cur) => (cur === id ? null : id))}
                                        style={{
                                            backgroundColor: active ? 'rgba(37, 99, 235, 0.14)' : undefined,
                                            color: active ? '#2563EB' : undefined,
                                            fontWeight: active ? 600 : 500,
                                        }}
                                    >
                                        <Icon size={16} />
                                        <span>{t(labelKey, fb)}</span>
                                    </button>
                                );
                            })}

                            <div style={{ width: 1, height: 28, backgroundColor: 'rgba(128,140,160,0.24)', margin: '0 4px' }} />

                            <button
                                type="button"
                                className="wf-dock-btn"
                                onClick={() => setCameraLocked((v) => !v)}
                                style={{
                                    backgroundColor: cameraLocked ? 'rgba(37, 99, 235, 0.14)' : undefined,
                                    color: cameraLocked ? '#2563EB' : undefined,
                                }}
                            >
                                {cameraLocked ? <LockIcon size={16} /> : <UnlockIcon size={16} />}
                                <span>{t('viewer.dock.lockCamera', '锁定镜头')}</span>
                            </button>
                            <button
                                type="button"
                                className="wf-dock-btn"
                                onClick={() => {
                                    setCameraLocked(false);
                                    sceneHandle.current?.fitView();
                                }}
                            >
                                <RotateCcwIcon size={16} />
                                <span>{t('viewer.dock.resetView', '重置视角')}</span>
                            </button>
                        </div>
                    </div>
                ) : null}

                {showHud ? (
                    <div style={{ position: 'absolute', bottom: 16, right: 16, zIndex: 20, display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 8, pointerEvents: 'auto' }}>
                        <div className={pillCls} style={{ borderRadius: 11, padding: 4, display: 'flex', gap: 4 }}>
                            <button type="button" className="wf-icon-btn" onClick={() => patchShading({ lockLight: !shading.lockLight })} title={t('viewer.shading.lockLight', '固定光源')} style={{ color: shading.lockLight ? '#2563EB' : undefined }}>
                                <BulbIcon size={15} />
                            </button>
                            <button type="button" className="wf-icon-btn" onClick={() => setTurntable((v) => !v)} title={t('viewer.camera.turntable', '自动旋转展示')} style={{ color: turntable ? '#2563EB' : undefined }}>
                                <RotateCcwIcon size={15} />
                            </button>
                        </div>

                        <div style={{ display: 'flex', gap: 8 }}>
                            <div className={pillCls} style={{ borderRadius: 12, padding: '8px 6px', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6 }}>
                                <BulbIcon size={13} />
                                <input type="range" className="wf-vslider" min={-180} max={180} step={1} value={shading.lightYaw} onChange={(e) => patchShading({ lightYaw: Number(e.target.value) })} aria-label="Light Yaw" />
                                <span style={{ fontSize: 10, fontFamily: 'Consolas, monospace', opacity: 0.75 }}>{Math.round(shading.lightYaw)}°</span>
                            </div>

                            <div className={pillCls} style={{ borderRadius: 12, padding: '8px 6px', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6 }}>
                                <span style={{ fontSize: 9.5, fontWeight: 700, opacity: 0.72 }}>FOV</span>
                                <input type="range" className="wf-vslider" min={15} max={75} step={1} value={fov} onChange={(e) => setFov(Number(e.target.value))} aria-label="FOV" />
                                <span style={{ fontSize: 10, fontFamily: 'Consolas, monospace', opacity: 0.75 }}>{Math.round(fov)}°</span>
                            </div>
                        </div>
                    </div>
                ) : null}

                <PackagePickerModal
                    open={pickerOpen}
                    darkGlass={darkGlass}
                    packages={packages}
                    loadingPackages={loadingPackages}
                    pathInput={pathInput}
                    onPathInputChange={setPathInput}
                    onLoadPath={(p) => void loadPackage({ path: p.trim() })}
                    onLoadPackageItem={(item) =>
                        void loadPackage(
                            item.folderName
                                ? { folder: item.folderName, inMods: item.inMods ?? true }
                                : { path: item.path },
                        )
                    }
                    onPickFolder={() => void pickFolder()}
                    onRefreshPackages={refreshPackages}
                    onClose={() => setPickerOpen(false)}
                />
            </FluentProvider>
        </div>
    );
}
