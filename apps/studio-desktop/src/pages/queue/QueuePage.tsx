/** Queue page: StudioCard table + GoldButton batch execution footer matching PySide6 QueuePage parity. */
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
    makeStyles,
    Text,
    Button,
    ProgressBar,
    Table,
    TableHeader,
    TableRow,
    TableHeaderCell,
    TableBody,
    TableCell,
} from '@fluentui/react-components';
import { call, onNotification } from '../../rpc/client';
import { useJobStore } from '../../stores/jobStore';
import { StudioCard, StatusPill, GoldButton, PageHeader, type PillTone } from '../../components/StudioPrimitives';
import { CloseIcon, PlayIcon, PlusIcon, RefreshIcon, TrashIcon } from '../../components/Icons';

const useStyles = makeStyles({
    tableWrap: {
        maxHeight: 'calc(100vh - 250px)',
        overflow: 'auto',
    },
    footer: {
        marginTop: '12px',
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
    status: 'pending' | 'running' | 'done' | 'error' | 'cancelled';
    jobId?: string;
    error?: string;
}

const STATUS_TONES: Record<string, PillTone> = {
    pending: 'info',
    running: 'accent',
    done: 'success',
    error: 'error',
    cancelled: 'warning',
};

export function QueuePage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const [items, setItems] = useState<QueueItem[]>([]);
    const [running, setRunning] = useState(false);
    const [notice, setNotice] = useState('');
    const jobs = useJobStore((s) => s.jobs);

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

    const start = async () => {
        await call('queue.start').catch(() => undefined);
    };
    const cancel = async () => {
        await call('queue.cancel').catch(() => undefined);
    };
    const remove = async (queueId: string) => {
        await call('queue.remove', { queueId }).catch(() => undefined);
    };
    const importAllEfmi = async () => {
        const res = await call<{ added: unknown[] }>('library.efmiBatch', {}).catch(() => ({ added: [] }));
        setNotice(
            res.added.length
                ? t('library.batchAdded', 'queued {{count}} mod(s)', { count: res.added.length })
                : t('library.batchNone', 'no EFMI mods found to convert'),
        );
    };

    const doneCount = items.filter((i) => i.status === 'done').length;
    const failCount = items.filter((i) => i.status === 'error').length;
    const finishedCount = doneCount + failCount + items.filter((i) => i.status === 'cancelled').length;
    const batchValue = items.length > 0 ? finishedCount / items.length : 0;

    return (
        <div>
            <PageHeader
                title={t('nav.queue')}
                badge={<StatusPill tone="neutral">{items.length}</StatusPill>}
                actions={
                    <>
                        <Button size="small" icon={<PlusIcon size={14} />} onClick={() => void importAllEfmi()}>
                            {t('queue.importAll', '扫描并加入 EFMI 模组')}
                        </Button>
                        <Button size="small" icon={<RefreshIcon size={14} />} onClick={refresh} />
                    </>
                }
            />

            {notice ? (
                <StudioCard tone="info" padding="8px 12px" style={{ marginBottom: 10 }}>
                    <Text size={200}>{notice}</Text>
                </StudioCard>
            ) : null}

            <StudioCard padding="8px">
                {items.length === 0 ? (
                    <div style={{ padding: '40px 20px', textAlign: 'center' }}>
                        <Text size={300} style={{ color: 'var(--studio-text-muted)' }}>
                            {t('queue.empty', 'Queue is empty — add conversions from the workspace page')}
                        </Text>
                    </div>
                ) : (
                    <div className={styles.tableWrap}>
                        <Table size="small">
                            <TableHeader>
                                <TableRow>
                                    <TableHeaderCell>{t('library.colName', '模组名称')}</TableHeaderCell>
                                    <TableHeaderCell style={{ width: 110 }}>{t('deps.status', '状态')}</TableHeaderCell>
                                    <TableHeaderCell>{t('queue.colProgress', '进度 / 结果')}</TableHeaderCell>
                                    <TableHeaderCell style={{ width: 100 }}>{t('home.colAction', '操作')}</TableHeaderCell>
                                </TableRow>
                            </TableHeader>
                            <TableBody>
                                {items.map((item) => {
                                    const job = item.jobId ? jobs[item.jobId] : undefined;
                                    const progress = job?.progress as { percent?: number; name?: string } | undefined;
                                    return (
                                        <TableRow key={item.queueId}>
                                            <TableCell title={item.modDir}>
                                                <Text size={200} weight="medium" style={{ wordBreak: 'break-all' }}>
                                                    {item.name}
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
                                                ) : (
                                                    <Text size={100} style={{ color: item.error ? '#F87171' : 'var(--studio-text-muted)' }}>
                                                        {item.error ?? '—'}
                                                    </Text>
                                                )}
                                            </TableCell>
                                            <TableCell>
                                                {item.status === 'pending' ? (
                                                    <Button
                                                        size="small"
                                                        icon={<TrashIcon size={13} />}
                                                        onClick={() => void remove(item.queueId)}
                                                    >
                                                        {t('queue.remove', 'Remove')}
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

            <StudioCard padding="12px 16px" style={{ marginTop: 12 }}>
                <div className={styles.footer} style={{ marginTop: 0 }}>
                    {running ? (
                        <GoldButton danger icon={<CloseIcon size={14} />} onClick={() => void cancel()}>
                            {t('deps.cancel')}
                        </GoldButton>
                    ) : (
                        <GoldButton
                            icon={<PlayIcon size={14} />}
                            disabled={!items.some((i) => i.status === 'pending')}
                            onClick={() => void start()}
                        >
                            {t('queue.start', 'Start queue')}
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
        </div>
    );
}
