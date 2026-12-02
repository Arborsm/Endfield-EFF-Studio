/** Warfarin + Nahida context-sensitive floating inspector drawer for all 7 dock tabs. */
import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button, Spinner, Text } from '@fluentui/react-components';
import { PillToggle } from '../../components/StudioPrimitives';
import {
    ChevronDownIcon,
    ChevronRightIcon,
    CloseIcon,
    FolderIcon,
    PlusIcon,
    RotateCcwIcon,
    SaveIcon,
    SearchIcon,
    TrashIcon,
} from '../../components/Icons';
import type { ClipInfo } from '../../viewer/animation';
import type { CameraPreset } from '../../viewer/EffScene';
import { DEFAULT_SHADING_CONFIG, type EffShadingConfig } from '../../viewer/effToonMaterial';
import { FEATURED_EXPRESSIONS } from '../../viewer/faceRig';
import { resolveCharacterLighting } from '../../viewer/data/efmiLighting';
import {
    BACKDROP_PRESETS,
    type FeaturedClipGroup,
    type PackageModel,
    type TogglePreset,
    type ViewerTab,
} from './types';

function SectionTitle({ children }: { children: string }) {
    return (
        <div className="wf-section-heading"
            style={{
                fontSize: 11,
                fontWeight: 700,
                letterSpacing: '0.03em',
                opacity: 0.62,
                marginTop: 8,
                marginBottom: 4,
            }}
        >
            {children}
        </div>
    );
}

function ToggleRow({
    label,
    checked,
    onChange,
    darkGlass,
    disabled,
}: {
    label: string;
    checked: boolean;
    onChange: (next: boolean) => void;
    darkGlass: boolean;
    disabled?: boolean;
}) {
    return (
        <div className="wf-toggle-row"
            style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 8,
                padding: '3.5px 0',
                opacity: disabled ? 0.45 : 1,
                pointerEvents: disabled ? 'none' : undefined,
            }}
        >
            <span style={{ fontSize: 12.5, fontWeight: 500 }}>{label}</span>
            <PillToggle checked={checked} onChange={onChange} dark={darkGlass} label={label} />
        </div>
    );
}

function SliderRow({
    label,
    value,
    min,
    max,
    step,
    suffix = '',
    onChange,
}: {
    label: string;
    value: number;
    min: number;
    max: number;
    step: number;
    suffix?: string;
    onChange: (val: number) => void;
}) {
    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 3, padding: '3.5px 0' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11.5 }}>
                <span style={{ opacity: 0.8 }}>{label}</span>
                <span style={{ fontFamily: 'Consolas, monospace', fontWeight: 600 }}>
                    {Number.isInteger(step) ? Math.round(value) : value.toFixed(step < 0.01 ? 3 : 2)}
                    {suffix}
                </span>
            </div>
            <input
                type="range"
                className="wf-range"
                aria-label={label}
                min={min}
                max={max}
                step={step}
                value={value}
                onChange={(e) => onChange(Number(e.target.value))}
            />
        </div>
    );
}

function formatSwitchLabel(raw: string): string {
    const clean = raw.replace(/^EFMI_/i, '').replace(/swapkey/i, 'Swap ');
    return clean.replace(/_/g, ' ').trim();
}

function clipBucket(clip: ClipInfo): string {
    const n = `${clip.source} ${clip.name}`.toLowerCase();
    if (n.includes('idle') || n.includes('relax') || n.includes('sit')) return 'idle';
    if (n.includes('run') || n.includes('walk') || n.includes('sprint') || n.includes('jump')) return 'move';
    if (n.includes('battle') || n.includes('skill') || n.includes('ult') || n.includes('attack')) return 'combat';
    if (n.includes('ui') || n.includes('gacha') || n.includes('menu') || n.includes('overview')) return 'ui';
    return 'other';
}

export function ViewerPanels({
    activeTab,
    darkGlass,
    model,
    variables,
    partVisibility,
    onSetVariable,
    onPreviewVariable,
    onResetVariables,
    onSaveStateIni,
    savingStateIni,
    presets,
    onSavePreset,
    onApplyPreset,
    onDeletePreset,
    onTogglePart,
    onShowAllParts,
    onOpenPicker,
    onPickFolder,
    clips,
    featuredGroups,
    useCameraTracks,onCameraTracks,potential,onPotential,hasPotential,


    selectedClip,
    autoPlayDefaultClip,
    onToggleAutoPlayDefaultClip,
    matchedCharacter,
    animOffline,
    loadingClips,
    loadingClipFile,
    clipStatus,
    onSelectAndPlayClip,
    onStopClip,
    faceEmotionNames,
    selectedExpression,
    onSelectExpression,
    autoBlink,
    onToggleAutoBlink,
    followClipFace,
    onToggleFollowClipFace,
    morphNames,
    morphValues,
    onChangeMorph,
    onResetMorphs,
    backdropId,
    customBg,
    showFloorRings,
    showGroundShadow,
    showGrid,
    onSelectBackdrop,
    onCustomBgChange,
    onToggleFloorRings,
    onToggleGroundShadow,
    onToggleGrid,
    shading,
    onChangeShading,
    onResetShading,
    onChangeMaxTexSize,
    fov,
    onChangeFov,
    turntable,
    turntableSpeed,
    onToggleTurntable,
    onChangeTurntableSpeed,
    cameraFrozen, onCameraFreeze,
    cameraLocked,
    onToggleCameraLock,
    onCameraPreset,
    onFitView,
    onScreenshotHiRes,
    onClose,
}: {
    activeTab: ViewerTab;
    darkGlass: boolean;
    model: PackageModel | null;
    variables: Record<string, number>;
    partVisibility: Record<string, boolean>;
    onSetVariable: (variable: string, value: number) => void;
    onPreviewVariable: (variable: string | null, value?: number) => void;
    onResetVariables: () => void;
    onSaveStateIni: () => void;
    savingStateIni: boolean;
    presets: TogglePreset[];
    onSavePreset: (name: string) => void;
    onApplyPreset: (preset: TogglePreset) => void;
    onDeletePreset: (id: string) => void;
    onTogglePart: (partName: string, visible: boolean) => void;
    onShowAllParts: (visible: boolean) => void;
    onOpenPicker: () => void;
    onPickFolder: () => void;
    clips: ClipInfo[];
    featuredGroups: FeaturedClipGroup[];
    useCameraTracks:boolean;onCameraTracks:(v:boolean)=>void;potential:boolean;onPotential:(v:boolean)=>void;hasPotential:boolean;
    autoPlayDefaultClip: boolean;
    onToggleAutoPlayDefaultClip: (val: boolean) => void;
    matchedCharacter: string;
    animOffline?: boolean | null;
    loadingClips?: boolean;
    selectedClip: string;
    loadingClipFile: string;
    clipStatus: string;
    onSelectAndPlayClip: (clipFile: string) => void;
    onStopClip: () => void;
    faceEmotionNames: string[];
    selectedExpression: string | null;
    onSelectExpression: (name: string | null) => void;
    autoBlink: boolean;
    onToggleAutoBlink: (val: boolean) => void;
    followClipFace: boolean;
    onToggleFollowClipFace: (val: boolean) => void;
    morphNames: string[];
    morphValues: Record<string, number>;
    onChangeMorph: (name: string, val: number) => void;
    onResetMorphs: () => void;
    backdropId: string;
    customBg: string;
    showFloorRings: boolean;
    showGroundShadow: boolean;
    showGrid: boolean;
    onSelectBackdrop: (id: string) => void;
    onCustomBgChange: (color: string) => void;
    onToggleFloorRings: (val: boolean) => void;
    onToggleGroundShadow: (val: boolean) => void;
    onToggleGrid: (val: boolean) => void;
    shading: EffShadingConfig;
    onChangeShading: (patch: Partial<EffShadingConfig>) => void;
    onResetShading: () => void;
    onChangeMaxTexSize: (maxSize: number) => void;
    fov: number;
    onChangeFov: (fov: number) => void;
    turntable: boolean;
    turntableSpeed: number;
    onToggleTurntable: (val: boolean) => void;
    onChangeTurntableSpeed: (speed: number) => void;
    cameraFrozen: boolean;
    onCameraFreeze: (value:boolean) => void;
    cameraLocked: boolean;
    onToggleCameraLock: (val: boolean) => void;
    onCameraPreset: (preset: CameraPreset) => void;
    onFitView: () => void;
    onScreenshotHiRes: () => void;
    onClose: () => void;
}) {
    const { t, i18n } = useTranslation();
    const [clipViewMode, setClipViewMode] = useState<'featured' | 'all'>('featured');
    const [clipSearch, setClipSearch] = useState('');
    const [clipCategory, setClipCategory] = useState<string>('all');
    const [collapsedAnimGroups, setCollapsedAnimGroups] = useState<Record<string, boolean>>({});
    const [exprViewMode, setExprViewMode] = useState<'featured' | 'all'>('featured');
    const [exprSearch, setExprSearch] = useState('');
    const [partSearch, setPartSearch] = useState('');
    const drag = useRef<{id:number; x:number; y:number} | null>(null);
    const [position,setPosition] = useState<{left:number;top:number} | null>(null);
    const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>({});
    const [presetDraft, setPresetDraft] = useState('');

    const filteredFeaturedGroups = useMemo(() => {
        const q = clipSearch.trim().toLowerCase();
        return featuredGroups
            .map((grp) => ({
                ...grp,
                items: grp.items.filter(
                    (it) =>
                        !q ||
                        it.name.toLowerCase().includes(q) ||
                        t(it.labelKey, it.name).toLowerCase().includes(q),
                ),
            }))
            .filter((g) => g.items.length > 0);
    }, [featuredGroups, clipSearch, t]);

    const featuredExprList = useMemo(() => {
        const available = new Set(faceEmotionNames);
        const q = exprSearch.trim().toLowerCase();
        const isEn = i18n.language.startsWith('en');
        return FEATURED_EXPRESSIONS.filter((meta) => available.size === 0 || available.has(meta.id))
            .map((meta) => ({
                id: meta.id,
                label: t(meta.labelKey, isEn ? meta.fallbackEn : meta.fallbackZh),
            }))
            .filter((item) => !q || item.label.toLowerCase().includes(q) || item.id.toLowerCase().includes(q));
    }, [faceEmotionNames, exprSearch, t, i18n.language]);

    const allExprList = useMemo(() => {
        const metaMap = new Map(FEATURED_EXPRESSIONS.map((m) => [m.id, m]));
        const isEn = i18n.language.startsWith('en');
        const q = exprSearch.trim().toLowerCase();
        return faceEmotionNames
            .map((id) => {
                const meta = metaMap.get(id);
                return {
                    id,
                    label: meta ? t(meta.labelKey, isEn ? meta.fallbackEn : meta.fallbackZh) : id,
                };
            })
            .filter((item) => !q || item.label.toLowerCase().includes(q) || item.id.toLowerCase().includes(q));
    }, [faceEmotionNames, exprSearch, t, i18n.language]);

    const filteredClips = useMemo(() => {
        const q = clipSearch.trim().toLowerCase();
        return clips.filter((c) => {
            if (clipCategory !== 'all' && clipBucket(c) !== clipCategory) return false;
            if (q && !c.name.toLowerCase().includes(q)) return false;
            return true;
        });
    }, [clips, clipSearch, clipCategory]);

    const switchGroups = useMemo(() => {
        if (model?.switchGroups?.length) return model.switchGroups;
        return (model?.keySwitches ?? [])
            .filter((sw) => sw.variable)
            .map((sw) => ({
                variable: sw.variable,
                name: sw.variable.replace(/^\$/, ''),
                label: sw.label || sw.section,
                key: sw.key,
                type: sw.type,
                defaultValue: sw.values[0] ?? 0,
                currentValue: sw.values[0] ?? 0,
                values: sw.values,
                valuePartCounts: {} as Record<string, number>,
            }));
    }, [model]);

    const hasSwitchesOrShapes = switchGroups.length > 0 || (model?.shapeControls?.length ?? 0) > 0;
    const [modelSubTab, setModelSubTab] = useState<'switches' | 'parts'>(() =>
        hasSwitchesOrShapes ? 'switches' : 'parts',
    );
    useEffect(() => {
        setModelSubTab(hasSwitchesOrShapes ? 'switches' : 'parts');
    }, [model?.id, hasSwitchesOrShapes]);

    const partGroups = useMemo(() => {
        const q = partSearch.trim().toLowerCase();
        if (model?.partGroups?.length) {
            return model.partGroups
                .map((grp) => ({
                    ...grp,
                    parts: grp.parts.filter(
                        (p) =>
                            !q ||
                            p.name.toLowerCase().includes(q) ||
                            p.displayName.toLowerCase().includes(q) ||
                            grp.label.toLowerCase().includes(q),
                    ),
                }))
                .filter((g) => g.parts.length > 0);
        }
        const names = Object.keys(model?.parts ?? {}).filter(
            (n) => !q || n.toLowerCase().includes(q),
        );
        return names.length
            ? [{ key: 'all', label: t('viewer.parts', 'Parts'), parts: names.map((n) => ({ name: n, displayName: n.replace(/^Part/, '') })) }]
            : [];
    }, [model, partSearch, t]);

    const tabTitleKey: Record<ViewerTab, string> = {
        animation: 'viewer.dock.animation',
        model: 'viewer.dock.model',
        backdrop: 'viewer.dock.backdrop',
        voice: 'viewer.voiceMenu',
        expression: 'viewer.dock.expression',
        shading: 'viewer.dock.shading',
        lighting: 'viewer.dock.lighting',
        camera: 'viewer.dock.camera',
    };

    const tabFallbacks: Record<ViewerTab, string> = {
        animation: '动画',
        model: '模型',
        backdrop: '背景',
        voice: i18n.language.startsWith('zh')?'游戏语音':'Game voice',
        expression: '表情',
        shading: '着色',
        lighting: '环境光',
        camera: '摄影',
    };

    return (
        <aside data-panel={activeTab} aria-label={t(tabTitleKey[activeTab], tabFallbacks[activeTab])}
            style={position ? {left:`clamp(0px, ${position.left}px, 100% - var(--wf-panel-width))`,top:position.top,right:'auto',transform:'none'} : undefined}
            className={`${darkGlass ? 'wf-glass-dark' : 'wf-glass'} wf-panel wf-panel-${activeTab === 'animation' ? 'left' : 'right'}`}>
            <div className="wf-panel-title"
                onPointerDown={event=>{
                    if(event.button!==0 || (event.target as Element).closest('button'))return;
                    const box=event.currentTarget.parentElement!.getBoundingClientRect();
                    drag.current={id:event.pointerId,x:event.clientX-box.left,y:event.clientY-box.top};
                    event.currentTarget.setPointerCapture(event.pointerId);
                }}
                onPointerMove={event=>{
                    const held=drag.current;
                    if(!held || held.id!==event.pointerId)return;
                    const panel=event.currentTarget.parentElement!;
                    const bounds=panel.offsetParent?.getBoundingClientRect();
                    if(!bounds)return;
                    setPosition({left:Math.max(0,Math.min(bounds.width-panel.offsetWidth,event.clientX-bounds.left-held.x)),
                        top:Math.max(0,Math.min(bounds.height-panel.offsetHeight,event.clientY-bounds.top-held.y))});
                }}
                onLostPointerCapture={()=>{drag.current=null;}}
                style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    paddingBottom: 6,
                    touchAction:'none', userSelect:'none', cursor:'grab',
                    borderBottom: '1px solid rgba(128,140,160,0.18)',
                    flexShrink: 0,
                }}
            >
                <span style={{ fontSize: 13, fontWeight: 700 }}>
                    {t(tabTitleKey[activeTab], tabFallbacks[activeTab])}
                </span>
                <button type="button" className="wf-icon-btn" onClick={onClose} aria-label={t('common.close')}>
                    <CloseIcon size={14} />
                </button>
            </div>

            <div className={activeTab === 'animation' ? 'wf-animation-content' : undefined} style={{ overflowY: 'auto', paddingRight: 3, display: 'flex', flexDirection: 'column', gap: 4 }}>
                {activeTab === 'shading' ? (
                    <>
                        <SectionTitle>{t('viewer.shading.sectionShading', '着色')}</SectionTitle>
                        <ToggleRow label={t('viewer.shading.toon', '卡通着色')} checked={shading.toonEnabled} onChange={(v) => onChangeShading({ toonEnabled: v })} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.shading.toneMapping', '色调映射 (Filmic)')} checked={shading.toneMapping} onChange={(v) => onChangeShading({ toneMapping: v })} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.shading.saturationLift', '饱和度提升')} checked={shading.saturationLift} onChange={(v) => onChangeShading({ saturationLift: v })} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.shading.outline', '描边')} checked={shading.outlineEnabled} onChange={(v) => onChangeShading({ outlineEnabled: v })} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.shading.ramp', '光照贴图 Ramp')} checked={shading.useRamp} onChange={(v) => onChangeShading({ useRamp: v })} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.shading.lightMap', 'PBR 光照遮罩')} checked={shading.useLightMap} onChange={(v) => onChangeShading({ useLightMap: v })} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.shading.normalMap', '表面细节法线')} checked={shading.useNormalMap} onChange={(v) => onChangeShading({ useNormalMap: v })} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.shading.hairHighlight', '头发高光')} checked={shading.useHairHighlight} onChange={(v) => onChangeShading({ useHairHighlight: v })} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.shading.eyeThroughHair', '眼睛透过头发')} checked={shading.eyeThroughHair} onChange={(v) => onChangeShading({ eyeThroughHair: v })} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.shading.sdf', '面部 SDF 阴影')} checked={shading.useSdf} onChange={(v) => onChangeShading({ useSdf: v })} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.shading.specular', '表面高光')} checked={shading.specularEnabled} onChange={(v) => onChangeShading({ specularEnabled: v })} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.shading.emission', '自发光')} checked={shading.useEmission} onChange={(v) => onChangeShading({ useEmission: v })} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.shading.wireframe', '网格线框')} checked={shading.wireframe} onChange={(v) => onChangeShading({ wireframe: v })} darkGlass={darkGlass} />

                        <SectionTitle>{t('viewer.shading.sectionLighting', '光照')}</SectionTitle>
                        <ToggleRow label={t('viewer.shading.rim', '轮廓光')} checked={shading.rimEnabled} onChange={(v) => onChangeShading({ rimEnabled: v })} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.shading.lockLight', '固定光源')} checked={shading.lockLight} onChange={(v) => onChangeShading({ lockLight: v })} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.shading.groundShadow', '地面阴影')} checked={showGroundShadow} onChange={onToggleGroundShadow} darkGlass={darkGlass} />

                        <SectionTitle>{t('viewer.shading.texResolution', '贴图清晰度')}</SectionTitle>
                        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 5 }}>
                            {[
                                { val: 0, label: '原画质' },
                                { val: 4096, label: '最高 4K' },
                                { val: 2048, label: '省显存（2K）' },
                            ].map((opt) => (
                                <Button
                                    key={opt.val}
                                    size="small"
                                    appearance={shading.maxTextureSize === opt.val ? 'primary' : 'secondary'}
                                    onClick={() => onChangeMaxTexSize(opt.val)}
                                >
                                    {opt.label}
                                </Button>
                            ))}
                        </div>

                        <SectionTitle>{t('viewer.shading.sectionFine', '参数微调')}</SectionTitle>
                        <SliderRow label={t('viewer.shading.exposure', '曝光度')} value={shading.exposure} min={0.5} max={1.8} step={0.02} onChange={(v) => onChangeShading({ exposure: v })} />
                        <SliderRow label={t('viewer.shading.brightness', '主光亮度')} value={shading.brightness} min={0.5} max={3.5} step={0.05} onChange={(v) => onChangeShading({ brightness: v })} />
                        <SliderRow label={t('viewer.shading.shadowBrightness', '阴影亮度')} value={shading.shadowBrightness} min={0.1} max={1.2} step={0.05} onChange={(v) => onChangeShading({ shadowBrightness: v })} />
                        <SliderRow label={t('viewer.shading.softness', '阴影柔和度')} value={shading.softness} min={0} max={0.3} step={0.005} onChange={(v) => onChangeShading({ softness: v })} />
                        <SliderRow label={t('viewer.shading.lightArea', '光照覆盖范围')} value={shading.lightArea} min={-0.3} max={0.9} step={0.01} onChange={(v) => onChangeShading({ lightArea: v })} />
                        <SliderRow label={t('viewer.shading.outlineWidth', '描边宽度')} value={shading.outlineWidth} min={0} max={1.0} step={0.02} onChange={(v) => onChangeShading({ outlineWidth: v })} />
                        <SliderRow label={t('viewer.shading.outlineBrightness', '描边亮度')} value={shading.outlineBrightness} min={0.05} max={1.0} step={0.02} onChange={(v) => onChangeShading({ outlineBrightness: v })} />
                        <SliderRow label={t('viewer.shading.specularStrength', '高光强度')} value={shading.specularStrength} min={0} max={2.5} step={0.05} onChange={(v) => onChangeShading({ specularStrength: v })} />
                        <SliderRow label={t('viewer.shading.rimStrength', '轮廓光强度')} value={shading.rimStrength} min={0} max={2.5} step={0.05} onChange={(v) => onChangeShading({ rimStrength: v })} />
                        <SliderRow label={t('viewer.shading.emissionStrength', '自发光强度')} value={shading.emissionStrength} min={0} max={3.0} step={0.1} onChange={(v) => onChangeShading({ emissionStrength: v })} />

                        <Button size="small" icon={<RotateCcwIcon size={13} />} style={{ marginTop: 6 }} onClick={onResetShading}>
                            {t('viewer.resetDefaults', '恢复默认')}
                        </Button>
                    </>
                ) : null}

                {activeTab === 'lighting' ? (
                    <>
                        <SectionTitle>{t('viewer.lighting.direction', '方向与强度')}</SectionTitle>
                        <ToggleRow label={t('viewer.shading.lockLight', '固定光源')} checked={shading.lockLight} onChange={(v) => onChangeShading({ lockLight: v })} darkGlass={darkGlass} />
                        <SliderRow label={t('viewer.lighting.yaw', '水平角度 (Yaw)')} value={Math.abs(shading.lightYaw) <= 180 ? shading.lightYaw : ((shading.lightYaw + 540) % 360) - 180} min={-180} max={180} step={1} suffix="°" onChange={(v) => onChangeShading({ lightYaw: v })} />
                        <SliderRow label={t('viewer.lighting.pitch', '俯仰角度 (Pitch)')} value={shading.lightPitch} min={-30} max={85} step={1} suffix="°" onChange={(v) => onChangeShading({ lightPitch: v })} />
                        <SliderRow label={t('viewer.lighting.strength', '光照强度')} value={shading.strength} min={0.3} max={2.0} step={0.05} onChange={(v) => onChangeShading({ strength: v })} />
                        <SliderRow label={t('viewer.lighting.ambient', '环境光')} value={shading.ambient} min={0.1} max={1.2} step={0.02} onChange={(v) => onChangeShading({ ambient: v })} />

                        <SectionTitle>{t('viewer.lighting.presets', '预设光效')}</SectionTitle>
                        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
                            <Button
                                size="small"
                                onClick={() => {
                                    const charLight = resolveCharacterLighting(model?.actor);
                                    onChangeShading({
                                        lightYaw: charLight.yaw,
                                        lightPitch: charLight.pitch,
                                        strength: charLight.strength,
                                        ambient: charLight.ambient,
                                        brightness: DEFAULT_SHADING_CONFIG.brightness,
                                    });
                                }}
                            >
                                {t('viewer.lighting.presetChar', '角色官方光效')}
                            </Button>
                            <Button size="small" onClick={() => onChangeShading({ lightYaw: 28, lightPitch: 42, strength: 1.25, ambient: 0.62, brightness: 2.2 })}>
                                {t('viewer.lighting.presetStudio', '高亮棚拍')}
                            </Button>
                            <Button size="small" onClick={() => onChangeShading({ lightYaw: -75, lightPitch: 18, strength: 1.15, ambient: 0.36, brightness: 1.9 })}>
                                {t('viewer.lighting.presetSide', '侧逆轮廓')}
                            </Button>
                            <Button size="small" onClick={() => onChangeShading({ lightYaw: 0, lightPitch: 20, strength: 1.0, ambient: 0.72, brightness: 1.75 })}>
                                {t('viewer.lighting.presetFront', '正面柔光')}
                            </Button>
                        </div>
                    </>
                ) : null}

                {activeTab === 'model' ? (
                    <>
                        <div className="wf-model-pkg">
                            <span className="wf-model-pkg-name" title={model?.id || ''}>
                                {model?.id || '—'}
                            </span>
                            <button
                                type="button"
                                className="wf-model-mini-btn"
                                onClick={onPickFolder}
                                title={t('viewer.pickFolder', '选择文件夹…')}
                            >
                                <FolderIcon size={12} />
                            </button>
                            <button
                                type="button"
                                className="wf-model-mini-btn"
                                onClick={onOpenPicker}
                                title={t('viewer.switchPkg', '切换模组')}
                            >
                                {t('viewer.switchPkg', '切换模组')}
                            </button>
                        </div>

                        <div className="wf-model-tabs" role="tablist">
                            <button
                                type="button"
                                role="tab"
                                aria-pressed={modelSubTab === 'switches'}
                                aria-selected={modelSubTab === 'switches'}
                                onClick={() => setModelSubTab('switches')}
                            >
                                <span>{t('viewer.keySwitches', '按键开关')}</span>
                                <small>{switchGroups.length}</small>
                            </button>
                            <button
                                type="button"
                                role="tab"
                                aria-pressed={modelSubTab === 'parts'}
                                aria-selected={modelSubTab === 'parts'}
                                onClick={() => setModelSubTab('parts')}
                            >
                                <span>{t('viewer.parts', '部件')}</span>
                                <small>{Object.keys(model?.parts ?? {}).length}</small>
                            </button>
                        </div>

                        {modelSubTab === 'switches' ? (
                            <>
                                <div className="wf-model-scroll">
                                    {switchGroups.length ? (
                                        <div className="wf-switch-grid">
                                            {switchGroups.map((sw) => {
                                                const current = variables[sw.name] ?? sw.defaultValue ?? 0;
                                                const values = sw.values.length ? sw.values : [0, 1];
                                                const inlinePills = values.length <= 4;
                                                return (
                                                    <div
                                                        key={sw.name}
                                                        className="wf-switch-card"
                                                        onMouseLeave={() => onPreviewVariable(null)}
                                                    >
                                                        <div className="wf-switch-head">
                                                            <span
                                                                className="wf-switch-label"
                                                                title={`${sw.variable}${sw.key ? ` [${sw.key}]` : ''}`}
                                                            >
                                                                {formatSwitchLabel(sw.label)}
                                                            </span>
                                                            {sw.key ? (
                                                                <span className="wf-keycap">{sw.key}</span>
                                                            ) : null}
                                                        </div>

                                                        {inlinePills ? (
                                                            <div
                                                                className="wf-switch-track"
                                                                style={{ gridTemplateColumns: `repeat(${values.length}, minmax(0, 1fr))` }}
                                                            >
                                                                {values.map((val) => {
                                                                    const active = current === val;
                                                                    const pCount = sw.valuePartCounts?.[String(val)];
                                                                    return (
                                                                        <button
                                                                            key={val}
                                                                            type="button"
                                                                            className="wf-switch-pill"
                                                                            aria-pressed={active}
                                                                            onClick={() => {
                                                                                onPreviewVariable(null);
                                                                                onSetVariable(sw.variable, val);
                                                                            }}
                                                                            onMouseEnter={() => onPreviewVariable(sw.variable, val)}
                                                                            title={pCount ? `${val} · ${pCount} parts` : String(val)}
                                                                        >
                                                                            {val}
                                                                            {values.length <= 2 && pCount ? <small>({pCount})</small> : null}
                                                                        </button>
                                                                    );
                                                                })}
                                                            </div>
                                                        ) : (
                                                            <select
                                                                className="wf-select"
                                                                aria-label={formatSwitchLabel(sw.label)}
                                                                value={String(current)}
                                                                onChange={(e) => {
                                                                    onPreviewVariable(null);
                                                                    onSetVariable(sw.variable, Number(e.target.value));
                                                                }}
                                                            >
                                                                {values.map((val) => {
                                                                    const pCount = sw.valuePartCounts?.[String(val)];
                                                                    return (
                                                                        <option key={val} value={String(val)}>
                                                                            {`${val}${pCount ? ` (${pCount})` : ''}`}
                                                                        </option>
                                                                    );
                                                                })}
                                                            </select>
                                                        )}
                                                    </div>
                                                );
                                            })}
                                        </div>
                                    ) : (
                                        <div style={{ padding: '14px 4px', textAlign: 'center', fontSize: 12, color: 'var(--wf-muted)' }}>
                                            {t('viewer.noSwitches', '无按键开关')}
                                        </div>
                                    )}

                                    {model?.shapeControls?.length ? (
                                        <div>
                                            <SectionTitle>{t('viewer.shapeControls', '形态控制')}</SectionTitle>
                                            {model.shapeControls.map((sc) => {
                                                const vName = sc.variable.replace(/^\$/, '');
                                                return (
                                                    <SliderRow
                                                        key={sc.section}
                                                        label={sc.label || vName}
                                                        value={variables[vName] ?? 0}
                                                        min={Number(sc.min) || 0}
                                                        max={Number(sc.max) || 1}
                                                        step={0.05}
                                                        onChange={(val) => onSetVariable(sc.variable, val)}
                                                    />
                                                );
                                            })}
                                        </div>
                                    ) : null}

                                    {(presets.length > 0 || hasSwitchesOrShapes) ? (
                                        <div className="wf-preset-box">
                                            <form
                                                className="wf-preset-form"
                                                onSubmit={(e) => {
                                                    e.preventDefault();
                                                    if (presetDraft.trim()) {
                                                        onSavePreset(presetDraft.trim());
                                                        setPresetDraft('');
                                                    }
                                                }}
                                            >
                                                <input
                                                    type="text"
                                                    className="wf-preset-input"
                                                    placeholder={t('viewer.presetNamePlaceholder', '保存当前搭配为预设…')}
                                                    value={presetDraft}
                                                    onChange={(e) => setPresetDraft(e.target.value)}
                                                />
                                                <button
                                                    type="submit"
                                                    className="wf-preset-add"
                                                    disabled={!presetDraft.trim()}
                                                    aria-label={t('viewer.presetNamePlaceholder', '保存预设')}
                                                    title={t('viewer.presetNamePlaceholder', '保存预设')}
                                                >
                                                    <PlusIcon size={13} />
                                                </button>
                                            </form>
                                            {presets.length > 0 ? (
                                                <div className="wf-preset-chips">
                                                    {presets.map((pr) => (
                                                        <span key={pr.id} className="wf-preset-chip">
                                                            <button type="button" onClick={() => onApplyPreset(pr)}>
                                                                {pr.name}
                                                            </button>
                                                            <button
                                                                type="button"
                                                                aria-label={t('common.delete', '删除')}
                                                                onClick={() => onDeletePreset(pr.id)}
                                                            >
                                                                <TrashIcon size={10} />
                                                            </button>
                                                        </span>
                                                    ))}
                                                </div>
                                            ) : null}
                                        </div>
                                    ) : null}
                                </div>

                                <div className="wf-model-footer">
                                    <button
                                        type="button"
                                        className="wf-btn-ghost"
                                        onClick={onResetVariables}
                                        disabled={!model}
                                    >
                                        <RotateCcwIcon size={12} />
                                        <span>{t('viewer.resetSwitches', '重置开关')}</span>
                                    </button>
                                    <button
                                        type="button"
                                        className="wf-btn-primary"
                                        disabled={!model || savingStateIni || model.capabilities?.saveState === false}
                                        onClick={onSaveStateIni}
                                        title={t('viewer.saveStateHint', '写入 mod 目录 state.ini')}
                                    >
                                        <SaveIcon size={12} />
                                        <span>{t('viewer.saveState', '保存 state.ini')}</span>
                                    </button>
                                </div>
                            </>
                        ) : (
                            <>
                                <div className="wf-parts-toolbar">
                                    <label className="wf-parts-search">
                                        <SearchIcon size={12} className="wf-search-icon" />
                                        <input
                                            type="text"
                                            placeholder={t('viewer.searchParts', '过滤部件…')}
                                            value={partSearch}
                                            onChange={(e) => setPartSearch(e.target.value)}
                                        />
                                        {partSearch ? (
                                            <button
                                                type="button"
                                                className="wf-search-clear"
                                                aria-label={t('common.clear', '清除')}
                                                onClick={() => setPartSearch('')}
                                            >
                                                <CloseIcon size={11} />
                                            </button>
                                        ) : null}
                                    </label>
                                    <button type="button" className="wf-model-mini-btn" onClick={() => onShowAllParts(true)}>
                                        {t('viewer.showAll', '全显')}
                                    </button>
                                    <button type="button" className="wf-model-mini-btn" onClick={() => onShowAllParts(false)}>
                                        {t('viewer.hideAll', '全隐')}
                                    </button>
                                </div>

                                <div className="wf-model-scroll">
                                    {partGroups.map((grp) => {
                                        const isCollapsed = collapsedGroups[grp.key] ?? false;
                                        return (
                                            <div key={grp.key} className="wf-part-group">
                                                <button
                                                    type="button"
                                                    className="wf-part-group-head"
                                                    aria-expanded={!isCollapsed}
                                                    onClick={() => setCollapsedGroups((c) => ({ ...c, [grp.key]: !c[grp.key] }))}
                                                >
                                                    {isCollapsed ? <ChevronRightIcon size={12} /> : <ChevronDownIcon size={12} />}
                                                    <span style={{ flex: 1, textAlign: 'left', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                                        {grp.label}
                                                    </span>
                                                    <span className="wf-part-group-count">{grp.parts.length}</span>
                                                </button>
                                                {!isCollapsed ? (
                                                    <div style={{ padding: '2px 0 4px 4px', display: 'flex', flexDirection: 'column', gap: 1 }}>
                                                        {grp.parts.map((p) => {
                                                            const expr = model?.parts[p.name]?.visible;
                                                            return (
                                                                <div key={p.name} className="wf-part-row">
                                                                    <div style={{ minWidth: 0, flex: 1 }}>
                                                                        <div className="wf-part-name" title={p.name}>
                                                                            {p.displayName}
                                                                        </div>
                                                                        {expr && expr !== '1' ? (
                                                                            <div className="wf-part-expr" title={expr}>
                                                                                {expr}
                                                                            </div>
                                                                        ) : null}
                                                                    </div>
                                                                    <PillToggle
                                                                        checked={partVisibility[p.name] !== false}
                                                                        onChange={(vis) => onTogglePart(p.name, vis)}
                                                                        dark={darkGlass}
                                                                        label={p.displayName}
                                                                    />
                                                                </div>
                                                            );
                                                        })}
                                                    </div>
                                                ) : null}
                                            </div>
                                        );
                                    })}
                                </div>
                            </>
                        )}
                    </>
                ) : null}

                {activeTab === 'animation' ? (
                    <>
                        <ToggleRow label={t('viewer.cameraTracks')} checked={useCameraTracks} onChange={onCameraTracks} darkGlass={darkGlass}/>
                        {hasPotential && <ToggleRow label={t('viewer.potential')} checked={potential} onChange={onPotential} darkGlass={darkGlass}/>}
                        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 4, marginTop: 2 }}>
                            <button type="button" className="wf-segment" aria-pressed={clipViewMode === 'featured'} onClick={() => setClipViewMode('featured')}>
                                {t('viewer.anim.tabFeatured', '精选')}
                            </button>
                            <button type="button" className="wf-segment" aria-pressed={clipViewMode === 'all'} onClick={() => setClipViewMode('all')}>
                                {t('viewer.anim.all', '全部动画')}
                            </button>
                        </div>

                        <input className="wf-motion-search" aria-label={t('viewer.searchClips')}
                            placeholder={t('viewer.searchClips', '搜索动画…')}
                            value={clipSearch}
                            onChange={(e) => setClipSearch(e.target.value)}
                        />

                        {clipStatus ? (
                            <Text size={100} style={{ opacity: 0.72 }}>
                                {clipStatus}
                            </Text>
                        ) : null}

                        {clipViewMode === 'featured' ? (
                            <div className="wf-motion-list">
                                {filteredFeaturedGroups.length === 0 ? (
                                    loadingClips ? (
                                        <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 4px', opacity: 0.78 }}>
                                            <Spinner size="extra-tiny" />
                                            <Text size={200}>{t('viewer.loadingClipsList', '正在加载动作列表…')}</Text>
                                        </div>
                                    ) : (
                                        <Text size={200} style={{ opacity: 0.6, padding: '8px 2px' }}>
                                            {t('viewer.noClips', '当前角色暂无可用动作数据')}
                                        </Text>
                                    )
                                ) : (
                                    filteredFeaturedGroups.map((grp) => {
                                        const isCollapsed = collapsedAnimGroups[grp.id] ?? false;
                                        return (
                                            <div key={grp.id} className="wf-motion-group">
                                                <button
                                                    type="button" className="wf-motion-heading" aria-expanded={!isCollapsed}
                                                    onClick={() =>
                                                        setCollapsedAnimGroups((prev) => ({
                                                            ...prev,
                                                            [grp.id]: !prev[grp.id],
                                                        }))
                                                    }
                                                >
                                                    <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" aria-hidden="true">
                                                        <circle cx="8" cy="5" r="3"/><path d="M2.5 14c0-6.4 11-6.4 11 0"/>
                                                    </svg>
                                                    <span style={{ flex: 1, textAlign: 'left' }}>{t(grp.labelKey, grp.id)}</span>
                                                    <span style={{ opacity: 0.65, fontSize: 10.5 }}>{grp.items.length}</span>
                                                </button>
                                                {!isCollapsed
                                                    ? grp.items.map((item) => {
                                                          const active = item.file === selectedClip;
                                                          const isBusy = loadingClipFile === item.file;
                                                          const sizeText = item.bytes > 0 ? `${(item.bytes / 1000000).toFixed(1)} MB` : '';
                                                          return (
                                                              <button
                                                                  key={item.id}
                                                                  type="button"
                                                                  className="wf-option"
                                                                  aria-pressed={active}
                                                                  onClick={() => onSelectAndPlayClip(item.file)}
                                                                  title={item.name}
                                                              >
                                                                  <svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" aria-hidden="true"><path d="M3 2.4c0-.6.6-.9 1.1-.6l9 5.5c.5.3.5 1 0 1.3l-9 5.5c-.5.3-1.1 0-1.1-.6z"/></svg>
                                                                  <div style={{ flex: 1, minWidth: 0 }}>
                                                                      <div style={{ fontSize: 12.5, fontWeight: 600 }}>
                                                                          {t(item.labelKey, item.name)}
                                                                      </div>
                                                                      {sizeText ? (
                                                                          <div style={{ fontSize: 10.5, opacity: active ? 0.8 : 0.62 }}>
                                                                              {sizeText}
                                                                          </div>
                                                                      ) : null}
                                                                  </div>
                                                                  {isBusy ? <Spinner size="extra-tiny" /> : <span className="wf-cache-dot" data-cached={item.downloaded} title={t(item.downloaded ? 'viewer.cached' : 'viewer.onDemand')} />}
                                                              </button>
                                                          );
                                                      })
                                                    : null}
                                            </div>
                                        );
                                    })
                                )}
                            </div>
                        ) : (
                            <>
                                <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginTop: 2 }}>
                                    {[
                                        { id: 'all', label: t('viewer.clipAll', '全部') },
                                        { id: 'idle', label: t('viewer.clipIdle', '待机') },
                                        { id: 'move', label: t('viewer.clipMove', '移动') },
                                        { id: 'combat', label: t('viewer.clipCombat', '战斗') },
                                        { id: 'ui', label: t('viewer.clipUi', '展示') },
                                        { id: 'other', label: t('viewer.clipOther', '其他') },
                                    ].map((cat) => (
                                        <Button
                                            key={cat.id}
                                            size="small"
                                            appearance={clipCategory === cat.id ? 'primary' : 'subtle'}
                                            onClick={() => setClipCategory(cat.id)}
                                        >
                                            {cat.label}
                                        </Button>
                                    ))}
                                </div>
                                <div className="wf-motion-list wf-raw-list">
                                    {filteredClips.length === 0 ? (
                                        loadingClips ? (
                                            <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 4px', opacity: 0.78 }}>
                                                <Spinner size="extra-tiny" />
                                                <Text size={200}>{t('viewer.loadingClipsList', '正在加载动作列表…')}</Text>
                                            </div>
                                        ) : (
                                            <Text size={200} style={{ opacity: 0.6, padding: '8px 2px' }}>
                                                {t('viewer.noClips', '当前角色暂无可用动作数据')}
                                            </Text>
                                        )
                                    ) : (
                                        filteredClips.map((c) => {
                                            const active = c.file === selectedClip;
                                            const isBusy = loadingClipFile === c.file;
                                            const shortName = c.name.replace(/^A_actor_[a-z0-9]+_/, '');
                                            return (
                                                <button
                                                    key={c.file}
                                                    type="button"
                                                    className="wf-option"
                                                    aria-pressed={active}
                                                    onClick={() => onSelectAndPlayClip(c.file)}
                                                    style={{
                                                        textAlign: 'left',
                                                        padding: '6px 8px',

                                                        cursor: 'pointer',
                                                        display: 'flex',
                                                        alignItems: 'center',
                                                        gap: 6,
                                                    }}
                                                    title={c.name}
                                                >
                                                    <span
                                                        style={{
                                                            width: 6,
                                                            height: 6,
                                                            borderRadius: '50%',
                                                            background: c.downloaded ? '#10B981' : '#94A3B8',
                                                            flexShrink: 0,
                                                        }}
                                                        title={t(c.downloaded ? 'viewer.cached' : 'viewer.onDemand')}
                                                    />
                                                    <span
                                                        style={{
                                                            flex: 1,
                                                            fontSize: 12,
                                                            fontWeight: active ? 600 : 400,
                                                            overflow: 'hidden',
                                                            textOverflow: 'ellipsis',
                                                            whiteSpace: 'nowrap',
                                                        }}
                                                    >
                                                        {shortName}
                                                    </span>
                                                    {isBusy ? (
                                                        <Spinner size="extra-tiny" />
                                                    ) : (
                                                        <span style={{ fontSize: 10.5, opacity: 0.65, fontFamily: 'Consolas, monospace' }}>
                                                            {c.duration.toFixed(1)}s
                                                        </span>
                                                    )}
                                                </button>
                                            );
                                        })
                                    )}
                                </div>
                            </>
                        )}
                        <ToggleRow label={t('viewer.anim.autoPlayDefault')} checked={autoPlayDefaultClip} onChange={onToggleAutoPlayDefaultClip} darkGlass={darkGlass} />
                        <div className="wf-motion-footer">
                            <small style={{ display: 'inline-flex', alignItems: 'center', gap: 5, flexWrap: 'wrap' }}>
                                <span>{matchedCharacter || model?.actor} · {t('viewer.clipCount', {count:clips.length})}</span>
                                {animOffline !== null && animOffline !== undefined ? (
                                    <span style={{
                                        fontSize: 10,
                                        padding: '1px 5px',
                                        borderRadius: 4,
                                        fontWeight: 600,
                                        backgroundColor: animOffline ? 'rgba(16, 185, 129, 0.16)' : 'rgba(59, 130, 246, 0.15)',
                                        color: animOffline ? '#10B981' : '#3B82F6',
                                    }}>
                                        {animOffline ? t('viewer.anim.sourceLocal', '本地离线') : t('viewer.anim.sourceOnline', 'Warfarin 在线')}
                                    </span>
                                ) : null}
                            </small>
                            <Button size="small" onClick={onStopClip}>{t('viewer.resetPose')}</Button>
                        </div>
                    </>
                ) : null}


                {activeTab === 'expression' ? (
                    <>
                        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 4 }}>
                            <button type="button" className="wf-segment" aria-pressed={exprViewMode === 'featured'} onClick={() => setExprViewMode('featured')}>
                                {t('viewer.expr.featured', '精选')}
                            </button>
                            <button type="button" className="wf-segment" aria-pressed={exprViewMode === 'all'} onClick={() => setExprViewMode('all')}>
                                {t('viewer.expr.all', '全部表情')}
                            </button>
                        </div>

                        <input className="wf-motion-search" aria-label={t('viewer.expr.search')}
                            placeholder={t('viewer.expr.search', '搜索表情…')}
                            value={exprSearch}
                            onChange={(e) => setExprSearch(e.target.value)}
                            style={{ marginTop: 2 }}
                        />

                        {faceEmotionNames.length > 0 ? (
                            <div className="wf-expression-list">
                                <button
                                    type="button"
                                    className="wf-option"
                                    aria-pressed={selectedExpression === null}
                                    onClick={() => onSelectExpression(null)}
                                    style={{
                                        textAlign: 'left',
                                        padding: '7px 9px',

                                        cursor: 'pointer',
                                        fontSize: 12.5,
                                        fontWeight: 600,
                                    }}
                                >
                                    {t('viewer.expr.default', '默认')}
                                </button>
                                {(exprViewMode === 'featured' ? featuredExprList : allExprList).map((item) => {
                                    const active = selectedExpression === item.id;
                                    return (
                                        <button
                                            key={item.id}
                                            type="button"
                                            className="wf-option"
                                            aria-pressed={active}
                                            onClick={() => onSelectExpression(item.id)}
                                            style={{
                                                textAlign: 'left',
                                                padding: '6px 9px',

                                                cursor: 'pointer',
                                            }}
                                        >
                                            <div style={{ fontSize: 12.5, fontWeight: active ? 600 : 500 }}>{item.label}</div>
                                            <div style={{ fontSize: 10.5, opacity: active ? 0.8 : 0.58, fontFamily: 'Consolas, monospace' }}>
                                                {item.id}
                                            </div>
                                        </button>
                                    );
                                })}
                            </div>
                        ) : (
                            <Text size={200} style={{ opacity: 0.7, padding: '6px 0' }}>
                                {t('viewer.expr.noRig', '该角色暂未加载到面部骨骼表情数据。')}
                            </Text>
                        )}

                        <ToggleRow label={t('viewer.expr.autoBlink', '自动眨眼')} checked={autoBlink} onChange={onToggleAutoBlink} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.expr.followClip', '跟随动画表情')} checked={followClipFace} onChange={onToggleFollowClipFace} darkGlass={darkGlass} />

                        {morphNames.length > 0 ? (
                            <>
                                <SectionTitle>{t('viewer.expr.morphTargets', '顶点形变 (Morph)')}</SectionTitle>
                                <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                                    <Button size="small" icon={<RotateCcwIcon size={12} />} onClick={onResetMorphs}>
                                        {t('viewer.resetDefaults', '恢复默认')}
                                    </Button>
                                </div>
                                {morphNames.map((name) => (
                                    <SliderRow
                                        key={name}
                                        label={name}
                                        value={morphValues[name] ?? 0}
                                        min={0}
                                        max={1}
                                        step={0.02}
                                        onChange={(v) => onChangeMorph(name, v)}
                                    />
                                ))}
                            </>
                        ) : null}
                    </>
                ) : null}

                {activeTab === 'backdrop' ? (
                    <>
                        <SectionTitle>{t('viewer.backdrop.presets', '摄影棚背景')}</SectionTitle>
                        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
                            {BACKDROP_PRESETS.map((preset) => (
                                <button
                                    key={preset.id}
                                    type="button"
                                    className="wf-backdrop-opt"
                                    aria-pressed={backdropId === preset.id}
                                    onClick={() => onSelectBackdrop(preset.id)}
                                >
                                    <span
                                        style={{
                                            width: 16,
                                            height: 16,
                                            borderRadius: 4,
                                            background: preset.css,
                                            border: '1px solid var(--wf-edge-strong)',
                                            flexShrink: 0,
                                        }}
                                    />
                                    <span>{t(preset.labelKey, preset.fallback)}</span>
                                </button>
                            ))}
                        </div>

                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginTop: 6 }}>
                            <span style={{ fontSize: 12 }}>{t('viewer.backdrop.custom', '自定义纯色')}</span>
                            <input
                                type="color"
                                value={customBg}
                                onChange={(e) => onCustomBgChange(e.target.value)}
                                style={{ width: 32, height: 24, border: 'none', background: 'transparent', cursor: 'pointer' }}
                            />
                        </div>

                        <SectionTitle>{t('viewer.backdrop.stage', '地面与参考')}</SectionTitle>
                        <ToggleRow label={t('viewer.backdrop.floorRings', '摄影棚地面圆环')} checked={showFloorRings} onChange={onToggleFloorRings} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.shading.groundShadow', '地面阴影')} checked={showGroundShadow} onChange={onToggleGroundShadow} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.backdrop.grid', '空间网格')} checked={showGrid} onChange={onToggleGrid} darkGlass={darkGlass} />
                    </>
                ) : null}

                {activeTab === 'camera' ? (
                    <>
                        <Button size="small" onClick={onStopClip}>{t('viewer.resetPose')}</Button>
                        <SectionTitle>{t('viewer.camera.presets', '视角预设')}</SectionTitle>
                        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 6 }}>
                            {(
                                [
                                    ['full', 'viewer.camera.full', '全身'],
                                    ['upper', 'viewer.camera.upper', '半身'],
                                    ['face', 'viewer.camera.face', '特写'],
                                    ['back', 'viewer.camera.back', '背面'],
                                    ['left', 'viewer.camera.left', '左侧'],
                                    ['right', 'viewer.camera.right', '右侧'],
                                ] as Array<[CameraPreset, string, string]>
                            ).map(([preset, key, fb]) => (
                                <Button key={preset} size="small" onClick={() => onCameraPreset(preset)}>
                                    {t(key, fb)}
                                </Button>
                            ))}
                        </div>

                        <SectionTitle>{t('viewer.camera.lens', '镜头与控制')}</SectionTitle>
                        <SliderRow label="FOV" value={fov} min={10} max={80} step={1} suffix="°" onChange={onChangeFov} />
                        <ToggleRow label={t('viewer.camera.turntable', '自动旋转展示')} checked={turntable} onChange={onToggleTurntable} darkGlass={darkGlass} />
                        {turntable ? (
                            <SliderRow label={t('viewer.camera.turntableSpeed', '旋转速度')} value={turntableSpeed} min={0.1} max={2.0} step={0.1} onChange={onChangeTurntableSpeed} />
                        ) : null}
                        <ToggleRow label={t('viewer.freezeView')} checked={cameraFrozen} onChange={onCameraFreeze} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.dock.lockCamera', '锁定镜头')} checked={cameraLocked} onChange={onToggleCameraLock} darkGlass={darkGlass} />
                        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6, marginTop: 4 }}>
                            <Button size="small" icon={<RotateCcwIcon size={13} />} onClick={onFitView}>
                                {t('viewer.dock.resetView', '重置视角')}
                            </Button>
                            <Button size="small" onClick={onScreenshotHiRes}>
                                {t('viewer.screenshot2x', '2x 超清截图')}
                            </Button>
                        </div>
                    </>
                ) : null}
            </div>
        </aside>
    );
}
