/**
 * Dependencies page: probe results, per-component install, cancellation,
 * install-all-missing. Progress comes from job notifications; install jobs
 * are matched to components by job id returned from deps.install.
 */
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
    makeStyles,
    tokens,
    Text,
    Badge,
    Button,
    Spinner,
    ProgressBar,
} from '@fluentui/react-components';
import { call } from '../../rpc/client';
import { useJobStore } from '../../stores/jobStore';

const useStyles = makeStyles({
    table: { marginTop: '16px', display: 'flex', flexDirection: 'column', gap: '2px' },
    row: {
        display: 'grid',
        gridTemplateColumns: '220px 90px 1fr 220px',
        gap: '12px',
        alignItems: 'center',
        padding: '10px 12px',
        borderRadius: tokens.borderRadiusMedium,
        backgroundColor: tokens.colorNeutralBackground2,
    },
    actions: { display: 'flex', gap: '8px', marginTop: '16px' },
    pathText: { wordBreak: 'break-all', opacity: 0.75 },
    rowButtons: { display: 'flex', gap: '6px', justifyContent: 'flex-end' },
});

type DepsInfo = Record<string, { ok?: boolean; path?: string; version?: string }>;

const COMPONENTS: Array<{ key: string; labelKey: string; installable: boolean }> = [
    { key: 'blender', labelKey: 'deps.blender', installable: true },
    { key: 'eff_addon', labelKey: 'deps.addon', installable: true },
    { key: 'animestudio', labelKey: 'deps.animestudio', installable: true },
    { key: 'shared_tools', labelKey: 'deps.sharedTools', installable: true },
    { key: 'eff_index', labelKey: 'deps.index', installable: false },
    { key: 'game_dir', labelKey: 'deps.gameDir', installable: false },
];

// deps component id used by the backend install action differs slightly.
const INSTALL_IDS: Record<string, string> = {
    blender: 'blender',
    eff_addon: 'addon',
    animestudio: 'animestudio',
    shared_tools: 'shared-tools',
};

export function DepsPage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const [deps, setDeps] = useState<DepsInfo | null>(null);
    const [installJobs, setInstallJobs] = useState<Record<string, string>>({});
    const jobs = useJobStore((s) => s.jobs);

    const probe = useCallback(() => {
        call<{ deps: DepsInfo }>('deps.list')
            .then((result) => setDeps(result.deps))
            .catch(() => setDeps(null));
    }, []);

    useEffect(probe, [probe]);

    // Re-probe whenever an install job reaches a terminal state.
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

    const install = async (componentKey: string) => {
        const installId = INSTALL_IDS[componentKey] ?? componentKey;
        try {
            const result = await call<{ jobId?: string; jobIds?: string[] }>('deps.install', { component: installId });
            if (result.jobId) {
                setInstallJobs((current) => ({ ...current, [componentKey]: result.jobId as string }));
            }
        } catch (error) {
            console.error('install failed to start', error);
        }
    };

    const installAll = async () => {
        try {
            const result = await call<{ jobIds: string[] }>('deps.install', { component: 'all' });
            const keys = COMPONENTS.filter((c) => c.installable && deps?.[c.key]?.ok !== true).map((c) => c.key);
            setInstallJobs((current) => {
                const next = { ...current };
                result.jobIds.forEach((jobId, index) => {
                    if (keys[index]) next[keys[index]] = jobId;
                });
                return next;
            });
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

    const anyMissing = deps != null && COMPONENTS.some((c) => c.installable && deps[c.key]?.ok !== true);

    return (
        <div>
            <Text as="h1" size={600} weight="semibold">
                {t('deps.title')}
            </Text>
            <div className={styles.actions}>
                <Button onClick={probe}>{t('deps.probe')}</Button>
                <Button appearance="primary" disabled={!anyMissing} onClick={() => void installAll()}>
                    {t('deps.installAll')}
                </Button>
            </div>
            <div className={styles.table}>
                {COMPONENTS.map(({ key, labelKey, installable }) => {
                    const entry = deps?.[key];
                    const ok = entry?.ok === true;
                    const jobId = installJobs[key];
                    const job = jobId ? jobs[jobId] : undefined;
                    const running = job?.status === 'running';
                    const progress = job?.progress as { percent?: number } | undefined;
                    return (
                        <div key={key} className={styles.row}>
                            <Text weight="semibold">{t(labelKey)}</Text>
                            {deps == null ? (
                                <Spinner size="extra-small" />
                            ) : (
                                <Badge color={ok ? 'success' : 'danger'}>{t(ok ? 'home.ok' : 'home.missing')}</Badge>
                            )}
                            <div>
                                {running ? (
                                    <ProgressBar
                                        value={typeof progress?.percent === 'number' ? progress.percent / 100 : undefined}
                                    />
                                ) : (
                                    <Text size={200} className={styles.pathText}>
                                        {entry?.path || entry?.version || ' '}
                                    </Text>
                                )}
                            </div>
                            <div className={styles.rowButtons}>
                                {running ? (
                                    <Button size="small" onClick={() => void cancel(key)}>
                                        {t('deps.cancel')}
                                    </Button>
                                ) : installable && !ok ? (
                                    <Button size="small" appearance="primary" onClick={() => void install(key)}>
                                        {t('deps.install')}
                                    </Button>
                                ) : null}
                            </div>
                        </div>
                    );
                })}
            </div>
        </div>
    );
}
