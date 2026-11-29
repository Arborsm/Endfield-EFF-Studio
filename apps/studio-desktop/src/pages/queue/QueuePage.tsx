/**
 * Queue page: batch conversion queue backed by queue.* RPC methods.
 * Items are added from the EFMI scan list, started as a sequential batch,
 * and can be cancelled; queue.changed notifications keep the view live.
 */
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
    makeStyles,
    tokens,
    Text,
    Button,
    Badge,
    ProgressBar,
} from '@fluentui/react-components';
import { call, onNotification } from '../../rpc/client';
import { useJobStore } from '../../stores/jobStore';

const useStyles = makeStyles({
    actions: { display: 'flex', gap: '8px', marginTop: '12px', marginBottom: '12px' },
    row: {
        display: 'grid',
        gridTemplateColumns: '1fr 110px 1fr 140px',
        gap: '12px',
        alignItems: 'center',
        padding: '8px 12px',
        borderRadius: tokens.borderRadiusMedium,
        backgroundColor: tokens.colorNeutralBackground2,
        marginBottom: '4px',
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

const STATUS_COLORS: Record<string, 'informative' | 'success' | 'danger' | 'warning'> = {
    pending: 'informative',
    running: 'warning',
    done: 'success',
    error: 'danger',
    cancelled: 'warning',
};

export function QueuePage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const [items, setItems] = useState<QueueItem[]>([]);
    const [running, setRunning] = useState(false);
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

    return (
        <div>
            <Text as="h1" size={600} weight="semibold">
                {t('nav.queue')}
            </Text>
            <div className={styles.actions}>
                {running ? (
                    <Button appearance="primary" onClick={() => void cancel()}>
                        {t('deps.cancel')}
                    </Button>
                ) : (
                    <Button
                        appearance="primary"
                        disabled={!items.some((i) => i.status === 'pending')}
                        onClick={() => void start()}
                    >
                        {t('queue.start', 'Start queue')}
                    </Button>
                )}
                <Button onClick={refresh}>↻</Button>
            </div>
            {items.length === 0 ? (
                <Text size={300} style={{ opacity: 0.6 }}>
                    {t('queue.empty', 'Queue is empty — add conversions from the workspace page')}
                </Text>
            ) : (
                items.map((item) => {
                    const job = item.jobId ? jobs[item.jobId] : undefined;
                    const progress = job?.progress as { percent?: number } | undefined;
                    return (
                        <div key={item.queueId} className={styles.row}>
                            <Text size={200} style={{ wordBreak: 'break-all' }}>{item.name}</Text>
                            <Badge color={STATUS_COLORS[item.status] ?? 'informative'}>
                                {t(`jobs.${item.status}`, item.status)}
                            </Badge>
                            <div>
                                {item.status === 'running' ? (
                                    <ProgressBar value={typeof progress?.percent === 'number' ? progress.percent / 100 : undefined} />
                                ) : (
                                    <Text size={100} style={{ opacity: 0.7 }}>{item.error ?? ''}</Text>
                                )}
                            </div>
                            <div>
                                {item.status === 'pending' ? (
                                    <Button size="small" onClick={() => void remove(item.queueId)}>
                                        {t('queue.remove', 'Remove')}
                                    </Button>
                                ) : null}
                            </div>
                        </div>
                    );
                })
            )}
        </div>
    );
}
