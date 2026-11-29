/** Warfarin + Nahida context-sensitive floating inspector drawer for all 7 dock tabs. */
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button, Input, Spinner, Text } from '@fluentui/react-components';
import { PillToggle } from '../../components/StudioPrimitives';
import {
    ChevronDownIcon,
    ChevronRightIcon,
    CloseIcon,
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
        <div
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
        <div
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
    autoPlayDefaultClip,
    onToggleAutoPlayDefaultClip,
    matchedCharacter,
    selectedClip,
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
    autoPlayDefaultClip: boolean;
    onToggleAutoPlayDefaultClip: (val: boolean) => void;
    matchedCharacter: string;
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
                        t(it.labelKey, it.id).toLowerCase().includes(q),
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
        expression: 'viewer.dock.expression',
        shading: 'viewer.dock.shading',
        lighting: 'viewer.dock.lighting',
        camera: 'viewer.dock.camera',
    };

    const tabFallbacks: Record<ViewerTab, string> = {
        animation: '动画',
        model: '模型',
        backdrop: '背景',
        expression: '表情',
        shading: '着色',
        lighting: '环境光',
        camera: '摄影',
    };

    const panelWidth = activeTab === 'model' ? 324 : 292;

    return (
        <aside
            className={darkGlass ? 'wf-glass-dark' : 'wf-glass'}
            style={{
                position: 'absolute',
                top: 60,
                right: 16,
                width: panelWidth,
                maxHeight: 'calc(100% - 296px)',
                borderRadius: 14,
                padding: '12px 14px',
                display: 'flex',
                flexDirection: 'column',
                gap: 6,
                zIndex: 20,
                overflow: 'hidden',
                pointerEvents: 'auto',
            }}
        >
            <div
                style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    paddingBottom: 6,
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

            <div style={{ overflowY: 'auto', paddingRight: 3, display: 'flex', flexDirection: 'column', gap: 4 }}>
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
                                { val: 2048, label: '2K 快速' },
                                { val: 4096, label: '4K 高清' },
                                { val: 0, label: '原图' },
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
                        <SliderRow label={t('viewer.lighting.yaw', '水平角度 (Yaw)')} value={shading.lightYaw} min={-180} max={180} step={1} suffix="°" onChange={(v) => onChangeShading({ lightYaw: v })} />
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
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
                            <Text size={200} weight="semibold" style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                {model?.id || '—'}
                            </Text>
                            <Button size="small" onClick={onPickFolder}>
                                {t('viewer.pickFolderShort', '浏览')}
                            </Button>
                            <Button size="small" onClick={onOpenPicker}>
                                {t('viewer.switchPkg', '切换')}
                            </Button>
                        </div>

                        {/* Presets & State Persistence */}
                        <div style={{ display: 'flex', gap: 4, alignItems: 'center', marginBottom: 4 }}>
                            <Button
                                size="small"
                                appearance="primary"
                                icon={<SaveIcon size={12} />}
                                disabled={!model || savingStateIni}
                                onClick={onSaveStateIni}
                                title={t('viewer.saveStateHint', '写入 mod 目录 state.ini')}
                            >
                                {t('viewer.saveState', '保存 state.ini')}
                            </Button>
                            <Button size="small" icon={<RotateCcwIcon size={12} />} onClick={onResetVariables}>
                                {t('viewer.resetSwitches', '重置')}
                            </Button>
                        </div>

                        {presets.length > 0 || model ? (
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginBottom: 4 }}>
                                <div style={{ display: 'flex', gap: 4 }}>
                                    <Input
                                        size="small"
                                        style={{ flex: 1 }}
                                        placeholder={t('viewer.presetNamePlaceholder', '保存当前搭配为预设…')}
                                        value={presetDraft}
                                        onChange={(e) => setPresetDraft(e.target.value)}
                                    />
                                    <Button
                                        size="small"
                                        icon={<PlusIcon size={12} />}
                                        disabled={!presetDraft.trim()}
                                        onClick={() => {
                                            if (presetDraft.trim()) {
                                                onSavePreset(presetDraft.trim());
                                                setPresetDraft('');
                                            }
                                        }}
                                    />
                                </div>
                                {presets.length > 0 ? (
                                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                                        {presets.map((pr) => (
                                            <div
                                                key={pr.id}
                                                style={{
                                                    display: 'inline-flex',
                                                    alignItems: 'center',
                                                    gap: 3,
                                                    padding: '2px 6px',
                                                    borderRadius: 6,
                                                    background: 'rgba(128,140,160,0.16)',
                                                    fontSize: 11,
                                                }}
                                            >
                                                <button
                                                    type="button"
                                                    onClick={() => onApplyPreset(pr)}
                                                    style={{ border: 'none', background: 'transparent', color: 'inherit', cursor: 'pointer', padding: 0, fontSize: 11, fontWeight: 600 }}
                                                >
                                                    {pr.name}
                                                </button>
                                                <button
                                                    type="button"
                                                    onClick={() => onDeletePreset(pr.id)}
                                                    style={{ border: 'none', background: 'transparent', color: 'inherit', cursor: 'pointer', padding: 0, opacity: 0.6, display: 'inline-flex' }}
                                                >
                                                    <TrashIcon size={10} />
                                                </button>
                                            </div>
                                        ))}
                                    </div>
                                ) : null}
                            </div>
                        ) : null}

                        {/* Nahida-style 2-column switch grid */}
                        <SectionTitle>
                            {`${t('viewer.keySwitches', '部件切换')} (${switchGroups.length})`}
                        </SectionTitle>
                        {switchGroups.length ? (
                            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
                                {switchGroups.map((sw) => {
                                    const current = variables[sw.name] ?? sw.defaultValue ?? 0;
                                    const values = sw.values.length ? sw.values : [0, 1];
                                    const isBinary = values.length === 2;
                                    return (
                                        <div
                                            key={sw.name}
                                            onMouseLeave={() => onPreviewVariable(null)}
                                            style={{
                                                borderRadius: 8,
                                                padding: '6px 7px',
                                                border: '1px solid rgba(128,140,160,0.22)',
                                                background: 'rgba(128,140,160,0.08)',
                                                display: 'flex',
                                                flexDirection: 'column',
                                                gap: 4,
                                            }}
                                        >
                                            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 4 }}>
                                                <span
                                                    title={`${sw.variable}${sw.key ? ` [${sw.key}]` : ''}`}
                                                    style={{
                                                        fontSize: 11.5,
                                                        fontWeight: 600,
                                                        overflow: 'hidden',
                                                        textOverflow: 'ellipsis',
                                                        whiteSpace: 'nowrap',
                                                    }}
                                                >
                                                    {formatSwitchLabel(sw.label)}
                                                </span>
                                                {sw.key ? (
                                                    <span style={{ fontSize: 9.5, opacity: 0.65, fontFamily: 'Consolas, monospace', flexShrink: 0 }}>
                                                        {sw.key}
                                                    </span>
                                                ) : null}
                                            </div>

                                            {isBinary ? (
                                                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 3 }}>
                                                    {values.map((val) => {
                                                        const active = current === val;
                                                        const pCount = sw.valuePartCounts?.[String(val)];
                                                        return (
                                                            <button
                                                                key={val}
                                                                type="button"
                                                                onClick={() => {
                                                                    onPreviewVariable(null);
                                                                    onSetVariable(sw.variable, val);
                                                                }}
                                                                onMouseEnter={() => onPreviewVariable(sw.variable, val)}
                                                                style={{
                                                                    border: active ? '1px solid #2563EB' : '1px solid rgba(128,140,160,0.25)',
                                                                    background: active ? '#2563EB' : 'transparent',
                                                                    color: active ? '#FFFFFF' : 'inherit',
                                                                    borderRadius: 6,
                                                                    padding: '3px 4px',
                                                                    fontSize: 11,
                                                                    fontWeight: active ? 600 : 500,
                                                                    cursor: 'pointer',
                                                                }}
                                                                title={pCount ? `${pCount} parts` : undefined}
                                                            >
                                                                {val}
                                                                {pCount ? ` (${pCount})` : ''}
                                                            </button>
                                                        );
                                                    })}
                                                </div>
                                            ) : (
                                                <select
                                                    value={current}
                                                    onChange={(e) => {
                                                        onPreviewVariable(null);
                                                        onSetVariable(sw.variable, Number(e.target.value));
                                                    }}
                                                    style={{
                                                        width: '100%',
                                                        borderRadius: 6,
                                                        padding: '3px 6px',
                                                        fontSize: 11.5,
                                                        border: '1px solid rgba(128,140,160,0.3)',
                                                        background: darkGlass ? 'rgba(20, 24, 34, 0.85)' : 'rgba(255, 255, 255, 0.85)',
                                                        color: 'inherit',
                                                    }}
                                                >
                                                    {values.map((val) => {
                                                        const pCount = sw.valuePartCounts?.[String(val)];
                                                        return (
                                                            <option key={val} value={val}>
                                                                {val}
                                                                {pCount ? ` (${pCount} 部件)` : ''}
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
                            <Text size={200} style={{ opacity: 0.6 }}>
                                {t('viewer.noSwitches', '无按键变量')}
                            </Text>
                        )}

                        {model?.shapeControls?.length ? (
                            <>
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
                            </>
                        ) : null}

                        {/* Grouped Component / Part Tree */}
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginTop: 8 }}>
                            <SectionTitle>
                                {`${t('viewer.parts', '模型部件')} (${Object.keys(model?.parts ?? {}).length})`}
                            </SectionTitle>
                            <div style={{ display: 'flex', gap: 4 }}>
                                <Button size="small" appearance="subtle" onClick={() => onShowAllParts(true)}>
                                    {t('viewer.showAll', '全显')}
                                </Button>
                                <Button size="small" appearance="subtle" onClick={() => onShowAllParts(false)}>
                                    {t('viewer.hideAll', '全隐')}
                                </Button>
                            </div>
                        </div>
                        <Input
                            size="small"
                            contentBefore={<SearchIcon size={12} />}
                            placeholder={t('viewer.searchParts', '过滤部件…')}
                            value={partSearch}
                            onChange={(e) => setPartSearch(e.target.value)}
                            style={{ marginBottom: 4 }}
                        />
                        {partGroups.map((grp) => {
                            const isCollapsed = collapsedGroups[grp.key] ?? false;
                            return (
                                <div key={grp.key} style={{ marginBottom: 4 }}>
                                    <button
                                        type="button"
                                        onClick={() => setCollapsedGroups((c) => ({ ...c, [grp.key]: !c[grp.key] }))}
                                        style={{
                                            width: '100%',
                                            display: 'flex',
                                            alignItems: 'center',
                                            gap: 5,
                                            padding: '4px 6px',
                                            borderRadius: 6,
                                            border: 'none',
                                            background: 'rgba(128,140,160,0.12)',
                                            color: 'inherit',
                                            cursor: 'pointer',
                                            fontSize: 11.5,
                                            fontWeight: 600,
                                        }}
                                    >
                                        {isCollapsed ? <ChevronRightIcon size={12} /> : <ChevronDownIcon size={12} />}
                                        <span style={{ flex: 1, textAlign: 'left' }}>{grp.label}</span>
                                        <span style={{ opacity: 0.65, fontSize: 10.5 }}>{grp.parts.length}</span>
                                    </button>
                                    {!isCollapsed ? (
                                        <div style={{ paddingLeft: 6, paddingTop: 2 }}>
                                            {grp.parts.map((p) => {
                                                const expr = model?.parts[p.name]?.visible;
                                                return (
                                                    <div key={p.name} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6, padding: '2.5px 0' }}>
                                                        <div style={{ minWidth: 0, flex: 1 }}>
                                                            <div title={p.name} style={{ fontSize: 11.5, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                                                {p.displayName}
                                                            </div>
                                                            {expr && expr !== '1' ? (
                                                                <div style={{ fontSize: 10, opacity: 0.55, fontFamily: 'Consolas, monospace' }}>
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
                    </>
                ) : null}

                {activeTab === 'animation' ? (
                    <>
                        <ToggleRow
                            label={t('viewer.anim.autoPlayDefault', '加载后自动播放默认动作')}
                            checked={autoPlayDefaultClip}
                            onChange={onToggleAutoPlayDefaultClip}
                            darkGlass={darkGlass}
                        />
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6, marginTop: 2 }}>
                            <Text size={100} style={{ opacity: 0.72 }}>
                                {matchedCharacter || model?.actor || '—'} · {clips.length} 动作
                            </Text>
                            <Button size="small" appearance="subtle" onClick={onStopClip}>
                                {t('viewer.resetPose', 'T-Pose 复位')}
                            </Button>
                        </div>

                        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 4, marginTop: 2 }}>
                            <Button
                                size="small"
                                appearance={clipViewMode === 'featured' ? 'primary' : 'secondary'}
                                onClick={() => setClipViewMode('featured')}
                            >
                                {t('viewer.anim.tabFeatured', '精选')}
                            </Button>
                            <Button
                                size="small"
                                appearance={clipViewMode === 'all' ? 'primary' : 'secondary'}
                                onClick={() => setClipViewMode('all')}
                            >
                                {t('viewer.anim.all', '全部动画')}
                            </Button>
                        </div>

                        <Input
                            size="small"
                            contentBefore={<SearchIcon size={13} />}
                            placeholder={t('viewer.searchClips', '搜索动画…')}
                            value={clipSearch}
                            onChange={(e) => setClipSearch(e.target.value)}
                            style={{ marginTop: 2 }}
                        />

                        {clipStatus ? (
                            <Text size={100} style={{ opacity: 0.72 }}>
                                {clipStatus}
                            </Text>
                        ) : null}

                        {clipViewMode === 'featured' ? (
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, maxHeight: 330, overflowY: 'auto', marginTop: 4 }}>
                                {filteredFeaturedGroups.length === 0 ? (
                                    <Text size={200} style={{ opacity: 0.6, padding: '8px 2px' }}>
                                        {t('viewer.noClips', '当前角色暂无可用动作数据')}
                                    </Text>
                                ) : (
                                    filteredFeaturedGroups.map((grp) => {
                                        const isCollapsed = collapsedAnimGroups[grp.id] ?? false;
                                        return (
                                            <div key={grp.id} style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                                                <button
                                                    type="button"
                                                    onClick={() =>
                                                        setCollapsedAnimGroups((prev) => ({
                                                            ...prev,
                                                            [grp.id]: !prev[grp.id],
                                                        }))
                                                    }
                                                    style={{
                                                        width: '100%',
                                                        display: 'flex',
                                                        alignItems: 'center',
                                                        gap: 5,
                                                        padding: '4px 6px',
                                                        borderRadius: 6,
                                                        border: 'none',
                                                        background: 'rgba(128,140,160,0.12)',
                                                        color: 'inherit',
                                                        cursor: 'pointer',
                                                        fontSize: 11.5,
                                                        fontWeight: 600,
                                                    }}
                                                >
                                                    {isCollapsed ? <ChevronRightIcon size={12} /> : <ChevronDownIcon size={12} />}
                                                    <span style={{ flex: 1, textAlign: 'left' }}>{t(grp.labelKey, grp.id)}</span>
                                                    <span style={{ opacity: 0.65, fontSize: 10.5 }}>{grp.items.length}</span>
                                                </button>
                                                {!isCollapsed
                                                    ? grp.items.map((item) => {
                                                          const active = item.file === selectedClip;
                                                          const isBusy = loadingClipFile === item.file;
                                                          const sizeText = item.bytes > 0 ? `${(item.bytes / (1024 * 1024)).toFixed(1)} MB` : '';
                                                          return (
                                                              <button
                                                                  key={item.id}
                                                                  type="button"
                                                                  onClick={() => onSelectAndPlayClip(item.file)}
                                                                  title={item.name}
                                                                  style={{
                                                                      textAlign: 'left',
                                                                      padding: '7px 9px',
                                                                      borderRadius: 9,
                                                                      border: active
                                                                          ? '1px solid #2563EB'
                                                                          : '1px solid rgba(128,140,160,0.16)',
                                                                      background: active
                                                                          ? darkGlass
                                                                              ? '#2563EB'
                                                                              : '#111827'
                                                                          : 'rgba(128,140,160,0.06)',
                                                                      color: active ? '#FFFFFF' : 'inherit',
                                                                      cursor: 'pointer',
                                                                      display: 'flex',
                                                                      alignItems: 'center',
                                                                      gap: 8,
                                                                  }}
                                                              >
                                                                  <span
                                                                      style={{
                                                                          width: 6,
                                                                          height: 6,
                                                                          borderRadius: '50%',
                                                                          background: item.downloaded ? '#10B981' : '#94A3B8',
                                                                          flexShrink: 0,
                                                                      }}
                                                                  />
                                                                  <div style={{ flex: 1, minWidth: 0 }}>
                                                                      <div style={{ fontSize: 12.5, fontWeight: 600 }}>
                                                                          {t(item.labelKey, item.id)}
                                                                      </div>
                                                                      {sizeText ? (
                                                                          <div style={{ fontSize: 10.5, opacity: active ? 0.8 : 0.62 }}>
                                                                              {sizeText}
                                                                          </div>
                                                                      ) : null}
                                                                  </div>
                                                                  {isBusy ? <Spinner size="extra-tiny" /> : null}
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
                                <div style={{ display: 'flex', flexDirection: 'column', gap: 3, maxHeight: 280, overflowY: 'auto', marginTop: 4 }}>
                                    {filteredClips.length === 0 ? (
                                        <Text size={200} style={{ opacity: 0.6, padding: '8px 2px' }}>
                                            {t('viewer.noClips', '当前角色暂无可用动作数据')}
                                        </Text>
                                    ) : (
                                        filteredClips.map((c) => {
                                            const active = c.file === selectedClip;
                                            const isBusy = loadingClipFile === c.file;
                                            const shortName = c.name.replace(/^A_actor_[a-z0-9]+_/, '');
                                            return (
                                                <button
                                                    key={c.file}
                                                    type="button"
                                                    onClick={() => onSelectAndPlayClip(c.file)}
                                                    style={{
                                                        textAlign: 'left',
                                                        padding: '6px 8px',
                                                        borderRadius: 8,
                                                        border: active ? '1px solid #3B82F6' : '1px solid transparent',
                                                        background: active ? 'rgba(59, 130, 246, 0.16)' : 'transparent',
                                                        color: 'inherit',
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
                                                        title={c.downloaded ? 'Cached locally' : 'On-demand download'}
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
                    </>
                ) : null}

                {activeTab === 'expression' ? (
                    <>
                        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 4 }}>
                            <Button
                                size="small"
                                appearance={exprViewMode === 'featured' ? 'primary' : 'secondary'}
                                onClick={() => setExprViewMode('featured')}
                            >
                                {t('viewer.expr.featured', '精选')}
                            </Button>
                            <Button
                                size="small"
                                appearance={exprViewMode === 'all' ? 'primary' : 'secondary'}
                                onClick={() => setExprViewMode('all')}
                            >
                                {t('viewer.expr.all', '全部表情')}
                            </Button>
                        </div>

                        <Input
                            size="small"
                            contentBefore={<SearchIcon size={13} />}
                            placeholder={t('viewer.expr.search', '搜索表情…')}
                            value={exprSearch}
                            onChange={(e) => setExprSearch(e.target.value)}
                            style={{ marginTop: 2 }}
                        />

                        <ToggleRow label={t('viewer.expr.autoBlink', '自动眨眼')} checked={autoBlink} onChange={onToggleAutoBlink} darkGlass={darkGlass} />
                        <ToggleRow label={t('viewer.expr.followClip', '跟随动画表情')} checked={followClipFace} onChange={onToggleFollowClipFace} darkGlass={darkGlass} />

                        {faceEmotionNames.length > 0 ? (
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 3, maxHeight: 280, overflowY: 'auto', marginTop: 4 }}>
                                <button
                                    type="button"
                                    onClick={() => onSelectExpression(null)}
                                    style={{
                                        textAlign: 'left',
                                        padding: '7px 9px',
                                        borderRadius: 9,
                                        border: selectedExpression === null ? '1px solid #2563EB' : '1px solid rgba(128,140,160,0.16)',
                                        background: selectedExpression === null ? (darkGlass ? '#2563EB' : '#111827') : 'rgba(128,140,160,0.06)',
                                        color: selectedExpression === null ? '#FFFFFF' : 'inherit',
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
                                            onClick={() => onSelectExpression(item.id)}
                                            style={{
                                                textAlign: 'left',
                                                padding: '6px 9px',
                                                borderRadius: 9,
                                                border: active ? '1px solid #2563EB' : '1px solid transparent',
                                                background: active ? (darkGlass ? '#2563EB' : '#111827') : 'transparent',
                                                color: active ? '#FFFFFF' : 'inherit',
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
                                    onClick={() => onSelectBackdrop(preset.id)}
                                    style={{
                                        display: 'flex',
                                        alignItems: 'center',
                                        gap: 7,
                                        padding: '6px 8px',
                                        borderRadius: 8,
                                        border:
                                            backdropId === preset.id
                                                ? '1.5px solid #2563EB'
                                                : '1px solid rgba(128,140,160,0.28)',
                                        background: backdropId === preset.id ? 'rgba(37,99,235,0.12)' : 'transparent',
                                        color: 'inherit',
                                        cursor: 'pointer',
                                        fontSize: 12,
                                    }}
                                >
                                    <span
                                        style={{
                                            width: 16,
                                            height: 16,
                                            borderRadius: 4,
                                            background: preset.css,
                                            border: '1px solid rgba(128,140,160,0.4)',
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
                        <SliderRow label="FOV" value={fov} min={15} max={75} step={1} suffix="°" onChange={onChangeFov} />
                        <ToggleRow label={t('viewer.camera.turntable', '自动旋转展示')} checked={turntable} onChange={onToggleTurntable} darkGlass={darkGlass} />
                        {turntable ? (
                            <SliderRow label={t('viewer.camera.turntableSpeed', '旋转速度')} value={turntableSpeed} min={0.1} max={2.0} step={0.1} onChange={onChangeTurntableSpeed} />
                        ) : null}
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
