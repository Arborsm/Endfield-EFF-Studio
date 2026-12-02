/**
 * Dependencies & Preferences page: organized into shared Game Dir +
 * 3-ecosystem tabs (EFMI / EFF / BEM) with live component version & update status,
 * native Browse & Open-Directory buttons, live progress bars, and Preferences card.
 */
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { invoke } from '@tauri-apps/api/core';
import {
    makeStyles,
    Text,
    Button,
    Input,
    Spinner,
    ProgressBar,
    Switch,
} from '@fluentui/react-components';
import { call } from '../../rpc/client';
import { useJobStore } from '../../stores/jobStore';
import { useAppStore } from '../../stores/appStore';
import { ECOSYSTEM_ORDER, ECOSYSTEM_SPECS } from '../../ecosystems/registry';
import type { EcosystemId, EcosystemStatusSnapshot } from '../../ecosystems/types';
import { applyLanguage, toBackendLanguage } from '../../i18n';
import { StudioCard, StatusPill, PageHeader, StudioSelect, type PillTone } from '../../components/StudioPrimitives';
import {
    DownloadIcon,
    ExternalLinkIcon,
    FolderIcon,
    RefreshIcon,
    TrashIcon,
} from '../../components/Icons';

const isTauri = () => typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;
// Wine only exists on non-Windows hosts; the Windows build keeps its native
// toolchain and must not show the Wine runtime card.
const IS_WINDOWS_HOST = typeof navigator !== 'undefined' && /Windows/i.test(navigator.userAgent);

const useStyles = makeStyles({
    stack: {
        display: 'flex',
        flexDirection: 'column',
        gap: '10px',
    },
    tabBar: {
        display: 'grid',
        gridTemplateColumns: 'repeat(3, minmax(0, 1fr))',
        gap: '8px',
        padding: '4px',
        borderRadius: '10px',
        backgroundColor: 'var(--studio-card-subtle)',
        border: '1px solid var(--studio-border)',
    },
    tabBtn: {
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        gap: '8px',
        padding: '8px 12px',
        borderRadius: '8px',
        border: '1px solid transparent',
        background: 'transparent',
        color: 'var(--studio-text-muted)',
        fontWeight: 600,
        fontSize: '13px',
        cursor: 'pointer',
        transition: 'background-color 0.14s ease, color 0.14s ease, border-color 0.14s ease',
    },
    cardTop: {
        display: 'flex',
        alignItems: 'center',
        gap: '8px',
        flexWrap: 'wrap',
    },
    actionsRow: {
        display: 'flex',
        alignItems: 'center',
        gap: '6px',
        flexWrap: 'wrap',
    },
    prefRow: {
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        padding: '8px 0',
        gap: '12px',
    },
});

interface DepEntry {
    name?: string;
    ok?: boolean;
    installed?: boolean;
    disabled?: boolean;
    managed?: boolean;
    needs_update?: boolean;
    installable?: boolean;
    path?: string;
    version?: string;
    hint?: string;
}

interface ModuleUpdateInfo {
    key: string;
    name: string;
    local_version: string;
    remote_version: string;
    has_update: boolean;
    status_text: string;
    url?: string;
    can_in_app_update?: boolean;
    error?: string;
}

interface UpdateCheckReport {
    modules?: ModuleUpdateInfo[];
    checked_at?: string;
    update_count?: number;
}

type DepsInfo = Record<string, DepEntry>;

interface WineStatus {
    prefix?: string;
    source?: string;
    valid?: boolean;
    wine?: string;
    wineSource?: string;
    dotnetFramework?: string;
    dotnetFrameworkVersions?: string[];
    dotnetMono?: boolean;
    dotnetCore?: boolean;
    dotnetCoreVersions?: string[];
    dotnetDesktopVersions?: string[];
    dotnetVersions?: string[];
    requiredDotnetMajor?: number;
    dotnet10?: boolean;
    dotnet10Version?: string;
    dotnet10DesktopVersion?: string;
    dotnetExe?: string;
    hasDotnet?: boolean;
    dotnetRecommended?: boolean;
    configured?: string;
    configuredBinary?: string;
    summary?: string;
}

interface DepActionSpec {
    action: string;
    labelKey: string;
    fallback: string;
    primary?: boolean;
    destructive?: boolean;
}

interface DepCardSpec {
    key: string;
    ecosystem: 'shared' | EcosystemId;
    labelKey: string;
    fallbackTitle: string;
    canBrowse?: 'file' | 'dir';
    browseFilter?: string;
    settingKey?: string;
    installAllAction?: string;
    actions: DepActionSpec[];
}

const GAME_DIR_CARD: DepCardSpec = {
    key: 'game_dir',
    ecosystem: 'shared',
    labelKey: 'deps.gameDir',
    fallbackTitle: '终末地游戏目录 (Endfield.exe)',
    canBrowse: 'dir',
    settingKey: 'game_dir',
    actions: [],
};

const ECO_DEP_CARDS: Record<EcosystemId, DepCardSpec[]> = {
    efmi: [
        {
            key: 'xxmi_launcher',
            ecosystem: 'efmi',
            labelKey: 'deps.xxmiLauncherCard',
            fallbackTitle: 'XXMI Launcher (EFMI 启动器)',
            canBrowse: 'file',
            browseFilter: 'XXMI Launcher (XXMI Launcher.exe)|XXMI Launcher.exe|Executables (*.exe)|*.exe|All files (*.*)|*.*',
            settingKey: 'xxmi_launcher_path',
            installAllAction: 'install-xxmi',
            actions: [
                { action: 'uninstall-xxmi', labelKey: 'deps.action.uninstall', fallback: '卸载', destructive: true },
                { action: 'install-xxmi', labelKey: 'deps.action.installUpdate', fallback: '安装 / 更新', primary: true },
            ],
        },
    ],
    eff: [
        {
            key: 'eff_runtime',
            ecosystem: 'eff',
            labelKey: 'deps.effRuntime',
            fallbackTitle: 'EFF 运行时框架 (eff.dll)',
            actions: [
                { action: 'uninstall-eff-runtime', labelKey: 'deps.action.uninstall', fallback: '卸载', destructive: true },
                { action: 'install-eff-runtime', labelKey: 'deps.action.install', fallback: '安装 / 更新', primary: true },
            ],
        },
        {
            key: 'eff_switcher',
            ecosystem: 'eff',
            labelKey: 'deps.effSwitcher',
            fallbackTitle: 'EFF Mod Switcher 游戏内切换器',
            actions: [
                { action: 'uninstall-switcher', labelKey: 'deps.action.uninstall', fallback: '卸载', destructive: true },
                { action: 'install-switcher', labelKey: 'deps.action.install', fallback: '安装 / 更新', primary: true },
            ],
        },
        {
            key: 'blender',
            ecosystem: 'eff',
            labelKey: 'deps.blender',
            fallbackTitle: 'Blender 5.2.5 Portable',
            canBrowse: 'file',
            browseFilter: 'Blender (blender.exe)|blender.exe|All files (*.*)|*.*',
            settingKey: 'blender_path',
            installAllAction: 'install-blender',
            actions: [
                { action: 'install-blender', labelKey: 'deps.action.downloadInstall', fallback: '下载安装', primary: true },
            ],
        },
        {
            key: 'eff_addon',
            ecosystem: 'eff',
            labelKey: 'deps.addon',
            fallbackTitle: 'EFF Blender 插件',
            canBrowse: 'dir',
            settingKey: 'eff_addon_path',
            installAllAction: 'update-addon',
            actions: [
                { action: 'update-addon', labelKey: 'deps.action.installUpdate', fallback: '安装 / 更新', primary: true },
            ],
        },
        {
            key: 'shared_tools',
            ecosystem: 'eff',
            labelKey: 'deps.sharedTools',
            fallbackTitle: 'EFF Shared Native Tools',
            installAllAction: 'install-shared-tools',
            actions: [
                { action: 'install-shared-tools', labelKey: 'deps.action.autoPrepare', fallback: '自动准备', primary: true },
            ],
        },
        {
            key: 'animestudio',
            ecosystem: 'eff',
            labelKey: 'deps.animestudio',
            fallbackTitle: 'AnimeStudio',
            canBrowse: 'file',
            browseFilter: 'AnimeStudio (AnimeStudio.GUI.exe)|AnimeStudio.GUI.exe|All files (*.*)|*.*',
            settingKey: 'animestudio_path',
            installAllAction: 'update-animestudio',
            actions: [
                { action: 'update-animestudio', labelKey: 'deps.action.installUpdate', fallback: '安装 / 更新', primary: true },
            ],
        },
        {
            key: 'eff_index',
            ecosystem: 'eff',
            labelKey: 'deps.index',
            fallbackTitle: 'Endfield 资产索引 (eidx)',
            actions: [
                { action: 'import-index', labelKey: 'deps.action.importLocal', fallback: '导入本地包' },
                { action: 'download-index', labelKey: 'deps.action.downloadPrebuilt', fallback: '下载预构建索引' },
                { action: 'update-index', labelKey: 'deps.action.updateIndex', fallback: '本地增量更新', primary: true },
            ],
        },
    ],
    bem: [
        {
            key: 'be_runtime',
            ecosystem: 'bem',
            labelKey: 'deps.beRuntimeCard',
            fallbackTitle: 'Better Endfield Next (BEM 运行时 / 启动器)',
            canBrowse: 'file',
            browseFilter: 'Better Endfield (*.exe)|*.exe|All files (*.*)|*.*',
            settingKey: 'be_launcher_path',
            actions: [
                { action: 'install-be-runtime', labelKey: 'deps.action.downloadLaunchSetup', fallback: '下载并运行安装程序', primary: true },
            ],
        },
        {
            key: 'bem_tools',
            ecosystem: 'bem',
            labelKey: 'deps.bemTools',
            fallbackTitle: 'BEM-Tools (BemConverter & 角色资料库)',
            installAllAction: 'install-bem-tools',
            actions: [
                { action: 'install-bem-tools', labelKey: 'deps.action.installUpdate', fallback: '安装 / 更新', primary: true },
            ],
        },
    ],
};

const ECO_CUSTOM_PATHS: Record<
    'efmi' | 'bem',
    Array<{ key: string; labelKey: string; fallback: string; kind: 'dir' | 'file' }>
> = {
    efmi: [
        { key: 'efmi_mods_dir', labelKey: 'deps.efmiModsDir', fallback: 'EFMI Mods 目录 (XXMI)', kind: 'dir' },
        { key: 'xxmi_launcher_path', labelKey: 'deps.xxmiLauncher', fallback: 'XXMI Launcher.exe 路径', kind: 'file' },
    ],
    bem: [
        { key: 'bem_dir', labelKey: 'deps.bemDir', fallback: 'Better Endfield custom-model 目录', kind: 'dir' },
        { key: 'be_launcher_path', labelKey: 'deps.beLauncher', fallback: 'Better Endfield 启动器路径', kind: 'file' },
    ],
};

interface CacheBucketInfo {
    id: string;
    bytes: number;
    sizeMb: number;
    files: number;
    safeDefault: boolean;
    paths: string[];
}

interface CacheSummary {
    buckets: CacheBucketInfo[];
    totalBytes: number;
    totalMb: number;
    reclaimableBytes: number;
    reclaimableMb: number;
}

const CACHE_BUCKET_LABELS: Record<string, { key: string; fallback: string }> = {
    dropped_efmi: { key: 'deps.cache.droppedEfmi', fallback: '拖入暂存目录 (work/dropped-efmi)' },
    exports: { key: 'deps.cache.exports', fallback: '转换导出副本 (outputs/exports)' },
    convert_work: { key: 'deps.cache.convertWork', fallback: '转换中间文件与日志 (work/convert)' },
    official_blend: { key: 'deps.cache.officialBlend', fallback: '官方角色 .blend 缓存' },
    viewer_tex: { key: 'deps.cache.viewerTex', fallback: '3D 预览贴图缓存 (viewer-tex)' },
    viewer_cache: { key: 'deps.cache.viewerCache', fallback: 'EFMI/BEM 预览网格缓存' },
    viewer_official: { key: 'deps.cache.viewerOfficial', fallback: '非角色官方预览解包缓存' },
    animestudio_bundles: { key: 'deps.cache.animestudioBundles', fallback: 'AnimeStudio 原始 .ab 包缓存' },
    downloads: { key: 'deps.cache.downloads', fallback: '安装包与下载缓存' },
    official_sources: { key: 'deps.cache.officialSources', fallback: '官方角色解包底座 (eff-character-sources)' },
};

function formatCacheSize(bytes: number): string {
    if (bytes >= 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
    if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
    if (bytes >= 1024) return `${(bytes / 1024).toFixed(0)} KB`;
    return `${bytes} B`;
}

const DEPS_TAB_KEY = 'studio.deps.activeTab';

function readStoredDepsTab(fallback: EcosystemId): EcosystemId {
    try {
        const raw = window.localStorage.getItem(DEPS_TAB_KEY);
        if (raw === 'efmi' || raw === 'eff' || raw === 'bem') return raw;
    } catch {
        // ignore
    }
    return fallback;
}

export function DepsPage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const settings = useAppStore((s) => s.settings);
    const updateSettings = useAppStore((s) => s.updateSettings);
    const activeEcosystem = useAppStore((s) => s.activeEcosystem);
    const [tab, setTab] = useState<EcosystemId>(() => readStoredDepsTab(activeEcosystem));
    useEffect(() => {
        try {
            window.localStorage.setItem(DEPS_TAB_KEY, tab);
        } catch {
            // ignore
        }
    }, [tab]);
    const [deps, setDeps] = useState<DepsInfo | null>(null);
    const [wine, setWine] = useState<WineStatus | null>(null);
    const [runtimes, setRuntimes] = useState<EcosystemStatusSnapshot | null>(null);
    const [updateReport, setUpdateReport] = useState<UpdateCheckReport | null>(null);
    const [checkingUpdates, setCheckingUpdates] = useState(false);
    const [installJobs, setInstallJobs] = useState<Record<string, string>>({});
    const [editingKey, setEditingKey] = useState<string | null>(null);
    const [pathDraft, setPathDraft] = useState('');
    const [cacheSummary, setCacheSummary] = useState<CacheSummary | null>(null);
    const [cacheLoading, setCacheLoading] = useState(false);
    const [clearingBucket, setClearingBucket] = useState<string | null>(null);
    const jobs = useJobStore((s) => s.jobs);

    const refreshCache = useCallback(() => {
        setCacheLoading(true);
        call<CacheSummary>('app.cacheSummary')
            .then((result) => setCacheSummary(result))
            .catch(() => setCacheSummary(null))
            .finally(() => setCacheLoading(false));
    }, []);

    const clearCache = useCallback(async (buckets?: string[], key = 'safe') => {
        setClearingBucket(key);
        try {
            const res = await call<{ summary: CacheSummary }>('app.clearCache', buckets ? { buckets } : {});
            if (res?.summary) {
                setCacheSummary(res.summary);
            } else {
                refreshCache();
            }
        } catch {
            // ignore
        } finally {
            setClearingBucket(null);
        }
    }, [refreshCache]);

    const probe = useCallback(() => {
        call<{ deps: DepsInfo }>('deps.list')
            .then((result) => setDeps(result.deps))
            .catch(() => setDeps(null));
        call<EcosystemStatusSnapshot>('ecosystem.runtime.probe')
            .then((snap) => setRuntimes(snap))
            .catch(() => setRuntimes(null));
    }, []);

    const refreshWine = useCallback(() => {
        call<{ wine: WineStatus }>('deps.wineStatus')
            .then((result) => setWine(result.wine))
            .catch(() => setWine(null));
    }, []);

    const checkUpdates = useCallback((force: boolean) => {
        setCheckingUpdates(true);
        call<UpdateCheckReport>('app.checkUpdates', { force })
            .then((result) => setUpdateReport(result))
            .catch(() => undefined)
            .finally(() => setCheckingUpdates(false));
    }, []);

    useEffect(() => {
        probe();
        checkUpdates(false);
        refreshWine();
        refreshCache();
    }, [probe, checkUpdates, refreshWine, refreshCache]);

    const updatesByKey: Record<string, ModuleUpdateInfo> = {};
    for (const m of updateReport?.modules ?? []) {
        updatesByKey[m.key] = m;
    }
    const studioUpdate = updatesByKey.studio;
    const totalUpdateCount = (updateReport?.modules ?? []).filter((m) => m.has_update).length;

    const terminalSignature = Object.entries(installJobs)
        .map(([key, jobId]) => `${key}:${jobs[jobId]?.status ?? 'running'}`)
        .join('|');
    useEffect(() => {
        const anyTerminal = Object.values(installJobs).some((jobId) => {
            const status = jobs[jobId]?.status;
            return status === 'done' || status === 'error' || status === 'cancelled';
        });
        if (anyTerminal) {
            const timer = setTimeout(() => {
                probe();
                checkUpdates(true);
                setInstallJobs((current) => {
                    const next = { ...current };
                    for (const [key, jobId] of Object.entries(next)) {
                        const status = jobs[jobId]?.status;
                        if (status === 'done' || status === 'error' || status === 'cancelled') {
                            delete next[key];
                        }
                    }
                    return next;
                });
            }, 600);
            return () => clearTimeout(timer);
        }
    }, [terminalSignature, installJobs, jobs, probe, checkUpdates]);

    const runAction = async (cardKey: string, action: string) => {
        try {
            let indexFile: string | undefined;
            if (action === 'import-index') {
                const picked = await call<{ path: string }>('app.pickFile', {
                    title: t('deps.pickIndexTitle', '选择离线 .effindex / .gz 索引包'),
                    filter: 'Index Archives (*.gz;*.effindex;*.eidx)|*.gz;*.effindex;*.eidx|All files (*.*)|*.*',
                });
                if (!picked.path) return;
                indexFile = picked.path;
            }
            const result = await call<{ jobId?: string }>('deps.install', {
                component: action,
                indexFile,
            });
            if (result.jobId) {
                setInstallJobs((current) => ({ ...current, [cardKey]: result.jobId as string }));
            }
        } catch (error) {
            console.error('dep action failed to start', error);
        }
    };

    const activeCards = ECO_DEP_CARDS[tab];
    const installAll = async () => {
        try {
            const missingCards = activeCards.filter((c) => c.installAllAction && deps?.[c.key]?.ok !== true);
            if (!missingCards.length) return;
            const actions = missingCards.map((c) => c.installAllAction as string);
            const res = await call<{ jobId?: string }>('deps.install', {
                component: 'all',
                components: actions,
            });
            if (res.jobId) {
                setInstallJobs((current) => {
                    const next = { ...current };
                    for (const c of missingCards) {
                        next[c.key] = res.jobId as string;
                    }
                    return next;
                });
            }
        } catch (error) {
            console.error('install-all failed to start', error);
        }
    };

    const cancel = async (componentKey: string) => {
        const jobId = installJobs[componentKey];
        if (jobId) {
            await call('deps.cancel', { jobId }).catch(() => undefined);
        }
    };

    const browseForCard = async (card: DepCardSpec, currentPath: string) => {
        if (!card.settingKey) return;
        try {
            const res =
                card.canBrowse === 'file'
                    ? await call<{ path: string }>('app.pickFile', {
                          title: card.fallbackTitle,
                          filter: card.browseFilter,
                      })
                    : await call<{ path: string }>('app.pickDirectory', {
                          title: card.fallbackTitle,
                          initialDir: currentPath,
                      });
            if (res.path) {
                updateSettings({ [card.settingKey]: res.path });
                await call('settings.set', { patch: { [card.settingKey]: res.path } }).catch(() => undefined);
                probe();
            }
        } catch {
            setEditingKey(card.key);
            setPathDraft(currentPath);
        }
    };

    const openDir = async (rawPath: string) => {
        if (!rawPath) return;
        try {
            if (isTauri()) {
                await invoke('open_path', { path: rawPath });
            } else {
                await call('app.openPath', { path: rawPath });
            }
        } catch {
            // ignore
        }
    };

    const saveCustomPath = async (settingKey: string) => {
        const clean = pathDraft.trim().replace(/^"|"$/g, '');
        updateSettings({ [settingKey]: clean });
        await call('settings.set', { patch: { [settingKey]: clean } }).catch(() => undefined);
        setEditingKey(null);
        probe();
    };

    const patchSetting = async (patch: Record<string, unknown>) => {
        updateSettings(patch);
        if (typeof patch.language === 'string') {
            applyLanguage(patch.language);
        }
        await call('settings.set', { patch }).catch(() => undefined);
        if (typeof patch.language === 'string') {
            await call('app.setLanguage', { language: toBackendLanguage(patch.language) }).catch(() => undefined);
        }
        if ('wine_prefix' in patch || 'wine_binary' in patch) {
            refreshWine();
        }
        if (Object.keys(patch).some((k) => k.endsWith('_dir') || k.endsWith('_path'))) {
            probe();
        }
    };

    const saveWinePrefix = async (value: string) => {
        const clean = value.trim().replace(/^"|"$/g, '');
        updateSettings({ wine_prefix: clean });
        await call('settings.set', { patch: { wine_prefix: clean || null } }).catch(() => undefined);
        setEditingKey(null);
        refreshWine();
        probe();
    };

    const browseWinePrefix = async () => {
        const current = String(settings.wine_prefix || wine?.prefix || '');
        try {
            const picked = await call<{ path: string }>('app.pickDirectory', {
                title: t('deps.wine.title', 'Wine 运行环境'),
                initialDir: current,
            });
            if (picked.path) await saveWinePrefix(picked.path);
        } catch {
            setEditingKey('wine_prefix');
            setPathDraft(current);
        }
    };

    const anyMissingInTab = deps != null && activeCards.some((c) => c.installAllAction && deps[c.key]?.ok !== true);

    const ecoUpdateCount = (eco: EcosystemId): number =>
        ECO_DEP_CARDS[eco].filter((c) => updatesByKey[c.key]?.has_update || deps?.[c.key]?.needs_update).length;

    const renderDepCard = (card: DepCardSpec) => {
        const entry = deps?.[card.key];
        const modUpdate = updatesByKey[card.key];
        const ok = entry?.ok === true;
        const disabled = entry?.disabled === true;
        const needsUpdate = entry?.needs_update === true || modUpdate?.has_update === true;
        const installed = entry?.installed ?? ok;
        const jobId = installJobs[card.key];
        const job = jobId ? jobs[jobId] : undefined;
        const running = job?.status === 'running';
        const progress = job?.progress as { percent?: number; name?: string } | undefined;
        const isEditing = editingKey === card.key;
        const titleText = entry?.name || t(card.labelKey, card.fallbackTitle);

        const badgeTone: PillTone = needsUpdate
            ? 'info'
            : disabled
              ? 'neutral'
              : ok
                ? 'success'
                : 'warning';
        const badgeText = needsUpdate
            ? t('deps.status.updateAvailable', '可更新')
            : disabled
              ? t('deps.status.installedDisabled', '已安装（已停用）')
              : ok
                ? t('home.ok', '就绪')
                : card.key === 'eff_switcher' || card.key === 'eff_runtime' || card.key === 'bem_tools' || card.key === 'xxmi_launcher' || card.key === 'be_runtime'
                  ? t('deps.status.notInstalled', '未安装')
                  : t('deps.status.notReady', '未就绪');

        // Clean, non-duplicated version & update pills
        const versionText = installed
            ? modUpdate?.has_update && modUpdate.remote_version && modUpdate.remote_version !== modUpdate.local_version
                ? `${modUpdate.local_version || entry?.version || '-'} → ${modUpdate.remote_version}`
                : modUpdate?.local_version || entry?.version || ''
            : '';

        const showRemoteLatest =
            !installed && modUpdate?.remote_version && modUpdate.remote_version !== '-';
        const showStatusPill =
            Boolean(modUpdate) &&
            (modUpdate!.has_update || Boolean(modUpdate!.error) || (installed && Boolean(modUpdate!.status_text)));

        const summaryText =
            entry?.path && entry?.hint && !entry.path.includes(entry.hint)
                ? `${entry.path}  (${entry.hint})`
                : entry?.path || entry?.hint || entry?.version || '—';

        return (
            <StudioCard key={card.key} padding="12px 16px">
                <div className={styles.cardTop}>
                    <Text weight="semibold" size={300}>
                        {titleText}
                    </Text>
                    {deps == null ? <Spinner size="extra-small" /> : <StatusPill tone={badgeTone}>{badgeText}</StatusPill>}
                    {versionText && versionText !== badgeText ? (
                        <StatusPill tone={modUpdate?.has_update ? 'info' : 'neutral'}>{versionText}</StatusPill>
                    ) : null}
                    {showRemoteLatest ? (
                        <StatusPill tone="neutral">
                            {t('deps.remoteLatest', '最新 {{version}}', { version: modUpdate!.remote_version })}
                        </StatusPill>
                    ) : null}
                    {showStatusPill && modUpdate!.status_text !== badgeText ? (
                        <StatusPill tone={modUpdate!.has_update ? 'info' : modUpdate!.error ? 'warning' : 'success'}>
                            {modUpdate!.status_text}
                        </StatusPill>
                    ) : checkingUpdates &&
                      (card.key === 'eff_runtime' || card.key === 'eff_addon' || card.key === 'animestudio' || card.key === 'bem_tools' || card.key === 'xxmi_launcher' || card.key === 'be_runtime') ? (
                        <Spinner size="extra-small" />
                    ) : null}
                    <div style={{ flex: 1 }} />

                    <div className={styles.actionsRow}>
                        <Button
                            size="small"
                            appearance="subtle"
                            icon={<ExternalLinkIcon size={13} />}
                            disabled={!entry?.path}
                            title={t('deps.openDir', '打开所在目录')}
                            onClick={() => void openDir(entry?.path || '')}
                        />

                        {card.canBrowse && card.settingKey ? (
                            <>
                                <Button
                                    size="small"
                                    appearance="subtle"
                                    icon={<FolderIcon size={13} />}
                                    onClick={() => void browseForCard(card, String(settings[card.settingKey!] || entry?.path || ''))}
                                >
                                    {t('deps.browse', '浏览…')}
                                </Button>
                                <Button
                                    size="small"
                                    appearance="subtle"
                                    onClick={() => {
                                        if (isEditing) setEditingKey(null);
                                        else {
                                            setEditingKey(card.key);
                                            setPathDraft(String(settings[card.settingKey!] || entry?.path || ''));
                                        }
                                    }}
                                >
                                    {t('deps.customPath')}
                                </Button>
                            </>
                        ) : null}

                        {running ? (
                            <Button size="small" onClick={() => void cancel(card.key)}>
                                {t('deps.cancel')}
                            </Button>
                        ) : (
                            card.actions.map((act) => {
                                if (act.destructive && !installed) return null;
                                if (act.action === 'uninstall-xxmi' && !entry?.managed) return null;
                                let label = t(act.labelKey, act.fallback);
                                if (act.action === 'install-switcher') {
                                    label = needsUpdate
                                        ? t('deps.action.updatePlugin', '更新插件')
                                        : ok
                                          ? t('deps.action.reinstall', '重装')
                                          : t('deps.action.install', '安装');
                                } else if (act.action === 'install-eff-runtime') {
                                    label = needsUpdate
                                        ? t('home.updateBtn', '更新')
                                        : installed
                                          ? t('deps.action.checkUpdate', '检查更新')
                                          : t('deps.action.install', '安装');
                                } else if (needsUpdate && act.primary) {
                                    label = t('home.updateBtn', '更新');
                                }
                                const actionDisabled =
                                    (act.action === 'install-switcher' || act.action === 'install-eff-runtime') &&
                                    entry?.installable === false;
                                return (
                                    <Button
                                        key={act.action}
                                        size="small"
                                        appearance={act.primary ? 'primary' : 'secondary'}
                                        icon={act.destructive ? <TrashIcon size={13} /> : undefined}
                                        disabled={actionDisabled}
                                        onClick={() => void runAction(card.key, act.action)}
                                    >
                                        {label}
                                    </Button>
                                );
                            })
                        )}
                    </div>
                </div>

                <Text
                    size={200}
                    style={{
                        color: 'var(--studio-text-muted)',
                        wordBreak: 'break-all',
                        display: 'block',
                        marginTop: 5,
                    }}
                >
                    {summaryText}
                </Text>

                {running ? (
                    <div style={{ marginTop: 8 }}>
                        <ProgressBar value={typeof progress?.percent === 'number' ? progress.percent / 100 : undefined} />
                        {progress?.name ? (
                            <Text size={100} style={{ color: 'var(--studio-text-muted)', marginTop: 3, display: 'block' }}>
                                {progress.name}
                            </Text>
                        ) : null}
                    </div>
                ) : null}

                {isEditing && card.settingKey ? (
                    <div style={{ display: 'flex', gap: 8, marginTop: 10, alignItems: 'center' }}>
                        <Input
                            size="small"
                            style={{ flex: 1 }}
                            value={pathDraft}
                            onChange={(e) => setPathDraft(e.target.value)}
                            onKeyDown={(e) => {
                                if (e.key === 'Enter') void saveCustomPath(card.settingKey!);
                            }}
                        />
                        <Button size="small" appearance="primary" onClick={() => void saveCustomPath(card.settingKey!)}>
                            {t('common.confirm')}
                        </Button>
                        <Button size="small" onClick={() => setEditingKey(null)}>
                            {t('common.cancel')}
                        </Button>
                    </div>
                ) : null}
            </StudioCard>
        );
    };

    const renderEcoPathsCard = (eco: 'efmi' | 'bem') => {
        const rt = runtimes?.ecosystems?.[eco];
        const rows = ECO_CUSTOM_PATHS[eco];
        return (
            <StudioCard padding="14px 16px">
                <div className={styles.cardTop} style={{ marginBottom: 8 }}>
                    <Text weight="semibold" size={300}>
                        {eco === 'efmi'
                            ? t('deps.efmiRuntimeCard', 'XXMI / EFMI 运行环境与路径')
                            : t('deps.bemRuntimeCard', 'Better Endfield (BEM) 运行环境与路径')}
                    </Text>
                    {rt ? (
                        <StatusPill tone={rt.installed ? (rt.enabled ? 'success' : 'neutral') : 'warning'}>
                            {rt.installed
                                ? rt.enabled
                                    ? t('loader.enabled', '已启用')
                                    : t('loader.disabled', '已停用')
                                : t('loader.notInstalled', '未安装')}
                        </StatusPill>
                    ) : null}
                    {rt?.version ? <StatusPill tone="neutral">{rt.version}</StatusPill> : null}
                </div>
                {rt?.root_path ? (
                    <Text size={100} style={{ color: 'var(--studio-text-muted)', display: 'block', marginBottom: 8, wordBreak: 'break-all' }}>
                        {rt.root_path}
                    </Text>
                ) : null}
                {rows.map(({ key, labelKey, fallback, kind }) => (
                    <div key={key} className={styles.prefRow}>
                        <Text size={200} style={{ width: 230, flexShrink: 0 }}>
                            {t(labelKey, fallback)}
                        </Text>
                        <Input
                            size="small"
                            style={{ flex: 1 }}
                            value={String(settings[key] ?? '')}
                            placeholder={t('deps.autoDetectPlaceholder', '留空自动探测')}
                            onChange={(_, d) => void patchSetting({ [key]: d.value })}
                        />
                        <Button
                            size="small"
                            icon={<FolderIcon size={13} />}
                            onClick={() => {
                                void (async () => {
                                    const picked =
                                        kind === 'dir'
                                            ? await call<{ path: string }>('app.pickDirectory', { title: t(labelKey, fallback) })
                                            : await call<{ path: string }>('app.pickFile', {
                                                  title: t(labelKey, fallback),
                                                  filter: 'Executables (*.exe)|*.exe|All files (*.*)|*.*',
                                              });
                                    if (picked?.path) void patchSetting({ [key]: picked.path });
                                })();
                            }}
                        >
                            {t('common.browse', '浏览')}
                        </Button>
                    </div>
                ))}
            </StudioCard>
        );
    };

    return (
        <div>
            <PageHeader
                title={t('deps.title')}
                badge={
                    totalUpdateCount > 0 ? (
                        <StatusPill tone="info">
                            {t('home.updatesAvailable', '{{count}} 个可用更新', { count: totalUpdateCount })}
                        </StatusPill>
                    ) : updateReport?.checked_at ? (
                        <StatusPill tone="success">
                            {t('deps.allUpToDate', '组件均为最新')} · {updateReport.checked_at}
                        </StatusPill>
                    ) : undefined
                }
                actions={
                    <>
                        <Button
                            icon={checkingUpdates ? <Spinner size="extra-small" /> : <RefreshIcon size={14} />}
                            disabled={checkingUpdates}
                            onClick={() => checkUpdates(true)}
                        >
                            {t('home.checkUpdates', '检查更新')}
                        </Button>
                        <Button icon={<RefreshIcon size={14} />} onClick={probe}>
                            {t('deps.probe')}
                        </Button>
                        {activeCards.some((c) => c.installAllAction) ? (
                            <Button
                                appearance="primary"
                                icon={<DownloadIcon size={14} />}
                                disabled={!anyMissingInTab}
                                onClick={() => void installAll()}
                            >
                                {t('deps.installAll')}
                            </Button>
                        ) : null}
                    </>
                }
            />

            {studioUpdate?.has_update ? (
                <StudioCard tone="info" padding="10px 14px" style={{ marginBottom: 10 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                        <Text size={200} weight="semibold">
                            {studioUpdate.name}: {studioUpdate.local_version} → {studioUpdate.remote_version}
                        </Text>
                        <StatusPill tone="info">{studioUpdate.status_text}</StatusPill>
                        <div style={{ flex: 1 }} />
                        {studioUpdate.url ? (
                            <Button
                                size="small"
                                appearance="primary"
                                icon={<ExternalLinkIcon size={13} />}
                                onClick={() => window.open(studioUpdate.url, '_blank', 'noopener')}
                            >
                                {t('deps.openRelease', '前往下载')}
                            </Button>
                        ) : null}
                    </div>
                </StudioCard>
            ) : null}

            <div className={styles.stack}>
                {/* Shared Game Directory */}
                {renderDepCard(GAME_DIR_CARD)}

                {/* 3-Ecosystem Dependencies Tab Switcher */}
                <div className={styles.tabBar} role="tablist" aria-label={t('deps.ecoTabsLabel', '按生态查看依赖')}>
                    {ECOSYSTEM_ORDER.map((eco) => {
                        const spec = ECOSYSTEM_SPECS[eco];
                        const active = tab === eco;
                        const upd = ecoUpdateCount(eco);
                        const rt = runtimes?.ecosystems?.[eco];
                        return (
                            <button
                                key={eco}
                                type="button"
                                role="tab"
                                aria-selected={active}
                                className={styles.tabBtn}
                                onClick={() => setTab(eco)}
                                style={
                                    active
                                        ? {
                                              backgroundColor: 'var(--studio-card-bg)',
                                              color: 'var(--studio-text)',
                                              borderColor: spec.accentColor + '88',
                                              boxShadow: '0 1px 3px rgba(0,0,0,0.08)',
                                          }
                                        : undefined
                                }
                            >
                                <span
                                    style={{
                                        width: 8,
                                        height: 8,
                                        borderRadius: '50%',
                                        background: rt?.installed ? spec.accentColor : 'var(--studio-text-muted)',
                                        opacity: rt?.installed ? 1 : 0.45,
                                    }}
                                />
                                <span>{spec.shortLabel}</span>
                                {upd > 0 ? (
                                    <StatusPill tone="info">{upd}</StatusPill>
                                ) : null}
                            </button>
                        );
                    })}
                </div>

                {/* Ecosystem-specific dependency cards & paths */}
                {tab === 'efmi' ? (
                    <>
                        {ECO_DEP_CARDS.efmi.map(renderDepCard)}
                        {renderEcoPathsCard('efmi')}
                        <StudioCard padding="12px 16px">
                            <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                                {t(
                                    'deps.efmiNoExtraTools',
                                    'EFMI 生态为原生源模组模式，仅需 XXMI Launcher 与 EFMI Mods 目录，无需安装 Blender 或转换工具。',
                                )}
                            </Text>
                        </StudioCard>
                    </>
                ) : tab === 'eff' ? (
                    <>{ECO_DEP_CARDS.eff.map(renderDepCard)}</>
                ) : (
                    <>
                        {ECO_DEP_CARDS.bem.map(renderDepCard)}
                        {renderEcoPathsCard('bem')}
                    </>
                )}

                {/* Wine runtime card (non-Windows hosts only) */}
                {!IS_WINDOWS_HOST ? (
                <StudioCard padding="14px 16px" style={{ marginTop: 4 }}>
                    <div className={styles.cardTop}>
                        <Text weight="semibold" size={400}>
                            {t('deps.wine.title', 'Wine 运行环境')}
                        </Text>
                        {wine == null ? (
                            <Spinner size="extra-small" />
                        ) : !wine.valid ? (
                            <StatusPill tone="warning">{t('deps.wine.badge.invalid', '前缀无效')}</StatusPill>
                        ) : wine.dotnet10 ? (
                            <StatusPill tone="success">{t('deps.wine.badge.ready', '前缀就绪')}</StatusPill>
                        ) : (
                            <StatusPill tone="warning">{t('deps.wine.badge.noDotnet10', '缺少 .NET 10')}</StatusPill>
                        )}
                        <div style={{ flex: 1 }} />
                        <Button size="small" appearance="subtle" icon={<FolderIcon size={13} />} onClick={() => void browseWinePrefix()}>
                            {t('deps.browse', '浏览…')}
                        </Button>
                        <Button
                            size="small"
                            appearance="subtle"
                            onClick={() => {
                                setEditingKey(editingKey === 'wine_prefix' ? null : 'wine_prefix');
                                setPathDraft(String(settings.wine_prefix || wine?.prefix || ''));
                            }}
                        >
                            {t('deps.customPath', '自定义路径')}
                        </Button>
                        <Button size="small" appearance="subtle" onClick={() => void patchSetting({ wine_prefix: null })}>
                            {t('deps.wine.useAuto', '自动检测')}
                        </Button>
                        <Button size="small" appearance="subtle" icon={<RefreshIcon size={13} />} onClick={refreshWine}>
                            {t('deps.wine.refresh', '重新检测')}
                        </Button>
                    </div>
                    <Text
                        size={200}
                        style={{ color: 'var(--studio-text-muted)', wordBreak: 'break-all', display: 'block', marginTop: 5 }}
                    >
                        {wine
                            ? `${wine.prefix || '—'}${
                                  wine.configured
                                      ? '  (' + t('deps.wine.source.settings', '来自设置') + ')'
                                      : wine.source === 'auto'
                                        ? '  (' + t('deps.wine.source.auto', '自动探测') + ')'
                                        : '  (' + t('deps.wine.source.env', '环境变量 {{key}}', { key: wine.source }) + ')'
                              }`
                            : '—'}
                    </Text>
                    <Text size={200} style={{ color: 'var(--studio-text-muted)', display: 'block', marginTop: 3 }}>
                        {wine?.dotnet10
                            ? t('deps.wine.dotnet10Ready', '已检测到 .NET {{version}}（Windows Desktop 运行时）', {
                                  version: wine.dotnet10Version,
                              })
                            : wine?.dotnetVersions?.length
                              ? t('deps.wine.dotnet10Other', '未检测到 .NET 10（当前运行时：{{versions}}）', {
                                    versions: wine.dotnetVersions.join(', '),
                                })
                              : wine?.dotnetFramework
                                ? t('deps.wine.dotnetFrameworkOnly', '未检测到 .NET 10（仅有 .NET Framework {{version}}）', {
                                      version: wine.dotnetFramework,
                                  })
                                : wine?.dotnetMono
                                  ? t('deps.wine.dotnetMono10', '仅检测到 Wine Mono，未检测到 .NET 10')
                                  : t('deps.wine.dotnet10Missing', '未检测到 .NET 10 — AnimeStudio 需要 .NET 10 桌面运行时')}
                    </Text>
                    {wine && wine.valid && !wine.dotnet10 ? (
                        <Text size={200} style={{ color: 'var(--studio-text-muted)', display: 'block', marginTop: 3 }}>
                            {t(
                                'deps.wine.hint10',
                                'AnimeStudio 基于 net10.0-windows，需要 .NET 10 桌面运行时：请选择已安装 .NET 10 的前缀（游戏前缀通常已带），或在当前前缀安装 windowsdesktop-runtime 10.0 后重新检测。',
                            )}
                        </Text>
                    ) : null}
                    {wine?.wine ? (
                        <Text size={200} style={{ color: 'var(--studio-text-muted)', wordBreak: 'break-all', display: 'block', marginTop: 3 }}>
                            {t('deps.wine.binary', 'Wine 命令')}: {wine.wine}
                        </Text>
                    ) : null}
                    {editingKey === 'wine_prefix' ? (
                        <div style={{ display: 'flex', gap: 8, marginTop: 10, alignItems: 'center' }}>
                            <Input
                                size="small"
                                style={{ flex: 1 }}
                                value={pathDraft}
                                placeholder="/home/user/Games/endfield"
                                onChange={(e) => setPathDraft(e.target.value)}
                                onKeyDown={(e) => {
                                    if (e.key === 'Enter') void saveWinePrefix(pathDraft);
                                }}
                            />
                            <Button size="small" appearance="primary" onClick={() => void saveWinePrefix(pathDraft)}>
                                {t('common.confirm')}
                            </Button>
                            <Button size="small" onClick={() => setEditingKey(null)}>
                                {t('common.cancel')}
                            </Button>
                        </div>
                    ) : null}
                </StudioCard>
                ) : null}

                {/* Cache & Storage Management Card */}
                <StudioCard padding="14px 16px" style={{ marginTop: 4 }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', marginBottom: 8 }}>
                        <div>
                            <Text weight="semibold" size={400} style={{ display: 'block' }}>
                                {t('deps.cacheTitle', '缓存与存储管理')}
                            </Text>
                            <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                                {cacheSummary
                                    ? t('deps.cacheSummaryLine', '总计 {{total}} · 可安全清理 {{reclaimable}}', {
                                          total: formatCacheSize(cacheSummary.totalBytes),
                                          reclaimable: formatCacheSize(cacheSummary.reclaimableBytes),
                                      })
                                    : t('deps.cacheHint', '查看并清理临时解压、贴图缓存、AnimeStudio 包缓存等磁盘占用。')}
                            </Text>
                        </div>
                        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                            <Button
                                size="small"
                                icon={cacheLoading ? <Spinner size="extra-small" /> : <RefreshIcon size={14} />}
                                disabled={cacheLoading || clearingBucket !== null}
                                onClick={refreshCache}
                            >
                                {t('common.refresh', '刷新')}
                            </Button>
                            <Button
                                size="small"
                                appearance="primary"
                                icon={clearingBucket === 'safe' ? <Spinner size="extra-small" /> : <TrashIcon size={14} />}
                                disabled={
                                    clearingBucket !== null ||
                                    !cacheSummary ||
                                    cacheSummary.reclaimableBytes <= 0
                                }
                                onClick={() => void clearCache(undefined, 'safe')}
                            >
                                {t('deps.cacheCleanSafe', '一键清理安全缓存')}
                            </Button>
                        </div>
                    </div>
                    {cacheSummary ? (
                        <div style={{ display: 'flex', flexDirection: 'column' }}>
                            {cacheSummary.buckets
                                .filter((b) => b.bytes > 0 || b.safeDefault)
                                .map((bucket, idx) => {
                                    const meta = CACHE_BUCKET_LABELS[bucket.id];
                                    const label = meta ? t(meta.key, meta.fallback) : bucket.id;
                                    return (
                                        <div key={bucket.id}>
                                            {idx > 0 ? <div style={{ height: 1, backgroundColor: 'var(--studio-border)' }} /> : null}
                                            <div className={styles.prefRow} style={{ padding: '7px 0', gap: 10 }}>
                                                <div style={{ minWidth: 0, flex: 1 }}>
                                                    <Text size={300} style={{ display: 'block' }}>{label}</Text>
                                                    <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                                                        {formatCacheSize(bucket.bytes)} · {bucket.files} {t('deps.cacheFiles', '个文件')}
                                                    </Text>
                                                </div>
                                                <Button
                                                    size="small"
                                                    appearance="subtle"
                                                    icon={clearingBucket === bucket.id ? <Spinner size="extra-small" /> : <TrashIcon size={13} />}
                                                    disabled={bucket.bytes <= 0 || clearingBucket !== null}
                                                    onClick={() => void clearCache([bucket.id], bucket.id)}
                                                >
                                                    {t('deps.cacheClearOne', '清理')}
                                                </Button>
                                            </div>
                                        </div>
                                    );
                                })}
                        </div>
                    ) : null}
                </StudioCard>

                {/* Shared Studio Preferences Card */}
                <StudioCard padding="14px 16px" style={{ marginTop: 4 }}>
                    <Text weight="semibold" size={400} style={{ display: 'block', marginBottom: 6 }}>
                        {t('deps.prefsTitle', '界面与偏好设置')}
                    </Text>
                    <div className={styles.prefRow}>
                        <Text size={300}>{t('common.theme')}</Text>
                        <StudioSelect
                            size="small"
                            style={{ width: 170 }}
                            value={(settings.theme as string) || 'dark'}
                            onChange={(val) => void patchSetting({ theme: val })}
                            options={[
                                { value: 'dark', label: t('common.dark') },
                                { value: 'light', label: t('common.light') },
                                { value: 'system', label: t('common.system') },
                            ]}
                        />
                    </div>
                    <div style={{ height: 1, backgroundColor: 'var(--studio-border)' }} />
                    <div className={styles.prefRow}>
                        <Text size={300}>{t('common.language')}</Text>
                        <StudioSelect
                            size="small"
                            style={{ width: 170 }}
                            value={(() => {
                                const raw = ((settings.language as string) || '').trim().toLowerCase();
                                if (!raw || raw === 'system' || raw === 'auto') return 'system';
                                if (raw === 'en' || raw.startsWith('en-')) return 'en';
                                return 'zh-CN';
                            })()}
                            onChange={(val) => void patchSetting({ language: val })}
                            options={[
                                { value: 'system', label: t('common.system') },
                                { value: 'zh-CN', label: '简体中文' },
                                { value: 'en', label: 'English' },
                            ]}
                        />
                    </div>
                    <div style={{ height: 1, backgroundColor: 'var(--studio-border)' }} />
                    <div className={styles.prefRow} style={{ paddingBottom: 0 }}>
                        <Text size={300}>{t('deps.allowDownload', '缺少工具时自动下载')}</Text>
                        <Switch
                            checked={settings.allow_download !== false}
                            onChange={(_, d) => void patchSetting({ allow_download: d.checked })}
                        />
                    </div>
                </StudioCard>
            </div>
        </div>
    );
}
