/** GameBanana browser: category & operator filter rail, 3-way NSFW control, responsive 30+ card grid, load-more, and detail modal. */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
    makeStyles,
    Text,
    Button,
    Input,
    Spinner,
    Dropdown,
    Option,
    Dialog,
    DialogSurface,
    DialogBody,
    DialogTitle,
    DialogContent,
    DialogActions,
} from '@fluentui/react-components';
import { call } from '../../rpc/client';
import { StudioCard, StatusPill, PageHeader } from '../../components/StudioPrimitives';
import {
    DownloadIcon,
    EyeIcon,
    ExternalLinkIcon,
    GlobeIcon,
    RefreshIcon,
    SearchIcon,
    ShieldIcon,
} from '../../components/Icons';

const useStyles = makeStyles({
    layout: {
        display: 'flex',
        gap: '14px',
        alignItems: 'flex-start',
    },
    rail: {
        width: '220px',
        flexShrink: 0,
        display: 'flex',
        flexDirection: 'column',
        gap: '10px',
        backgroundColor: 'var(--studio-card-bg)',
        border: '1px solid var(--studio-border)',
        borderRadius: '12px',
        padding: '10px',
    },
    railSectionTitle: {
        fontSize: '11px',
        fontWeight: 700,
        color: 'var(--studio-text-muted)',
        letterSpacing: '0.03em',
        padding: '2px 4px',
    },
    catBtn: {
        width: '100%',
        display: 'flex',
        alignItems: 'center',
        gap: '7px',
        padding: '6px 8px',
        borderRadius: '7px',
        border: 'none',
        background: 'transparent',
        color: 'var(--studio-text)',
        cursor: 'pointer',
        fontSize: '12.5px',
        textAlign: 'left',
    },
    main: {
        flex: 1,
        minWidth: 0,
    },
    toolbar: {
        display: 'flex',
        gap: '8px',
        alignItems: 'center',
        flexWrap: 'wrap',
        marginBottom: '12px',
    },
    grid: {
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fill, minmax(232px, 1fr))',
        gap: '12px',
    },
    card: {
        borderRadius: '10px',
        backgroundColor: 'var(--studio-card-bg)',
        border: '1px solid var(--studio-border)',
        overflow: 'hidden',
        display: 'flex',
        flexDirection: 'column',
    },
    thumbWrap: {
        position: 'relative',
        width: '100%',
        aspectRatio: '16/9',
        backgroundColor: 'var(--studio-card-subtle)',
        overflow: 'hidden',
        cursor: 'pointer',
    },
    thumb: {
        width: '100%',
        height: '100%',
        objectFit: 'cover',
        display: 'block',
        transition: 'filter 0.2s ease',
    },
    catPill: {
        position: 'absolute',
        top: '8px',
        left: '8px',
        background: 'rgba(15, 23, 42, 0.78)',
        color: '#F8FAFC',
        borderRadius: '6px',
        padding: '2px 7px',
        fontSize: '11px',
        fontWeight: 600,
        maxWidth: '72%',
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
    },
    nsfwPill: {
        position: 'absolute',
        top: '8px',
        right: '8px',
        background: 'rgba(220, 38, 38, 0.88)',
        color: '#FFFFFF',
        borderRadius: '6px',
        padding: '2px 6px',
        fontSize: '10.5px',
        fontWeight: 700,
    },
    blurGate: {
        position: 'absolute',
        inset: 0,
        background: 'rgba(15, 23, 42, 0.42)',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        gap: '4px',
        color: '#F8FAFC',
    },
    body: { padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: '4px', flex: 1 },
    name: { fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' },
    meta: { display: 'flex', gap: '8px', alignItems: 'center', color: 'var(--studio-text-muted)', fontSize: '12px' },
    actions: { display: 'flex', gap: '6px', padding: '0 12px 12px' },
    pager: { display: 'flex', gap: '8px', alignItems: 'center', justifyContent: 'center', margin: '18px 0' },
    fileRow: {
        display: 'flex',
        gap: '8px',
        alignItems: 'center',
        padding: '8px 0',
        borderBottom: '1px solid var(--studio-border)',
    },
});

interface GbCategory {
    id: number;
    name: string;
    count: number;
    iconUrl: string;
}

interface GbRecord {
    id: number;
    model: string;
    name: string;
    thumbnail: string;
    thumbnailSfw?: string;
    nsfw?: boolean;
    likes: number;
    views: number;
    downloads?: number;
    submitter: string;
    profileUrl: string;
    hasFiles: boolean;
    category: string;
    subCategory?: string;
}

interface GbFile {
    id: number;
    file: string;
    downloadUrl: string;
    md5: string;
    version: string;
    size: number;
    downloads?: number;
}

interface GbDetail {
    id: number;
    name: string;
    description?: string;
    nsfw?: boolean;
    thumbnail?: string;
    submitter?: string;
    category?: string;
    subCategory?: string;
    profileUrl?: string;
    likes?: number;
    downloads?: number;
    files: GbFile[];
}

type NsfwMode = 'hide' | 'blur' | 'show';

const SORTS = ['default', 'Generic_Newest', 'Generic_MostLiked', 'Generic_MostDownloaded'];

export function GamebananaPage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const [notice, setNotice] = useState<{ kind: 'ok' | 'warn' | 'info'; message: string } | null>(null);
    const [records, setRecords] = useState<GbRecord[]>([]);
    const [page, setPage] = useState(1);
    const [total, setTotal] = useState(0);
    const [perPage, setPerPage] = useState(30);
    const [isComplete, setIsComplete] = useState(false);
    const [sort, setSort] = useState('default');
    const [categoryId, setCategoryId] = useState(0);
    const [searchText, setSearchText] = useState('');
    const [charSearch, setCharSearch] = useState('');
    const [loading, setLoading] = useState(false);
    const [loadingMore, setLoadingMore] = useState(false);
    const [showRail, setShowRail] = useState(true);

    const [nsfwMode, setNsfwMode] = useState<NsfwMode>(() => {
        try {
            const saved = window.localStorage.getItem('gb.nsfwMode');
            if (saved === 'hide' || saved === 'blur' || saved === 'show') return saved;
        } catch {
            // ignore
        }
        return 'hide';
    });
    const [revealedIds, setRevealedIds] = useState<Record<number, boolean>>({});

    const [categories, setCategories] = useState<{
        root: GbCategory[];
        skinsSubcategories: GbCategory[];
        operators: GbCategory[];
    }>({ root: [], skinsSubcategories: [], operators: [] });

    const [detail, setDetail] = useState<GbDetail | null>(null);
    const [downloading, setDownloading] = useState<string>('');

    useEffect(() => {
        call<{ root: GbCategory[]; skinsSubcategories: GbCategory[]; operators: GbCategory[] }>('gb.categories', {})
            .then((res) => setCategories(res))
            .catch(() => undefined);
    }, []);

    const changeNsfwMode = (mode: NsfwMode) => {
        setNsfwMode(mode);
        try {
            window.localStorage.setItem('gb.nsfwMode', mode);
        } catch {
            // ignore
        }
    };

    const load = useCallback(async (pg: number, srt: string, catId: number, append = false) => {
        if (append) setLoadingMore(true);
        else setLoading(true);
        try {
            const res = (await call('gb.feed', {
                page: pg,
                sort: srt,
                categoryId: catId,
                perPage: 30,
            })) as {
                records: GbRecord[];
                totalRecords: number;
                perPage: number;
                isComplete?: boolean;
            };
            const incoming = res.records ?? [];
            setRecords((prev) => {
                if (!append) return incoming;
                const seen = new Set(prev.map((r) => `${r.model}-${r.id}`));
                return [...prev, ...incoming.filter((r) => !seen.has(`${r.model}-${r.id}`))];
            });
            setTotal(res.totalRecords);
            setPerPage(res.perPage || 30);
            setIsComplete(Boolean(res.isComplete));
        } catch (err) {
            setNotice({ kind: 'warn', message: `gb.feed: ${String(err).slice(0, 120)}` });
        } finally {
            setLoading(false);
            setLoadingMore(false);
        }
    }, []);

    useEffect(() => {
        void load(page, sort, categoryId, false);
    }, [page, sort, categoryId, load]);

    const openDetail = useCallback(async (rec: GbRecord) => {
        try {
            const res = (await call('gb.detail', { id: rec.id, model: rec.model })) as GbDetail;
            setDetail(res);
        } catch (err) {
            setNotice({ kind: 'warn', message: `gb.detail: ${String(err).slice(0, 120)}` });
        }
    }, []);

    const download = useCallback(
        async (file: GbFile) => {
            setDownloading(file.file);
            try {
                const res = (await call('gb.download', {
                    downloadUrl: file.downloadUrl,
                    file: file.file,
                    md5: file.md5,
                })) as { kind: string; error?: string; imported?: string[]; staged?: string[] };
                if (res.kind === 'eff') {
                    setNotice({ kind: 'ok', message: t('gb.importedEff', { count: (res.imported || []).length }) });
                } else if (res.kind === 'efmi') {
                    setNotice({ kind: 'ok', message: t('gb.stagedEfmi', { count: (res.staged || []).length }) });
                } else if (res.kind === 'error') {
                    setNotice({ kind: 'warn', message: res.error || 'classification error' });
                } else {
                    setNotice({ kind: 'warn', message: t('gb.unknownKind') });
                }
            } catch (err) {
                setNotice({ kind: 'warn', message: `gb.download: ${String(err).slice(0, 150)}` });
            }
            setDownloading('');
        },
        [t],
    );

    const { visibleRecords, hiddenNsfwCount } = useMemo(() => {
        const q = searchText.trim().toLowerCase();
        let hidden = 0;
        const out: GbRecord[] = [];
        for (const r of records) {
            if (nsfwMode === 'hide' && r.nsfw) {
                hidden++;
                continue;
            }
            if (q) {
                const hay = `${r.name} ${r.submitter} ${r.subCategory ?? ''} ${r.category}`.toLowerCase();
                if (!hay.includes(q)) continue;
            }
            out.push(r);
        }
        return { visibleRecords: out, hiddenNsfwCount: hidden };
    }, [records, nsfwMode, searchText]);

    const filteredOperators = useMemo(() => {
        const q = charSearch.trim().toLowerCase();
        if (!q) return categories.operators;
        return categories.operators.filter((op) => op.name.toLowerCase().includes(q));
    }, [categories.operators, charSearch]);

    const selectedCategoryLabel = useMemo(() => {
        if (categoryId === 0) return t('gb.allMods', '全部模组');
        const all = [...categories.root, ...categories.skinsSubcategories, ...categories.operators];
        return all.find((c) => c.id === categoryId)?.name ?? `#${categoryId}`;
    }, [categoryId, categories, t]);

    const pageCount = Math.max(1, Math.ceil(total / perPage));

    const selectCategory = (id: number) => {
        setCategoryId(id);
        setPage(1);
    };

    const nsfwLabels: Record<NsfwMode, string> = {
        hide: t('gb.nsfw.hide', '安全模式（隐藏 18+）'),
        blur: t('gb.nsfw.blur', '模糊预览（点击解锁）'),
        show: t('gb.nsfw.show', '显示全部（含 18+）'),
    };

    return (
        <div>
            <PageHeader
                title={t('nav.gamebanana', '模组站')}
                icon={<GlobeIcon size={20} />}
                badge={
                    <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                        <StatusPill tone="info">{t('gb.total', { count: total })}</StatusPill>
                        {categoryId > 0 ? <StatusPill tone="success">{selectedCategoryLabel}</StatusPill> : null}
                        {hiddenNsfwCount > 0 ? (
                            <StatusPill tone="warning">
                                {t('gb.nsfwHiddenCount', { count: hiddenNsfwCount, defaultValue: `已隐藏 ${hiddenNsfwCount} 个成人内容` })}
                            </StatusPill>
                        ) : null}
                    </div>
                }
                actions={
                    <>
                        <Button size="small" onClick={() => setShowRail((v) => !v)}>
                            {showRail ? t('gb.hideFilters', '收起分类') : t('gb.showFilters', '展开分类')}
                        </Button>
                        <Button size="small" icon={<RefreshIcon size={14} />} onClick={() => void load(page, sort, categoryId, false)} disabled={loading} />
                    </>
                }
            />

            {notice ? (
                <StudioCard tone={notice.kind} padding="8px 12px" style={{ marginBottom: 12 }}>
                    <Text size={200}>{notice.message}</Text>
                </StudioCard>
            ) : null}

            <div className={styles.layout}>
                {showRail ? (
                    <aside className={styles.rail}>
                        <span className={styles.railSectionTitle}>{t('gb.categories', '分类筛选')}</span>
                        <button
                            type="button"
                            className={styles.catBtn}
                            onClick={() => selectCategory(0)}
                            style={{
                                background: categoryId === 0 ? 'var(--studio-accent-soft)' : undefined,
                                fontWeight: categoryId === 0 ? 600 : 400,
                            }}
                        >
                            <span style={{ flex: 1 }}>{t('gb.allMods', '全部 (Subfeed)')}</span>
                        </button>
                        {categories.root.map((c) => (
                            <button
                                key={c.id}
                                type="button"
                                className={styles.catBtn}
                                onClick={() => selectCategory(c.id)}
                                style={{
                                    background: categoryId === c.id ? 'var(--studio-accent-soft)' : undefined,
                                    fontWeight: categoryId === c.id ? 600 : 400,
                                }}
                            >
                                {c.iconUrl ? <img src={c.iconUrl} alt="" style={{ width: 16, height: 16, borderRadius: 3 }} referrerPolicy="no-referrer" /> : null}
                                <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.name}</span>
                                <span style={{ fontSize: 11, color: 'var(--studio-text-muted)' }}>{c.count}</span>
                            </button>
                        ))}

                        {categories.skinsSubcategories.length > 0 ? (
                            <>
                                <span className={styles.railSectionTitle} style={{ marginTop: 4 }}>
                                    {t('gb.skinsSubcats', '外观细分')}
                                </span>
                                {categories.skinsSubcategories.map((c) => (
                                    <button
                                        key={c.id}
                                        type="button"
                                        className={styles.catBtn}
                                        onClick={() => selectCategory(c.id)}
                                        style={{
                                            background: categoryId === c.id ? 'var(--studio-accent-soft)' : undefined,
                                            fontWeight: categoryId === c.id ? 600 : 400,
                                        }}
                                    >
                                        <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.name}</span>
                                        <span style={{ fontSize: 11, color: 'var(--studio-text-muted)' }}>{c.count}</span>
                                    </button>
                                ))}
                            </>
                        ) : null}

                        {categories.operators.length > 0 ? (
                            <>
                                <span className={styles.railSectionTitle} style={{ marginTop: 4 }}>
                                    {t('gb.operators', '按干员筛选')} ({categories.operators.length})
                                </span>
                                <Input
                                    size="small"
                                    contentBefore={<SearchIcon size={12} />}
                                    placeholder={t('gb.searchOperator', '搜索干员…')}
                                    value={charSearch}
                                    onChange={(e) => setCharSearch(e.target.value)}
                                />
                                <div style={{ maxHeight: 340, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 2 }}>
                                    {filteredOperators.map((op) => (
                                        <button
                                            key={op.id}
                                            type="button"
                                            className={styles.catBtn}
                                            onClick={() => selectCategory(op.id)}
                                            style={{
                                                background: categoryId === op.id ? 'var(--studio-accent-soft)' : undefined,
                                                fontWeight: categoryId === op.id ? 600 : 400,
                                                padding: '5px 7px',
                                            }}
                                        >
                                            {op.iconUrl ? (
                                                <img src={op.iconUrl} alt="" style={{ width: 18, height: 18, borderRadius: 4, objectFit: 'cover' }} referrerPolicy="no-referrer" />
                                            ) : null}
                                            <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{op.name}</span>
                                            <span style={{ fontSize: 11, color: 'var(--studio-text-muted)' }}>{op.count}</span>
                                        </button>
                                    ))}
                                </div>
                            </>
                        ) : null}
                    </aside>
                ) : null}

                <div className={styles.main}>
                    <div className={styles.toolbar}>
                        <Input
                            size="small"
                            style={{ minWidth: 210, flex: '1 1 220px', maxWidth: 320 }}
                            contentBefore={<SearchIcon size={13} />}
                            placeholder={t('gb.searchLocal', '筛选当前列表模组 / 作者 / 干员…')}
                            value={searchText}
                            onChange={(e) => setSearchText(e.target.value)}
                        />
                        <Dropdown
                            value={t(`gb.sort.${sort}`, sort)}
                            selectedOptions={[sort]}
                            onOptionSelect={(_, d) => {
                                setSort(String(d.optionValue));
                                setPage(1);
                            }}
                            style={{ minWidth: '150px' }}
                        >
                            {SORTS.map((s) => (
                                <Option key={s} value={s}>
                                    {t(`gb.sort.${s}`, s)}
                                </Option>
                            ))}
                        </Dropdown>
                        <Dropdown
                            value={nsfwLabels[nsfwMode]}
                            selectedOptions={[nsfwMode]}
                            onOptionSelect={(_, d) => changeNsfwMode(d.optionValue as NsfwMode)}
                            style={{ minWidth: '180px' }}
                        >
                            <Option value="hide">{nsfwLabels.hide}</Option>
                            <Option value="blur">{nsfwLabels.blur}</Option>
                            <Option value="show">{nsfwLabels.show}</Option>
                        </Dropdown>
                    </div>

                    {loading && records.length === 0 ? (
                        <div style={{ padding: 48, textAlign: 'center' }}>
                            <Spinner />
                        </div>
                    ) : (
                        <div className={styles.grid}>
                            {visibleRecords.map((rec) => {
                                const isBlurred = nsfwMode === 'blur' && Boolean(rec.nsfw) && !revealedIds[rec.id];
                                const thumbSrc = isBlurred && rec.thumbnailSfw ? rec.thumbnailSfw : rec.thumbnail;
                                return (
                                    <div key={`${rec.model}-${rec.id}`} className={styles.card}>
                                        <div
                                            className={styles.thumbWrap}
                                            onClick={() => {
                                                if (isBlurred) {
                                                    setRevealedIds((p) => ({ ...p, [rec.id]: true }));
                                                } else if (rec.hasFiles) {
                                                    void openDetail(rec);
                                                }
                                            }}
                                        >
                                            {thumbSrc ? (
                                                <img
                                                    className={styles.thumb}
                                                    src={thumbSrc}
                                                    alt=""
                                                    loading="lazy"
                                                    referrerPolicy="no-referrer"
                                                    style={{ filter: isBlurred && !rec.thumbnailSfw ? 'blur(18px) brightness(0.75)' : undefined }}
                                                />
                                            ) : (
                                                <div style={{ width: '100%', height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--studio-text-muted)' }}>
                                                    <Text size={200}>{rec.subCategory || rec.category || 'Mod'}</Text>
                                                </div>
                                            )}
                                            <span className={styles.catPill}>{rec.subCategory || rec.category || rec.model}</span>
                                            {rec.nsfw ? <span className={styles.nsfwPill}>18+</span> : null}
                                            {isBlurred ? (
                                                <div className={styles.blurGate}>
                                                    <ShieldIcon size={20} />
                                                    <span style={{ fontSize: 11, fontWeight: 600 }}>
                                                        {t('gb.clickToReveal', '成人内容 · 点击查看')}
                                                    </span>
                                                </div>
                                            ) : null}
                                        </div>
                                        <div className={styles.body}>
                                            <Text className={styles.name} title={rec.name}>
                                                {rec.name}
                                            </Text>
                                            <div className={styles.meta}>
                                                <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                                    {rec.submitter}
                                                </span>
                                                {rec.likes ? <span>♥ {rec.likes}</span> : null}
                                                {rec.downloads ? <span>↓ {rec.downloads}</span> : null}
                                            </div>
                                        </div>
                                        <div className={styles.actions}>
                                            <Button
                                                size="small"
                                                appearance="primary"
                                                style={{ flex: 1 }}
                                                icon={<DownloadIcon size={13} />}
                                                disabled={!rec.hasFiles}
                                                onClick={() => void openDetail(rec)}
                                            >
                                                {t('gb.files')}
                                            </Button>
                                            {isBlurred ? (
                                                <Button
                                                    size="small"
                                                    icon={<EyeIcon size={13} />}
                                                    onClick={() => setRevealedIds((p) => ({ ...p, [rec.id]: true }))}
                                                    title={t('gb.revealThumb', '解除模糊')}
                                                />
                                            ) : null}
                                        </div>
                                    </div>
                                );
                            })}
                        </div>
                    )}

                    <div className={styles.pager}>
                        <Button size="small" disabled={page <= 1 || loading} onClick={() => setPage(page - 1)}>
                            ‹
                        </Button>
                        <Text size={200}>
                            {page} / {pageCount}
                        </Text>
                        <Button size="small" disabled={page >= pageCount || loading} onClick={() => setPage(page + 1)}>
                            ›
                        </Button>
                        {!isComplete && page < pageCount ? (
                            <Button
                                size="small"
                                appearance="secondary"
                                disabled={loadingMore || loading}
                                onClick={() => {
                                    const next = page + 1;
                                    setPage(next);
                                    void load(next, sort, categoryId, true);
                                }}
                            >
                                {loadingMore ? t('common.loading', '加载中…') : t('gb.loadMore', '追加下一页')}
                            </Button>
                        ) : null}
                    </div>
                </div>
            </div>

            {detail ? (
                <Dialog open onOpenChange={() => setDetail(null)}>
                    <DialogSurface style={{ maxWidth: 680 }}>
                        <DialogBody>
                            <DialogTitle>{detail.name}</DialogTitle>
                            <DialogContent>
                                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                                    {detail.thumbnail && !(nsfwMode === 'hide' && detail.nsfw) ? (
                                        <img
                                            src={detail.thumbnail}
                                            alt={detail.name}
                                            referrerPolicy="no-referrer"
                                            style={{ width: '100%', maxHeight: 260, objectFit: 'cover', borderRadius: 8 }}
                                        />
                                    ) : null}
                                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                                        {detail.subCategory ? <StatusPill tone="info">{detail.subCategory}</StatusPill> : null}
                                        {detail.nsfw ? <StatusPill tone="error">18+ NSFW</StatusPill> : null}
                                        {detail.submitter ? <Text size={200}>{detail.submitter}</Text> : null}
                                        {detail.likes != null ? <Text size={200}>♥ {detail.likes}</Text> : null}
                                        {detail.downloads != null ? <Text size={200}>↓ {detail.downloads}</Text> : null}
                                    </div>
                                    {detail.description ? (
                                        <Text size={200} style={{ color: 'var(--studio-text-muted)', whiteSpace: 'pre-wrap', maxHeight: 110, overflowY: 'auto' }}>
                                            {detail.description}
                                        </Text>
                                    ) : null}
                                    {detail.files.length === 0 ? <Text>{t('gb.noFiles')}</Text> : null}
                                    {detail.files.map((f) => (
                                        <div key={f.id} className={styles.fileRow}>
                                            <div style={{ flex: 1, minWidth: 0 }}>
                                                <Text style={{ display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                                    {f.file} {f.version ? `(${f.version})` : ''}
                                                </Text>
                                            </div>
                                            <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                                                {(f.size / 1024 / 1024).toFixed(1)} MB
                                            </Text>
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
                                </div>
                            </DialogContent>
                            <DialogActions>
                                {detail.profileUrl ? (
                                    <Button
                                        icon={<ExternalLinkIcon size={13} />}
                                        onClick={() => window.open(detail.profileUrl, '_blank', 'noopener,noreferrer')}
                                    >
                                        GameBanana
                                    </Button>
                                ) : null}
                                <Button onClick={() => setDetail(null)}>{t('common.close')}</Button>
                            </DialogActions>
                        </DialogBody>
                    </DialogSurface>
                </Dialog>
            ) : null}
        </div>
    );
}
