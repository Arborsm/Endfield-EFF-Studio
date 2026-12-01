/**
 * Queue page: Full-height StudioCard table, Add Folder/Archive/Scan EFMI/Clear/Retry,
 * shared Install Dir bar, per-row Enable + Character selector, and GoldButton batch footer.
 */
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from '@tanstack/react-router';
import { invoke } from '@tauri-apps/api/core';
import {
    makeStyles,
    Text,
    Button,
    Checkbox,
    Input,
    ProgressBar,
    Table,
    TableHeader,
    TableRow,
    TableHeaderCell,
    TableBody,
    TableCell,
} from '@fluentui/react-components';
import { call, onNotification } from '../../rpc/client';
import { dropUnknownSummary, type DropUnknownEntry, type DropTrFn } from '../../files/dropFeedback';
import { useJobStore } from '../../stores/jobStore';
import { useAppStore } from '../../stores/appStore';
import { PageContainer, StudioCard, StatusPill, GoldButton, PageHeader, StudioSelect, type PillTone } from '../../components/StudioPrimitives';
import {
    CloseIcon,
    ExternalLinkIcon,
    FolderIcon,
    PlayIcon,
    PlusIcon,
    RefreshIcon,
    SearchIcon,
    TrashIcon,
    ViewerIcon,
} from '../../components/Icons';

const isTauri = () => typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;

const useStyles = makeStyles({
    tableCard: {
        flex: 1,
        minHeight: 0,
        display: 'flex',
        flexDirection: 'column',
    },
    tableWrap: {
        flex: 1,
        minHeight: 0,
        overflow: 'auto',
    },
    emptyDrop: {
        flex: 1,
        minHeight: '220px',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        gap: '10px',
        textAlign: 'center',
        border: '1.5px dashed var(--studio-border-strong)',
        borderRadius: '10px',
        backgroundColor: 'var(--studio-card-subtle)',
        margin: '6px',
        padding: '28px 20px',
    },
    footer: {
        display: 'flex',
        alignItems: 'center',
        gap: '14px',
        flexWrap: 'wrap',
    },
});

interface QueueItem {
    queueId: string;
    name: string;
    modDir: string;
    enabled?: boolean;
    character?: string;
    detectedCharacter?: string;
    detectionReason?: string;
    targetEcosystem?: 'eff' | 'bem';
    status: 'pending' | 'running' | 'done' | 'error' | 'cancelled';
    jobId?: string;
    error?: string;
    artifacts?: { installed?: string; out?: string };
}

interface CharEntry {
    id: string;
    display_name: string;
    internal: string;
}

const STATUS_TONES: Record<string, PillTone> = {
    pending: 'info',
    running: 'accent',
    done: 'success',
    error: 'error',
    cancelled: 'warning',
};

async function openLocalPath(path: string): Promise<void> {
    if (!path.trim()) return;
    if (isTauri()) {
        try {
            await invoke('open_path', { path });
            return;
        } catch {
            // fallback
        }
    }
    await call('app.openPath', { path }).catch(() => undefined);
}

export function QueuePage({ targetEcosystem = 'eff' }: { targetEcosystem?: 'eff' | 'bem' } = {}) {
    const styles = useStyles();
    const { t } = useTranslation();
    const navigate = useNavigate();
    const settings = useAppStore((s) => s.settings);
    const updateSettings = useAppStore((s) => s.updateSettings);
    const setViewerTarget = useAppStore((s) => s.setViewerTarget);
    const jobs = useJobStore((s) => s.jobs);

    const [items, setItems] = useState<QueueItem[]>([]);
    const [running, setRunning] = useState(false);
    const [chars, setChars] = useState<CharEntry[]>([]);
    const [installDir, setInstallDir] = useState<string>((settings.install_dir as string) || '');
    const [notice, setNotice] = useState('');

    const refresh = useCallback(() => {
        call<{ items: QueueItem[]; running: boolean }>('queue.list')
            .then((result) => {
                setItems(result.items ?? []);
                setRunning(result.running);
            })
            .catch(() => undefined);
    }, []);

    useEffect(() => {
        refresh();
        const off = onNotification('queue.changed', (params) => {
            const p = params as { items?: QueueItem[]; running?: boolean };
            setItems(p.items ?? []);
            setRunning(p.running ?? false);
        });
        return off;
    }, [refresh]);

    useEffect(() => {
        call<{ characters: CharEntry[] }>('chars.list', {})
            .then((r) => setChars(r.characters ?? []))
            .catch(() => undefined);
    }, []);

    const detectInstall = useCallback(
        async (explicitToast: boolean) => {
            try {
                const res = await call<{
                    env: Record<string, { library_dir?: string; mods_dir?: string }>;
                }>('env.probe');
                const preferred = res.env?.game_dir?.library_dir || res.env?.game_dir?.mods_dir || '';
                if (preferred && (explicitToast || !installDir)) {
                    setInstallDir(preferred);
                    updateSettings({ install_dir: preferred });
                    void call('settings.set', { patch: { install_dir: preferred } }).catch(() => undefined);
                    if (explicitToast) {
                        setNotice(`${t('workspace.detectedInstall', '已定位安装目录')}: ${preferred}`);
                    }
                }
            } catch {
                // ignore
            }
        },
        [installDir, t, updateSettings],
    );

    useEffect(() => {
        if (!installDir) void detectInstall(false);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    const saveInstallDir = (next: string) => {
        setInstallDir(next);
        updateSettings({ install_dir: next });
        void call('settings.set', { patch: { install_dir: next } }).catch(() => undefined);
    };

    const pickInstallDir = async () => {
        const res = await call<{ path: string }>('app.pickDirectory', {
            title: t('workspace.pickInstallTitle', '选择安装目标目录'),
            initialDir: installDir || undefined,
        }).catch(() => ({ path: '' }));
        if (res.path) saveInstallDir(res.path);
    };

    const ingestPaths = async (paths: string[]) => {
        if (!paths.length) return;
        const res = await call<{ added: QueueItem[]; effPaths: string[]; unknown: DropUnknownEntry[] }>('queue.ingest', {
            paths,
            targetEcosystem,
            deploy: targetEcosystem === 'bem' ? true : undefined,
            installDir: targetEcosystem === 'eff' ? installDir || undefined : undefined,
            lods: (settings.lods as string) || '0,1,2,3',
            switches: settings.switches !== false,
            colors: settings.colors !== false,
            ttl: settings.ttl !== false,
            physics: (settings.physics as string) === 'inherit' || settings.physics === true ? 'inherit' : 'off',
            audit: Boolean(settings.audit),
            maxTextureSize: Number(settings.max_texture_size ?? 0),
            allowDownload: settings.allow_download !== false,
        }).catch(() => ({ added: [], effPaths: [], unknown: [] }));
        if (res.effPaths?.length) {
            await call('library.drop', { paths: res.effPaths }).catch(() => undefined);
        }
        const parts: string[] = [];
        if (res.added.length) parts.push(t('library.batchAdded', '已入队 {{count}} 个模组', { count: res.added.length }));
        if (res.effPaths?.length) parts.push(t('library.dropImported', '已导入 {{count}} 个 EFF 包', { count: res.effPaths.length }));
        if (res.unknown?.length) parts.push(dropUnknownSummary(t as DropTrFn, res.unknown));
        if (parts.length) setNotice(parts.join(' · '));
    };

    const addFolder = async () => {
        const res = await call<{ path: string }>('app.pickDirectory', {
            title: t('queue.pickFolderTitle', '选择要加入队列的 EFMI 模组目录'),
        }).catch(() => ({ path: '' }));
        if (res.path) await ingestPaths([res.path]);
    };

    const addArchives = async () => {
        const res = await call<{ path: string; paths?: string[] }>('app.pickFile', {
            title: t('queue.pickArchiveTitle', '选择要加入队列的模组压缩包'),
            filter: 'Mod archives (*.zip;*.7z;*.rar)|*.zip;*.7z;*.rar|All files (*.*)|*.*',
            multiple: true,
        }).catch(() => ({ path: '', paths: [] }));
        const picked = res.paths?.length ? res.paths : res.path ? [res.path] : [];
        if (picked.length) await ingestPaths(picked);
    };

    const importAllEfmi = async () => {
        const res = await call<{ added: unknown[] }>('library.efmiBatch', {
            installDir: installDir || undefined,
        }).catch(() => ({ added: [] }));
        setNotice(
            res.added.length
                ? t('library.batchAdded', '已入队 {{count}} 个模组', { count: res.added.length })
                : t('library.batchNone', '没有找到可转换的 EFMI 模组'),
        );
    };

    const updateItem = async (queueId: string, patch: Record<string, unknown>) => {
        await call('queue.update', { queueId, patch }).catch(() => undefined);
    };

    const start = async () => {
        if (installDir.trim()) {
            await call('settings.set', { patch: { install_dir: installDir.trim() } }).catch(() => undefined);
        }
        await call('queue.start').catch(() => undefined);
    };

    const cancel = async () => {
        await call('queue.cancel').catch(() => undefined);
    };

    const remove = async (queueId: string) => {
        await call('queue.remove', { queueId }).catch(() => undefined);
    };

    const clearFinished = async () => {
        const res = await call<{ cleared: number }>('queue.clear', { onlyFinished: true }).catch(() => ({ cleared: 0 }));
        if (res.cleared) setNotice(t('queue.clearedCount', '已清理 {{count}} 项', { count: res.cleared }));
    };

    const clearAll = async () => {
        await call('queue.clear', { onlyFinished: false }).catch(() => undefined);
    };

    const retryFailed = async () => {
        await call('queue.retryFailed').catch(() => undefined);
    };

    const doneCount = items.filter((i) => i.status === 'done').length;
    const failCount = items.filter((i) => i.status === 'error').length;
    const finishedCount = doneCount + failCount + items.filter((i) => i.status === 'cancelled').length;
    const hasRunnable = items.some((i) => i.status === 'pending' && i.enabled !== false);
    const hasRetryable = items.some((i) => i.status === 'error' || i.status === 'cancelled');
    const batchValue = items.length > 0 ? finishedCount / items.length : 0;

    return (
        <PageContainer fullHeight>
            <PageHeader
                title={t('nav.queue')}
                badge={<StatusPill tone="neutral">{items.length}</StatusPill>}
                actions={
                    <>
                        <Button size="small" icon={<FolderIcon size={14} />} onClick={() => void addFolder()}>
                            {t('queue.addFolder', '添加目录')}
                        </Button>
                        <Button size="small" icon={<PlusIcon size={14} />} onClick={() => void addArchives()}>
                            {t('queue.addArchive', '添加压缩包')}
                        </Button>
                        <Button size="small" icon={<SearchIcon size={14} />} onClick={() => void importAllEfmi()}>
                            {t('queue.importAll', '扫描并加入 EFMI 模组')}
                        </Button>
                        {hasRetryable ? (
                            <Button size="small" onClick={() => void retryFailed()} disabled={running}>
                                {t('queue.retryFailed', '重试失败')}
                            </Button>
                        ) : null}
                        {finishedCount > 0 ? (
                            <Button size="small" onClick={() => void clearFinished()}>
                                {t('queue.clearFinished', '清除已完成')}
                            </Button>
                        ) : null}
                        <Button size="small" icon={<TrashIcon size={13} />} disabled={running || !items.length} onClick={() => void clearAll()}>
                            {t('logs.clear', '清空')}
                        </Button>
                        <Button size="small" icon={<RefreshIcon size={14} />} onClick={refresh} />
                    </>
                }
            />

            {/* Shared install dir bar */}
            <StudioCard padding="8px 12px" style={{ marginBottom: 10, flexShrink: 0 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <Text size={200} weight="semibold" style={{ flexShrink: 0 }}>
                        {t('workspace.installDir', '安装目录')}
                    </Text>
                    <Input
                        size="small"
                        style={{ flex: 1, minWidth: 220 }}
                        value={installDir}
                        placeholder={t('workspace.installDirPlaceholder', '留空则仅导出到 outputs/exports')}
                        onChange={(e) => saveInstallDir(e.target.value)}
                    />
                    <Button
                        size="small"
                        icon={<SearchIcon size={13} />}
                        onClick={() => void detectInstall(true)}
                        title={t('workspace.detectInstall', '自动探测游戏 mod_library')}
                    />
                    <Button size="small" icon={<FolderIcon size={13} />} onClick={() => void pickInstallDir()}>
                        {t('deps.browse', '浏览…')}
                    </Button>
                    <Button
                        size="small"
                        icon={<ExternalLinkIcon size={13} />}
                        disabled={!installDir.trim()}
                        onClick={() => void openLocalPath(installDir)}
                        title={t('deps.openDir', '打开所在目录')}
                    />
                </div>
            </StudioCard>

            {notice ? (
                <StudioCard tone="info" padding="8px 12px" style={{ marginBottom: 10, flexShrink: 0 }}>
                    <Text size={200}>{notice}</Text>
                </StudioCard>
            ) : null}

            <StudioCard padding="8px" className={styles.tableCard}>
                {items.length === 0 ? (
                    <div className={styles.emptyDrop}>
                        <Text size={400} weight="semibold">
                            {t('queue.dropTitle', '将 EFMI 模组目录或压缩包拖放到此处')}
                        </Text>
                        <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                            {t('queue.empty', '队列为空 — 可点击上方「添加目录 / 添加压缩包 / 扫描加入」，或从转换工作区添加任务')}
                        </Text>
                        <div style={{ display: 'flex', gap: 8, marginTop: 4 }}>
                            <Button size="small" appearance="primary" icon={<FolderIcon size={13} />} onClick={() => void addFolder()}>
                                {t('queue.addFolder', '添加目录')}
                            </Button>
                            <Button size="small" icon={<PlusIcon size={13} />} onClick={() => void addArchives()}>
                                {t('queue.addArchive', '添加压缩包')}
                            </Button>
                        </div>
                    </div>
                ) : (
                    <div className={styles.tableWrap}>
                        <Table size="small">
                            <TableHeader>
                                <TableRow>
                                    <TableHeaderCell style={{ width: 52 }}>{t('queue.colEnabled', '启用')}</TableHeaderCell>
                                    <TableHeaderCell>{t('library.colName', '模组名称')}</TableHeaderCell>
                                    <TableHeaderCell style={{ width: 180 }}>{t('workspace.character', '角色')}</TableHeaderCell>
                                    <TableHeaderCell style={{ width: 160 }}>{t('queue.colReason', '识别依据')}</TableHeaderCell>
                                    <TableHeaderCell style={{ width: 96 }}>{t('home.colStatus', '状态')}</TableHeaderCell>
                                    <TableHeaderCell>{t('queue.colProgress', '进度 / 结果')}</TableHeaderCell>
                                    <TableHeaderCell style={{ width: 92 }}>{t('home.colAction', '操作')}</TableHeaderCell>
                                </TableRow>
                            </TableHeader>
                            <TableBody>
                                {items.map((item) => {
                                    const job = item.jobId ? jobs[item.jobId] : undefined;
                                    const progress = job?.progress as { percent?: number; name?: string } | undefined;
                                    const previewTarget = item.artifacts?.installed || item.artifacts?.out;
                                    return (
                                        <TableRow key={item.queueId}>
                                            <TableCell>
                                                <Checkbox
                                                    checked={item.enabled !== false}
                                                    disabled={item.status === 'running'}
                                                    onChange={(_, d) =>
                                                        void updateItem(item.queueId, { enabled: d.checked === true })
                                                    }
                                                />
                                            </TableCell>
                                            <TableCell title={item.modDir}>
                                                <div style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                                                    <Text size={200} weight="medium" style={{ wordBreak: 'break-all' }}>
                                                        {item.name}
                                                    </Text>
                                                    <Text
                                                        size={100}
                                                        style={{
                                                            color: 'var(--studio-text-muted)',
                                                            wordBreak: 'break-all',
                                                        }}
                                                    >
                                                        {item.modDir}
                                                    </Text>
                                                </div>
                                            </TableCell>
                                            <TableCell>
                                                <StudioSelect
                                                    size="small"
                                                    disabled={item.status === 'running'}
                                                    value={item.character || ''}
                                                    onChange={(val) =>
                                                        void updateItem(item.queueId, { character: val })
                                                    }
                                                    options={[
                                                        { value: '', label: t('workspace.autoCharacter', '自动识别') },
                                                        ...chars.map((c) => ({
                                                            value: c.id,
                                                            label: `${c.display_name} (${c.id})`,
                                                        })),
                                                    ]}
                                                />
                                            </TableCell>
                                            <TableCell>
                                                <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
                                                    {item.detectionReason || item.detectedCharacter || '—'}
                                                </Text>
                                            </TableCell>
                                            <TableCell>
                                                <StatusPill tone={STATUS_TONES[item.status] ?? 'neutral'}>
                                                    {t(`jobs.${item.status}`, item.status)}
                                                </StatusPill>
                                            </TableCell>
                                            <TableCell>
                                                {item.status === 'running' ? (
                                                    <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                                                        <ProgressBar
                                                            value={
                                                                typeof progress?.percent === 'number'
                                                                    ? progress.percent / 100
                                                                    : undefined
                                                            }
                                                        />
                                                        {progress?.name ? (
                                                            <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
                                                                {progress.name}
                                                            </Text>
                                                        ) : null}
                                                    </div>
                                                ) : item.status === 'done' && previewTarget ? (
                                                    <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                                                        <Button
                                                            size="small"
                                                            icon={<ViewerIcon size={13} />}
                                                            onClick={() => {
                                                                setViewerTarget({ path: previewTarget });
                                                                void navigate({ to: '/viewer' });
                                                            }}
                                                        >
                                                            {t('library.preview3dShort', '3D 预览')}
                                                        </Button>
                                                        <Button
                                                            size="small"
                                                            icon={<ExternalLinkIcon size={12} />}
                                                            onClick={() => void openLocalPath(previewTarget)}
                                                            title={previewTarget}
                                                        />
                                                    </div>
                                                ) : (
                                                    <Text size={100} style={{ color: item.error ? '#F87171' : 'var(--studio-text-muted)' }}>
                                                        {item.error || '—'}
                                                    </Text>
                                                )}
                                            </TableCell>
                                            <TableCell>
                                                {item.status !== 'running' ? (
                                                    <Button
                                                        size="small"
                                                        icon={<TrashIcon size={13} />}
                                                        onClick={() => void remove(item.queueId)}
                                                    >
                                                        {t('queue.remove', '移除')}
                                                    </Button>
                                                ) : null}
                                            </TableCell>
                                        </TableRow>
                                    );
                                })}
                            </TableBody>
                        </Table>
                    </div>
                )}
            </StudioCard>

            <StudioCard padding="12px 16px" style={{ marginTop: 12, flexShrink: 0 }}>
                <div className={styles.footer}>
                    {running ? (
                        <GoldButton danger icon={<CloseIcon size={14} />} onClick={() => void cancel()}>
                            {t('deps.cancel')}
                        </GoldButton>
                    ) : (
                        <GoldButton
                            icon={<PlayIcon size={14} />}
                            disabled={!hasRunnable}
                            onClick={() => void start()}
                        >
                            {t('queue.start', '开始队列')}
                        </GoldButton>
                    )}
                    <div style={{ flex: 1, minWidth: 160 }}>
                        <ProgressBar value={batchValue} />
                    </div>
                    <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                        {finishedCount}/{items.length} · {t('jobs.done')}: {doneCount} · {t('jobs.error')}: {failCount}
                    </Text>
                </div>
            </StudioCard>
        </PageContainer>
    );
}
