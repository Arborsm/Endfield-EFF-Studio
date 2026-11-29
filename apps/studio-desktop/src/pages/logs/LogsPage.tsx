/** Logs page: live job log stream with per-job filter and auto-scroll. */
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
    makeStyles,
    tokens,
    Text,
    Button,
    Select,
    Checkbox,
} from '@fluentui/react-components';
import { useJobStore } from '../../stores/jobStore';

const useStyles = makeStyles({
    toolbar: { display: 'flex', gap: '12px', alignItems: 'center', marginTop: '12px' },
    stream: {
        marginTop: '12px',
        height: 'calc(100vh - 160px)',
        overflow: 'auto',
        backgroundColor: tokens.colorNeutralBackground2,
        borderRadius: tokens.borderRadiusMedium,
        padding: '10px 12px',
        fontFamily: 'Consolas, "Cascadia Mono", monospace',
        fontSize: '12px',
        lineHeight: 1.5,
        whiteSpace: 'pre-wrap',
        wordBreak: 'break-all',
    },
    line: { minHeight: '16px' },
});

export function LogsPage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const logs = useJobStore((s) => s.logs);
    const jobs = useJobStore((s) => s.jobs);
    const clearLogs = useJobStore((s) => s.clearLogs);
    const [filter, setFilter] = useState<string>('all');
    const [autoscroll, setAutoscroll] = useState(true);
    const streamRef = useRef<HTMLDivElement>(null);

    const visible = filter === 'all' ? logs : logs.filter((entry) => entry.jobId === filter);

    useEffect(() => {
        if (autoscroll && streamRef.current) {
            streamRef.current.scrollTop = streamRef.current.scrollHeight;
        }
    }, [visible.length, autoscroll]);

    const jobIds = [...new Set(logs.map((entry) => entry.jobId))];

    return (
        <div>
            <Text as="h1" size={600} weight="semibold">
                {t('logs.title')}
            </Text>
            <div className={styles.toolbar}>
                <Select value={filter} onChange={(e) => setFilter(e.target.value)}>
                    <option value="all">{t('logs.all')}</option>
                    {jobIds.map((jobId) => (
                        <option key={jobId} value={jobId}>
                            {jobs[jobId]?.label ? `${jobs[jobId].label} (${jobId})` : jobId}
                        </option>
                    ))}
                </Select>
                <Checkbox
                    label={t('logs.autoscroll')}
                    checked={autoscroll}
                    onChange={(_, data) => setAutoscroll(data.checked === true)}
                />
                <Button size="small" onClick={clearLogs}>
                    {t('logs.clear')}
                </Button>
            </div>
            <div className={styles.stream} ref={streamRef}>
                {visible.length === 0 ? (
                    <Text size={200} style={{ opacity: 0.6 }}>
                        {t('logs.empty')}
                    </Text>
                ) : (
                    visible.map((entry, index) => (
                        <div key={index} className={styles.line}>
                            <span style={{ opacity: 0.5 }}>[{entry.jobId}]</span> {entry.line}
                        </div>
                    ))
                )}
            </div>
        </div>
    );
}
