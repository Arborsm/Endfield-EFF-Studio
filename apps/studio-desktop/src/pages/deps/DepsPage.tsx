/**
 * Dependencies & Preferences page: Full PySide6 DepsPage parity —
 * all 8 DependencyCards (blender, eff_addon, shared_tools, animestudio, eff_index,
 * game_dir, eff_runtime, eff_switcher), native Browse & Open-Directory buttons,
 * multi-action index/runtime/switcher operations, live progress bars, and Preferences card.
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
import { applyLanguage, toBackendLanguage } from '../../i18n';
import { StudioCard, StatusPill, PageHeader, StudioSelect } from '../../components/StudioPrimitives';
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
    needs_update?: boolean;
    installable?: boolean;
    path?: string;
    version?: string;
    hint?: string;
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
    labelKey: string;
    fallbackTitle: string;
    canBrowse?: 'file' | 'dir';
    browseFilter?: string;
    settingKey?: string;
    installAllAction?: string;
    actions: DepActionSpec[];
}

const DEP_CARDS: DepCardSpec[] = [
    {
        key: 'game_dir',
        labelKey: 'deps.gameDir',
        fallbackTitle: '终末地游戏目录 (Endfield.exe)',
        canBrowse: 'dir',
        settingKey: 'game_dir',
        actions: [],
    },
    {
        key: 'eff_runtime',
        labelKey: 'deps.effRuntime',
        fallbackTitle: 'EFF 运行时框架 (eff.dll)',
        actions: [
            { action: 'uninstall-eff-runtime', labelKey: 'deps.action.uninstall', fallback: '卸载', destructive: true },
            { action: 'install-eff-runtime', labelKey: 'deps.action.install', fallback: '安装 / 更新', primary: true },
        ],
    },
    {
        key: 'eff_switcher',
        labelKey: 'deps.effSwitcher',
        fallbackTitle: 'EFF Mod Switcher 游戏内切换器',
        actions: [
            { action: 'uninstall-switcher', labelKey: 'deps.action.uninstall', fallback: '卸载', destructive: true },
            { action: 'install-switcher', labelKey: 'deps.action.install', fallback: '安装 / 更新', primary: true },
        ],
    },
    {
        key: 'blender',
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
        labelKey: 'deps.sharedTools',
        fallbackTitle: 'EFF Shared Native Tools',
        installAllAction: 'install-shared-tools',
        actions: [
            { action: 'install-shared-tools', labelKey: 'deps.action.autoPrepare', fallback: '自动准备', primary: true },
        ],
    },
    {
        key: 'animestudio',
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
        labelKey: 'deps.index',
        fallbackTitle: 'Endfield 资产索引 (eidx)',
        actions: [
            { action: 'import-index', labelKey: 'deps.action.importLocal', fallback: '导入本地包' },
            { action: 'download-index', labelKey: 'deps.action.downloadPrebuilt', fallback: '下载预构建索引' },
            { action: 'update-index', labelKey: 'deps.action.updateIndex', fallback: '本地增量更新', primary: true },
        ],
    },
];

export function DepsPage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const settings = useAppStore((s) => s.settings);
    const updateSettings = useAppStore((s) => s.updateSettings);
    const [deps, setDeps] = useState<DepsInfo | null>(null);
    const [wine, setWine] = useState<WineStatus | null>(null);
    const [installJobs, setInstallJobs] = useState<Record<string, string>>({});
    const [editingKey, setEditingKey] = useState<string | null>(null);
    const [pathDraft, setPathDraft] = useState('');
    const jobs = useJobStore((s) => s.jobs);

    const probe = useCallback(() => {
        call<{ deps: DepsInfo }>('deps.list')
            .then((result) => setDeps(result.deps))
            .catch(() => setDeps(null));
    }, []);

    const refreshWine = useCallback(() => {
        call<{ wine: WineStatus }>('deps.wineStatus')
            .then((result) => setWine(result.wine))
            .catch(() => setWine(null));
    }, []);

    useEffect(probe, [probe]);
    useEffect(refreshWine, [refreshWine]);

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
    }, [terminalSignature, installJobs, jobs, probe]);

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

    const installAll = async () => {
        try {
            const missingCards = DEP_CARDS.filter((c) => c.installAllAction && deps?.[c.key]?.ok !== true);
            for (const c of missingCards) {
                const res = await call<{ jobId?: string }>('deps.install', { component: c.installAllAction });
                if (res.jobId) {
                    setInstallJobs((current) => ({ ...current, [c.key]: res.jobId as string }));
                }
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
            // Fall back to inline text editing if native picker unavailable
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


    const anyMissing = deps != null && DEP_CARDS.some((c) => c.installAllAction && deps[c.key]?.ok !== true);

    return (
        <div>
            <PageHeader
                title={t('deps.title')}
                actions={
                    <>
                        <Button icon={<RefreshIcon size={14} />} onClick={probe}>
                            {t('deps.probe')}
                        </Button>
                        <Button appearance="primary" icon={<DownloadIcon size={14} />} disabled={!anyMissing} onClick={() => void installAll()}>
                            {t('deps.installAll')}
                        </Button>
                    </>
                }
            />

            <div className={styles.stack}>
                {DEP_CARDS.map((card) => {
                    const entry = deps?.[card.key];
                    const ok = entry?.ok === true;
                    const needsUpdate = entry?.needs_update === true;
                    const installed = entry?.installed ?? ok;
                    const jobId = installJobs[card.key];
                    const job = jobId ? jobs[jobId] : undefined;
                    const running = job?.status === 'running';
                    const progress = job?.progress as { percent?: number; name?: string } | undefined;
                    const isEditing = editingKey === card.key;
                    const titleText = entry?.name || t(card.labelKey, card.fallbackTitle);

                    const badgeTone = ok ? 'success' : needsUpdate ? 'info' : 'warning';
                    const badgeText = ok
                        ? t('home.ok', '就绪')
                        : needsUpdate
                          ? t('deps.status.updateAvailable', '可更新')
                          : card.key === 'eff_switcher' || card.key === 'eff_runtime'
                            ? t('deps.status.notInstalled', '未安装')
                            : t('deps.status.notReady', '未就绪');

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
                                            let label = t(act.labelKey, act.fallback);
                                            if (act.action === 'install-switcher') {
                                                label = needsUpdate
                                                    ? t('deps.action.updatePlugin', '更新插件')
                                                    : ok
                                                      ? t('deps.action.reinstall', '重装')
                                                      : t('deps.action.install', '安装');
                                            } else if (act.action === 'install-eff-runtime') {
                                                label = installed
                                                    ? t('deps.action.checkUpdate', '检查更新')
                                                    : t('deps.action.install', '安装');
                                            }
                                            const disabled =
                                                (act.action === 'install-switcher' || act.action === 'install-eff-runtime') &&
                                                entry?.installable === false;
                                            return (
                                                <Button
                                                    key={act.action}
                                                    size="small"
                                                    appearance={act.primary ? 'primary' : 'secondary'}
                                                    icon={act.destructive ? <TrashIcon size={13} /> : undefined}
                                                    disabled={disabled}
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
                })}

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

                {/* Studio Preferences Card */}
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
