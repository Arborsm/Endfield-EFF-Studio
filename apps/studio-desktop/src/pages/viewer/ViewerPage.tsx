/** Fullscreen EFF stage with motion, inspector and package controls. */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useLanguageToggle } from '../../i18n/useLanguageToggle';
import { useNavigate } from '@tanstack/react-router';
import { useTranslation } from 'react-i18next';
import { FluentProvider, Spinner, Text } from '@fluentui/react-components';
import { getCurrentWebviewWindow } from '@tauri-apps/api/webviewWindow';
import * as THREE from 'three';
import { call, onNotification } from '../../rpc/client';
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
import { MotionDecor } from '../../viewer/motionDecor';
import { ClipCache, embeddedFaces, bakeStats } from '../../viewer/clipCache';
import type { MotionCatalog, MotionPart } from '../../viewer/motionProgram';
import type { Emitter } from '../../viewer/potential';
import { type ClipInfo, type PlaybackState } from '../../viewer/animation';
import { studioFileUrl } from '../../files/studioFileUrl';
import type { EffMesh } from '../../viewer/effmesh';
import { evaluateVisibility } from '../../viewer/expression';
import { EffScene, disposeSceneParts, type CameraPreset, type EffSceneHandle, type PerfStats, type ScenePart } from '../../viewer/EffScene';
import {
    ActivityIcon, FolderIcon, WireframeIcon, ChevronRightIcon,
    BulbIcon,
    CameraIcon,
    CloseIcon,
    EyeIcon,
    EyeOffIcon,
    FilmIcon,
    VoiceIcon,
    HomeIcon,
    ImageIcon,
    LockIcon,
    MaximizeIcon,
    MinimizeIcon,
    MoonIcon,
    PaletteIcon,
    PauseIcon,
    PlayIcon,
    RefreshIcon,
    RepeatIcon,
    RotateCcwIcon,
    SkipNextIcon,
    SkipPrevIcon,
    GridIcon,
    GlobeIcon,
    SlidersIcon,
    SmileIcon,
    SunIcon,
    UnlockIcon,
    VideoIcon,
    ViewerIcon,

} from '../../components/Icons';
import { PackageSelectorContent } from './PackagePickerModal';
import './viewer.css';
import { BackdropChoices } from './BackdropChoices';
import { ViewerPanels } from './ViewerPanels';
import {
    BACKDROP_PRESETS,
    type FeaturedClipGroup,
    type PackageModel,
    type TogglePreset,
    type ViewerPackageItem,
    type ViewerTab,
} from './types';

function useViewerPreference<T extends string | boolean | number | null>(key: string, fallback: T) {
    const storageKey = 'viewer.preferences.' + key;
    const [value, setValue] = useState<T>(() => {
        try {
            const raw = localStorage.getItem(storageKey);
            if (raw === null) return fallback;
            const saved = JSON.parse(raw);
            return (fallback === null ? saved === null || typeof saved === 'boolean' : typeof saved === typeof fallback)
                ? saved as T : fallback;
        } catch { return fallback; }
    });
    useEffect(() => {
        try { localStorage.setItem(storageKey, JSON.stringify(value)); } catch { /* Storage may be unavailable. */ }
    }, [storageKey, value]);
    return [value, setValue] as const;
}

function formatTime(sec: number): string {
    if (!Number.isFinite(sec) || sec < 0) return '0:00.0';
    const mins = Math.floor(sec / 60);
    const rem = sec % 60;
    const whole = Math.floor(rem);
    const tenths = Math.floor((rem - whole) * 10);
    return `${mins}:${String(whole).padStart(2, '0')}.${tenths}`;
}

function PerformancePanel({ pillCls, firstRenderMs, report }: {
    pillCls: string;
    firstRenderMs: number | null;
    report: { current: ((value: PerfStats) => void) | null };
}) {
    const [perfStats, setPerfStats] = useState<PerfStats | null>(null);
    useEffect(() => {
        report.current = setPerfStats;
        return () => { report.current = null; };
    }, [report]);
    if (!perfStats) return null;
    return (
        <div
            className={pillCls + ' wf-perf'}
            style={{
                borderRadius: 8,
                padding: '9px 12px',
                fontFamily: 'Consolas, "Cascadia Mono", monospace',
                fontSize: 11,
                lineHeight: 1.5,
                minWidth: 208,
            }}
        >
            <div style={{ display: 'grid', gridTemplateColumns: '64px 1fr', gap: '0 8px' }}>
                <span style={{ opacity: 0.6 }}>frame</span>
                <span>
                    {perfStats.frameAvgMs.toFixed(1)} avg · {perfStats.frameP95Ms.toFixed(1)} p95 ms
                </span>
                <span style={{ opacity: 0.6 }}>fps</span>
                <span>{perfStats.fps}</span>
                <span style={{ opacity: 0.6 }}>cpu</span>
                <span>{perfStats.cpuMs.toFixed(1)} ms</span>
                <span style={{ opacity: 0.6 }}>gpu</span>
                <span>{perfStats.gpuMs === null ? 'N/A' : perfStats.gpuMs.toFixed(1) + ' ms'}</span>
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
    );
}

export function ViewerPage() {
    const { t, i18n } = useTranslation();
    const navigate = useNavigate();
    const { isEn, toggleLanguage } = useLanguageToggle();
    const [settingsOpen, setSettingsOpen] = useState(false);
    useEffect(() => {
        if (!settingsOpen) return;
        const dismiss = (event: PointerEvent) => {
            if (event.target instanceof Element && !event.target.closest('.wf-settings,[data-settings-button]')) setSettingsOpen(false);
        };
        document.addEventListener('pointerdown', dismiss);
        return () => document.removeEventListener('pointerdown', dismiss);
    }, [settingsOpen]);
    const [showProps, setShowProps] = useViewerPreference<boolean>('showProps', true);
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
    const [loadProgress, setLoadProgress] = useState<{
        phase: '' | 'vfs' | 'unpack' | 'describe' | 'meshes' | 'materials';
        detail?: string;
        done: number;
        total: number;
    }>({ phase: '', done: 0, total: 0 });
    const [loadingTargetName, setLoadingTargetName] = useState('');
    const [loadElapsedSec, setLoadElapsedSec] = useState(0);
    const [firstRenderMs, setFirstRenderMs] = useState<number | null>(null);

    useEffect(() => {
        if (!loading) {
            setLoadElapsedSec(0);
            return;
        }
        const t0 = performance.now();
        setLoadElapsedSec(0);
        const timer = window.setInterval(() => {
            setLoadElapsedSec((performance.now() - t0) / 1000);
        }, 100);
        const off = onNotification('viewer.progress', (payload) => {
            if (!payload || typeof payload !== 'object') return;
            const p = payload as { stage?: string; detail?: string };
            if (p.stage === 'vfs' || p.stage === 'unpack' || p.stage === 'describe') {
                setLoadProgress({ phase: p.stage, detail: p.detail ?? '', done: 0, total: 0 });
            }
        });
        return () => {
            window.clearInterval(timer);
            off();
        };
    }, [loading]);

    const [packages, setPackages] = useState<ViewerPackageItem[]>([]);
    const [loadingPackages, setLoadingPackages] = useState(false);
    const [backdropOpen,setBackdropOpen]=useState(false);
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
    const previousPlayback = useRef(playback);
    const handlePlayback = useCallback((next: PlaybackState) => {
        const prev = previousPlayback.current;
        if (prev.active === next.active && prev.playing === next.playing && prev.paused === next.paused &&
            prev.duration === next.duration && prev.timeScale === next.timeScale && prev.loop === next.loop) return;
        previousPlayback.current = next;
        setPlayback(next);
    }, []);
    // Per-frame timeline DOM channel: the slider, time label and active clip
    // progress bar are written directly from the render loop so the timeline
    // feels continuous, while React state stays throttled for button states.
    const progressSliderRef = useRef<HTMLInputElement>(null);
    const progressTimeRef = useRef<HTMLSpanElement>(null);
    const progressBarRef = useRef<HTMLElement | null>(null);
    const handleProgressFrame = useCallback((time: number, duration: number) => {
        const slider = progressSliderRef.current;
        if (slider && document.activeElement !== slider) {
            slider.value = String(Math.min(time, duration || time));
        }
        if (progressTimeRef.current) {
            const label = formatTime(time) + ' / ' + formatTime(duration);
            if (progressTimeRef.current.textContent !== label) progressTimeRef.current.textContent = label;
        }
        let bar = progressBarRef.current;
        if (!bar || !bar.isConnected || bar.getAttribute('aria-pressed') !== 'true') {
            bar = document.querySelector('.wf-motion-list .wf-option[aria-pressed="true"]') as HTMLElement | null;
            progressBarRef.current = bar;
        }
        if (bar) {
            const pct = duration > 0 ? Math.min(100, (100 * time) / duration) : 0;
            bar.style.setProperty('--wf-progress', pct + '%');
        }
    }, []);

    const [faceEmotionNames, setFaceEmotionNames] = useState<string[]>([]);
    const [animOffline, setAnimOffline] = useState<boolean | null>(null);
    const [loadingClips, setLoadingClips] = useState(false);
    const [savingCover, setSavingCover] = useState(false);
    const [coverToast, setCoverToast] = useState('');
    const [compareSource, setCompareSource] = useState<{ path: string; ecosystem?: 'official' | 'eff' | 'bem' | 'efmi' } | null>(null);
    const [selectedExpression, setSelectedExpression] = useState<string | null>(null);
    const [autoBlink, setAutoBlink] = useViewerPreference<boolean>('autoBlink', true);
    const [followClipFace, setFollowClipFace] = useViewerPreference<boolean>('followClipFace', true);
    const [morphValues, setMorphValues] = useState<Record<string, number>>({});
    const [rightTab, setRightTab] = useState<ViewerTab | null>(null);
    const [motionOpen, setMotionOpen] = useViewerPreference<boolean>('motionOpen', true);
    const [frontPanel, setFrontPanel] = useState<'left' | 'right'>('left');
    const viewport = useRef<HTMLDivElement>(null);
    const [compact, setCompact] = useState(false);
    useEffect(() => {
        const el = viewport.current;
        if (!el) return;
        const observer = new ResizeObserver(() => setCompact(el.clientWidth < 900));
        observer.observe(el);
        return () => observer.disconnect();
    }, []);
    const leftVisible = motionOpen && (!compact || !rightTab || frontPanel === 'left');
    const rightVisible = rightTab && (!compact || !motionOpen || frontPanel === 'right');
    const panels: ViewerTab[] = [...(leftVisible ? ['animation' as const] : []), ...(rightVisible && rightTab ? [rightTab] : [])];
    const togglePanel = (tab: ViewerTab) => {
        if(tab==='voice'){setVoiceOpen(v=>!v);setBackdropOpen(false);setPickerOpen(false);return;}
        setVoiceOpen(false);
        if(tab==='backdrop'){setBackdropOpen(v=>!v);setPickerOpen(false);return;}
        setBackdropOpen(false);
        if (compact) setPickerOpen(false);
        if (tab === 'animation') {
            setFrontPanel('left');
            setMotionOpen(!leftVisible);
        } else {
            setFrontPanel('right');
            setRightTab(rightVisible && rightTab === tab ? null : tab);
        }
    };
    const [showHud, setShowHud] = useState(true);
    const [showPerf, setShowPerf] = useViewerPreference<boolean>('showPerf', true);
    const statsReport = useRef<((value: PerfStats) => void) | null>(null);
    const latestStatsRef = useRef<PerfStats | null>(null);
    const handleStats = useCallback((value: PerfStats) => {
        latestStatsRef.current = value;
        statsReport.current?.(value);
    }, []);

    const [backdropId, setBackdropId] = useViewerPreference<string>('backdropId', 'studio-light');
    const [customBg, setCustomBg] = useViewerPreference<string>('customBg', '#242938');
    const [ringOverride, setShowFloorRings] = useViewerPreference<boolean | null>('ringOverride', null);
    const showFloorRings = ringOverride ?? backdropId.startsWith('studio-');
    const [shadows,setShadows]=useViewerPreference<boolean>('shadows', true);
    const [showSkeleton,setShowSkeleton]=useViewerPreference<boolean>('showSkeleton', false);
    const [showCenter,setShowCenter]=useViewerPreference<boolean>('showCenter', false);
    const [showGroundShadow, setShowGroundShadow] = useViewerPreference<boolean>('showGroundShadow', true);
    const [gridOverride, setShowGrid] = useViewerPreference<boolean | null>('gridOverride', null);
    const showGrid = gridOverride ?? backdropId === 'grid';
    const selectBackdrop = (id:string) => { setBackdropId(id); setShowFloorRings(null); setShowGrid(null); };

    const overrides = useRef<Partial<EffShadingConfig> | null>(null);
    if (!overrides.current) {
        let saved: Partial<EffShadingConfig> = {};
        try {
            const entries = Object.entries(JSON.parse(localStorage.getItem('viewer.shadingOverrides') ?? '{}'));
            saved = Object.fromEntries(entries.filter(([key, value]) =>
                Object.prototype.hasOwnProperty.call(DEFAULT_SHADING_CONFIG, key) && typeof value === typeof DEFAULT_SHADING_CONFIG[key as keyof EffShadingConfig]));
        } catch { /* Use the authored defaults. */ }
        overrides.current = saved;
    }
    const [shading, setShading] = useState<EffShadingConfig>(() => ({ ...DEFAULT_SHADING_CONFIG, ...overrides.current }));
    const shadingRef = useRef(shading);
    shadingRef.current = shading;
    const [fov, setFov] = useViewerPreference<number>('fov', 20);
    const [turntable, setTurntable] = useViewerPreference<boolean>('turntable', false);
    const [turntableSpeed, setTurntableSpeed] = useViewerPreference<number>('turntableSpeed', 0.6);
    const [cameraFrozen, setCameraFrozen] = useViewerPreference<boolean>('cameraFrozen', false);
    const changeTurntable = (enabled:boolean) => {
        if (enabled) setCameraFrozen(false);
        setTurntable(enabled);
    };
    const freezeView = (enabled:boolean) => {
        if (enabled) setTurntable(false);
        setCameraFrozen(enabled);
    };
    useEffect(() => sceneHandle.current?.setCameraFrozen(cameraFrozen), [cameraFrozen]);
    const [cameraLocked, setCameraLocked] = useViewerPreference<boolean>('cameraLocked', true);
    const [useCameraTracks,setUseCameraTracks]=useViewerPreference<boolean>('useCameraTracks', true);
    const [orthographic,setOrthographic]=useViewerPreference<boolean>('orthographic', false);
    const [potential,setPotential]=useState(false);
    const [hasPotential,setHasPotential]=useState(false);
    const [muted,setMuted]=useViewerPreference<boolean>('muted', false);
    const [voiceLanguage,setVoiceLanguage]=useViewerPreference<string>('voiceLanguage', 'CN');
    const [volume,setVolume]=useViewerPreference<number>('volume', 0.8);
    const [voiceOpen,setVoiceOpen]=useState(false);
    useEffect(()=>sceneHandle.current?.setAudio(muted,voiceLanguage,volume),[muted,voiceLanguage,volume]);
    const [effects,setEffects]=useViewerPreference<boolean>('effects', true);
    const [particles,setParticles]=useViewerPreference<boolean>('particles', true);
    const [resolution,setResolution]=useViewerPreference<number>('resolution', 1);
    const [showAxes,setShowAxes]=useViewerPreference<boolean>('showAxes', true);
    const [showFaders,setShowFaders]=useViewerPreference<boolean>('showFaders', true);
    const [showPlayback,setShowPlayback]=useViewerPreference<boolean>('showPlayback', true);
    const catalog=useRef<MotionCatalog|null>(null);
    const decoration=useRef<MotionDecor|null>(null);
    const cache=useRef<ClipCache|null>(null);
    const lastPage=useRef('overview');
    useEffect(()=>()=>{cache.current?.dispose();decoration.current?.dispose();},[]);
    useEffect(()=>sceneHandle.current?.setOrthographic(orthographic),[orthographic]);
    useEffect(()=>sceneHandle.current?.setUseCameraTracks(useCameraTracks),[useCameraTracks]);
    useEffect(()=>sceneHandle.current?.setResolution(resolution),[resolution]);
    useEffect(()=>{
        const key=(e:KeyboardEvent)=>{
            if(e.target instanceof HTMLElement && (e.target.matches('input,textarea,select') || e.target.isContentEditable))return;
            if(e.code==='KeyC' && !e.ctrlKey && !e.metaKey && !e.altKey)setCameraLocked(v=>!v);
        };
        window.addEventListener('keydown',key);return ()=>window.removeEventListener('keydown',key);
    },[]);

    const packageRequest = useRef(0);
    const clipRequest = useRef(0);
    useEffect(() => () => {
        ++packageRequest.current;
        ++clipRequest.current;
    }, []);
    const sceneHandle = useRef<EffSceneHandle | null>(null);

    useEffect(() => {
        function escape(event: KeyboardEvent) {
            if (event.key !== 'Escape' || event.defaultPrevented) return;
            if (settingsOpen) setSettingsOpen(false);
            else if(voiceOpen)setVoiceOpen(false);
            else if(backdropOpen)setBackdropOpen(false);
            else if (pickerOpen) setPickerOpen(false);
            else if (!showHud) setShowHud(true);
            else if (viewerFullscreen) setViewerFullscreen(false);
        }
        window.addEventListener('keydown', escape);
        return () => window.removeEventListener('keydown', escape);
    }, [pickerOpen, voiceOpen, backdropOpen, settingsOpen, showHud, viewerFullscreen, setViewerFullscreen]);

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
        call<{ packages: ViewerPackageItem[] }>('viewer.listPackages', {language: i18n.language})
            .then((res) => setPackages(res.packages ?? []))
            .catch(() => setPackages([]))
            .finally(() => setLoadingPackages(false));
    }, [i18n]);

    useEffect(() => {
        refreshPackages();
    }, [refreshPackages]);

    useEffect(() => {
        sceneHandle.current?.setShadingConfig(shading);
    }, [shading]);

    useEffect(() => {
        sceneHandle.current?.setStageOptions({
            studioLight: activeBackdrop.studioLight,
            studioBackground: backdropId.startsWith('studio-'),
            showFloorRings,
            showGroundShadow,shadows,skeleton:showSkeleton,orbitCenter:showCenter,
            showGrid,
            backgroundCss: activeBackdrop.css,
        });
    }, [activeBackdrop, backdropId, showFloorRings, showGroundShadow, showGrid, shadows,showSkeleton,showCenter]);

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
                visibility[partName] = part.defaultVisible !== false && evaluateVisibility(part.visible, vars);
            } catch {
                visibility[partName] = part.defaultVisible !== false;
            }
        }
        setPartVisibility(visibility);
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
        async (
            describeParams: {
                path?: string;
                folder?: string;
                inMods?: boolean;
                prefab?: string;
                npcAssembly?: string;
                ecosystem?: string;
            },
            texSizeOverride?: number,
            displayLabel?: string,
        ) => {
            const request = ++packageRequest.current;
            ++clipRequest.current;
            decoration.current?.dispose();decoration.current=null;cache.current?.dispose();cache.current=null;catalog.current=null;lastPage.current='overview';
            setHasPotential(false);setPotential(false);
            sceneHandle.current?.stopClip();
            sceneHandle.current?.setCompanionClip(null);
            setModel(null);
            setLoadingClipFile('');
            const fallbackLabel = displayLabel
                || describeParams.npcAssembly
                || describeParams.folder
                || (describeParams.prefab ? describeParams.prefab.split('/').pop()?.replace(/_postmodel\.prefab$/i, '').replace(/\.prefab$/i, '') : '')
                || (describeParams.path ? describeParams.path.replace(/[\\/]+$/, '').split(/[\\/]/).pop() : '')
                || '';
            setLoadingTargetName(fallbackLabel);
            setLoadProgress({ phase: describeParams.prefab || describeParams.npcAssembly ? 'unpack' : 'describe', detail: fallbackLabel, done: 0, total: 0 });
            setLoading(true);
            setError('');
            setParts([]);
            setClips([]);
            setFeaturedClips([]);
            setMatchedCharacter('');
            setAnimOffline(null);
            setLoadingClips(false);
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
            const currentShading = shadingRef.current;
            const texLimit = texSizeOverride ?? currentShading.maxTextureSize;
            try {
                const result = await call<PackageModel>('viewer.describe', describeParams);
                if (request !== packageRequest.current) return;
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
                    ...currentShading,
                    maxTextureSize: texLimit,
                    lightYaw: charLight.yaw + (overrides.current?.lightYaw ?? 0),
                    lightPitch: charLight.pitch + (overrides.current?.lightPitch ?? 0),
                    ambient: charLight.ambient + (overrides.current?.ambient ?? 0),
                    strength: charLight.strength + (overrides.current?.strength ?? 0),
                };
                setShading(nextShading);

                const packageModels = [result, ...(result.companions ?? [])];
                const sources = result.baseParts ? [...packageModels, result.baseParts] : packageModels;
                const texCounts = new Map<number, { done: number; started: number }>();
                const factories = sources.map(
                    (pkg, packageIndex) =>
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
                            (done, started) => {
                                if (request !== packageRequest.current) return;
                                texCounts.set(packageIndex, { done, started });
                                let d = 0;
                                let s = 0;
                                for (const c of texCounts.values()) {
                                    d += c.done;
                                    s += c.started;
                                }
                                setLoadProgress({ phase: 'materials', done: d, total: s });
                            },
                            sceneHandle.current?.renderer,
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
                const meshJobs = sources.flatMap((pkg, sourceIndex) =>
                    Object.entries(pkg.parts).map(([name, part]) => ({
                        pkg, sourceIndex, packageIndex: pkg === result.baseParts ? 0 : sourceIndex,
                        partName: pkg === result.baseParts ? `base_${name}` : name, part,
                    })),
                );
                await Promise.all(
                    meshJobs.map(async ({ pkg, sourceIndex, packageIndex, partName, part }) => {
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
                            const inherited = pkg === result ? result.inheritedMaterials?.[partName] : undefined;
                            if (inherited && result.baseParts) {
                                decoded.set(loadedName, { mesh, part: {...part, material: inherited}, pkg: result.baseParts,
                                    packageIndex, factory: factories[sources.indexOf(result.baseParts)] });
                            } else {
                                decoded.set(loadedName, { mesh, part, pkg, packageIndex, factory: factories[sourceIndex] });
                            }
                        } catch (err) {
                            if (request === packageRequest.current) setError((prev) => prev || `mesh decode failed for ${partName}: ${String(err).slice(0, 100)}`);
                        }
                        done++;
                        if (request === packageRequest.current) setLoadProgress({ phase: 'meshes', done, total: meshJobs.length });
                    }),
                );

                if (request !== packageRequest.current) return;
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
                const perMeshSkeletons = new Map<string, NonNullable<ReturnType<typeof rebuildSkeleton>>>();
                const conflictingPackages = new Set<number>();
                packageModels.forEach((_pkg, packageIndex) => {
                    const palettes = [...decoded.values()]
                        .filter((d) => d.packageIndex === packageIndex && d.mesh.bonePaths.length && d.mesh.bindposes.length)
                        .map((d) => ({ bonePaths: d.mesh.bonePaths, bindposes: d.mesh.bindposes }));
                    // NPC part meshes can use different authored mesh spaces even
                    // when they reference the same bone path (notably Bip001_Head).
                    // Sharing one rest bone across those incompatible inverse
                    // bindings rotates facial/ear geometry into the face. Detect
                    // the conflict and give such packages per-mesh skeletons.
                    const firstBind = new Map<string, ArrayLike<number>>();
                    for (const palette of palettes) {
                        for (let i = 0; i < palette.bonePaths.length; i++) {
                            const path = palette.bonePaths[i];
                            const bind = palette.bindposes[i];
                            const previous = firstBind.get(path);
                            if (!previous) {
                                if (bind?.length === 16) firstBind.set(path, bind);
                                continue;
                            }
                            if (bind?.length === 16) {
                                let delta = 0;
                                for (let j = 0; j < 16; j++) delta = Math.max(delta, Math.abs(Number(bind[j]) - Number(previous[j])));
                                if (delta > 0.0001) conflictingPackages.add(packageIndex);
                            }
                        }
                    }
                    const rebuilt = palettes.length
                        ? rebuildSkeleton(palettes, skeletonRestGroups[packageIndex] ?? [], packageIndex > 0 ? 'mirror-x' : 'legacy-z-up')
                        : null;
                    if (rebuilt) packageSkeletons.set(packageIndex, rebuilt);
                });

                const loaded: ScenePart[] = [];
                if (request === packageRequest.current) setLoadProgress((prev) => (prev.phase === 'materials' ? prev : { phase: 'materials', done: 0, total: 0 }));
                await Promise.all(
                    [...decoded.entries()].map(async ([partName, { mesh, part, pkg, packageIndex, factory }]) => {
                        const slots = Math.max(1, mesh.submeshes.length);
                        let partMaterials: THREE.Material[];
                        let extraPassMaterials: THREE.Material[] | undefined;
                        if (part.materials && part.materials.length > 1) {
                            const resolvedCount = Math.max(slots, part.materials.length);
                            const resolved: THREE.Material[] = [];
                            for (let sIdx = 0; sIdx < resolvedCount; sIdx++) {
                                const mk = part.materials[sIdx] ?? part.material;
                                const arr = await factory.materialsForPart(
                                    `${partName}_slot${sIdx}`,
                                    mk,
                                    pkg.materials?.[mk],
                                    1,
                                );
                                resolved.push(arr[0]);
                            }
                            partMaterials = resolved.slice(0, slots);
                            // Unity multi-material single-submesh renderers (e.g. hair_01 + hairt_01)
                            // draw extra material passes over the same submesh 0 geometry.
                            if (resolved.length > slots) {
                                extraPassMaterials = resolved.slice(slots);
                            }
                        } else {
                            partMaterials = await factory.materialsForPart(
                                partName,
                                part.material,
                                pkg.materials?.[part.material],
                                slots,
                            );
                        }
                        const geometry = buildGeometry(mesh, packageIndex > 0 ? 'mirror-x' : 'legacy-z-up');
                        let shared = packageSkeletons.get(packageIndex) ?? null;
                        if (conflictingPackages.has(packageIndex) && mesh.bonePaths.length && mesh.bindposes.length) {
                            const key = `${packageIndex}|${partName}`;
                            if (!perMeshSkeletons.has(key)) {
                                perMeshSkeletons.set(key, rebuildSkeleton(
                                    [{ bonePaths: mesh.bonePaths, bindposes: mesh.bindposes }],
                                    [],
                                    packageIndex > 0 ? 'mirror-x' : 'legacy-z-up',
                                )!);
                            }
                            shared = perMeshSkeletons.get(key) ?? null;
                        }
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
                            geometry.morphTargetsRelative = true;
                            geometry.morphAttributes.position = morphs.positions;
                            morphNames = morphs.names;
                        }
                        loaded.push({
                            name: partName,
                            geometry,
                            materialSlotCount: mesh.submeshes.length,
                            materials: partMaterials,
                            extraPassMaterials,
                            skeleton,
                            skeletonRoot: shared?.root,
                            packageIndex,
                            morphNames,
                            shapeBindings: part.shapeBindings,
                            defaultVisible: part.defaultVisible,
                        });
                    }),
                );
                if (request !== packageRequest.current) {
                    disposeSceneParts(loaded);
                    return;
                }
                setModel(result);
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
                    setLoadingClips(true);
                    void Promise.all([
                        call<MotionCatalog & {
                            matched?: string;
                            clips: ClipInfo[];
                            defaultClip?: string | null;
                            featured?: FeaturedClipGroup[];
                            programs:MotionCatalog['programs'];camera:MotionCatalog['camera'];deco:MotionCatalog['deco'];potential:boolean;
                            rootId: string | null;
                            offline?: boolean;
                        }>('viewer.clips', { character: actorHint }).catch(() => null),
                        call<{ matched?: string; face?: WarfarinFaceRigData | null }>('viewer.faceRig', {
                            character: actorHint,
                        }).catch(() => null),
                    ]).then(([clipResult, faceResult]) => {
                        if (request !== packageRequest.current) return;
                        if (faceResult?.face) {
                            setFaceEmotionNames(Object.keys(faceResult.face.emotions ?? {}));
                            sceneHandle.current?.setFaceRigData(faceResult.face);
                            sceneHandle.current?.setAutoBlink(autoBlink);
                            sceneHandle.current?.setFollowClipFace(followClipFace);
                        }
                        if (clipResult) {
                            setAnimOffline(Boolean(clipResult.offline));
                            const fetched = clipResult.clips ?? [];
                            setClips(fetched);
                            setFeaturedClips(clipResult.featured ?? []);
                            const matched = clipResult.matched ?? actorHint;
                            setMatchedCharacter(matched);
                            catalog.current=clipResult;
                            setHasPotential(clipResult.potential);
                            const bodyRoot=packageSkeletons.get(0)?.root;
                            if(bodyRoot) {
                                decoration.current = new MotionDecor(bodyRoot,clipResult,matched,!!packageSkeletons.get(1)?.root, () => shadingRef.current);
                                cache.current = new ClipCache(matched, bodyRoot, packageSkeletons.get(1)?.root, decoration.current.mounts, faceResult?.face?.bones, file => {
                                    if (request !== packageRequest.current) return;
                                    setClips(list => list.some(c => c.file === file && !c.downloaded)
                                        ? list.map(c => c.file === file ? {...c, downloaded:true} : c) : list);
                                });
                            }
                            if (fetched.length) {
                                const defFile = clipResult.defaultClip;
                                const initialFile=defFile || fetched[0].file;
                                setSelectedClip(initialFile);
                                if(shouldAutoPlay)void playClipFileRef.current?.(initialFile,fetched);
                            }
                        }
                    }).finally(() => {
                        if (request === packageRequest.current) setLoadingClips(false);
                    });
                }

                setFirstRenderMs(performance.now() - startedAt);
                evaluateAll(initialVars, result);
                requestAnimationFrame(() => {
                    if (request === packageRequest.current) sceneHandle.current?.setShadingConfig(nextShading);
                });
            } catch (err) {
                if (request === packageRequest.current) setError(String(err));
            } finally {
                if (request === packageRequest.current) setLoading(false);
            }
        },
        [evaluateAll, loadPresetsForPackage, autoBlink, followClipFace],
    );

    const cancelLoading = useCallback(() => {
        ++packageRequest.current;
        ++clipRequest.current;
        setLoading(false);
        setLoadingClips(false);
        setLoadProgress({ phase: '', done: 0, total: 0 });
        setPickerOpen(true);
    }, []);

    const pickFolder = useCallback(async () => {
        try {
            const res = await call<{ path: string }>('app.pickDirectory', {
                title: t('viewer.pickerTitle', '选择模组包'),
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
            target.path
                ? { path: target.path, ...(target.ecosystem ? { ecosystem: target.ecosystem } : {}) }
                : { folder: target.folder, inMods: target.inMods ?? true },
        );
    }, [viewerTarget, setViewerTarget, loadPackage]);

    const playClipFile = useCallback(async (file:string, override?:ClipInfo[])=>{
        const library=catalog.current, loader=cache.current, scene=sceneHandle.current;
        if (!library || !scene) return;
        if (!loader) { setClipStatus(t('viewer.noSkeleton')); return; }
        const clipList=override ?? clips;
        const raw=clipList.find(c=>c.file===file);
        const recipe = Object.hasOwn(library.programs, file) ? library.programs[file] : undefined;
        if(!raw && !recipe)return;
        const request=++clipRequest.current;
        const previous=lastPage.current, page=file.slice(1);
        const source:MotionPart[]=recipe?.routes?.[previous] ?? recipe?.parts ?? [{
            file,at:0,offset:0,length:raw!.duration,speed:1,fade:0,camera:[],
        }];
        const pendingDownloads = new Set(source.filter(p => {
            const info = clipList.find(c => c.file === p.file);
            return !info?.downloaded && !info?.local;
        }).map(p => p.file));
        setLoadingClipFile(file);
        setClipStatus(t(pendingDownloads.size ? 'viewer.fetchingClip' : 'viewer.loadingClip'));
        try {
            const prepared=await Promise.all(source.map(async (part,index)=>{
                const companion=library.deco[part.file];
                const [body,prop,assets]=await Promise.all([
                    loader.get(part.file, false, () => {
                        pendingDownloads.delete(part.file);
                        if (request === clipRequest.current && !pendingDownloads.size) setClipStatus(t('viewer.loadingClip'));
                    }),companion?loader.get(companion,true):undefined,
                    decoration.current?.prepare(part.file,part.effectCues),
                ]);
                const track = library.tracks?.rows?.[page]?.parts[String(index)] ?? library.tracks?.clips?.[part.file];
                const partLength = part.length > 0 ? part.length : body.duration;
                return {...part,length:partLength,body,prop,decor:assets?.decor,missing:assets?.missing ?? [],track,embeddedFace:embeddedFaces.has(body),sounds:part.sounds ?? library.sounds?.[part.file],face:clipList.find(c=>c.file===part.file)?.face?.anim};
            }));
            if(request!==clipRequest.current)return;
            const frames=library.camera.moves?.[previous+'_'+page] ?? library.camera.poses?.[page];
            const camera=frames?{at:0,rate:library.camera.rate||30,duration:Infinity,frames}:undefined;
            scene.playProgram({parts:prepared,loop:recipe?.loop ?? Boolean(raw?.loop),
                loopTail:Boolean(recipe?.loop && prepared.length>1 && (recipe.loopTail ?? false)),camera});
            lastPage.current=library.camera.poses?.[page]?page:'overview';
            setSelectedClip(file);
            const missing=prepared.flatMap(part=>part.missing);
            const stats = !recipe && bakeStats.get(prepared[0].body);
            setClipStatus(missing.length ? t('viewer.missingMotionAssets',{count:missing.length}) : stats ? t('viewer.bakeStats', {resolved: stats.resolved, aux: stats.aux}) : '');
        }catch(error){if(request===clipRequest.current)setClipStatus('clip error: '+String(error));}
        finally{if(request===clipRequest.current)setLoadingClipFile('');}
    },[clips,t]);
    const playClipFileRef = useRef(playClipFile);
    playClipFileRef.current = playClipFile;



    const featuredWithCache = useMemo(() => {
        const cached = new Set(clips.filter(c => c.downloaded).map(c => c.file));
        return featuredClips.map(group => ({...group, items: group.items.map(item => {
            const parts = catalog.current?.programs[item.file]?.parts;
            return {...item, downloaded: parts?.length ? parts.every(p => cached.has(p.file)) : cached.has(item.file)};
        })}));
    }, [clips, featuredClips]);
    const stepClip = (dir: -1 | 1) => {
        const file = loadingClipFile || selectedClip;
        const files = file.startsWith('@') ? featuredClips.flatMap(group => group.items.map(item => item.file)) : clips.map(c => c.file);
        if (!files.length) return;
        const index = files.indexOf(file);
        void playClipFile(files[index < 0 ? (dir > 0 ? 0 : files.length - 1) : (index + dir + files.length) % files.length]);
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

    const isModPackage = Boolean(model && model.ecosystem && model.ecosystem !== 'official' && !compareSource);

    const saveAsCover = async () => {
        if (!model || savingCover) return;
        const targetDir = model.sourceDir || model.sourceFile || model.packageDir;
        if (!targetDir) return;
        const dataUrl = sceneHandle.current?.screenshot(activeBackdrop.css, 1);
        if (!dataUrl) return;
        setSavingCover(true);
        try {
            await call('viewer.savePreview', { packageDir: targetDir, dataUrl });
            setCoverToast(t('viewer.coverSaved', '已设为模组封面'));
            window.setTimeout(() => setCoverToast(''), 2400);
            refreshPackages();
        } catch (err) {
            setError(String(err));
        } finally {
            setSavingCover(false);
        }
    };

    const toggleCompareOriginal = () => {
        if (compareSource) {
            const back = compareSource;
            setCompareSource(null);
            void loadPackage({ path: back.path, ...(back.ecosystem ? { ecosystem: back.ecosystem } : {}) });
            return;
        }
        if (!model?.officialBasePath) return;
        const modPath = model.sourceFile || model.sourceDir || model.packageDir;
        setCompareSource({ path: modPath, ecosystem: model.ecosystem });
        void loadPackage({ path: model.officialBasePath, ecosystem: 'official' });
    };

    const debugBridgeRef = useRef<Record<string, unknown>>({});
    debugBridgeRef.current = {
        loadPackage: (params: { path?: string; folder?: string; inMods?: boolean; prefab?: string; npcAssembly?: string }, texSize?: number) =>
            loadPackage(params, texSize),
        getState: () => ({
            loading,
            loadProgress,
            error,
            packageDir: model?.packageDir ?? '',
            packageId: model?.id ?? '',
            matchedCharacter,
            partsCount: parts.length,
            visiblePartNames: sceneHandle.current?.getVisiblePartNames?.(),
            visiblePartsCount: parts.filter((p) => partVisibility[p.name] ?? (p.defaultVisible !== false)).length,
            partNames: parts.map((p) => p.name),
            constants: model?.constants ?? {},
            variables,
            switches: model?.switchGroups ?? model?.keySwitches ?? [],
            clips: clips.map((c) => ({ file: c.file, name: c.name, duration: c.duration })),
            featuredClips: featuredClips.map((g) => ({
                label: g.id || g.labelKey,
                items: g.items.map((i) => ({ file: i.file, label: i.name || i.id || i.file })),
            })),
            selectedClip,
            loadingClipFile,
            clipStatus,
            playback,
            perfStats: latestStatsRef.current,
        }),
        setCameraPreset: (preset: CameraPreset, smooth = false) => {
            sceneHandle.current?.setCameraPreset(preset, smooth);
        },
        fitView: () => sceneHandle.current?.fitView(),
        setHudVisible: (visible: boolean) => {
            setShowHud(visible);
            if (!visible) {
                setRightTab(null);
                setMotionOpen(false);
                setPickerOpen(false);
                setBackdropOpen(false);
                setVoiceOpen(false);
                setSettingsOpen(false);
            }
        },
        setTurntable: (enabled: boolean) => changeTurntable(enabled),
        setCameraFrozen: (frozen: boolean) => freezeView(frozen),
        stopClip: () => {
            sceneHandle.current?.stopClip();
            setSelectedClip('');
        },
        selectClip: (file: string) => playClipFileRef.current(file),
        seekClip: (seconds: number, pause = true) => {
            sceneHandle.current?.seekClip(seconds);
            if (pause) sceneHandle.current?.setPaused(true);
        },
        setPaused: (paused: boolean) => sceneHandle.current?.setPaused(paused),
        setVariable: (name: string, value: number) => setVariableValue(name, value),
        resetAndSetVariable: (name: string, value: number) => {
            if (!model) return;
            const clean: Record<string, number> = {};
            for (const [k, info] of Object.entries(model.constants)) {
                clean[k.replace(/^\$/, '')] = info.value;
            }
            clean[name.replace(/^\$/, '')] = value;
            setVariables(clean);
            evaluateAll(clean, model);
        },
        resetVariables: () => resetVariables(),
        capturePng: (scale: 1 | 2 = 1) => sceneHandle.current?.screenshot(activeBackdrop.css, scale) ?? null,
    };

    useEffect(() => {
        const proxy = new Proxy(
            {},
            {
                get: (_target, prop: string) => debugBridgeRef.current[prop],
            },
        );
        (window as unknown as Record<string, unknown>).__studioViewer = proxy;
        return () => {
            delete (window as unknown as Record<string, unknown>).__studioViewer;
        };
    }, []);

    const morphNames = useMemo(() => {
        const names = new Set<string>();
        for (const p of parts) {
            for (const n of p.morphNames ?? []) names.add(n);
        }
        return [...names];
    }, [parts]);

    useEffect(() => {
        for (const p of parts) {
            const visible = partVisibility[p.name] ?? (p.defaultVisible !== false);
            const isEffect = /vfxpart|toppotential/i.test(p.name);
            sceneHandle.current?.setPartVisible(p.name, (isEffect ? effects && (potential || visible) : visible)
                && ((p.packageIndex ?? 0) === 0 || showProps));
        }
    }, [parts, partVisibility, potential, effects, showProps]);

    useEffect(() => {
        for (const part of parts) {
            for (const [channel, binding] of Object.entries(part.shapeBindings ?? {})) {
                const variable = binding.replace(/^\$/, '');
                sceneHandle.current?.setMorphInfluence(channel, variables[variable] ?? 0, part.name);
            }
        }
    }, [parts, variables]);

    useEffect(()=>{
        let current=true;
        sceneHandle.current?.setParticles('',[]);
        if(potential && effects && particles && matchedCharacter) {
            void call<{rootId:string;emitters:Emitter[]}>('viewer.potential',{character:matchedCharacter}).then(r=>{
                if(current && r.rootId)sceneHandle.current?.setParticles(r.rootId,r.emitters);
            }).catch(e=>{if(current)setClipStatus('clip error: '+String(e));});
        }
        return ()=>{current=false;};
    },[parts,potential,effects,particles,matchedCharacter]);
    useEffect(()=>sceneHandle.current?.setDecorVisibility(showProps,effects,particles),[showProps,effects,particles]);
    const hasProps = Boolean(Object.keys(catalog.current?.assets ?? {}).length) || parts.some(p => (p.packageIndex ?? 0) > 0);


    const patchShading = (patch: Partial<EffShadingConfig>) => {
        const light = resolveCharacterLighting(model?.actor);
        const saved = { ...overrides.current, ...patch };
        for (const [key, base] of [['lightYaw', light.yaw], ['lightPitch', light.pitch],
            ['strength', light.strength], ['ambient', light.ambient]] as const) {
            if (patch[key] !== undefined) saved[key] = patch[key]! - base;
        }
        overrides.current = saved;
        try { localStorage.setItem('viewer.shadingOverrides', JSON.stringify(saved)); } catch { /* Storage may be unavailable. */ }
        setShading((prev) => ({ ...prev, ...patch }));
    };

    const pillCls = darkGlass ? 'wf-glass-dark' : 'wf-glass';

    const pickerProps = {
        packages, loadingPackages, pathInput, onPathInputChange: setPathInput,
        onLoadPath: (path: string) => void loadPackage({ path: path.trim() }),
        onLoadPackageItem: (item: ViewerPackageItem) => void loadPackage(
            item.npcAssembly
                ? { npcAssembly: item.npcAssembly }
                : item.prefab
                  ? { prefab: item.prefab }
                  : item.folderName
                    ? { folder: item.folderName, inMods: item.inMods ?? true }
                    : { path: item.path, ...(item.ecosystem ? { ecosystem: item.ecosystem } : {}) },
            undefined,
            item.source === 'official' ? (item.charDisplay || item.name) : item.name,
        ),
    };

    const swatches=<BackdropChoices id={backdropId} color={customBg} select={selectBackdrop} custom={color=>{setCustomBg(color);selectBackdrop('custom');}}/>;
    const setting=(label:string,checked:boolean,toggle:(v:boolean)=>void)=><label key={label} className="wf-setting-row"><span>{label}</span><input type="checkbox" role="switch" checked={checked} onChange={e=>toggle(e.target.checked)}/></label>;
    const shadingSetting=(key: keyof EffShadingConfig,label:string)=>setting(label,Boolean(shading[key]),v=>patchShading({[key]:v}));
    const characterLight = resolveCharacterLighting(model?.actor);
    // The stage fader is an offset from the character's authored key light.
    const relativeYaw = shading.lightYaw - characterLight.yaw;
    const stageYaw = Math.abs(relativeYaw) <= 180 ? relativeYaw : THREE.MathUtils.euclideanModulo(relativeYaw + 180, 360) - 180;
    const setStageYaw = (value:number) => patchShading({lightYaw: characterLight.yaw + value});
    const resetShading = () => {
        overrides.current = {};
        try { localStorage.removeItem('viewer.shadingOverrides'); } catch { /* Storage may be unavailable. */ }
        setShading({...DEFAULT_SHADING_CONFIG, lightYaw: characterLight.yaw, lightPitch: characterLight.pitch,
            strength: characterLight.strength, ambient: characterLight.ambient});
    };
    const resetSettings = () => {
        resetShading();
        setMotionOpen(true);
        setFollowClipFace(true);
        setCustomBg('#242938');
        setResolution(1);
        setCameraLocked(true);
        setCameraFrozen(false);
        setFov(20);
        setTurntable(false);
        setTurntableSpeed(0.6);
        setUseCameraTracks(true);
        setOrthographic(false);
        setShowAxes(true);
        setShowFaders(true);
        selectBackdrop('studio-light');
        setShowGroundShadow(true);
        setShadows(true);
        setShowCenter(false);
        setShowSkeleton(false);
        setEffects(true);
        setParticles(true);
        setShowProps(true);
        setPotential(false);
        setMuted(false);
        setVolume(0.8);
        setVoiceLanguage('CN');
        setShowPlayback(true);
        setShowPerf(true);
        setAutoBlink(true);
        setAutoPlayDefaultClip(true);
        window.localStorage.setItem('viewer.autoPlayDefaultClip', '1');
        sceneHandle.current?.fitView();
    };
    const extras=(zh:string,en:string)=>isEn?en:zh;
    const inspectors = [['model',extras('部件与变量','Parts and variables'),ViewerIcon],
                               ['shading',extras('材质参数','Material settings'),PaletteIcon],
                               ['lighting',extras('环境光','Scene lighting'),BulbIcon],
                               ['camera',extras('摄影','Camera'),VideoIcon]] as const;
    const DOCK_TABS: Array<{ id: ViewerTab | 'packages'; labelKey: string; fb: string; Icon: typeof FilmIcon }> = [
        { id: 'animation', labelKey: 'viewer.dock.animation', fb: '动画', Icon: FilmIcon },
        { id: 'packages', labelKey: 'viewer.dock.model', fb: '模型', Icon: ViewerIcon },
        { id: 'backdrop', labelKey: 'viewer.dock.backdrop', fb: '背景', Icon: ImageIcon },
        { id: 'voice', labelKey:'viewer.voiceMenu', fb:extras('游戏语音','Game voice'), Icon: VoiceIcon },
        { id: 'expression', labelKey: 'viewer.dock.expression', fb: '表情', Icon: SmileIcon },
        { id: 'shading', labelKey: 'viewer.dock.shading', fb: '着色', Icon: PaletteIcon },


    ];

    const loadPct = loadProgress.total > 0 ? Math.min(100, Math.round((loadProgress.done / loadProgress.total) * 100)) : 0;
    const loadPhaseLabel = loadProgress.phase === 'vfs'
        ? t('viewer.phaseVfs', '正在初始化本地游戏资源档案（首次约 5 秒）…')
        : loadProgress.phase === 'unpack'
            ? (loadProgress.detail
                ? t('viewer.phaseUnpackDetail', '正在从游戏解包 {{name}}…', { name: loadProgress.detail })
                : t('viewer.phaseUnpack', '正在从游戏解包模型与贴图…'))
            : loadProgress.phase === 'meshes'
                ? t('viewer.phaseMeshes', '解码网格 {{done}}/{{total}}', { done: loadProgress.done, total: loadProgress.total })
                : loadProgress.phase === 'materials'
                    ? t('viewer.phaseMaterials', '加载贴图与材质 {{done}}/{{total}}', { done: loadProgress.done, total: loadProgress.total })
                    : t('viewer.phaseDescribe', '读取模组包信息…');

    return (
        <div ref={viewport} className="wf-viewport" data-hud={showHud} data-axes={showAxes}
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
                onStats={showPerf ? handleStats : undefined}
                onPlayback={handlePlayback}
                onProgressFrame={handleProgressFrame}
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
                        <div className={pillCls + ' wf-load-card'}>
                            <div className="wf-load-head">
                                <Spinner size="tiny" />
                                <span className="wf-load-title" title={loadingTargetName}>
                                    {loadingTargetName || t('viewer.loadingPkg', '加载模型')}
                                </span>
                                {loadElapsedSec >= 0.5 ? (
                                    <span className="wf-load-elapsed">{loadElapsedSec.toFixed(1)}s</span>
                                ) : null}
                                <button
                                    type="button"
                                    className="wf-load-cancel"
                                    onClick={cancelLoading}
                                    title={t('viewer.cancelLoad', '取消')}
                                >
                                    {t('viewer.cancelLoad', '取消')}
                                </button>
                            </div>
                            <div className="wf-loadbar" data-indeterminate={loadProgress.total === 0}>
                                <div style={{ width: `${loadPct}%` }} />
                            </div>
                            <div className="wf-load-meta">
                                <span title={loadPhaseLabel}>{loadPhaseLabel}</span>
                                {loadProgress.total > 0 ? <span>{loadPct}%</span> : null}
                            </div>
                        </div>
                    </div>
                ) : null}

                {showHud ? (
                    <div className="wf-head-left">
                        <button type="button" className={pillCls + ' wf-top-action'} onClick={() => void navigate({ to: '/' })} title={t('nav.home')}>
                            <HomeIcon size={17} />
                        </button>
                        {model && <>
                            <button type="button" className={pillCls+' wf-top-action'} onClick={() => void pickFolder()} title={t('viewer.pickFolder')}><FolderIcon size={16}/></button>
                            <button type="button" className={pillCls+' wf-package-name'} title={(model.charDisplay ? model.charDisplay+' · ' : '')+t('viewer.switchPkg')+' · '+model.packageDir}
                                aria-expanded={pickerOpen} onClick={() => {setPickerOpen(!pickerOpen);setVoiceOpen(false);setBackdropOpen(false);}}>
                                <span>{model.charDisplay || t('viewer.packages')}</span><strong>{model.id}</strong>
                            </button>
                            <nav className={pillCls+' wf-inspector-bar'} aria-label={extras('查看器工具','Viewer tools')}>
                                {inspectors.map(([tab,label,Icon]) => <button type="button" key={tab} title={label} aria-label={label} aria-pressed={Boolean(rightVisible && rightTab === tab)}
                                    onClick={() => {setPickerOpen(false);togglePanel(tab);}}><Icon size={15}/><span>{label}</span></button>)}
                            </nav>
                        </>}
                        {model && showPerf && <PerformancePanel pillCls={pillCls} firstRenderMs={firstRenderMs} report={statsReport} />}
                    </div>
                ) : null}

                <div className={'wf-quick ' + (darkGlass ? 'wf-dark' : '')}>
                    <button type="button" className="wf-icon-btn" onClick={() => setShowHud((v) => !v)} title={showHud ? t('viewer.hideHud', '隐藏 HUD') : t('viewer.showHud', '显示 HUD')}>
                        {showHud ? <EyeIcon size={15} /> : <EyeOffIcon size={15} />}
                    </button>
                    <button type="button" className="wf-icon-btn" aria-pressed={showPerf} title={t('viewer.togglePerf')} onClick={() => setShowPerf(v=>!v)}><ActivityIcon size={15}/></button>
                    <button type="button" className="wf-icon-btn" aria-pressed={shading.wireframe} title={t('viewer.shading.wireframe')} onClick={() => patchShading({wireframe:!shading.wireframe})}><WireframeIcon size={15}/></button>
                    <button type="button" className="wf-icon-btn" onClick={() => shoot(1)} title={t('viewer.screenshot', '截图')}>
                        <CameraIcon size={15} />
                    </button>
                    {isModPackage ? (
                        <button
                            type="button"
                            className="wf-icon-btn wf-labeled"
                            disabled={savingCover}
                            onClick={() => void saveAsCover()}
                            title={t('viewer.saveCover', '设为封面')}
                        >
                            <span>{coverToast || t('viewer.saveCover', '设为封面')}</span>
                        </button>
                    ) : null}
                    {(compareSource || model?.officialBasePath) ? (
                        <button
                            type="button"
                            className="wf-icon-btn wf-labeled"
                            aria-pressed={Boolean(compareSource)}
                            onClick={toggleCompareOriginal}
                            style={compareSource ? { color: '#2563EB', fontWeight: 600 } : undefined}
                            title={compareSource ? t('viewer.backToMod', '返回模组') : t('viewer.compareOriginal', '对比原版')}
                        >
                            <span>{compareSource ? t('viewer.backToMod', '返回模组') : t('viewer.compareOriginal', '对比原版')}</span>
                        </button>
                    ) : null}
                    <button type="button" className="wf-icon-btn" onClick={() => setViewerFullscreen(!viewerFullscreen)} title={viewerFullscreen ? t('viewer.exitFullscreen', '退出全屏') : t('viewer.fullscreen', '沉浸全屏')}>
                        {viewerFullscreen ? <MinimizeIcon size={15} /> : <MaximizeIcon size={15} />}
                    </button>
                    <button type="button" className="wf-icon-btn" onClick={() => selectBackdrop(backdropId === 'studio-light' ? 'studio-dark' : 'studio-light')} title={t('viewer.toggleStudioTheme', '切换浅/深摄影棚')}>
                        {activeBackdrop.studioLight ? <MoonIcon size={15} /> : <SunIcon size={15} />}
                    </button>
                    <button type="button" className="wf-icon-btn wf-labeled" title={t('common.language')} onClick={() => void toggleLanguage().then(refreshPackages)}>
                        <GlobeIcon size={15} /><span>{isEn ? 'English' : '简体中文'}</span>
                    </button>
                    <button type="button" className="wf-icon-btn wf-labeled" data-settings-button aria-expanded={settingsOpen} onClick={() => setSettingsOpen(!settingsOpen)}>
                        <SlidersIcon size={15} /><span>{t('viewer.settings')}</span>
                    </button>
                    {settingsOpen && <section className={pillCls+' wf-settings'} aria-label={t('viewer.settings')}>
                        <h3>{t('viewer.dock.shading')}</h3>
                        {shadingSetting('toonEnabled',t('viewer.dock.shading'))}
                        {shadingSetting('outlineEnabled',extras('描边','Outlines'))}
                        {shadingSetting('litOutlines',extras('光照描边','Lit outlines'))}
                        {shadingSetting('useNormalMap',extras('表面细节','Surface details'))}
                        {shadingSetting('useHairHighlight',extras('头发高光','Hair highlights'))}
                        {shadingSetting('eyeThroughHair',extras('眼睛透过头发','Eyes through hair'))}
                        {shadingSetting('saturationLift',extras('鲜艳高光','Vivid highlights'))}
                        {shadingSetting('useEmission',extras('发光','Emission'))}
                        {setting(t('viewer.effects'),effects,setEffects)}
                        {setting(extras('粒子','Particles'),particles,setParticles)}
                        <h3>{extras('光照','Lighting')}</h3>
                        {setting(t('viewer.shadow'),shadows,setShadows)}
                        {shadingSetting('overlayShadows',extras('头发与眼部阴影','Hair and eye shadows'))}
                        {shadingSetting('lockLight',t('viewer.shading.lockLight'))}
                        {shadingSetting('rimEnabled',t('viewer.rim'))}
                        {setting(t('viewer.shading.groundShadow'),showGroundShadow,setShowGroundShadow)}
                        <label>{t('viewer.shading.brightness')} <output>{shading.brightness.toFixed(2)}</output><input type="range" min=".5" max="3.5" step=".05" value={shading.brightness} onChange={e=>patchShading({brightness:+e.target.value})}/></label>
                        <label>{t('viewer.lighting.yaw')} <output>{stageYaw}°</output><input type="range" min="-180" max="180" value={stageYaw} onChange={e=>setStageYaw(+e.target.value)}/></label>
                        <h3>{extras('镜头','Camera')}</h3>{setting(t('viewer.cameraTracks'),useCameraTracks,setUseCameraTracks)}
                        {setting(extras('显示旋转中心','Show orbit center'),showCenter,setShowCenter)}
                        {setting(extras('视图坐标轴','View axes'),showAxes,setShowAxes)}
                        {setting(extras('镜头与光照控制','Camera and light controls'),showFaders,setShowFaders)}
                        {setting(t('viewer.ortho'),orthographic,setOrthographic)}
                        <label>FOV <output>{fov}°</output><input type="range" min="10" max="80" value={fov} onChange={e=>setFov(+e.target.value)}/></label>
                        <h3>{t('viewer.dock.backdrop')}</h3>{swatches}{setting(t('viewer.backdrop.grid'),showGrid,setShowGrid)}
                        <h3>{extras('播放','Playback')}</h3>{setting(extras('播放栏','Playback bar'),showPlayback,setShowPlayback)}
                        {setting(t('viewer.anim.autoPlayDefault'),autoPlayDefaultClip,v=>{setAutoPlayDefaultClip(v);window.localStorage.setItem('viewer.autoPlayDefaultClip',v?'1':'0');})}
                        {setting(t('viewer.face.autoBlink','自动眨眼'),autoBlink,setAutoBlink)}
                        {setting(extras('动画音效','Animation audio'),!muted,on=>setMuted(!on))}
                        <label>{extras('动画音量','Animation volume')} <output>{Math.round(volume*100)}%</output><input type="range" min="0" max="1" step=".01" value={volume} onChange={e=>setVolume(+e.target.value)}/></label>
                        <label className="wf-setting-row">{extras('游戏语音','Voice language')}
                            <select value={voiceLanguage} onChange={e=>setVoiceLanguage(e.target.value)}>
                                {Object.entries({CN:'中文',EN:'English',JP:'日本語',KR:'한국어'}).map(([value,label])=><option key={value} value={value}>{label}</option>)}
                            </select>
                        </label>
                        <h3>{extras('分辨率','Resolution')}</h3><div className="wf-quality">{[0.75,1,1.5].map((v,i)=><button key={v} aria-pressed={resolution===v} onClick={()=>setResolution(v)}>{(isEn?['Performance','Standard','High']:['性能','标准','高'])[i]}</button>)}</div>
                        <h3>{extras('其他','Other')}</h3>{setting(t('viewer.props'),showProps,setShowProps)}
                        {setting(extras('骨骼','Skeleton'),showSkeleton,setShowSkeleton)}
                        {shadingSetting('wireframe',extras('线框','Wireframe'))}{setting(t('viewer.togglePerf'),showPerf,setShowPerf)}
                        <div className="wf-inspector-links">
                            {inspectors.map(([tab,label,Icon])=>
                                   <button type="button" key={tab} onClick={()=>{setFrontPanel('right');setRightTab(tab);setSettingsOpen(false);}}><Icon size={15}/>{label}</button>)}
                        </div>
                        <button onClick={()=>shoot(2)} disabled={!model}><CameraIcon size={15}/>{t('viewer.screenshot2x')}</button>
                        <button onClick={resetSettings}>{extras('重置设置','Reset settings')}</button>
                    </section>}
                </div>

                {showHud && model && !loading && !(compact && pickerOpen) && panels.map((activeTab) => (
                    <ViewerPanels key={activeTab}
                        useCameraTracks={useCameraTracks} onCameraTracks={setUseCameraTracks}
                        potential={potential} onPotential={setPotential} hasPotential={hasPotential}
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
                        }}
                        onShowAllParts={(visible) => {
                            if (!model) return;
                            const next: Record<string, boolean> = {};
                            for (const p of Object.keys(model.parts)) {
                                next[p] = visible;
                            }
                            setPartVisibility(next);
                        }}
                        onOpenPicker={() => setPickerOpen(true)}
                        onPickFolder={() => void pickFolder()}
                        clips={clips}
                        featuredGroups={featuredWithCache}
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
                        animOffline={animOffline}
                        loadingClips={loadingClips}
                        selectedClip={selectedClip}
                        loadingClipFile={loadingClipFile}
                        clipStatus={clipStatus}
                        onSelectAndPlayClip={(f) => void playClipFile(f)}
                        onStopClip={() => {
                            ++clipRequest.current;
                            setSelectedClip('');setClipStatus('');setLoadingClipFile('');
                            sceneHandle.current?.setCompanionClip(null);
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
                        onSelectBackdrop={selectBackdrop}
                        onCustomBgChange={(c) => {
                            setCustomBg(c);
                            selectBackdrop('custom');
                        }}
                        onToggleFloorRings={setShowFloorRings}
                        onToggleGroundShadow={setShowGroundShadow}
                        onToggleGrid={setShowGrid}
                        shading={shading}
                        onChangeShading={patchShading}
                        onResetShading={resetShading}
                        onChangeMaxTexSize={(maxSize) => {
                            patchShading({ maxTextureSize: maxSize });
                            if (model) void loadPackage({ path: model.packageDir }, maxSize);
                        }}
                        fov={fov}
                        onChangeFov={setFov}
                        turntable={turntable}
                        turntableSpeed={turntableSpeed}
                        onToggleTurntable={changeTurntable}
                        cameraFrozen={cameraFrozen} onCameraFreeze={freezeView}
                        onChangeTurntableSpeed={setTurntableSpeed}
                        cameraLocked={cameraLocked}
                        onToggleCameraLock={setCameraLocked}
                        onCameraPreset={(preset) => sceneHandle.current?.setCameraPreset(preset)}
                        onFitView={() => sceneHandle.current?.fitView()}
                        onScreenshotHiRes={() => shoot(2)}
                        onClose={() => activeTab === 'animation' ? setMotionOpen(false) : setRightTab(null)}
                    />
                ))}

                {error && model ? <div role="alert" className={pillCls + ' wf-load-error'}>{error}</div> : null}
                {showHud && model && !loading ? (
                    <div className="wf-console">
                        {voiceOpen && <section className={pillCls+' wf-background-tray wf-voice-tray'}>
                            <h3>{extras('游戏语音','Game voice')}</h3>
                            <div className="wf-language-options" role="radiogroup" aria-label={extras('游戏语音','Game voice')}>
                                {Object.entries({CN:'中文',EN:'English',JP:'日本語',KR:'한국어'}).map(([value,label])=>
                                    <button type="button" role="radio" aria-checked={voiceLanguage===value} key={value} onClick={()=>setVoiceLanguage(value)}>
                                        {voiceLanguage===value?'✓ ':''}{label}</button>)}
                            </div>
                        </section>}
                        {backdropOpen && <section className={pillCls+' wf-background-tray'}><h3>{t('viewer.dock.backdrop')}</h3>{swatches}
                            <div className="wf-stage-choices">
                                {setting(t('viewer.backdrop.floorRings'), showFloorRings, setShowFloorRings)}
                                {setting(t('viewer.shading.groundShadow'), showGroundShadow, setShowGroundShadow)}
                                {setting(t('viewer.backdrop.grid'), showGrid, setShowGrid)}
                            </div></section>}
                        {clips.length > 0 && showPlayback ? (
                            <div className={pillCls + ' wf-playback'} aria-label={t('viewer.timeline')}>
                                <button type="button" className="wf-icon-btn" title={t('viewer.previousClip')} onClick={() => stepClip(-1)}><SkipPrevIcon size={15}/></button>
                                <button type="button" className="wf-icon-btn" onClick={() => sceneHandle.current?.stepFrame(-1)} title={extras('上一帧','Previous frame')}>
                                    <ChevronRightIcon size={13} style={{transform:"rotate(180deg)"}} />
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
                                <button type="button" className="wf-icon-btn" onClick={() => sceneHandle.current?.stepFrame(1)} title={extras('下一帧','Next frame')}>
                                    <ChevronRightIcon size={13} />
                                </button>
                                <button type="button" className="wf-icon-btn" title={t('viewer.nextClip')} onClick={() => stepClip(1)}><SkipNextIcon size={15}/></button>
                                <button type="button" className="wf-icon-btn" onClick={cycleSpeed} style={{ width: 34, fontSize: 11, fontWeight: 700, fontFamily: 'Consolas, monospace' }} title="Speed">
                                    {playback.timeScale}x
                                </button>
                                <input
                                    type="range"
                                    className="wf-range"
                                    aria-label={t('viewer.timeline')}
                                    style={{ flex: 1, minWidth: 30 }}
                                    min={0}
                                    max={Math.max(0.01, playback.duration || clips.find((c) => c.file === selectedClip)?.duration || 1)}
                                    step={0.01}
                                    ref={progressSliderRef}
                                    onChange={(e) => sceneHandle.current?.seekClip(Number(e.target.value))}
                                />
                                <span ref={progressTimeRef} style={{ fontSize: 11, fontFamily: 'Consolas, monospace', opacity: 0.78, whiteSpace: 'nowrap' }}>
                                    {'0:00 / 0:00'}
                                </span>
                                <button type="button" className="wf-icon-btn" onClick={() => sceneHandle.current?.setLoop(!playback.loop)} style={{ color: playback.loop ? '#2563EB' : undefined }} title="Loop">
                                    <RepeatIcon size={13} />
                                </button>
                                <button type="button" className="wf-icon-btn" aria-pressed={muted}
                                    title={muted ? extras('开启动画声音','Unmute animation audio') : extras('静音动画声音','Mute animation audio')}
                                    onClick={()=>setMuted(v=>!v)}>
                                    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
                                        <path d="M3 9h4l5-4v14l-5-4H3z"/>
                                        <path d={muted ? 'm16 9 6 6m0-6-6 6' : 'M16 8q4 4 0 8m3-11q6 7 0 14'}/>
                                    </svg>
                                </button>
                            </div>
                        ) : null}

                        <div className={pillCls + ' wf-dock'}>
                            {DOCK_TABS.map(({ id, labelKey, fb, Icon }) => {
                                const active = id==='packages' ? pickerOpen : id==='voice' ? voiceOpen : id==='backdrop' ? backdropOpen : id==='shading' ? shading.toonEnabled : panels.includes(id) && !(compact && pickerOpen);
                                return (
                                    <button
                                        key={id}
                                        type="button"
                                        className="wf-dock-btn"
                                        aria-expanded={active}
                                        onClick={() => {
                                            if(id==='packages'){setBackdropOpen(false);setVoiceOpen(false);setPickerOpen(!pickerOpen);}
                                            else if(id==='shading')patchShading({toonEnabled:!shading.toonEnabled});
                                            else togglePanel(id);
                                        }}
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

                            <button type="button" className="wf-dock-btn" aria-pressed={shading.rimEnabled} onClick={()=>patchShading({rimEnabled:!shading.rimEnabled})}><BulbIcon size={16}/><span>{t('viewer.rim')}</span></button>
                            <button type="button" className="wf-dock-btn" aria-pressed={shadows} onClick={() => setShadows(!shadows)}>
                                <SunIcon size={16} /><span>{t('viewer.shadow')}</span>
                            </button>
                            {hasProps && <button type="button" className="wf-dock-btn" aria-pressed={showProps} onClick={() => setShowProps(!showProps)}>
                                <ViewerIcon size={16} /><span>{t('viewer.props')}</span>
                            </button>}
                            <button type="button" className="wf-dock-btn" aria-pressed={effects} onClick={()=>setEffects(!effects)}><PaletteIcon size={16}/><span>{t('viewer.effects')}</span></button>
                            <div style={{ width: 1, height: 28, backgroundColor: 'rgba(128,140,160,0.24)', margin: '0 4px' }} />

                            <button
                                type="button"
                                className="wf-dock-btn"
                                aria-pressed={cameraLocked} title={t(cameraLocked?'viewer.panLocked':'viewer.panFree')}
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
                                    setFov(20);
                                    sceneHandle.current?.setFov(20);
                                    sceneHandle.current?.fitView();
                                }}
                            >
                                <RotateCcwIcon size={16} />
                                <span>{t('viewer.dock.resetView', '重置视角')}</span>
                            </button>
                        </div>
                    </div>
                ) : null}

                {showHud && model ? (
                    <div className="wf-faders" hidden={!showFaders}>
                        <div className={pillCls} style={{ borderRadius: 11, padding: 4, display: 'flex', gap: 4 }}>
                            <button type="button" className="wf-icon-btn" onClick={() => patchShading({ lockLight: !shading.lockLight })} title={t('viewer.shading.lockLight', '固定光源')} style={{ color: shading.lockLight ? '#2563EB' : undefined }}>
                                <BulbIcon size={15} />
                            </button>
                            <button type="button" className="wf-icon-btn" aria-pressed={turntable} title={t('viewer.camera.turntable')} onClick={() => changeTurntable(!turntable)}><RotateCcwIcon size={15}/></button>
                            <button type="button" className="wf-icon-btn" aria-pressed={orthographic} title={t(orthographic?'viewer.toPerspective':'viewer.toOrtho')} onClick={()=>setOrthographic(!orthographic)}>
                                <GridIcon size={15}/>
                            </button>
                        </div>

                        <div style={{ display: 'flex', gap: 8 }}>
                            <div className={pillCls} style={{ borderRadius: 12, padding: '8px 6px', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6 }}>
                                <BulbIcon size={13} />
                                <input type="range" className="wf-vslider" min={-180} max={180} step={1} value={stageYaw} onChange={e => setStageYaw(Number(e.target.value))} aria-label="Light Yaw" />
                                <span style={{ fontSize: 10, fontFamily: 'Consolas, monospace', opacity: 0.75 }}>{Math.round(stageYaw)}°</span>
                            </div>

                            <div className={pillCls} style={{ borderRadius: 12, padding: '8px 6px', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6 }}>
                                <span style={{ fontSize: 9.5, fontWeight: 700, opacity: 0.72 }}>FOV</span>
                                <input type="range" className="wf-vslider" min={10} max={80} step={1} value={fov} onChange={(e) => setFov(Number(e.target.value))} aria-label="FOV" />
                                <span style={{ fontSize: 10, fontFamily: 'Consolas, monospace', opacity: 0.75 }}>{Math.round(fov)}°</span>
                            </div>
                        </div>
                    </div>
                ) : null}

                {(!model && !loading) || (model && pickerOpen) ? (
                    <div
                        className="wf-entry-backdrop"
                        style={model ? { pointerEvents: 'auto' } : undefined}
                        onClick={(event) => {
                            if (model && event.target === event.currentTarget) setPickerOpen(false);
                        }}
                    >
                        <div className={pillCls + ' wf-entry-modal'}>
                            <div className="wf-entry-header">
                                <div className="wf-entry-title-group">
                                    <div className="wf-entry-title-row">
                                        <ViewerIcon size={20} />
                                        <Text size={500} weight="semibold">
                                            {t('viewer.pickerTitle')}
                                        </Text>
                                    </div>
                                    <Text size={200} className="wf-entry-subtitle">
                                        {t('viewer.welcomeHint', '从已安装或已导出的 EFF 模组包中选择，或点击「选择文件夹…」/直接拖入模组文件夹开始预览。')}
                                    </Text>
                                </div>
                                <div className="wf-entry-actions">
                                    <button type="button" className="wf-entry-pick-btn" onClick={() => void pickFolder()}>
                                        <FolderIcon size={15} />
                                        <span>{t('viewer.pickFolder')}</span>
                                    </button>
                                    <button
                                        type="button"
                                        className="wf-icon-btn wf-entry-refresh-btn"
                                        title={t('deps.probe')}
                                        aria-label={t('deps.probe')}
                                        onClick={refreshPackages}
                                        disabled={loadingPackages}
                                    >
                                        <RefreshIcon size={15} className={loadingPackages ? 'wf-spin' : undefined} />
                                    </button>
                                    {model ? (
                                        <button
                                            type="button"
                                            className="wf-icon-btn wf-entry-refresh-btn"
                                            title={t('common.close')}
                                            aria-label={t('common.close')}
                                            onClick={() => setPickerOpen(false)}
                                        >
                                            <CloseIcon size={15} />
                                        </button>
                                    ) : null}
                                </div>
                            </div>

                            <div className="wf-entry-catalog">
                                <PackageSelectorContent {...pickerProps} currentPath={model?.packageDir} />
                            </div>

                            {!model && error ? (
                                <Text size={200} style={{ color: '#EF4444' }}>
                                    {error.slice(0, 200)}
                                </Text>
                            ) : null}
                        </div>
                    </div>
                ) : null}

            </FluentProvider>
        </div>
    );
}
