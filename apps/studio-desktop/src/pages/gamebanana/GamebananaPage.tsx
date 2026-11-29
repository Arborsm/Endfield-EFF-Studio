/**
 * GameBanana browser: Endfield mod feed with paging, detail file listing,
 * and one-click download that hands off to the drop pipeline (EFF → library
 * import, EFMI → conversion staging). Mirrors the nahida reference scope:
 * feed browsing, no anonymous text search (apiv13 does not support it).
 */
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
    makeStyles,
    MessageBar,
    MessageBarBody,
    tokens,
    Text,
    Button,
    Badge,
    Spinner,
    Dropdown,
    Option,
    Dialog,
    DialogSurface,
    DialogBody,
    DialogTitle,
    DialogContent,
} from '@fluentui/react-components';
import { call } from '../../rpc/client';

const useStyles = makeStyles({
    toolbar: { display: 'flex', gap: '8px', alignItems: 'center', margin: '12px 0', flexWrap: 'wrap' },
    grid: {
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 1fr))',
        gap: '10px',
    },
    card: {
        borderRadius: tokens.borderRadiusMedium,
        backgroundColor: tokens.colorNeutralBackground2,
        overflow: 'hidden',
        display: 'flex',
        flexDirection: 'column',
    },
    thumb: {
        width: '100%',
        aspectRatio: '16/9',
        objectFit: 'cover',
        backgroundColor: tokens.colorNeutralBackground4,
        display: 'block',
    },
    thumbPlaceholder: {
        width: '100%',
        aspectRatio: '16/9',
        backgroundColor: tokens.colorNeutralBackground4,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        color: tokens.colorNeutralForeground4,
    },
    body: { padding: '8px 10px', display: 'flex', flexDirection: 'column', gap: '4px', flex: 1 },
    name: { fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' },
    meta: { display: 'flex', gap: '8px', alignItems: 'center', color: tokens.colorNeutralForeground3, fontSize: '12px' },
    actions: { display: 'flex', gap: '6px', padding: '0 10px 10px' },
    pager: { display: 'flex', gap: '8px', alignItems: 'center', justifyContent: 'center', margin: '14px 0' },
    fileRow: {
        display: 'flex', gap: '8px', alignItems: 'center', padding: '6px 0',
        borderBottom: `1px solid ${tokens.colorNeutralStroke2}`,
    },
});

interface GbRecord {
    id: number;
    model: string;
    name: string;
    thumbnail: string;
    likes: number;
    views: number;
    submitter: string;
    profileUrl: string;
    hasFiles: boolean;
    category: string;
}

interface GbFile {
    id: number;
    file: string;
    downloadUrl: string;
    md5: string;
    version: string;
    size: number;
}

const SORTS = ['default', 'Generic_Newest', 'Generic_MostLiked', 'Generic_MostDownloaded'];

export function GamebananaPage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const [notice, setNotice] = useState<{ kind: 'success' | 'error' | 'warning'; message: string } | null>(null);
    const [records, setRecords] = useState<GbRecord[]>([]);
    const [page, setPage] = useState(1);
    const [total, setTotal] = useState(0);
    const [perPage, setPerPage] = useState(15);
    const [sort, setSort] = useState('default');
    const [loading, setLoading] = useState(false);
    const [detail, setDetail] = useState<{ name: string; files: GbFile[] } | null>(null);
    const [downloading, setDownloading] = useState<string>('');

    const load = useCallback(async (pg: number, srt: string) => {
        setLoading(true);
        try {
            const res = await call('gb.feed', { page: pg, sort: srt }) as {
                records: GbRecord[]; totalRecords: number; perPage: number;
            };
            setRecords(res.records);
            setTotal(res.totalRecords);
            setPerPage(res.perPage || 15);
        } catch (err) {
            setNotice({ kind: 'error', message: `gb.feed: ${String(err).slice(0, 120)}` });
        }
        setLoading(false);
    }, []);

    useEffect(() => { void load(page, sort); }, [page, sort, load]);

    const openDetail = useCallback(async (rec: GbRecord) => {
        try {
            const res = await call('gb.detail', { id: rec.id, model: rec.model }) as { name: string; files: GbFile[] };
            setDetail({ name: res.name, files: res.files });
        } catch (err) {
            setNotice({ kind: 'error', message: `gb.detail: ${String(err).slice(0, 120)}` });
        }
    }, []);

    const download = useCallback(async (file: GbFile) => {
        setDownloading(file.file);
        try {
            const res = await call('gb.download', {
                downloadUrl: file.downloadUrl, file: file.file, md5: file.md5,
            }) as { kind: string; error?: string; imported?: string[]; staged?: string[] };
            if (res.kind === 'eff') {
                setNotice({ kind: 'success', message: t('gb.importedEff', { count: (res.imported || []).length }) });
            } else if (res.kind === 'efmi') {
                setNotice({ kind: 'success', message: t('gb.stagedEfmi', { count: (res.staged || []).length }) });
            } else if (res.kind === 'error') {
                setNotice({ kind: 'error', message: res.error || 'classification error' });
            } else {
                setNotice({ kind: 'warning', message: t('gb.unknownKind') });
            }
        } catch (err) {
            setNotice({ kind: 'error', message: `gb.download: ${String(err).slice(0, 150)}` });
        }
        setDownloading('');
    }, [t]);

    const pageCount = Math.max(1, Math.ceil(total / perPage));

    return (
        <div style={{ padding: '0 4px' }}>
            <div className={styles.toolbar}>
                <Text size={400} weight="semibold">GameBanana</Text>
                <Dropdown
                    value={sort}
                    onOptionSelect={(_, d) => { setSort(String(d.optionValue)); setPage(1); }}
                    style={{ minWidth: '180px' }}
                >
                    {SORTS.map((s) => <Option key={s} value={s}>{t(`gb.sort.${s}`, s)}</Option>)}
                </Dropdown>
                <Text size={200}>{t('gb.total', { count: total })}</Text>
                {loading && <Spinner size="tiny" />}
            </div>

            {notice && (
                <MessageBar intent={notice.kind} style={{ marginBottom: '8px' }}>
                    <MessageBarBody>{notice.message}</MessageBarBody>
                </MessageBar>
            )}

            <div className={styles.grid}>
                {records.map((rec) => (
                    <div key={`${rec.model}-${rec.id}`} className={styles.card}>
                        {rec.thumbnail
                            ? <img className={styles.thumb} src={rec.thumbnail} alt="" loading="lazy" referrerPolicy="no-referrer" />
                            : <div className={styles.thumbPlaceholder}><Text>{rec.category || 'Mod'}</Text></div>}
                        <div className={styles.body}>
                            <Text className={styles.name} title={rec.name}>{rec.name}</Text>
                            <div className={styles.meta}>
                                <span>{rec.submitter}</span>
                                <Badge appearance="outline" size="small">{rec.category || rec.model}</Badge>
                            </div>
                        </div>
                        <div className={styles.actions}>
                            <Button size="small" appearance="primary" disabled={!rec.hasFiles} onClick={() => void openDetail(rec)}>
                                {t('gb.files')}
                            </Button>
                        </div>
                    </div>
                ))}
            </div>

            <div className={styles.pager}>
                <Button size="small" disabled={page <= 1 || loading} onClick={() => setPage(page - 1)}>‹</Button>
                <Text>{page} / {pageCount}</Text>
                <Button size="small" disabled={page >= pageCount || loading} onClick={() => setPage(page + 1)}>›</Button>
            </div>

            {detail && (
                <Dialog open onOpenChange={() => setDetail(null)}>
                    <DialogSurface>
                        <DialogBody>
                            <DialogTitle>{detail.name}</DialogTitle>
                            <DialogContent>
                                {detail.files.length === 0 && <Text>{t('gb.noFiles')}</Text>}
                                {detail.files.map((f) => (
                                    <div key={f.id} className={styles.fileRow}>
                                        <Text style={{ flex: 1 }}>{f.file} {f.version && `(${f.version})`}</Text>
                                        <Text size={200}>{(f.size / 1024 / 1024).toFixed(1)} MB</Text>
                                        <Button
                                            size="small"
                                            appearance="primary"
                                            disabled={downloading !== ''}
                                            onClick={() => void download(f)}
                                        >
                                            {downloading === f.file ? t('gb.downloading') : t('gb.download')}
                                        </Button>
                                    </div>
                                ))}
                            </DialogContent>
                        </DialogBody>
                    </DialogSurface>
                </Dialog>
            )}
        </div>
    );
}
