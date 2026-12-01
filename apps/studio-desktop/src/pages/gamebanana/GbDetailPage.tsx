/**
 * GameBanana mod detail — desktop-style locked-viewport workspace, not a
 * scrolling web article: compact header bar, independent left content pane
 * (gallery + tabbed overview/updates/comments) and a pinned right action
 * rail where files and download state are always visible.
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { TFunction } from 'i18next';
import { useNavigate, useParams, useSearch } from '@tanstack/react-router';
import {
    makeStyles,
    Text,
    Button,
    Spinner,
    Dialog,
    DialogSurface,
    Menu,
    MenuTrigger,
    MenuPopover,
    MenuList,
    MenuItem,
    SplitButton,
    type MenuButtonProps,
} from '@fluentui/react-components';
import { call } from '../../rpc/client';
import { useAppStore } from '../../stores/appStore';
import { PageContainer, StatusPill } from '../../components/StudioPrimitives';
import { ChevronRightIcon, CloseIcon, DownloadIcon, ExternalLinkIcon, ShieldIcon } from '../../components/Icons';
import { sanitizeGbHtml } from './gbHtml';
import {
    cancelDownload,
    completionMessage,
    formatBytes,
    formatEta,
    formatSpeed,
    isActiveStatus,
    recordForFile,
    redeployDownload,
    startDownload,
    useDownloadStore,
    type DeployTarget,
    type DownloadRecord,
} from '../../stores/downloadStore';

const useStyles = makeStyles({
    header: {
        display: 'flex',
        alignItems: 'center',
        gap: '10px',
        flexWrap: 'wrap',
        flexShrink: 0,
    },
    title: {
        fontSize: '15px',
        fontWeight: 700,
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
        maxWidth: '40%',
    },
    split: {
        display: 'flex',
        gap: '14px',
        flex: 1,
        minHeight: 0,
        overflow: 'hidden',
    },
    mainCol: {
        flex: 1,
        minWidth: 0,
        minHeight: 0,
        display: 'flex',
        flexDirection: 'column',
        gap: '10px',
    },
    galleryZone: {
        flexShrink: 0,
        display: 'flex',
        flexDirection: 'column',
        gap: '8px',
    },
    hero: {
        position: 'relative',
        width: '100%',
        height: 'min(340px, 42vh)',
        borderRadius: '10px',
        overflow: 'hidden',
        backgroundColor: 'var(--studio-card-subtle)',
        border: '1px solid var(--studio-border)',
        cursor: 'zoom-in',
        flexShrink: 0,
    },
    heroBackdrop: {
        position: 'absolute',
        inset: 0,
        width: '100%',
        height: '100%',
        objectFit: 'cover',
        filter: 'blur(26px) brightness(0.55) saturate(1.15)',
        transform: 'scale(1.15)',
    },
    heroImg: {
        position: 'relative',
        width: '100%',
        height: '100%',
        objectFit: 'contain',
        display: 'block',
    },
    thumbStrip: {
        display: 'flex',
        gap: '6px',
        overflowX: 'auto',
        paddingBottom: '2px',
        flexShrink: 0,
    },
    stripThumb: {
        width: '96px',
        height: '54px',
        borderRadius: '6px',
        objectFit: 'cover',
        cursor: 'pointer',
        flexShrink: 0,
        border: '2px solid transparent',
        opacity: 0.7,
        transition: 'opacity 0.12s ease, border-color 0.12s ease',
    },
    stripThumbActive: {
        border: '2px solid var(--studio-gold)',
        opacity: 1,
    },
    tabBar: {
        display: 'flex',
        gap: '2px',
        borderBottom: '1px solid var(--studio-border)',
        flexShrink: 0,
    },
    tabBtn: {
        padding: '7px 13px',
        fontSize: '12.5px',
        fontWeight: 600,
        color: 'var(--studio-text-muted)',
        background: 'none',
        border: 'none',
        borderBottom: '2px solid transparent',
        cursor: 'pointer',
        display: 'inline-flex',
        alignItems: 'center',
        gap: '6px',
    },
    tabBtnActive: {
        color: 'var(--studio-text)',
        borderBottom: '2px solid var(--studio-gold)',
    },
    tabCount: {
        fontSize: '10.5px',
        padding: '1px 6px',
        borderRadius: '999px',
        backgroundColor: 'var(--studio-card-subtle)',
        border: '1px solid var(--studio-border)',
    },
    tabViewport: {
        flex: 1,
        minHeight: 0,
        overflowY: 'auto',
        paddingRight: '4px',
    },
    rail: {
        width: '312px',
        flexShrink: 0,
        minHeight: 0,
        overflowY: 'auto',
        display: 'flex',
        flexDirection: 'column',
        gap: '10px',
        paddingRight: '2px',
    },
    railCard: {
        backgroundColor: 'var(--studio-card-bg)',
        border: '1px solid var(--studio-border)',
        borderRadius: '10px',
        padding: '11px 13px',
        display: 'flex',
        flexDirection: 'column',
        gap: '8px',
    },
    railLabel: {
        fontSize: '11px',
        fontWeight: 700,
        color: 'var(--studio-text-muted)',
        letterSpacing: '0.03em',
    },
    authorRow: {
        display: 'flex',
        alignItems: 'center',
        gap: '9px',
    },
    avatar: {
        width: '32px',
        height: '32px',
        borderRadius: '50%',
        objectFit: 'cover',
        flexShrink: 0,
        backgroundColor: 'var(--studio-card-subtle)',
    },
    metaGrid: {
        display: 'grid',
        gridTemplateColumns: '1fr 1fr',
        gap: '5px 10px',
        fontSize: '11.5px',
    },
    metaKey: {
        color: 'var(--studio-text-muted)',
    },
    fileCard: {
        display: 'flex',
        flexDirection: 'column',
        gap: '6px',
        padding: '9px 11px',
        borderRadius: '8px',
        border: '1px solid var(--studio-border)',
        backgroundColor: 'var(--studio-card-subtle)',
    },
    fileName: {
        fontWeight: 600,
        fontSize: '12px',
        wordBreak: 'break-all',
        lineHeight: 1.35,
    },
    fileMeta: {
        display: 'flex',
        alignItems: 'center',
        gap: '8px',
        flexWrap: 'wrap',
        fontSize: '11px',
        color: 'var(--studio-text-muted)',
    },
    fileCaption: {
        fontSize: '11.5px',
        color: 'var(--studio-text-muted)',
        whiteSpace: 'pre-wrap',
        lineHeight: 1.5,
        borderTop: '1px solid var(--studio-border)',
        paddingTop: '6px',
    },
    progressOuter: {
        height: '5px',
        borderRadius: '3px',
        backgroundColor: 'var(--studio-card-bg)',
        overflow: 'hidden',
    },
    progressInner: {
        height: '100%',
        borderRadius: '3px',
        backgroundColor: 'var(--studio-gold)',
        transition: 'width 0.25s ease',
    },
    postCard: {
        display: 'flex',
        gap: '10px',
        padding: '10px 12px',
        borderRadius: '10px',
        border: '1px solid var(--studio-border)',
        backgroundColor: 'var(--studio-card-bg)',
        marginBottom: '8px',
    },
    updateCard: {
        padding: '10px 12px',
        borderRadius: '10px',
        border: '1px solid var(--studio-border)',
        backgroundColor: 'var(--studio-card-bg)',
        display: 'flex',
        flexDirection: 'column',
        gap: '7px',
        marginBottom: '8px',
    },
    contentCard: {
        maxWidth: '880px',
        margin: '0 auto',
        backgroundColor: 'var(--studio-card-bg)',
        border: '1px solid var(--studio-border)',
        borderRadius: '10px',
        padding: '14px 16px',
    },
    blurVeil: {
        position: 'absolute',
        inset: 0,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        gap: '6px',
        background: 'rgba(15, 23, 42, 0.5)',
        color: '#F8FAFC',
        cursor: 'pointer',
    },
});

interface GbFile {
    id: number;
    file: string;
    downloadUrl: string;
    md5: string;
    version: string;
    size: number;
    downloads?: number;
    description?: string;
    dateAdded?: number;
    avResult?: string;
    archived?: boolean;
}

interface GbScreenshot {
    url: string;
    thumb: string;
    nsfwThumb?: string;
}

interface GbCredit {
    group: string;
    name: string;
    avatarUrl: string;
    profileUrl: string;
}

interface GbDetailFull {
    id: number;
    model: string;
    name: string;
    description?: string;
    textHtml?: string;
    nsfw?: boolean;
    thumbnail?: string;
    submitter?: string;
    submitterAvatar?: string;
    submitterProfileUrl?: string;
    category?: string;
    subCategory?: string;
    profileUrl?: string;
    likes?: number;
    views?: number;
    downloads?: number;
    postCount?: number;
    updatesCount?: number;
    version?: string;
    dateAdded?: number;
    dateModified?: number;
    obsolete?: boolean;
    screenshots: GbScreenshot[];
    credits: GbCredit[];
    files: GbFile[];
}

interface GbPost {
    id: number;
    textHtml: string;
    trashed: boolean;
    dateAdded: number;
    replyCount: number;
    pinned: boolean;
    labels?: string[];
    posterName: string;
    posterAvatar: string;
    posterProfileUrl: string;
    posterTitle: string;
}

interface GbUpdate {
    id: number;
    name: string;
    textHtml: string;
    dateAdded: number;
    profileUrl: string;
    significant: boolean;
    changelog: Array<{ text: string; cat: string }>;
}

type TabKey = 'overview' | 'updates' | 'posts';

function fmtDate(ts?: number): string {
    if (!ts) return '';
    try {
        return new Date(ts * 1000).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
    } catch {
        return '';
    }
}

function dlStateText(rec: DownloadRecord, pct: number | null, t: TFunction<'translation', undefined>): string {
    if (rec.status === 'queued') return t('gb.dl.queued', '排队中');
    if (rec.status === 'verifying') return t('gb.dl.verifying', '校验中');
    if (rec.status === 'processing') return t('gb.dl.processing', '处理中');
    const parts: string[] = [];
    parts.push(pct == null ? formatBytes(rec.bytes) : `${pct}%`);
    if (rec.speed) parts.push(formatSpeed(rec.speed));
    const eta = formatEta(rec);
    if (eta) parts.push(eta);
    return parts.join(' · ');
}

/** GB's default avatar is an ugly X placeholder — show a letter chip instead;
 * also falls back on image load failure. */
function GbAvatar({ url, name, size = 32 }: { url?: string; name?: string; size?: number }) {
    const [failed, setFailed] = useState(false);
    const isDefault = !url || url.includes('/defaults/avatar');
    const letter = (name || '?').trim().charAt(0).toUpperCase() || '?';
    if (isDefault || failed) {
        return (
            <span
                style={{
                    width: size,
                    height: size,
                    borderRadius: '50%',
                    flexShrink: 0,
                    display: 'inline-flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    backgroundColor: 'var(--studio-accent-soft)',
                    color: 'var(--studio-text)',
                    fontSize: size * 0.44,
                    fontWeight: 700,
                }}
            >
                {letter}
            </span>
        );
    }
    return (
        <img
            src={url}
            alt=""
            referrerPolicy="no-referrer"
            loading="lazy"
            onError={() => setFailed(true)}
            style={{ width: size, height: size, borderRadius: '50%', objectFit: 'cover', flexShrink: 0, backgroundColor: 'var(--studio-card-subtle)' }}
        />
    );
}

/** One comment row with lazily-loaded, nestable replies (/Post/{id}/Posts). */
function PostCard({ post, depth = 0 }: { post: GbPost; depth?: number }) {
    const styles = useStyles();
    const { t } = useTranslation();
    const [expanded, setExpanded] = useState(post.replyCount > 0);
    const [replies, setReplies] = useState<GbPost[] | null>(null);
    const [replyTotal, setReplyTotal] = useState(0);
    const [loading, setLoading] = useState(false);

    const [replyError, setReplyError] = useState(false);

    const loadReplies = () => {
        if (loading) return;
        setLoading(true);
        setReplyError(false);
        call<{ posts: GbPost[]; totalRecords: number }>('gb.postReplies', { postId: post.id, page: 1 })
            .then((res) => {
                setReplies(res.posts);
                setReplyTotal(res.totalRecords);
            })
            .catch(() => setReplyError(true))
            .finally(() => setLoading(false));
    };

    // Auto-load replies on mount — GB threads are rarely deep, and the
    // backend rate-limits requests anyway.
    useEffect(() => {
        if (post.replyCount > 0) loadReplies();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    const toggleReplies = () => {
        const next = !expanded;
        setExpanded(next);
        if (next && replies === null && !loading) loadReplies();
    };

    if (post.trashed) {
        return (
            <Text size={100} style={{ color: 'var(--studio-text-muted)', fontStyle: 'italic', padding: '4px 0' }}>
                {t('gb.detail.deletedPost', '[已删除]')}
            </Text>
        );
    }
    const isAuthor = (post.labels ?? []).some((l) => l.toLowerCase() === 'submitter');
    return (
        <div className={styles.postCard} style={depth > 0 ? { marginLeft: 0 } : undefined}>
            <GbAvatar url={post.posterAvatar} name={post.posterName} size={32} />
            <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                    <Text size={200} weight="semibold">
                        {post.posterName || '—'}
                    </Text>
                    {isAuthor ? <StatusPill tone="accent">{t('gb.detail.authorBadge', '作者')}</StatusPill> : null}
                    {post.pinned ? <StatusPill tone="accent">{t('gb.detail.pinned', '置顶')}</StatusPill> : null}
                    <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
                        {fmtDate(post.dateAdded)}
                    </Text>
                </div>
                <div className="gb-rich-text gb-rich-comment" dangerouslySetInnerHTML={{ __html: sanitizeGbHtml(post.textHtml) }} />
                {post.replyCount > 0 ? (
                    <button
                        type="button"
                        onClick={toggleReplies}
                        style={{
                            background: 'none',
                            border: 'none',
                            padding: '3px 0 0',
                            fontSize: 11.5,
                            fontWeight: 600,
                            color: 'var(--studio-gold)',
                            cursor: 'pointer',
                        }}
                    >
                        {expanded
                            ? t('gb.detail.hideReplies', '收起回复')
                            : t('gb.detail.viewReplies', '查看 {{count}} 条回复', { count: post.replyCount })}
                    </button>
                ) : null}
                {expanded ? (
                    <div
                        style={{
                            marginTop: 8,
                            paddingLeft: 12,
                            borderLeft: '2px solid var(--studio-border)',
                            display: 'flex',
                            flexDirection: 'column',
                            gap: 8,
                        }}
                    >
                        {loading ? (
                            <Spinner size="extra-small" />
                        ) : replyError ? (
                            <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
                                {t('gb.detail.repliesFailed', '回复加载失败')}
                                <button
                                    type="button"
                                    onClick={loadReplies}
                                    style={{
                                        background: 'none',
                                        border: 'none',
                                        padding: 0,
                                        marginLeft: 8,
                                        fontSize: 11.5,
                                        fontWeight: 600,
                                        color: 'var(--studio-gold)',
                                        cursor: 'pointer',
                                    }}
                                >
                                    {t('gb.detail.retry', '重试')}
                                </button>
                            </Text>
                        ) : replies !== null && replies.length === 0 ? (
                            <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
                                {t('gb.detail.noVisibleReplies', '没有可见回复')}
                            </Text>
                        ) : (
                            (replies ?? []).map((r) => <PostCard key={r.id} post={r} depth={depth + 1} />)
                        )}
                        {replies !== null && replyTotal > replies.length ? (
                            <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
                                {t('gb.detail.moreRepliesHidden', '其余 {{count}} 条回复请在网页查看', {
                                    count: replyTotal - replies.length,
                                })}
                            </Text>
                        ) : null}
                    </div>
                ) : null}
            </div>
        </div>
    );
}

function FileCard({ modId, modName, file }: { modId: number; modName: string; file: GbFile }) {
    const styles = useStyles();
    const { t } = useTranslation();
    const activeEcosystem = useAppStore((s) => s.activeEcosystem);
    const records = useDownloadStore((s) => s.records);
    const rec = recordForFile(records, modId, file.id, file.file);
    const active = rec && isActiveStatus(rec.status);
    const pct = rec && rec.total ? Math.min(100, Math.round((rec.bytes / rec.total) * 100)) : rec?.bytes ? null : 0;

    const isBemFile = file.file.toLowerCase().endsWith('.bem');
    const defaultTarget: DeployTarget = isBemFile ? 'bem' : activeEcosystem;
    const triggerDeploy = (target: DeployTarget) =>
        void startDownload({
            downloadUrl: file.downloadUrl,
            file: file.file,
            md5: file.md5,
            modId,
            modName,
            fileId: file.id,
            targetEcosystem: target,
        });

    const targetLabel = (target: DeployTarget) => {
        if (target === 'efmi') return t('gb.deployToEfmi', '部署到 EFMI');
        if (target === 'eff') return t('gb.deployToEff', '部署到 EFF');
        if (target === 'bem') return t('gb.deployToBem', '部署到 BEM');
        return t('gb.downloadOnly', '仅下载保存');
    };

    const doneNotice = rec?.status === 'done' ? completionMessage(rec) : null;

    return (
        <div className={styles.fileCard}>
            <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
                <span className={styles.fileName} style={{ flex: 1 }}>
                    {file.file}
                </span>
                {isBemFile ? <StatusPill tone="accent">BEM</StatusPill> : null}
                {file.version ? <StatusPill tone="accent">v{file.version}</StatusPill> : null}
            </div>
            <div className={styles.fileMeta}>
                <span>{formatBytes(file.size)}</span>
                {file.dateAdded ? <span>{fmtDate(file.dateAdded)}</span> : null}
                {file.downloads != null ? <span>↓ {file.downloads}</span> : null}
                {file.avResult === 'clean' ? (
                    <StatusPill tone="success" title={t('gb.detail.avClean', '已通过 GameBanana 病毒扫描')}>
                        {t('gb.detail.scanClean', '扫描通过')}
                    </StatusPill>
                ) : null}
                {file.archived ? <StatusPill tone="neutral">{t('gb.detail.archived', '已归档')}</StatusPill> : null}
            </div>
            {active && rec ? (
                <>
                    <div className={styles.progressOuter}>
                        <div
                            className={styles.progressInner}
                            style={{ width: pct == null ? '100%' : `${pct}%`, opacity: pct == null ? 0.35 : 1 }}
                        />
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <Text size={100} style={{ flex: 1, color: 'var(--studio-text-muted)' }}>
                            {dlStateText(rec, pct, t)}
                        </Text>
                        <Button size="small" appearance="subtle" icon={<CloseIcon size={11} />} onClick={() => void cancelDownload(rec.id)}>
                            {t('gb.dl.cancel', '取消')}
                        </Button>
                    </div>
                </>
            ) : (
                <Menu positioning="below-end">
                    <MenuTrigger disableButtonEnhancement>
                        {(triggerProps: MenuButtonProps) => (
                            <SplitButton
                                size="small"
                                appearance="primary"
                                icon={<DownloadIcon size={13} />}
                                menuButton={triggerProps}
                                primaryActionButton={{ onClick: () => triggerDeploy(defaultTarget) }}
                                style={{ width: '100%' }}
                            >
                                {targetLabel(defaultTarget)}
                            </SplitButton>
                        )}
                    </MenuTrigger>
                    <MenuPopover>
                        <MenuList>
                            <MenuItem onClick={() => triggerDeploy('efmi')}>
                                {t('gb.deployToEfmi', '部署到 EFMI')}
                            </MenuItem>
                            <MenuItem onClick={() => triggerDeploy('eff')}>
                                {t('gb.deployToEff', '部署到 EFF')}
                            </MenuItem>
                            <MenuItem onClick={() => triggerDeploy('bem')}>
                                {t('gb.deployToBem', '部署到 BEM')}
                            </MenuItem>
                            <MenuItem onClick={() => triggerDeploy('none')}>
                                {t('gb.downloadOnly', '仅下载保存')}
                            </MenuItem>
                        </MenuList>
                    </MenuPopover>
                </Menu>
            )}
            {doneNotice ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                    <Text size={100} style={{ color: doneNotice.tone === 'warning' ? 'var(--pill-warn-fg, #F59E0B)' : 'var(--studio-text-muted)' }}>
                        {doneNotice.message}
                    </Text>
                    {rec?.deployState === 'failed_fallback_ready' && rec.id ? (
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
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
            ) : null}
            {rec?.status === 'error' ? (
                <Text size={100} style={{ color: 'var(--pill-err-fg)' }}>
                    {rec.error}
                </Text>
            ) : null}
            {file.description ? <div className={styles.fileCaption}>{file.description}</div> : null}
        </div>
    );
}

export function GbDetailPage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const navigate = useNavigate();
    const { modId } = useParams({ from: '/gamebanana/$modId' });
    const search = useSearch({ strict: false }) as { model?: string };
    const model = search.model || 'Mod';

    const [detail, setDetail] = useState<GbDetailFull | null>(null);
    const [error, setError] = useState('');
    const [tab, setTab] = useState<TabKey>('overview');
    const [shotIndex, setShotIndex] = useState(0);
    const [lightbox, setLightbox] = useState(false);
    const [revealed, setRevealed] = useState(false);

    const [posts, setPosts] = useState<GbPost[] | null>(null);
    const [postsTotal, setPostsTotal] = useState(0);
    const [postsPage, setPostsPage] = useState(1);
    const [postsLoading, setPostsLoading] = useState(false);
    const [updates, setUpdates] = useState<GbUpdate[] | null>(null);

    const nsfwMode = useMemo(() => {
        try {
            const saved = window.localStorage.getItem('gb.nsfwMode');
            if (saved === 'blur' || saved === 'show') return saved;
        } catch {
            // ignore
        }
        return 'hide';
    }, []);
    const gated = Boolean(detail?.nsfw) && nsfwMode !== 'show' && !revealed;

    useEffect(() => {
        let cancelled = false;
        setDetail(null);
        setError('');
        setPosts(null);
        setUpdates(null);
        setShotIndex(0);
        setRevealed(false);
        call<GbDetailFull>('gb.detail', { id: Number(modId), model })
            .then((res) => {
                if (cancelled) return;
                setDetail(res);
                setTab('overview');
            })
            .catch((err) => {
                if (!cancelled) setError(String(err).slice(0, 200));
            });
        return () => {
            cancelled = true;
        };
    }, [modId, model]);

    const loadPosts = useCallback(
        (page: number, append: boolean) => {
            if (!detail) return;
            setPostsLoading(true);
            call<{ posts: GbPost[]; totalRecords: number; isComplete: boolean }>('gb.posts', {
                id: detail.id,
                model: detail.model || 'Mod',
                page,
            })
                .then((res) => {
                    setPosts((prev) => (append && prev ? [...prev, ...res.posts] : res.posts));
                    setPostsTotal(res.totalRecords);
                    setPostsPage(page);
                })
                .catch(() => setPosts((prev) => prev ?? []))
                .finally(() => setPostsLoading(false));
        },
        [detail],
    );

    useEffect(() => {
        if (tab === 'posts' && posts === null && detail) loadPosts(1, false);
        if (tab === 'updates' && updates === null && detail) {
            call<{ updates: GbUpdate[] }>('gb.updates', { id: detail.id, model: detail.model || 'Mod', page: 1 })
                .then((res) => setUpdates(res.updates))
                .catch(() => setUpdates([]));
        }
    }, [tab, posts, updates, detail, loadPosts]);

    if (error) {
        return (
            <PageContainer>
                <div className={styles.header}>
                    <Button appearance="subtle" onClick={() => void navigate({ to: '/gamebanana' })}>
                        ← {t('gb.detail.back', '返回模组站')}
                    </Button>
                </div>
                <Text style={{ color: 'var(--pill-err-fg)' }}>{error}</Text>
            </PageContainer>
        );
    }

    if (!detail) {
        return (
            <PageContainer>
                <div style={{ padding: 80, textAlign: 'center' }}>
                    <Spinner />
                </div>
            </PageContainer>
        );
    }

    const shots = detail.screenshots ?? [];
    const hero = shots[Math.min(shotIndex, Math.max(0, shots.length - 1))];
    const heroSrc = gated && hero?.nsfwThumb ? hero.nsfwThumb : hero?.url;

    const tabs: Array<{ key: TabKey; label: string; count?: number }> = [
        { key: 'overview', label: t('gb.detail.tabOverview', '介绍') },
        { key: 'updates', label: t('gb.detail.tabUpdates', '更新日志'), count: detail.updatesCount ?? 0 },
        { key: 'posts', label: t('gb.detail.tabPosts', '评论'), count: detail.postCount ?? 0 },
    ];

    return (
        <PageContainer fullHeight>
            {/* Compact desktop header bar — identity + classification + actions in one row */}
            <div className={styles.header}>
                <Button appearance="subtle" size="small" onClick={() => void navigate({ to: '/gamebanana' })}>
                    ← {t('gb.detail.back', '返回模组站')}
                </Button>
                <span className={styles.title} title={detail.name}>
                    {detail.name}
                </span>
                {detail.subCategory ? <StatusPill tone="info">{detail.subCategory}</StatusPill> : null}
                {detail.version ? <StatusPill tone="accent">v{detail.version}</StatusPill> : null}
                {detail.nsfw ? <StatusPill tone="error">18+</StatusPill> : null}
                {detail.obsolete ? <StatusPill tone="warning">{t('gb.detail.obsolete', '已过时')}</StatusPill> : null}
                <div style={{ flex: 1 }} />
                <Text size={200} style={{ color: 'var(--studio-text-muted)', whiteSpace: 'nowrap' }}>
                    ♥ {detail.likes ?? 0} · ↓ {detail.downloads ?? 0} · 👁 {detail.views ?? 0}
                </Text>
                {detail.profileUrl ? (
                    <Button
                        size="small"
                        icon={<ExternalLinkIcon size={13} />}
                        onClick={() => window.open(detail.profileUrl, '_blank', 'noopener,noreferrer')}
                    >
                        GameBanana
                    </Button>
                ) : null}
            </div>

            <div className={styles.split}>
                {/* Left: media + tabbed content, each scrolling independently */}
                <div className={styles.mainCol}>
                    {shots.length > 0 ? (
                        <div className={styles.galleryZone}>
                            <div
                                className={styles.hero}
                                onClick={() => {
                                    if (gated) setRevealed(true);
                                    else setLightbox(true);
                                }}
                            >
                                {heroSrc ? (
                                    <>
                                        <img src={heroSrc} alt="" aria-hidden className={styles.heroBackdrop} referrerPolicy="no-referrer" />
                                        <img
                                            src={heroSrc}
                                            alt=""
                                            className={styles.heroImg}
                                            referrerPolicy="no-referrer"
                                            style={gated && !hero.nsfwThumb ? { filter: 'blur(22px) brightness(0.7)' } : undefined}
                                        />
                                    </>
                                ) : null}
                                {gated ? (
                                    <div className={styles.blurVeil}>
                                        <ShieldIcon size={22} />
                                        <span style={{ fontSize: 12, fontWeight: 600 }}>{t('gb.clickToReveal', '成人内容 · 点击查看')}</span>
                                    </div>
                                ) : null}
                            </div>
                            {shots.length > 1 ? (
                                <div className={styles.thumbStrip}>
                                    {shots.map((shot, i) => (
                                        <img
                                            key={shot.url}
                                            src={gated && shot.nsfwThumb ? shot.nsfwThumb : shot.thumb}
                                            alt=""
                                            className={`${styles.stripThumb} ${i === shotIndex ? styles.stripThumbActive : ''}`}
                                            referrerPolicy="no-referrer"
                                            loading="lazy"
                                            onClick={() => {
                                                setShotIndex(i);
                                                if (gated) setRevealed(true);
                                            }}
                                            style={gated && !shot.nsfwThumb ? { filter: 'blur(8px) brightness(0.7)' } : undefined}
                                        />
                                    ))}
                                </div>
                            ) : null}
                        </div>
                    ) : null}

                    <div className={styles.tabBar}>
                        {tabs.map(({ key, label, count }) => (
                            <button
                                key={key}
                                type="button"
                                className={`${styles.tabBtn} ${tab === key ? styles.tabBtnActive : ''}`}
                                onClick={() => setTab(key)}
                            >
                                {label}
                                {count != null && count > 0 ? <span className={styles.tabCount}>{count}</span> : null}
                            </button>
                        ))}
                    </div>

                    <div className={styles.tabViewport}>
                        {tab === 'overview' ? (
                            <div className={styles.contentCard}>
                                {detail.description ? (
                                    <Text size={200} style={{ display: 'block', marginBottom: 8, fontWeight: 600 }}>
                                        {detail.description}
                                    </Text>
                                ) : null}
                                {detail.textHtml ? (
                                    <div className="gb-rich-text" dangerouslySetInnerHTML={{ __html: sanitizeGbHtml(detail.textHtml) }} />
                                ) : (
                                    <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                                        {t('gb.detail.noOverview', '作者没有填写介绍。')}
                                    </Text>
                                )}
                                {detail.credits.length > 0 ? (
                                    <div style={{ marginTop: 12 }}>
                                        <Text size={200} weight="semibold" style={{ display: 'block', marginBottom: 6 }}>
                                            {t('gb.detail.credits', '贡献者')}
                                        </Text>
                                        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                                            {detail.credits.map((c) => (
                                                <span
                                                    key={`${c.group}-${c.name}`}
                                                    title={c.group}
                                                    style={{
                                                        display: 'inline-flex',
                                                        alignItems: 'center',
                                                        gap: 6,
                                                        padding: '2px 9px 2px 2px',
                                                        borderRadius: 999,
                                                        border: '1px solid var(--studio-border)',
                                                        backgroundColor: 'var(--studio-card-bg)',
                                                        fontSize: 12,
                                                        fontWeight: 600,
                                                    }}
                                                >
                                                    <GbAvatar url={c.avatarUrl} name={c.name} size={18} />
                                                    {c.name}
                                                </span>
                                            ))}
                                        </div>
                                    </div>
                                ) : null}
                            </div>
                        ) : null}

                        {tab === 'updates' ? (
                            <div style={{ maxWidth: 880, margin: '0 auto' }}>
                                {updates === null ? (
                                    <div style={{ textAlign: 'center', padding: 30 }}>
                                        <Spinner size="small" />
                                    </div>
                                ) : updates.length === 0 ? (
                                    <Text style={{ color: 'var(--studio-text-muted)' }}>{t('gb.detail.noUpdates', '暂无更新日志。')}</Text>
                                ) : (
                                    updates.map((u) => (
                                        <div key={u.id} className={styles.updateCard}>
                                            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                                <Text weight="semibold" size={300}>
                                                    {u.name || t('gb.detail.updateUntitled', '更新')}
                                                </Text>
                                                {u.significant ? <StatusPill tone="accent">{t('gb.detail.majorUpdate', '重要')}</StatusPill> : null}
                                                <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                                                    {fmtDate(u.dateAdded)}
                                                </Text>
                                            </div>
                                            {u.changelog.length > 0 ? (
                                                <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                                                    {u.changelog.map((entry, i) => (
                                                        <div key={i} style={{ display: 'flex', gap: 8, alignItems: 'baseline' }}>
                                                            {entry.cat ? (
                                                                <StatusPill tone="info" style={{ flexShrink: 0 }}>
                                                                    {entry.cat}
                                                                </StatusPill>
                                                            ) : null}
                                                            <Text size={200}>{entry.text}</Text>
                                                        </div>
                                                    ))}
                                                </div>
                                            ) : null}
                                            {u.textHtml ? (
                                                <div className="gb-rich-text" dangerouslySetInnerHTML={{ __html: sanitizeGbHtml(u.textHtml) }} />
                                            ) : null}
                                        </div>
                                    ))
                                )}
                            </div>
                        ) : null}

                        {tab === 'posts' ? (
                            <div style={{ maxWidth: 880, margin: '0 auto' }}>
                                {posts === null ? (
                                    <div style={{ textAlign: 'center', padding: 30 }}>
                                        <Spinner size="small" />
                                    </div>
                                ) : posts.length === 0 ? (
                                    <Text style={{ color: 'var(--studio-text-muted)' }}>{t('gb.detail.noPosts', '暂无评论。')}</Text>
                                ) : (
                                    <>
                                        {posts.map((p) => (
                                            <PostCard key={p.id} post={p} />
                                        ))}
                                        {posts.length < postsTotal ? (
                                            <div style={{ textAlign: 'center', padding: '4px 0 10px' }}>
                                                <Button size="small" disabled={postsLoading} onClick={() => loadPosts(postsPage + 1, true)}>
                                                    {postsLoading ? t('common.loading', '加载中…') : t('gb.loadMore', '追加下一页')}
                                                </Button>
                                            </div>
                                        ) : null}
                                    </>
                                )}
                            </div>
                        ) : null}
                    </div>
                </div>

                {/* Right rail: author/metadata card + always-visible files action panel */}
                <aside className={styles.rail}>
                    <div className={styles.railCard}>
                        <div className={styles.authorRow}>
                            <GbAvatar url={detail.submitterAvatar} name={detail.submitter} size={32} />
                            <div style={{ flex: 1, minWidth: 0 }}>
                                <Text size={200} weight="semibold" style={{ display: 'block', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                                    {detail.submitter || '—'}
                                </Text>
                                <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
                                    {detail.category}
                                </Text>
                            </div>
                        </div>
                        <div className={styles.metaGrid}>
                            <span className={styles.metaKey}>{t('gb.detail.metaPublished', '发布')}</span>
                            <span>{fmtDate(detail.dateAdded) || '—'}</span>
                            <span className={styles.metaKey}>{t('gb.detail.metaUpdated', '更新')}</span>
                            <span>{fmtDate(detail.dateModified) || '—'}</span>
                            <span className={styles.metaKey}>{t('gb.detail.metaVersion', '版本')}</span>
                            <span>{detail.version || '—'}</span>
                            <span className={styles.metaKey}>{t('gb.detail.metaLikes', '点赞')}</span>
                            <span>{detail.likes ?? 0}</span>
                            <span className={styles.metaKey}>{t('gb.detail.metaDownloads', '下载')}</span>
                            <span>{detail.downloads ?? 0}</span>
                            <span className={styles.metaKey}>{t('gb.detail.metaViews', '浏览')}</span>
                            <span>{detail.views ?? 0}</span>
                        </div>
                    </div>

                    <div className={styles.railCard}>
                        <span className={styles.railLabel}>
                            {t('gb.detail.tabFiles', '文件')} ({detail.files.length})
                        </span>
                        {detail.files.length === 0 ? (
                            <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                                {t('gb.noFiles')}
                            </Text>
                        ) : (
                            detail.files.map((f) => <FileCard key={f.id} modId={detail.id} modName={detail.name} file={f} />)
                        )}
                    </div>
                </aside>
            </div>

            <Dialog open={lightbox} onOpenChange={() => setLightbox(false)}>
                <DialogSurface style={{ maxWidth: '92vw', maxHeight: '92vh', width: 'auto', height: 'auto', background: 'transparent', boxShadow: 'none' }}>
                    <div style={{ position: 'relative' }}>
                        {hero ? (
                            <img
                                src={hero.url}
                                alt=""
                                referrerPolicy="no-referrer"
                                style={{ maxWidth: '88vw', maxHeight: '88vh', objectFit: 'contain', borderRadius: 8, display: 'block' }}
                            />
                        ) : null}
                        <Button
                            appearance="subtle"
                            icon={<CloseIcon size={14} />}
                            onClick={() => setLightbox(false)}
                            style={{ position: 'absolute', top: 8, right: 8, background: 'rgba(15,23,42,0.6)', color: '#fff' }}
                        />
                        {shots.length > 1 ? (
                            <>
                                <Button
                                    appearance="subtle"
                                    icon={<ChevronRightIcon size={14} style={{ transform: 'rotate(180deg)' }} />}
                                    onClick={() => setShotIndex((i) => (i - 1 + shots.length) % shots.length)}
                                    style={{ position: 'absolute', top: '50%', left: 8, background: 'rgba(15,23,42,0.6)', color: '#fff' }}
                                />
                                <Button
                                    appearance="subtle"
                                    icon={<ChevronRightIcon size={14} />}
                                    onClick={() => setShotIndex((i) => (i + 1) % shots.length)}
                                    style={{ position: 'absolute', top: '50%', right: 8, background: 'rgba(15,23,42,0.6)', color: '#fff' }}
                                />
                            </>
                        ) : null}
                    </div>
                </DialogSurface>
            </Dialog>
        </PageContainer>
    );
}
