/**
 * Conversion workspace: PySide6 3-card deck parity (Source & Character,
 * Essential + Collapsible Advanced Options, Execution Deck with 8-stage
 * timeline & highlighted mini log) + left EFMI mod selector.
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
    makeStyles,
    Text,
    Button,
    Input,
    Spinner,
    ProgressBar,
    Checkbox,
    Select,
    Drawer,
    DrawerBody,
    DrawerHeader,
    DrawerHeaderTitle,
    Field,
} from '@fluentui/react-components';
import { useNavigate } from '@tanstack/react-router';
import { call } from '../../rpc/client';
import { studioFileUrl } from '../../files/studioFileUrl';
import { useJobStore } from '../../stores/jobStore';
import { useAppStore } from '../../stores/appStore';
import type { ConvertOptions, EfmiModEntry, InspectResult, ModProfile } from './types';
import { InspectPanel } from './InspectPanel';
import { ProfileEditor } from './ProfileEditor';
import { StudioCard, StatusPill, GoldButton, PageHeader, type PillTone } from '../../components/StudioPrimitives';
import {
    ChevronDownIcon,
    ChevronRightIcon,
    LogsIcon,
    PlayIcon,
    PlusIcon,
    RefreshIcon,
    SearchIcon,
    SlidersIcon,
    ViewerIcon,
    CloseIcon,
} from '../../components/Icons';

const PIPELINE_STAGES: Array<[string, string]> = [
    ['source', 'workspace.stage.source'],
    ['slotmap', 'workspace.stage.slotmap'],
    ['reconstruct', 'workspace.stage.reconstruct'],
    ['bones', 'workspace.stage.bones'],
    ['attach', 'workspace.stage.attach'],
    ['physics', 'workspace.stage.physics'],
    ['export', 'workspace.stage.export'],
    ['install', 'workspace.stage.install'],
];

const AVATAR_PALETTES = [
    ['#F59E0B', '#B45309'],
    ['#06B6D4', '#0E7490'],
    ['#8B5CF6', '#5B21B6'],
    ['#EC4899', '#9D174D'],
    ['#10B981', '#047857'],
    ['#3B82F6', '#1D4ED8'],
    ['#EF4444', '#991B1B'],
    ['#14B8A6', '#0F766E'],
];

interface CharEntry {
    id: string;
    display_name: string;
    internal: string;
    has_source?: boolean;
    icon?: { rootId: string; relativePath: string } | null;
}

const useStyles = makeStyles({
    layout: {
        display: 'grid',
        gridTemplateColumns: '268px 1fr',
        gap: '14px',
        alignItems: 'start',
    },
    modList: {
        display: 'flex',
        flexDirection: 'column',
        gap: '3px',
        maxHeight: 'calc(100vh - 190px)',
        overflow: 'auto',
        marginTop: '8px',
    },
    modItem: {
        padding: '8px 10px',
        borderRadius: '8px',
        cursor: 'pointer',
        border: '1px solid transparent',
        transition: 'background-color 0.12s ease, border-color 0.12s ease',
        ':hover': {
            backgroundColor: 'var(--studio-card-hover)',
        },
    },
    modItemActive: {
        backgroundColor: 'var(--studio-accent-soft)',
        border: '1px solid var(--studio-accent)',
    },
    deck: {
        display: 'flex',
        flexDirection: 'column',
        gap: '12px',
        minWidth: 0,
    },
    charStrip: {
        display: 'flex',
        alignItems: 'center',
        gap: '12px',
        paddingTop: '10px',
        borderTop: '1px solid var(--studio-border)',
        flexWrap: 'wrap',
    },
    essRow: {
        display: 'grid',
        gridTemplateColumns: '1fr 220px',
        gap: '12px',
        alignItems: 'end',
    },
    advGrid: {
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fill, minmax(175px, 1fr))',
        gap: '6px 14px',
        marginTop: '8px',
    },
    stageStrip: {
        display: 'grid',
        gridTemplateColumns: 'repeat(8, minmax(0, 1fr))',
        gap: '6px',
    },
    logBox: {
        backgroundColor: 'var(--studio-card-subtle)',
        border: '1px solid var(--studio-border)',
        borderRadius: '8px',
        padding: '8px 10px',
        fontFamily: 'Consolas, "Cascadia Mono", monospace',
        fontSize: '12px',
        lineHeight: 1.5,
        minHeight: '110px',
        maxHeight: '210px',
        overflow: 'auto',
        whiteSpace: 'pre-wrap',
        wordBreak: 'break-all',
    },
});

function logColor(line: string): string | undefined {
    const up = line.toUpperCase();
    if (up.includes('[ERROR]') || up.includes('TRACEBACK') || up.includes('EXCEPTION') || up.includes('EXIT CODE')) {
        return '#F87171';
    }
    if (up.includes('[WARN') || up.includes('WARNING:')) return '#FBBF24';
    if (line.startsWith('DONE ') || line.startsWith('INSTALLED ')) return '#4ADE80';
    if (line.startsWith('+ ') || line.startsWith('$ ')) return '#60A5FA';
    return undefined;
}

export function WorkspacePage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const navigate = useNavigate();
    const settings = useAppStore((s) => s.settings);
    const setViewerTarget = useAppStore((s) => s.setViewerTarget);
    const jobs = useJobStore((s) => s.jobs);
    const logs = useJobStore((s) => s.logs);

    const [mods, setMods] = useState<EfmiModEntry[]>([]);
    const [modFilter, setModFilter] = useState('');
    const [chars, setChars] = useState<CharEntry[]>([]);
    const [scanning, setScanning] = useState(true);
    const [selectedMod, setSelectedMod] = useState<string>('');
    const [inspect, setInspect] = useState<InspectResult | null>(null);
    const [inspecting, setInspecting] = useState(false);
    const [convertJobId, setConvertJobId] = useState<string | null>(null);
    const [profileOpen, setProfileOpen] = useState(false);
    const [advOpen, setAdvOpen] = useState(false);
    const [queueNotice, setQueueNotice] = useState('');
    const [options, setOptions] = useState<ConvertOptions>({
        modDir: '',
        lods: (settings.lods as string) || '0,1,2,3',
        switches: settings.switches !== false,
        colors: settings.colors !== false,
        ttl: settings.ttl !== false,
        physics: (settings.physics as string) === 'inherit' ? 'inherit' : 'off',
        audit: Boolean(settings.audit),
        maxTextureSize: Number(settings.max_texture_size ?? 0),
        allowDownload: settings.allow_download !== false,
    });

    const scan = useCallback(() => {
        setScanning(true);
        call<{ mods: EfmiModEntry[] }>('efmi.scan', {})
            .then((result) => setMods(result.mods ?? []))
            .catch(() => setMods([]))
            .finally(() => setScanning(false));
    }, []);

    useEffect(scan, [scan]);

    useEffect(() => {
        call<{ characters: CharEntry[] }>('chars.list', {})
            .then((r) => setChars(r.characters ?? []))
            .catch(() => undefined);
    }, []);

    const selectMod = useCallback((path: string) => {
        setSelectedMod(path);
        setInspect(null);
        setInspecting(true);
        setQueueNotice('');
        setOptions((current) => ({ ...current, modDir: path, character: undefined }));
        call<InspectResult>('efmi.inspect', { modDir: path })
            .then((result) => {
                setInspect(result);
                setOptions((current) => ({
                    ...current,
                    modDir: path,
                    character: (result.profile?.character as string) || result.detected_character || current.character,
                    physics: (result.profile?.physics as string) || current.physics,
                }));
            })
            .catch((error) => setInspect({ ok: false, error: String(error), modDir: path }))
            .finally(() => setInspecting(false));
    }, []);

    const convertJob = convertJobId ? jobs[convertJobId] : undefined;
    const convertRunning = convertJob?.status === 'running';
    const progress = convertJob?.progress as { percent?: number; name?: string; step?: string } | undefined;

    const jobLogs = useMemo(
        () => (convertJobId ? logs.filter((entry) => entry.jobId === convertJobId).slice(-200) : []),
        [logs, convertJobId],
    );

    const activeChar = useMemo(() => {
        const cid = options.character || inspect?.detected_character || chars[0]?.id;
        return chars.find((c) => c.id === cid) ?? null;
    }, [chars, options.character, inspect?.detected_character]);

    const lodSet = useMemo(() => {
        const parts = String(options.lods || '0,1,2,3')
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean);
        return new Set(parts.length ? parts : ['0']);
    }, [options.lods]);

    const toggleLod = (idx: number) => {
        const next = new Set(lodSet);
        const key = String(idx);
        if (next.has(key) && next.size > 1) next.delete(key);
        else next.add(key);
        const ordered = ['0', '1', '2', '3'].filter((k) => next.has(k));
        setOptions((o) => ({ ...o, lods: ordered.join(',') }));
    };

    const advSummary = useMemo(() => {
        const lods = ['0', '1', '2', '3'].filter((k) => lodSet.has(k));
        const lodLabel = `LOD${lods.join(',') || '0'}`;
        const flags: string[] = [];
        if (options.switches !== false) flags.push('Switch');
        if (options.colors !== false) flags.push(t('workspace.summaryColors', '颜色'));
        if (options.ttl !== false) flags.push('TTL');
        if (options.audit) flags.push(t('workspace.summaryAudit', '审计'));
        if (options.physics === 'inherit') flags.push(t('workspace.summaryPhysics', '物理'));
        return `${lodLabel} · ${flags.join('/') || t('workspace.summaryStatic', '仅静态')}`;
    }, [lodSet, options, t]);

    const startConvert = async () => {
        if (!selectedMod) return;
        try {
            const result = await call<{ jobId: string }>('efmi.convert', {
                ...options,
                modDir: selectedMod,
                installDir: options.installDir || (settings.install_dir as string) || undefined,
                out: options.out || undefined,
                eff: options.eff || undefined,
            });
            setConvertJobId(result.jobId);
        } catch (error) {
            console.error('convert failed to start', error);
        }
    };

    const cancelConvert = async () => {
        if (convertJobId) {
            await call('job.cancel', { jobId: convertJobId }).catch(() => undefined);
        }
    };

    const addToQueue = async () => {
        if (!selectedMod) return;
        await call('queue.add', {
            items: [
                {
                    modDir: selectedMod,
                    name: selectedMod.split(/[\\/]/).pop() || selectedMod,
                    character: options.character || undefined,
                    installDir: options.installDir || undefined,
                    lods: options.lods,
                    switches: options.switches,
                    colors: options.colors,
                    ttl: options.ttl,
                    physics: options.physics,
                    audit: options.audit,
                    maxTextureSize: options.maxTextureSize,
                    allowDownload: options.allowDownload,
                },
            ],
        })
            .then(() => setQueueNotice(t('workspace.addedToQueue', '已加入批量队列')))
            .catch(() => undefined);
    };

    const saveProfile = async (profile: ModProfile) => {
        await call('profile.save', { modDir: selectedMod, profile });
        setProfileOpen(false);
        selectMod(selectedMod);
    };

    const filteredMods = useMemo(() => {
        const q = modFilter.trim().toLowerCase();
        if (!q) return mods;
        return mods.filter((m) => m.name.toLowerCase().includes(q));
    }, [mods, modFilter]);

    const stageTones = useMemo(() => {
        const order = PIPELINE_STAGES.map(([k]) => k);
        const currentStep = progress?.step;
        const currentIdx = currentStep ? order.indexOf(currentStep) : -1;
        const map: Record<string, PillTone> = {};
        for (let i = 0; i < order.length; i++) {
            const key = order[i];
            if (convertJob?.status === 'done') {
                if (key === 'physics' && options.physics !== 'inherit') map[key] = 'neutral';
                else map[key] = 'success';
            } else if (convertRunning && currentIdx >= 0) {
                if (i < currentIdx) map[key] = 'success';
                else if (i === currentIdx) map[key] = 'accent';
                else map[key] = 'neutral';
            } else if (convertJob?.status === 'error' && currentIdx === i) {
                map[key] = 'error';
            } else {
                map[key] = 'neutral';
            }
        }
        return map;
    }, [convertJob?.status, convertRunning, progress?.step, options.physics]);

    const avatarColors = activeChar
        ? AVATAR_PALETTES[Math.max(0, chars.findIndex((c) => c.id === activeChar.id)) % AVATAR_PALETTES.length]
        : AVATAR_PALETTES[0];
    const avatarUrl = activeChar?.icon ? studioFileUrl(activeChar.icon.rootId, activeChar.icon.relativePath) : null;

    return (
        <div>
            <PageHeader
                title={t('nav.workspace')}
                actions={
                    <Button size="small" icon={<LogsIcon size={14} />} onClick={() => void navigate({ to: '/logs' })}>
                        {t('nav.logs')}
                    </Button>
                }
            />

            <div className={styles.layout}>
                {/* Left EFMI mod browser card */}
                <StudioCard padding="12px">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                        <Text weight="semibold" size={300}>
                            {t('workspace.efmiList', 'EFMI 模组')} ({filteredMods.length})
                        </Text>
                        <Button size="small" icon={<RefreshIcon size={13} />} onClick={scan} disabled={scanning} />
                    </div>
                    <Input
                        size="small"
                        contentBefore={<SearchIcon size={13} />}
                        placeholder={t('workspace.filterMods', '筛选模组…')}
                        value={modFilter}
                        onChange={(e) => setModFilter(e.target.value)}
                        style={{ width: '100%' }}
                    />
                    <div className={styles.modList}>
                        {filteredMods.map((mod) => (
                            <div
                                key={mod.path}
                                className={`${styles.modItem} ${mod.path === selectedMod ? styles.modItemActive : ''}`}
                                onClick={() => selectMod(mod.path)}
                                title={mod.path}
                            >
                                <Text size={200} weight={mod.path === selectedMod ? 'semibold' : 'regular'}>
                                    {mod.name}
                                </Text>
                            </div>
                        ))}
                        {!scanning && filteredMods.length === 0 ? (
                            <Text size={200} style={{ color: 'var(--studio-text-muted)', padding: 8 }}>
                                {t('workspace.emptyMods', '未找到 EFMI 模组')}
                            </Text>
                        ) : null}
                    </div>
                </StudioCard>

                {/* Right 3-Card Deck */}
                <div className={styles.deck}>
                    {!selectedMod ? (
                        <StudioCard padding="36px 24px" style={{ textAlign: 'center' }}>
                            <Text size={300} style={{ color: 'var(--studio-text-muted)' }}>
                                {t('workspace.selectMod', '请在左侧选择一个 EFMI 模组目录开始检查与转换')}
                            </Text>
                        </StudioCard>
                    ) : (
                        <>
                            {/* Card 1: Source Mod + Target Character + Inspect */}
                            <StudioCard padding="14px 16px" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                                    <Text weight="semibold" size={400} style={{ wordBreak: 'break-all' }}>
                                        {selectedMod.split(/[\\/]/).pop()}
                                    </Text>
                                    {inspecting ? (
                                        <Spinner size="extra-small" />
                                    ) : inspect?.ok ? (
                                        <>
                                            <StatusPill tone="accent">{inspect.format}</StatusPill>
                                            <StatusPill tone="neutral">
                                                {inspect.components ?? 0} {t('workspace.components', 'Components')}
                                            </StatusPill>
                                            {inspect.ttl_draws ? (
                                                <StatusPill tone="info">{inspect.ttl_draws} TTL</StatusPill>
                                            ) : null}
                                            {inspect.detected_character ? (
                                                <StatusPill tone="success" title={inspect.detected_reason || ''}>
                                                    {inspect.detected_character}
                                                </StatusPill>
                                            ) : null}
                                        </>
                                    ) : (
                                        <StatusPill tone="error">{t('workspace.inspectFailed', '解析失败')}</StatusPill>
                                    )}
                                    <div style={{ flex: 1 }} />
                                    <Button
                                        size="small"
                                        icon={<PlusIcon size={13} />}
                                        disabled={!inspect?.ok}
                                        onClick={() => void addToQueue()}
                                    >
                                        {t('workspace.enqueue', '加入队列')}
                                    </Button>
                                    <Button
                                        size="small"
                                        icon={<SlidersIcon size={13} />}
                                        disabled={!inspect?.ok}
                                        onClick={() => setProfileOpen(true)}
                                    >
                                        {t('workspace.profileButton', '配置文件 (Profile)')}
                                    </Button>
                                </div>

                                {queueNotice ? (
                                    <Text size={200} style={{ color: 'var(--pill-ok-fg)' }}>
                                        {queueNotice}
                                    </Text>
                                ) : null}

                                {/* Integrated Character Strip */}
                                <div className={styles.charStrip}>
                                    {avatarUrl ? (
                                        <img
                                            src={avatarUrl}
                                            alt=""
                                            style={{
                                                width: 42,
                                                height: 42,
                                                borderRadius: 8,
                                                objectFit: 'cover',
                                                border: '1px solid var(--studio-border)',
                                                flexShrink: 0,
                                            }}
                                        />
                                    ) : (
                                        <div
                                            style={{
                                                width: 42,
                                                height: 42,
                                                borderRadius: 8,
                                                background: `linear-gradient(135deg, ${avatarColors[0]}, ${avatarColors[1]})`,
                                                color: '#FFFFFF',
                                                display: 'flex',
                                                alignItems: 'center',
                                                justifyContent: 'center',
                                                fontWeight: 700,
                                                fontSize: 16,
                                                flexShrink: 0,
                                            }}
                                        >
                                            {(activeChar?.display_name || options.character || '?').slice(0, 1).toUpperCase()}
                                        </div>
                                    )}
                                    <div style={{ flex: 1, minWidth: 160 }}>
                                        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                            <Text weight="semibold" size={300}>
                                                {activeChar?.display_name || options.character || '-'}
                                            </Text>
                                            <StatusPill tone={activeChar?.has_source ? 'success' : 'warning'}>
                                                {activeChar?.has_source
                                                    ? t('workspace.sourceReady', '本地角色源就绪')
                                                    : t('workspace.sourceFirstGen', '首次转换自动拉取')}
                                            </StatusPill>
                                        </div>
                                        <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                                            {activeChar ? `${activeChar.internal} · id: ${activeChar.id}` : inspect?.detected_character || '-'}
                                        </Text>
                                    </div>
                                    <div style={{ width: 220 }}>
                                        {chars.length > 0 ? (
                                            <Select
                                                size="small"
                                                value={options.character ?? ''}
                                                onChange={(e) => setOptions((o) => ({ ...o, character: e.target.value || undefined }))}
                                            >
                                                <option value="">{t('workspace.autoCharacter', '自动识别')}</option>
                                                {chars.map((c) => (
                                                    <option key={c.id} value={c.id}>
                                                        {c.display_name} ({c.id})
                                                    </option>
                                                ))}
                                            </Select>
                                        ) : (
                                            <Input
                                                size="small"
                                                value={options.character ?? ''}
                                                placeholder={inspect?.detected_character ?? ''}
                                                onChange={(e) => setOptions((o) => ({ ...o, character: e.target.value || undefined }))}
                                            />
                                        )}
                                    </div>
                                </div>

                                {inspect?.ok ? <InspectPanel inspect={inspect} /> : null}
                            </StudioCard>

                            {/* Card 2: Essential + Collapsible Advanced Options */}
                            <StudioCard padding="14px 16px" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                                <div className={styles.essRow}>
                                    <Field label={t('workspace.installDir', 'Install dir (optional)')}>
                                        <Input
                                            size="small"
                                            value={options.installDir ?? ''}
                                            placeholder={(settings.install_dir as string) || ''}
                                            onChange={(e) => setOptions((o) => ({ ...o, installDir: e.target.value || undefined }))}
                                        />
                                    </Field>
                                    <Field label={t('workspace.textureSize', 'Max texture size')}>
                                        <Select
                                            size="small"
                                            value={String(options.maxTextureSize ?? 0)}
                                            onChange={(e) => setOptions((o) => ({ ...o, maxTextureSize: Number(e.target.value) }))}
                                        >
                                            <option value="0">{t('workspace.texOriginal', '保持原尺寸')}</option>
                                            <option value="4096">4096</option>
                                            <option value="2048">2048</option>
                                            <option value="1024">1024</option>
                                        </Select>
                                    </Field>
                                </div>

                                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                                    <Button
                                        size="small"
                                        icon={advOpen ? <ChevronDownIcon size={14} /> : <ChevronRightIcon size={14} />}
                                        onClick={() => setAdvOpen((v) => !v)}
                                    >
                                        {t('workspace.advancedOptions', '高级选项')}
                                    </Button>
                                    <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                                        {advSummary}
                                    </Text>
                                </div>

                                {advOpen ? (
                                    <div style={{ paddingTop: 8, borderTop: '1px solid var(--studio-border)' }}>
                                        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                                            <Text size={200} style={{ color: 'var(--studio-text-muted)', marginRight: 4 }}>
                                                LODs
                                            </Text>
                                            {[0, 1, 2, 3].map((lod) => {
                                                const active = lodSet.has(String(lod));
                                                return (
                                                    <Button
                                                        key={lod}
                                                        size="small"
                                                        appearance={active ? 'primary' : 'secondary'}
                                                        onClick={() => toggleLod(lod)}
                                                    >
                                                        LOD{lod}
                                                    </Button>
                                                );
                                            })}
                                        </div>

                                        <div className={styles.advGrid}>
                                            <Checkbox
                                                label={t('workspace.optSwitches', '生成按键开关')}
                                                checked={options.switches !== false}
                                                onChange={(_, d) => setOptions((o) => ({ ...o, switches: d.checked === true }))}
                                            />
                                            <Checkbox
                                                label={t('workspace.optColors', '颜色变体')}
                                                checked={options.colors !== false}
                                                onChange={(_, d) => setOptions((o) => ({ ...o, colors: d.checked === true }))}
                                            />
                                            <Checkbox
                                                label={t('workspace.optTtl', 'TTL 透明材质')}
                                                checked={options.ttl !== false}
                                                onChange={(_, d) => setOptions((o) => ({ ...o, ttl: d.checked === true }))}
                                            />
                                            <Checkbox
                                                label={t('workspace.optPhysics', '继承物理骨骼')}
                                                checked={options.physics === 'inherit'}
                                                onChange={(_, d) => setOptions((o) => ({ ...o, physics: d.checked === true ? 'inherit' : 'off' }))}
                                            />
                                            <Checkbox
                                                label={t('workspace.optAudit', '导出审计报告')}
                                                checked={options.audit === true}
                                                onChange={(_, d) => setOptions((o) => ({ ...o, audit: d.checked === true }))}
                                            />
                                            <Checkbox
                                                label={t('workspace.optNoDownload', '禁止自动下载')}
                                                checked={options.allowDownload === false}
                                                onChange={(_, d) => setOptions((o) => ({ ...o, allowDownload: d.checked !== true }))}
                                            />
                                        </div>

                                        <div className={styles.essRow} style={{ marginTop: 10 }}>
                                            <Field label={t('workspace.outDir', '自定义输出目录 (可选)')}>
                                                <Input
                                                    size="small"
                                                    value={options.out ?? ''}
                                                    placeholder={(settings.out_dir as string) || ''}
                                                    onChange={(e) => setOptions((o) => ({ ...o, out: e.target.value || undefined }))}
                                                />
                                            </Field>
                                            <Field label={t('workspace.effDir', '自定义 EFF 源 (可选)')}>
                                                <Input
                                                    size="small"
                                                    value={options.eff ?? ''}
                                                    onChange={(e) => setOptions((o) => ({ ...o, eff: e.target.value || undefined }))}
                                                />
                                            </Field>
                                        </div>
                                    </div>
                                ) : null}
                            </StudioCard>

                            {/* Card 3: Execution Deck */}
                            <StudioCard padding="14px 16px" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                                    {convertRunning ? (
                                        <GoldButton danger icon={<CloseIcon size={14} />} onClick={() => void cancelConvert()}>
                                            {t('deps.cancel')}
                                        </GoldButton>
                                    ) : (
                                        <GoldButton
                                            icon={<PlayIcon size={14} />}
                                            disabled={!inspect?.ok}
                                            onClick={() => void startConvert()}
                                        >
                                            {t('workspace.convert', 'Convert')}
                                        </GoldButton>
                                    )}
                                    {convertJob && !convertRunning ? (
                                        <StatusPill
                                            tone={
                                                convertJob.status === 'done'
                                                    ? 'success'
                                                    : convertJob.status === 'cancelled'
                                                      ? 'warning'
                                                      : 'error'
                                            }
                                        >
                                            {t(`jobs.${convertJob.status}`)}
                                        </StatusPill>
                                    ) : null}
                                    {progress?.name ? (
                                        <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                                            {progress.name}
                                        </Text>
                                    ) : null}
                                    {convertJob?.status === 'done' && (convertJob.artifacts?.installed || convertJob.artifacts?.out) ? (
                                        <Button
                                            size="small"
                                            appearance="primary"
                                            icon={<ViewerIcon size={14} />}
                                            onClick={() => {
                                                const target = convertJob.artifacts?.installed || convertJob.artifacts?.out;
                                                if (target) {
                                                    setViewerTarget({ path: target });
                                                    void navigate({ to: '/viewer' });
                                                }
                                            }}
                                        >
                                            {t('workspace.openInViewer', '在 3D 查看器中预览')}
                                        </Button>
                                    ) : null}
                                    {convertJob?.artifacts?.out ? (
                                        <Text size={200} style={{ color: 'var(--studio-text-muted)', wordBreak: 'break-all' }}>
                                            {convertJob.artifacts.out}
                                        </Text>
                                    ) : null}
                                </div>

                                {convertRunning ? (
                                    <ProgressBar value={typeof progress?.percent === 'number' ? progress.percent / 100 : undefined} />
                                ) : null}

                                <div className={styles.stageStrip}>
                                    {PIPELINE_STAGES.map(([key, labelKey]) => (
                                        <StatusPill key={key} tone={stageTones[key]} style={{ width: '100%' }}>
                                            {t(labelKey)}
                                        </StatusPill>
                                    ))}
                                </div>

                                <div className={styles.logBox}>
                                    {jobLogs.length === 0 ? (
                                        <span style={{ color: 'var(--studio-text-muted)' }}>
                                            {t('workspace.miniLogEmpty', '等待启动转换任务…')}
                                        </span>
                                    ) : (
                                        jobLogs.map((entry, i) => (
                                            <div key={i} style={{ color: logColor(entry.line) }}>
                                                {entry.line}
                                            </div>
                                        ))
                                    )}
                                </div>
                            </StudioCard>
                        </>
                    )}
                </div>
            </div>

            <Drawer type="overlay" size="medium" open={profileOpen} onOpenChange={(_, d) => setProfileOpen(d.open)}>
                <DrawerHeader>
                    <DrawerHeaderTitle>{t('workspace.profile', 'Profile')}</DrawerHeaderTitle>
                </DrawerHeader>
                <DrawerBody>
                    {inspect?.ok ? (
                        <ProfileEditor
                            inspect={inspect}
                            onSave={(p) => void saveProfile(p)}
                            onCancel={() => setProfileOpen(false)}
                        />
                    ) : null}
                </DrawerBody>
            </Drawer>
        </div>
    );
}
