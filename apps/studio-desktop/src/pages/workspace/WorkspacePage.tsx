/**
 * Conversion workspace: Full PySide6 3-card deck parity (arbitrary folder/archive
 * selection & dropzone, inspect + character strip, Essential + Advanced options,
 * full-height Execution Deck with 8-stage timeline & stretched mini log) + left EFMI browser.
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { invoke } from '@tauri-apps/api/core';
import {
    makeStyles,
    Text,
    Button,
    Input,
    Spinner,
    ProgressBar,
    Checkbox,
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
import { PageContainer, StudioCard, StatusPill, GoldButton, PageHeader, StudioSelect, type PillTone } from '../../components/StudioPrimitives';
import {
    ChevronDownIcon,
    ChevronRightIcon,
    FolderIcon,
    LogsIcon,
    PlayIcon,
    PlusIcon,
    RefreshIcon,
    SearchIcon,
    SlidersIcon,
    ViewerIcon,
    CloseIcon,
    ExternalLinkIcon,
} from '../../components/Icons';

const isTauri = () => typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;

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
        gridTemplateColumns: '276px minmax(0, 1fr)',
        gap: '14px',
        flex: 1,
        minHeight: 0,
        alignItems: 'stretch',
    },
    leftCard: {
        display: 'flex',
        flexDirection: 'column',
        minHeight: 0,
        height: '100%',
    },
    modList: {
        display: 'flex',
        flexDirection: 'column',
        gap: '3px',
        flex: 1,
        minHeight: 0,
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
        minHeight: 0,
        height: '100%',
    },
    dropPlaceholder: {
        border: '1.5px dashed var(--studio-border-strong)',
        borderRadius: '10px',
        backgroundColor: 'var(--studio-card-subtle)',
        padding: '18px 16px',
        textAlign: 'center',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        gap: '8px',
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
        gridTemplateColumns: 'minmax(0, 1fr) 235px',
        gap: '12px',
        alignItems: 'end',
    },
    advGrid: {
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fill, minmax(175px, 1fr))',
        gap: '6px 14px',
        marginTop: '8px',
    },
    execCard: {
        display: 'flex',
        flexDirection: 'column',
        gap: '10px',
        flex: 1,
        minHeight: '220px',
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
        flex: 1,
        minHeight: '110px',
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

async function openLocalPath(path: string): Promise<void> {
    if (!path.trim()) return;
    if (isTauri()) {
        try {
            await invoke('open_path', { path });
            return;
        } catch {
            // fallback to backend RPC
        }
    }
    await call('app.openPath', { path }).catch(() => undefined);
}

export function WorkspacePage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const navigate = useNavigate();
    const settings = useAppStore((s) => s.settings);
    const updateSettings = useAppStore((s) => s.updateSettings);
    const setViewerTarget = useAppStore((s) => s.setViewerTarget);
    const pendingWorkspaceMod = useAppStore((s) => s.pendingWorkspaceMod);
    const setPendingWorkspaceMod = useAppStore((s) => s.setPendingWorkspaceMod);
    const jobs = useJobStore((s) => s.jobs);
    const logs = useJobStore((s) => s.logs);

    const [scanDir, setScanDir] = useState<string>('');
    const [mods, setMods] = useState<EfmiModEntry[]>([]);
    const [modFilter, setModFilter] = useState('');
    const [chars, setChars] = useState<CharEntry[]>([]);
    const [envReady, setEnvReady] = useState<{ ready: number; total: number } | null>(null);
    const [scanning, setScanning] = useState(true);
    const [selectedMod, setSelectedMod] = useState<string>('');
    const [modPathInput, setModPathInput] = useState<string>('');
    const [inspect, setInspect] = useState<InspectResult | null>(null);
    const [inspecting, setInspecting] = useState(false);
    const [convertJobId, setConvertJobId] = useState<string | null>(null);
    const [profileOpen, setProfileOpen] = useState(false);
    const [advOpen, setAdvOpen] = useState(false);
    const [notice, setNotice] = useState<{ tone: 'ok' | 'warn' | 'info'; text: string } | null>(null);
    const [options, setOptions] = useState<ConvertOptions>({
        modDir: '',
        installDir: (settings.install_dir as string) || '',
        out: (settings.out_dir as string) || undefined,
        lods: (settings.lods as string) || '0,1,2,3',
        switches: settings.switches !== false,
        colors: settings.colors !== false,
        ttl: settings.ttl !== false,
        physics: (settings.physics as string) === 'inherit' || settings.physics === true ? 'inherit' : 'off',
        audit: Boolean(settings.audit),
        maxTextureSize: Number(settings.max_texture_size ?? 0),
        allowDownload: settings.allow_download !== false,
    });

    const scan = useCallback((dirOverride?: string) => {
        setScanning(true);
        const params = dirOverride ? { dir: dirOverride } : {};
        call<{ dir?: string; mods: EfmiModEntry[] }>('efmi.scan', params)
            .then((result) => {
                setMods(result.mods ?? []);
                if (result.dir) setScanDir(result.dir);
            })
            .catch(() => setMods([]))
            .finally(() => setScanning(false));
    }, []);

    useEffect(() => {
        scan();
    }, [scan]);

    useEffect(() => {
        call<{ characters: CharEntry[] }>('chars.list', {})
            .then((r) => setChars(r.characters ?? []))
            .catch(() => undefined);
    }, []);

    const probeEnvironment = useCallback(
        async (fillInstallDir: boolean) => {
            try {
                const res = await call<{
                    env: Record<string, { ok?: boolean; library_dir?: string; mods_dir?: string }>;
                }>('env.probe');
                const env = res.env ?? {};
                const keys = ['blender', 'eff_addon', 'shared_tools', 'animestudio', 'game_dir'];
                const ready = keys.filter((k) => env[k]?.ok === true).length;
                setEnvReady({ ready, total: keys.length });
                const preferred = env.game_dir?.library_dir || env.game_dir?.mods_dir || '';
                if (preferred && (fillInstallDir || !options.installDir)) {
                    setOptions((o) => ({ ...o, installDir: preferred }));
                    updateSettings({ install_dir: preferred });
                    void call('settings.set', { patch: { install_dir: preferred } }).catch(() => undefined);
                    if (fillInstallDir) {
                        setNotice({ tone: 'ok', text: `${t('workspace.detectedInstall', '已定位安装目录')}: ${preferred}` });
                    }
                }
            } catch {
                // ignore probe errors
            }
        },
        [options.installDir, t, updateSettings],
    );

    useEffect(() => {
        void probeEnvironment(false);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    const selectMod = useCallback((path: string) => {
        const clean = path.trim().replace(/^"|"$/g, '');
        if (!clean) return;
        setSelectedMod(clean);
        setModPathInput(clean);
        setInspect(null);
        setInspecting(true);
        setNotice(null);
        setOptions((current) => ({ ...current, modDir: clean, character: undefined }));
        call<InspectResult>('efmi.inspect', { modDir: clean })
            .then((result) => {
                setInspect(result);
                setOptions((current) => ({
                    ...current,
                    modDir: clean,
                    character: (result.profile?.character as string) || result.detected_character || current.character,
                    physics: (result.profile?.physics as string) || current.physics,
                }));
            })
            .catch((error) => setInspect({ ok: false, error: String(error), modDir: clean }))
            .finally(() => setInspecting(false));
    }, []);

    useEffect(() => {
        if (pendingWorkspaceMod) {
            const target = pendingWorkspaceMod;
            setPendingWorkspaceMod(null);
            selectMod(target);
        }
    }, [pendingWorkspaceMod, setPendingWorkspaceMod, selectMod]);

    const handlePickedPaths = useCallback(
        async (paths: string[]) => {
            if (!paths.length) return;
            try {
                const res = await call<{
                    items: Array<{ path: string; name: string; character: string; reason: string }>;
                    effPaths: string[];
                    unknown: string[];
                }>('efmi.preparePaths', { paths });
                if (res.effPaths?.length) {
                    await call('library.drop', { paths: res.effPaths }).catch(() => undefined);
                }
                if (res.items.length === 1) {
                    selectMod(res.items[0].path);
                } else if (res.items.length > 1) {
                    await call('queue.add', {
                        items: res.items.map((it) => ({
                            modDir: it.path,
                            name: it.name,
                            character: it.character || undefined,
                            detectedCharacter: it.character || undefined,
                            detectionReason: it.reason || undefined,
                            installDir: options.installDir || undefined,
                            lods: options.lods,
                            switches: options.switches,
                            colors: options.colors,
                            ttl: options.ttl,
                            physics: options.physics,
                            audit: options.audit,
                            maxTextureSize: options.maxTextureSize,
                            allowDownload: options.allowDownload,
                            enabled: true,
                        })),
                    });
                    setNotice({
                        tone: 'info',
                        text: t('library.dropStaged', '已将 {{count}} 个 EFMI 模组加入转换队列', {
                            count: res.items.length,
                        }),
                    });
                    void navigate({ to: '/queue' });
                } else if (res.unknown?.length) {
                    setNotice({
                        tone: 'warn',
                        text: t('workspace.unrecognizedPath', '未在所选目录或压缩包中发现 EFMI 模组'),
                    });
                }
            } catch (err) {
                setNotice({ tone: 'warn', text: String(err) });
            }
        },
        [navigate, options, selectMod, t],
    );

    const pickModFolder = async () => {
        const res = await call<{ path: string }>('app.pickDirectory', {
            title: t('workspace.pickModDirTitle', '选择 EFMI 模组目录'),
            initialDir: selectedMod || scanDir || undefined,
        }).catch(() => ({ path: '' }));
        if (res.path) await handlePickedPaths([res.path]);
    };

    const pickModArchive = async () => {
        const res = await call<{ path: string; paths?: string[] }>('app.pickFile', {
            title: t('workspace.pickArchiveTitle', '选择 EFMI 模组压缩包'),
            filter: 'Mod archives (*.zip;*.7z;*.rar)|*.zip;*.7z;*.rar|All files (*.*)|*.*',
            initialDir: scanDir || undefined,
            multiple: true,
        }).catch(() => ({ path: '', paths: [] }));
        const picked = res.paths?.length ? res.paths : res.path ? [res.path] : [];
        if (picked.length) await handlePickedPaths(picked);
    };

    const pickScanRootDir = async () => {
        const res = await call<{ path: string }>('app.pickDirectory', {
            title: t('workspace.pickScanDirTitle', '选择 EFMI 模组扫描目录'),
            initialDir: scanDir || undefined,
        }).catch(() => ({ path: '' }));
        if (res.path) {
            updateSettings({ efmi_mods_dir: res.path });
            await call('settings.set', { patch: { efmi_mods_dir: res.path } }).catch(() => undefined);
            scan(res.path);
        }
    };

    const detectScanDirs = async () => {
        const res = await call<{ dirs: string[] }>('efmi.detectDirs').catch(() => ({ dirs: [] as string[] }));
        if (!res.dirs?.length) {
            setNotice({ tone: 'warn', text: t('workspace.noDetectedDir', '未自动探测到 XXMI / EFMI Mods 目录') });
            return;
        }
        const curIdx = res.dirs.indexOf(scanDir);
        const nextDir = res.dirs[(curIdx + 1) % res.dirs.length];
        updateSettings({ efmi_mods_dir: nextDir });
        await call('settings.set', { patch: { efmi_mods_dir: nextDir } }).catch(() => undefined);
        scan(nextDir);
        setNotice({ tone: 'info', text: `${t('workspace.switchedScanDir', '已切换扫描目录')}: ${nextDir}` });
    };

    const pickFieldDirectory = async (title: string, initialDir: string | undefined, onPicked: (p: string) => void) => {
        const res = await call<{ path: string }>('app.pickDirectory', { title, initialDir }).catch(() => ({ path: '' }));
        if (res.path) onPicked(res.path);
    };

    const pickEffSource = async () => {
        const res = await call<{ path: string }>('app.pickDirectory', {
            title: t('workspace.pickEffDirTitle', '选择官方 .eff 源目录'),
            initialDir: options.eff || undefined,
        }).catch(() => ({ path: '' }));
        if (res.path) setOptions((o) => ({ ...o, eff: res.path }));
    };

    const convertJob = convertJobId ? jobs[convertJobId] : undefined;
    const convertRunning = convertJob?.status === 'running';
    const progress = convertJob?.progress as { percent?: number; name?: string; step?: string } | undefined;

    const jobLogs = useMemo(
        () => (convertJobId ? logs.filter((entry) => entry.jobId === convertJobId).slice(-300) : []),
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
        const persistPatch = {
            install_dir: options.installDir || '',
            out_dir: options.out || '',
            lods: options.lods || '0,1,2,3',
            switches: options.switches !== false,
            colors: options.colors !== false,
            ttl: options.ttl !== false,
            physics: options.physics || 'off',
            audit: Boolean(options.audit),
            max_texture_size: options.maxTextureSize ?? 0,
            allow_download: options.allowDownload !== false,
        };
        updateSettings(persistPatch);
        void call('settings.set', { patch: persistPatch }).catch(() => undefined);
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
            setNotice({ tone: 'warn', text: String(error) });
        }
    };

    const cancelConvert = async () => {
        if (convertJobId) {
            await call('job.cancel', { jobId: convertJobId }).catch(() => undefined);
        }
    };

    const addToQueue = async () => {
        if (!selectedMod) return;
        const res = await call<{ added: unknown[] }>('queue.add', {
            items: [
                {
                    modDir: selectedMod,
                    name: selectedMod.split(/[\\/]/).pop() || selectedMod,
                    character: options.character || undefined,
                    detectedCharacter: inspect?.detected_character || undefined,
                    detectionReason: inspect?.detected_reason || undefined,
                    installDir: options.installDir || undefined,
                    out: options.out || undefined,
                    lods: options.lods,
                    switches: options.switches,
                    colors: options.colors,
                    ttl: options.ttl,
                    physics: options.physics,
                    audit: options.audit,
                    maxTextureSize: options.maxTextureSize,
                    allowDownload: options.allowDownload,
                    enabled: true,
                },
            ],
        }).catch(() => ({ added: [] }));
        setNotice({
            tone: res.added.length ? 'ok' : 'info',
            text: res.added.length
                ? t('workspace.addedToQueue', '已加入批量队列')
                : t('queue.alreadyQueued', '该模组已在队列中'),
        });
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
    const [avatarFailed, setAvatarFailed] = useState(false);

    useEffect(() => {
        setAvatarFailed(false);
    }, [avatarUrl]);

    return (
        <PageContainer fullHeight>
            <PageHeader
                title={t('nav.workspace')}
                actions={
                    <>
                        <StatusPill
                            tone={!envReady ? 'neutral' : envReady.ready === envReady.total ? 'success' : 'warning'}
                            onClick={() => void navigate({ to: '/deps' })}
                            title={t('workspace.envPillHint', '点击打开依赖管理')}
                        >
                            {!envReady
                                ? t('home.checking', '检查中…')
                                : envReady.ready === envReady.total
                                  ? t('home.allReady', '环境就绪')
                                  : t('workspace.envPartial', '依赖 {{ready}}/{{total}}', {
                                        ready: envReady.ready,
                                        total: envReady.total,
                                    })}
                        </StatusPill>
                        <Button size="small" icon={<LogsIcon size={14} />} onClick={() => void navigate({ to: '/logs' })}>
                            {t('nav.logs')}
                        </Button>
                    </>
                }
            />

            <div className={styles.layout}>
                {/* Left EFMI mod browser card — fills full height */}
                <StudioCard padding="12px" className={styles.leftCard}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 4, marginBottom: 6 }}>
                        <Text weight="semibold" size={300}>
                            {t('workspace.efmiList', 'EFMI 模组')} ({filteredMods.length})
                        </Text>
                        <div style={{ display: 'flex', gap: 4 }}>
                            <Button
                                size="small"
                                icon={<FolderIcon size={13} />}
                                onClick={() => void pickScanRootDir()}
                                title={t('workspace.pickScanDir', '更改扫描目录')}
                            />
                            <Button
                                size="small"
                                icon={<SearchIcon size={13} />}
                                onClick={() => void detectScanDirs()}
                                title={t('workspace.detectScanDir', '自动探测 XXMI / EFMI 目录')}
                            />
                            <Button size="small" icon={<RefreshIcon size={13} />} onClick={() => scan()} disabled={scanning} />
                        </div>
                    </div>
                    {scanDir ? (
                        <div style={{ display: 'flex', alignItems: 'center', gap: 4, marginBottom: 6 }}>
                            <Text
                                size={100}
                                title={scanDir}
                                style={{
                                    color: 'var(--studio-text-muted)',
                                    flex: 1,
                                    minWidth: 0,
                                    overflow: 'hidden',
                                    textOverflow: 'ellipsis',
                                    whiteSpace: 'nowrap',
                                }}
                            >
                                {scanDir}
                            </Text>
                            <Button
                                size="small"
                                appearance="subtle"
                                icon={<ExternalLinkIcon size={12} />}
                                onClick={() => void openLocalPath(scanDir)}
                                title={t('deps.openDir', '打开所在目录')}
                            />
                        </div>
                    ) : null}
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

                {/* Right 3-Card Deck — always visible and stretches full height */}
                <div className={styles.deck}>
                    {/* Card 1: Source Path + Browse / Archive / Dropzone + Character & Inspect */}
                    <StudioCard padding="14px 16px" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                        <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                            <Input
                                size="small"
                                style={{ flex: 1, minWidth: 220 }}
                                placeholder={t('workspace.modPathPlaceholder', '输入或拖入 EFMI 模组文件夹 / 压缩包路径…')}
                                value={modPathInput}
                                onChange={(e) => setModPathInput(e.target.value)}
                                onKeyDown={(e) => {
                                    if (e.key === 'Enter' && modPathInput.trim()) {
                                        void handlePickedPaths([modPathInput.trim().replace(/^"|"$/g, '')]);
                                    }
                                }}
                            />
                            <Button
                                size="small"
                                disabled={!modPathInput.trim() || modPathInput.trim() === selectedMod}
                                onClick={() => void handlePickedPaths([modPathInput.trim().replace(/^"|"$/g, '')])}
                            >
                                {t('workspace.loadPath', '载入')}
                            </Button>
                            <Button size="small" icon={<FolderIcon size={13} />} onClick={() => void pickModFolder()}>
                                {t('workspace.browseFolder', '选择目录')}
                            </Button>
                            <Button size="small" icon={<PlusIcon size={13} />} onClick={() => void pickModArchive()}>
                                {t('workspace.browseArchive', '选择压缩包')}
                            </Button>
                        </div>

                        {notice ? (
                            <StudioCard tone={notice.tone} padding="7px 10px">
                                <Text size={200}>{notice.text}</Text>
                            </StudioCard>
                        ) : null}

                        {!selectedMod ? (
                            <div className={styles.dropPlaceholder}>
                                <Text size={300} weight="medium">
                                    {t('workspace.dropZoneTitle', '拖入 EFMI 模组文件夹或 .zip / .7z / .rar 压缩包')}
                                </Text>
                                <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                                    {t('workspace.selectMod', '也可点击上方「选择目录 / 选择压缩包」，或在左侧列表挑选模组')}
                                </Text>
                            </div>
                        ) : (
                            <>
                                <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                                    <Text weight="semibold" size={300} style={{ wordBreak: 'break-all' }}>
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
                                            {inspect.ttl_draws ? <StatusPill tone="info">{inspect.ttl_draws} TTL</StatusPill> : null}
                                            {inspect.detected_character ? (
                                                <StatusPill tone="success" title={inspect.detected_reason || ''}>
                                                    {inspect.detected_character}
                                                </StatusPill>
                                            ) : null}
                                        </>
                                    ) : (
                                        <StatusPill tone="error" title={inspect?.error}>
                                            {t('workspace.inspectFailed', '解析失败')}
                                        </StatusPill>
                                    )}
                                    <div style={{ marginLeft: 'auto', display: 'flex', gap: 6 }}>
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
                                </div>

                                <div className={styles.charStrip}>
                                    {avatarUrl && !avatarFailed ? (
                                        <img
                                            src={avatarUrl}
                                            alt=""
                                            onError={() => setAvatarFailed(true)}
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
                                            {activeChar
                                                ? `${activeChar.internal} · id: ${activeChar.id}`
                                                : inspect?.detected_character || '-'}
                                        </Text>
                                    </div>
                                    <div style={{ width: 220 }}>
                                        {chars.length > 0 ? (
                                            <StudioSelect
                                                size="small"
                                                value={options.character ?? ''}
                                                onChange={(val) => setOptions((o) => ({ ...o, character: val || undefined }))}
                                                options={[
                                                    { value: '', label: t('workspace.autoCharacter', '自动识别') },
                                                    ...chars.map((c) => ({
                                                        value: c.id,
                                                        label: `${c.display_name} (${c.id})`,
                                                    })),
                                                ]}
                                            />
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

                                {inspect?.ok ? (
                                    <InspectPanel inspect={inspect} />
                                ) : inspect?.error ? (
                                    <Text size={200} style={{ color: '#F87171', wordBreak: 'break-all' }}>
                                        {inspect.error}
                                    </Text>
                                ) : null}
                            </>
                        )}
                    </StudioCard>

                    {/* Card 2: Essential + Collapsible Advanced Options */}
                    <StudioCard padding="14px 16px" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                        <div className={styles.essRow}>
                            <Field label={t('workspace.installDir', '安装目录')}>
                                <div style={{ display: 'flex', gap: 5, alignItems: 'center' }}>
                                    <Input
                                        size="small"
                                        style={{ flex: 1 }}
                                        value={options.installDir ?? ''}
                                        placeholder={(settings.install_dir as string) || t('workspace.installDirPlaceholder', '留空则仅导出到 outputs/exports')}
                                        onChange={(e) => setOptions((o) => ({ ...o, installDir: e.target.value }))}
                                    />
                                    <Button
                                        size="small"
                                        icon={<SearchIcon size={13} />}
                                        onClick={() => void probeEnvironment(true)}
                                        title={t('workspace.detectInstall', '自动探测游戏 mod_library')}
                                    />
                                    <Button
                                        size="small"
                                        icon={<FolderIcon size={13} />}
                                        onClick={() =>
                                            void pickFieldDirectory(
                                                t('workspace.pickInstallTitle', '选择安装目标目录'),
                                                options.installDir,
                                                (p) => setOptions((o) => ({ ...o, installDir: p })),
                                            )
                                        }
                                        title={t('deps.browse', '浏览…')}
                                    />
                                    <Button
                                        size="small"
                                        icon={<ExternalLinkIcon size={13} />}
                                        disabled={!options.installDir?.trim()}
                                        onClick={() => void openLocalPath(options.installDir || '')}
                                        title={t('deps.openDir', '打开所在目录')}
                                    />
                                </div>
                            </Field>
                            <Field label={t('workspace.textureSize', '纹理尺寸')}>
                                <StudioSelect
                                    size="small"
                                    value={String(options.maxTextureSize ?? 0)}
                                    onChange={(val) => setOptions((o) => ({ ...o, maxTextureSize: Number(val) }))}
                                    options={[
                                        { value: '0', label: t('workspace.texOriginal', '保持原尺寸') },
                                        { value: '4096', label: t('workspace.tex4k', '不超过 4096 (4K)') },
                                        { value: '-1', label: t('workspace.texHalf', '仅超 2K 贴图减半') },
                                        { value: '2048', label: t('workspace.tex2k', '不超过 2048 (2K)') },
                                        { value: '1024', label: t('workspace.tex1k', '不超过 1024 (1K)') },
                                    ]}
                                />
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
                                        onChange={(_, d) =>
                                            setOptions((o) => ({ ...o, physics: d.checked === true ? 'inherit' : 'off' }))
                                        }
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

                                <div className={styles.essRow} style={{ gridTemplateColumns: '1fr 1fr', marginTop: 10 }}>
                                    <Field label={t('workspace.outDir', '自定义输出目录 (可选)')}>
                                        <div style={{ display: 'flex', gap: 5 }}>
                                            <Input
                                                size="small"
                                                style={{ flex: 1 }}
                                                value={options.out ?? ''}
                                                placeholder={(settings.out_dir as string) || ''}
                                                onChange={(e) => setOptions((o) => ({ ...o, out: e.target.value || undefined }))}
                                            />
                                            <Button
                                                size="small"
                                                icon={<FolderIcon size={13} />}
                                                onClick={() =>
                                                    void pickFieldDirectory(
                                                        t('workspace.outDir', '自定义输出目录 (可选)'),
                                                        options.out,
                                                        (p) => setOptions((o) => ({ ...o, out: p })),
                                                    )
                                                }
                                            />
                                        </div>
                                    </Field>
                                    <Field label={t('workspace.effDir', '自定义 EFF 源 (可选)')}>
                                        <div style={{ display: 'flex', gap: 5 }}>
                                            <Input
                                                size="small"
                                                style={{ flex: 1 }}
                                                value={options.eff ?? ''}
                                                onChange={(e) => setOptions((o) => ({ ...o, eff: e.target.value || undefined }))}
                                            />
                                            <Button
                                                size="small"
                                                icon={<FolderIcon size={13} />}
                                                onClick={() => void pickEffSource()}
                                            />
                                        </div>
                                    </Field>
                                </div>
                            </div>
                        ) : null}
                    </StudioCard>

                    {/* Card 3: Execution Deck — fills remaining vertical height */}
                    <StudioCard padding="14px 16px" className={styles.execCard}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                            {convertRunning ? (
                                <GoldButton danger icon={<CloseIcon size={14} />} onClick={() => void cancelConvert()}>
                                    {t('deps.cancel')}
                                </GoldButton>
                            ) : (
                                <GoldButton
                                    icon={<PlayIcon size={14} />}
                                    disabled={!selectedMod || inspecting || !inspect?.ok}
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
                            {convertJob?.status === 'done' && convertJob.artifacts?.health ? (() => {
                                try {
                                    const h = typeof convertJob.artifacts.health === 'string'
                                        ? JSON.parse(convertJob.artifacts.health)
                                        : convertJob.artifacts.health;
                                    if (!h || typeof h !== 'object') return null;
                                    const items: string[] = [];
                                    if (typeof h.meshes === 'number') items.push(t('workspace.healthMeshes', { count: h.meshes, defaultValue: `${h.meshes} 网格` }));
                                    if (typeof h.textures === 'number') items.push(t('workspace.healthTextures', { count: h.textures, defaultValue: `${h.textures} 贴图` }));
                                    if (h.switches > 0) items.push(t('workspace.healthSwitches', { count: h.switches, defaultValue: `${h.switches} 开关` }));
                                    if (h.controls > 0) items.push(t('workspace.healthControls', { count: h.controls, defaultValue: `${h.controls} 滑条` }));
                                    if (h.physics) items.push(t('workspace.summaryPhysics', '物理'));
                                    if (h.repairedTriangles > 0) items.push(t('workspace.healthRepaired', { count: h.repairedTriangles, defaultValue: `修复 ${h.repairedTriangles} 退化面` }));
                                    return items.length ? (
                                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, flexWrap: 'wrap' }}>
                                            {items.map((label) => (
                                                <StatusPill key={label} tone="neutral">{label}</StatusPill>
                                            ))}
                                        </span>
                                    ) : null;
                                } catch {
                                    return null;
                                }
                            })() : null}
                            {progress?.name ? (
                                <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                                    {progress.name}
                                </Text>
                            ) : null}
                            <div style={{ flex: 1 }} />
                            {options.installDir?.trim() ? (
                                <Button
                                    size="small"
                                    icon={<FolderIcon size={13} />}
                                    onClick={() => void openLocalPath(options.installDir || '')}
                                >
                                    {t('workspace.openInstallDir', '打开安装目录')}
                                </Button>
                            ) : null}
                            {convertJob?.artifacts?.out ? (
                                <Button
                                    size="small"
                                    icon={<ExternalLinkIcon size={13} />}
                                    onClick={() => void openLocalPath(convertJob.artifacts?.out || '')}
                                >
                                    {t('workspace.openOutDir', '打开导出目录')}
                                </Button>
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
        </PageContainer>
    );
}
