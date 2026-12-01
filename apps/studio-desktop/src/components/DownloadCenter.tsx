/** Download manager slide-over panel: active transfers with live progress,
 * plus persistent history (done/error/cancelled/interrupted) with outcomes. */
import { useTranslation } from 'react-i18next';
import type { TFunction } from 'i18next';
import { makeStyles, Text, Button } from '@fluentui/react-components';
import { StatusPill, type PillTone } from './StudioPrimitives';
import { CloseIcon, TrashIcon } from './Icons';
import {
    activeDownloads,
    cancelDownload,
    clearFinishedDownloads,
    completionMessage,
    finishedDownloads,
    formatBytes,
    formatEta,
    formatSpeed,
    redeployDownload,
    removeDownload,
    useDownloadStore,
    type DownloadRecord,
} from '../stores/downloadStore';

const useStyles = makeStyles({
    backdrop: {
        position: 'fixed',
        inset: 0,
        zIndex: 120,
        backgroundColor: 'rgba(10, 14, 23, 0.32)',
    },
    panel: {
        position: 'fixed',
        top: '38px',
        right: 0,
        bottom: 0,
        width: '380px',
        maxWidth: '92vw',
        zIndex: 121,
        backgroundColor: 'var(--studio-bg)',
        borderLeft: '1px solid var(--studio-border)',
        boxShadow: '-12px 0 40px rgba(0,0,0,0.28)',
        display: 'flex',
        flexDirection: 'column',
    },
    header: {
        display: 'flex',
        alignItems: 'center',
        gap: '8px',
        padding: '12px 14px',
        borderBottom: '1px solid var(--studio-border)',
        flexShrink: 0,
    },
    body: {
        flex: 1,
        minHeight: 0,
        overflowY: 'auto',
        padding: '10px 12px 16px',
        display: 'flex',
        flexDirection: 'column',
        gap: '8px',
    },
    sectionLabel: {
        fontSize: '11px',
        fontWeight: 700,
        color: 'var(--studio-text-muted)',
        letterSpacing: '0.03em',
        padding: '6px 2px 2px',
    },
    row: {
        border: '1px solid var(--studio-border)',
        borderRadius: '10px',
        backgroundColor: 'var(--studio-card-bg)',
        padding: '10px 12px',
        display: 'flex',
        flexDirection: 'column',
        gap: '6px',
    },
    rowTop: {
        display: 'flex',
        alignItems: 'center',
        gap: '8px',
    },
    fileName: {
        fontSize: '12.5px',
        fontWeight: 600,
        flex: 1,
        minWidth: 0,
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
    },
    modName: {
        fontSize: '11px',
        color: 'var(--studio-text-muted)',
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
    },
    progressOuter: {
        height: '6px',
        borderRadius: '3px',
        backgroundColor: 'var(--studio-card-subtle)',
        overflow: 'hidden',
    },
    progressInner: {
        height: '100%',
        borderRadius: '3px',
        backgroundColor: 'var(--studio-gold)',
        transition: 'width 0.25s ease',
    },
    empty: {
        textAlign: 'center',
        color: 'var(--studio-text-muted)',
        padding: '40px 0',
        fontSize: '12.5px',
    },
});

const STATUS_TONE: Record<string, PillTone> = {
    done: 'success',
    error: 'error',
    cancelled: 'neutral',
    interrupted: 'warning',
};


function statusLabel(rec: DownloadRecord, t: TFunction<'translation', undefined>): string {
    const keys: Record<string, [string, string]> = {
        queued: ['gb.dl.queued', '排队中'],
        downloading: ['gb.dl.downloading', '下载中'],
        verifying: ['gb.dl.verifying', '校验中'],
        processing: ['gb.dl.processing', '处理中'],
        done: ['gb.dl.done', '已完成'],
        error: ['gb.dl.error', '失败'],
        cancelled: ['gb.dl.cancelled', '已取消'],
        interrupted: ['gb.dl.interrupted', '已中断'],
    };
    const entry = keys[rec.status];
    return entry ? t(entry[0], entry[1]) : rec.status;
}

function ActiveRow({ rec }: { rec: DownloadRecord }) {
    const styles = useStyles();
    const { t } = useTranslation();
    const pct = rec.total ? Math.min(100, Math.round((rec.bytes / rec.total) * 100)) : null;
    const indeterminate = rec.status === 'queued' || rec.status === 'verifying' || rec.status === 'processing' || pct === null;
    return (
        <div className={styles.row}>
            <div className={styles.rowTop}>
                <span className={styles.fileName} title={rec.file}>
                    {rec.file}
                </span>
                <Button
                    size="small"
                    appearance="subtle"
                    icon={<CloseIcon size={11} />}
                    title={t('gb.dl.cancel', '取消')}
                    onClick={() => void cancelDownload(rec.id)}
                />
            </div>
            {rec.modName ? <span className={styles.modName}>{rec.modName}</span> : null}
            <div className={styles.progressOuter}>
                <div
                    className={styles.progressInner}
                    style={{ width: indeterminate ? '100%' : `${pct}%`, opacity: indeterminate ? 0.35 : 1 }}
                />
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: 'var(--studio-text-muted)' }}>
                <span>{statusLabel(rec, t)}</span>
                <span>
                    {pct != null ? `${pct}% · ` : ''}
                    {formatBytes(rec.bytes)}
                    {rec.total ? ` / ${formatBytes(rec.total)}` : ''}
                    {rec.speed ? ` · ${formatSpeed(rec.speed)}` : ''}
                    {formatEta(rec) ? ` · ${formatEta(rec)}` : ''}
                </span>
            </div>
        </div>
    );
}

function HistoryRow({ rec }: { rec: DownloadRecord }) {
    const styles = useStyles();
    const { t } = useTranslation();
    const msg = completionMessage(rec);
    const outcome = msg?.message || rec.error || '';
    const targetBadge =
        rec.targetEcosystem && rec.targetEcosystem !== 'none'
            ? `→ ${rec.targetEcosystem.toUpperCase()}`
            : '';
    return (
        <div className={styles.row}>
            <div className={styles.rowTop}>
                <span className={styles.fileName} title={rec.file}>
                    {rec.file}
                </span>
                {targetBadge ? <StatusPill tone="info">{targetBadge}</StatusPill> : null}
                <StatusPill tone={rec.deployState === 'failed_fallback_ready' ? 'warning' : (STATUS_TONE[rec.status] ?? 'neutral')}>
                    {statusLabel(rec, t)}
                </StatusPill>
                <Button
                    size="small"
                    appearance="subtle"
                    icon={<TrashIcon size={11} />}
                    title={t('gb.dl.remove', '移除记录')}
                    onClick={() => void removeDownload(rec.id)}
                />
            </div>
            {rec.modName ? <span className={styles.modName}>{rec.modName}</span> : null}
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, fontSize: 11, color: 'var(--studio-text-muted)' }}>
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }} title={outcome}>
                    {outcome}
                </span>
                <span style={{ flexShrink: 0 }}>{formatBytes(rec.bytes || rec.total || 0)}</span>
            </div>
            {rec.deployState === 'failed_fallback_ready' ? (
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 2 }}>
                    {rec.kind === 'efmi' ? (
                        <Button size="small" appearance="secondary" onClick={() => void redeployDownload(rec.id, 'efmi')}>
                            {t('gb.fallbackDeployEfmi', '改部署到 EFMI 原版')}
                        </Button>
                    ) : null}
                    {rec.kind === 'eff' ? (
                        <Button size="small" appearance="secondary" onClick={() => void redeployDownload(rec.id, 'eff')}>
                            {t('gb.deployToEff', '部署到 EFF')}
                        </Button>
                    ) : null}
                    {(rec.kind === 'bem' || rec.kind === 'bem_bundle') ? (
                        <Button size="small" appearance="secondary" onClick={() => void redeployDownload(rec.id, 'bem')}>
                            {t('gb.deployToBem', '部署到 BEM')}
                        </Button>
                    ) : null}
                </div>
            ) : null}
        </div>
    );
}

export function DownloadCenter() {
    const styles = useStyles();
    const { t } = useTranslation();
    const open = useDownloadStore((s) => s.panelOpen);
    const setOpen = useDownloadStore((s) => s.setPanelOpen);
    const records = useDownloadStore((s) => s.records);

    if (!open) return null;
    const active = activeDownloads(records);
    const finished = finishedDownloads(records);

    return (
        <>
            <div className={styles.backdrop} onClick={() => setOpen(false)} />
            <div className={styles.panel} data-testid="download-center">
                <div className={styles.header}>
                    <Text size={300} weight="semibold" style={{ flex: 1 }}>
                        {t('gb.dl.title', '下载管理')}
                    </Text>
                    {finished.length > 0 ? (
                        <Button size="small" appearance="subtle" onClick={() => void clearFinishedDownloads()}>
                            {t('gb.dl.clearFinished', '清空记录')}
                        </Button>
                    ) : null}
                    <Button size="small" appearance="subtle" icon={<CloseIcon size={12} />} onClick={() => setOpen(false)} />
                </div>
                <div className={styles.body}>
                    {active.length === 0 && finished.length === 0 ? (
                        <div className={styles.empty}>{t('gb.dl.empty', '还没有下载任务')}</div>
                    ) : null}
                    {active.length > 0 ? (
                        <>
                            <span className={styles.sectionLabel}>{t('gb.dl.activeSection', '进行中')} ({active.length})</span>
                            {active.map((rec) => (
                                <ActiveRow key={rec.id} rec={rec} />
                            ))}
                        </>
                    ) : null}
                    {finished.length > 0 ? (
                        <>
                            <span className={styles.sectionLabel}>{t('gb.dl.historySection', '历史记录')}</span>
                            {finished.map((rec) => (
                                <HistoryRow key={rec.id} rec={rec} />
                            ))}
                        </>
                    ) : null}
                </div>
            </div>
        </>
    );
}
