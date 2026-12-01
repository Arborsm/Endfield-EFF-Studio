/** Application shell: Frameless custom TitleBar, collapsible sidebar rail, global drag-drop, routed outlet. */
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate, useRouterState } from '@tanstack/react-router';
import { getCurrentWebviewWindow } from '@tauri-apps/api/webviewWindow';
import {
    makeStyles,
    TabList,
    Tab,
    Badge,
    Text,
    Button,
    tokens,
    Spinner,
} from '@fluentui/react-components';
import { useAppStore } from '../stores/appStore';
import { useJobStore } from '../stores/jobStore';
import { call, onNotification } from '../rpc/client';
import { formatBytes } from '../stores/downloadStore';
import { dropUnknownSummary, type DropUnknownEntry } from '../files/dropFeedback';
import {
    HomeIcon,
    ConvertIcon,
    QueueIcon,
    LibraryIcon,
    ViewerIcon,
    GlobeIcon,
    DepsIcon,
    LogsIcon,
    CloseIcon,
} from './Icons';
import { StudioCard } from './StudioPrimitives';
import { TitleBar } from './TitleBar';
import { DownloadCenter } from './DownloadCenter';

const useStyles = makeStyles({
    frame: {
        display: 'flex',
        flexDirection: 'column',
        height: '100vh',
        overflow: 'hidden',
        backgroundColor: 'var(--studio-bg)',
        color: 'var(--studio-text)',
    },
    body: {
        display: 'flex',
        flex: 1,
        minHeight: 0,
        overflow: 'hidden',
    },
    nav: {
        display: 'flex',
        flexDirection: 'column',
        backgroundColor: 'var(--studio-nav-bg)',
        borderRight: '1px solid var(--studio-border)',
        padding: '10px 8px',
        gap: '6px',
        flexShrink: 0,
        transition: 'width 0.16s ease',
    },
    tabList: {
        gap: '2px',
    },
    tab: {
        borderRadius: '8px',
        padding: '8px 10px',
        justifyContent: 'flex-start',
    },
    tabInner: {
        display: 'flex',
        alignItems: 'center',
        gap: '9px',
        width: '100%',
        fontSize: '13px',
    },
    content: {
        display: 'flex',
        flexDirection: 'column',
        flex: 1,
        minHeight: 0,
        overflow: 'auto',
        padding: '16px 22px',
        backgroundColor: 'var(--studio-bg)',
        minWidth: 0,
    },
    dropOverlay: {
        position: 'fixed',
        inset: '38px 0 0 0',
        zIndex: 90,
        backgroundColor: 'rgba(15, 23, 42, 0.52)',
        backdropFilter: 'blur(6px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        pointerEvents: 'none',
    },
    dropBox: {
        padding: '28px 40px',
        borderRadius: '14px',
        border: '2px dashed var(--studio-gold)',
        backgroundColor: 'var(--studio-card-bg)',
        boxShadow: '0 16px 48px rgba(0,0,0,0.35)',
        textAlign: 'center',
        maxWidth: '460px',
    },
    toastWrap: {
        position: 'fixed',
        top: '48px',
        right: '18px',
        zIndex: 95,
        maxWidth: '420px',
    },
    progressWrap: {
        position: 'fixed',
        top: '48px',
        right: '18px',
        zIndex: 96,
        width: '340px',
    },
    progressBar: {
        height: '4px',
        borderRadius: '2px',
        backgroundColor: 'var(--studio-border)',
        overflow: 'hidden',
        position: 'relative',
    },
    progressFill: {
        height: '100%',
        borderRadius: '2px',
        backgroundColor: tokens.colorBrandBackground,
        transitionProperty: 'width',
        transitionDuration: '0.2s',
    },
    progressSlide: {
        position: 'absolute',
        top: 0,
        bottom: 0,
        width: '40%',
        borderRadius: '2px',
        backgroundColor: tokens.colorBrandBackground,
        animationName: {
            from: { left: '-40%' },
            to: { left: '100%' },
        },
        animationDuration: '1.1s',
        animationIterationCount: 'infinite',
        animationTimingFunction: 'ease-in-out',
    },
    viewerContent: {
        flex: 1,
        overflow: 'hidden',
        padding: 0,
        position: 'relative',
        minWidth: 0,
    },
});

const NAV_ITEMS = [
    { path: '/', key: 'nav.home', Icon: HomeIcon },
    { path: '/workspace', key: 'nav.workspace', Icon: ConvertIcon },
    { path: '/queue', key: 'nav.queue', Icon: QueueIcon },
    { path: '/library', key: 'nav.library', Icon: LibraryIcon },
    { path: '/viewer', key: 'nav.viewer', Icon: ViewerIcon },
    { path: '/gamebanana', key: 'nav.gamebanana', Icon: GlobeIcon },
    { path: '/deps', key: 'nav.deps', Icon: DepsIcon },
    { path: '/logs', key: 'nav.logs', Icon: LogsIcon },
] as const;

export function Shell({ children }: { children: ReactNode }) {
    const styles = useStyles();
    const { t } = useTranslation();
    const navigate = useNavigate();
    const pathname = useRouterState({ select: (s) => s.location.pathname });
    const settings = useAppStore((s) => s.settings);
    const viewerFullscreen = useAppStore((s) => s.viewerFullscreen);
    const setViewerTarget = useAppStore((s) => s.setViewerTarget);
    const setPendingWorkspaceMod = useAppStore((s) => s.setPendingWorkspaceMod);
    const dropToast = useAppStore((s) => s.dropToast);
    const setDropToast = useAppStore((s) => s.setDropToast);
    const dropProgress = useAppStore((s) => s.dropProgress);
    const setDropProgress = useAppStore((s) => s.setDropProgress);
    const jobs = useJobStore((s) => s.jobs);
    const runningCount = Object.values(jobs).filter((j) => j.status === 'running').length;

    const [dragOver, setDragOver] = useState(false);
    const pathnameRef = useRef(pathname);
    pathnameRef.current = pathname;
    const settingsRef = useRef(settings);
    settingsRef.current = settings;
    const tRef = useRef(t);
    tRef.current = t;

    useEffect(() => {
        return onNotification('drop.progress', (params) => {
            const p = (params ?? {}) as { phase?: string; name?: string; index?: number; total?: number; bytesDone?: number; bytesTotal?: number };
            setDropProgress({
                phase: p.phase || 'scan',
                name: p.name || '',
                index: p.index ?? 0,
                total: p.total ?? 0,
                bytesDone: p.bytesDone ?? 0,
                bytesTotal: p.bytesTotal ?? 0,
            });
        });
    }, [setDropProgress]);

    useEffect(() => {
        if (!dropToast) return;
        const timer = window.setTimeout(() => setDropToast(null), 5000);
        return () => window.clearTimeout(timer);
    }, [dropToast, setDropToast]);

    useEffect(() => {
        if (typeof window === 'undefined' || !('__TAURI_INTERNALS__' in window)) return;
        let unlisten: (() => void) | undefined;
        try {
            getCurrentWebviewWindow()
                .onDragDropEvent((event) => {
                    const kind = event.payload.type;
                    if (kind === 'enter' || kind === 'over') {
                        setDragOver(true);
                    } else if (kind === 'leave') {
                        setDragOver(false);
                    } else if (kind === 'drop') {
                        setDragOver(false);
                        const paths = event.payload.paths ?? [];
                        if (!paths.length) return;
                        void (async () => {
                            const route = pathnameRef.current;
                            const tr = tRef.current;
                            const installDir = (settingsRef.current.install_dir as string) || undefined;
                            try {
                                if (route !== '/viewer') {
                                    setDropProgress({
                                        phase: 'start',
                                        name: paths.length === 1 ? paths[0].replace(/.*[\\/]/, '') : '',
                                        index: 0,
                                        total: paths.length,
                                        bytesDone: 0,
                                        bytesTotal: 0,
                                    });
                                }
                                if (route === '/viewer') {
                                    setViewerTarget({ path: paths[0] });
                                    setDropToast({
                                        tone: 'info',
                                        message: tr('shell.dropViewer', '已载入预览包：{{name}}', {
                                            name: paths[0].replace(/.*[\\/]/, ''),
                                        }),
                                        ts: Date.now(),
                                    });
                                    return;
                                }
                                if (route === '/queue') {
                                    const res = await call<{
                                        added: Array<{ name: string }>;
                                        effPaths: string[];
                                        unknown: DropUnknownEntry[];
                                    }>('queue.ingest', { paths, installDir });
                                    let importedEff = 0;
                                    if (res.effPaths?.length) {
                                        const dropRes = await call<{ outcomes: Array<{ kind: string; imported?: string[] }> }>(
                                            'library.drop',
                                            { paths: res.effPaths },
                                        );
                                        importedEff = dropRes.outcomes.reduce(
                                            (acc, o) => acc + (o.kind === 'eff' ? (o.imported?.length ?? 0) : 0),
                                            0,
                                        );
                                    }
                                    const parts: string[] = [];
                                    if (res.added?.length) {
                                        parts.push(
                                            tr('library.dropStaged', '已将 {{count}} 个 EFMI 模组加入转换队列', {
                                                count: res.added.length,
                                            }),
                                        );
                                    }
                                    if (importedEff) {
                                        parts.push(tr('library.dropImported', '已导入 {{count}} 个 EFF 包', { count: importedEff }));
                                    }
                                    if (res.unknown?.length) {
                                        parts.push(dropUnknownSummary(tr, res.unknown));
                                    }
                                    setDropToast({
                                        tone: parts.length && !res.unknown?.length ? 'success' : res.added?.length || importedEff ? 'info' : 'warning',
                                        message: parts.join(' · ') || tr('library.dropUnknown', '拖入的内容无法识别'),
                                        ts: Date.now(),
                                    });
                                    return;
                                }
                                if (route === '/workspace') {
                                    const res = await call<{
                                        items: Array<{ path: string; name: string; character: string; reason: string }>;
                                        effPaths: string[];
                                        unknown: DropUnknownEntry[];
                                    }>('efmi.preparePaths', { paths });
                                    if (res.effPaths?.length) {
                                        const dropRes = await call<{ outcomes: Array<{ kind: string; imported?: string[] }> }>(
                                            'library.drop',
                                            { paths: res.effPaths },
                                        );
                                        const imp = dropRes.outcomes.reduce(
                                            (acc, o) => acc + (o.kind === 'eff' ? (o.imported?.length ?? 0) : 0),
                                            0,
                                        );
                                        if (imp) {
                                            setDropToast({
                                                tone: 'success',
                                                message: tr('library.dropImported', '已导入 {{count}} 个 EFF 包', { count: imp }),
                                                ts: Date.now(),
                                            });
                                        }
                                    }
                                    if (res.items.length === 1) {
                                        setPendingWorkspaceMod(res.items[0].path);
                                        setDropToast({
                                            tone: 'success',
                                            message: tr('shell.dropWorkspaceOne', '已载入 EFMI 模组：{{name}}', {
                                                name: res.items[0].name,
                                            }),
                                            ts: Date.now(),
                                        });
                                    } else if (res.items.length > 1) {
                                        await call('queue.add', {
                                            items: res.items.map((it) => ({
                                                modDir: it.path,
                                                name: it.name,
                                                character: it.character || undefined,
                                                detectedCharacter: it.character || undefined,
                                                detectionReason: it.reason || undefined,
                                                installDir,
                                                enabled: true,
                                            })),
                                        });
                                        setDropToast({
                                            tone: 'info',
                                            message: tr('library.dropStaged', '已将 {{count}} 个 EFMI 模组加入转换队列', {
                                                count: res.items.length,
                                            }),
                                            ts: Date.now(),
                                        });
                                        void navigate({ to: '/queue' });
                                    } else if (!res.effPaths?.length) {
                                        setDropToast({
                                            tone: 'warning',
                                            message: res.unknown?.length
                                                ? dropUnknownSummary(tr, res.unknown)
                                                : tr('library.dropUnknown', '拖入的内容无法识别'),
                                            ts: Date.now(),
                                        });
                                    }
                                    return;
                                }

                                // Default: Home / Library / other routes
                                const dropRes = await call<{
                                    outcomes: Array<{ kind: string; path: string; staged?: string[]; imported?: string[]; reason?: string; error?: string }>;
                                }>('library.drop', { paths });
                                let imported = 0;
                                const stagedDirs: string[] = [];
                                const failures: DropUnknownEntry[] = [];
                                for (const o of dropRes.outcomes ?? []) {
                                    if (o.kind === 'eff') imported += o.imported?.length ?? 0;
                                    else if (o.kind === 'efmi') stagedDirs.push(...(o.staged ?? []));
                                    else if (o.kind === 'error' || o.kind === 'missing' || o.kind === 'unknown') {
                                        failures.push({
                                            path: o.path,
                                            name: o.path.replace(/.*[\/]/, ''),
                                            reason: o.error || o.reason || o.kind,
                                        });
                                    }
                                }
                                const parts: string[] = [];
                                if (imported) parts.push(tr('library.dropImported', '已导入 {{count}} 个 EFF 包', { count: imported }));
                                if (stagedDirs.length === 1) {
                                    setPendingWorkspaceMod(stagedDirs[0]);
                                    parts.push(
                                        tr('shell.dropWorkspaceOne', '已载入 EFMI 模组：{{name}}', {
                                            name: stagedDirs[0].replace(/.*[\\/]/, ''),
                                        }),
                                    );
                                    if (!imported) void navigate({ to: '/workspace' });
                                } else if (stagedDirs.length > 1) {
                                    await call('queue.ingest', { paths: stagedDirs, installDir });
                                    parts.push(
                                        tr('library.dropStaged', '已将 {{count}} 个 EFMI 模组加入转换队列', {
                                            count: stagedDirs.length,
                                        }),
                                    );
                                    if (!imported) void navigate({ to: '/queue' });
                                }
                                if (failures.length) {
                                    parts.push(dropUnknownSummary(tr, failures));
                                }
                                setDropToast({
                                    tone: imported || stagedDirs.length ? 'success' : 'warning',
                                    message: parts.join(' · ') || tr('library.dropUnknown', '拖入的内容无法识别'),
                                    ts: Date.now(),
                                });
                            } catch (err) {
                                setDropToast({
                                    tone: 'error',
                                    message: String(err),
                                    ts: Date.now(),
                                });
                            } finally {
                                setDropProgress(null);
                            }
                        })();
                    }
                })
                .then((fn) => {
                    unlisten = fn;
                })
                .catch(() => undefined);
        } catch {
            // Non-Tauri web preview
        }
        return () => {
            unlisten?.();
        };
    }, [navigate, setDropToast, setPendingWorkspaceMod, setViewerTarget]);

    const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
        try {
            return window.localStorage.getItem('studio.sidebarCollapsed') === '1';
        } catch {
            return false;
        }
    });

    const toggleSidebar = () => {
        setSidebarCollapsed((prev) => {
            const next = !prev;
            try {
                window.localStorage.setItem('studio.sidebarCollapsed', next ? '1' : '0');
            } catch {
                // ignore
            }
            return next;
        });
    };

    const currentItem =
        NAV_ITEMS.find((item) => item.path === pathname) ??
        NAV_ITEMS.find((item) => item.path !== '/' && pathname.startsWith(`${item.path}/`)) ??
        NAV_ITEMS[0];
    const selected = currentItem.path;
    const isViewer = pathname === '/viewer';
    const hideChrome = isViewer && viewerFullscreen;

    const dropPhaseLabel = (phase: string): string => {
        const key = `shell.dropPhase${phase.charAt(0).toUpperCase() + phase.slice(1)}`;
        return t(key, phase);
    };
    const dropBytesText = dropProgress
        ? dropProgress.bytesTotal > 0
            ? `${formatBytes(dropProgress.bytesDone)} / ${formatBytes(dropProgress.bytesTotal)}`
            : dropProgress.bytesDone > 0
              ? formatBytes(dropProgress.bytesDone)
              : ''
        : '';
    const dropPct = dropProgress && dropProgress.bytesTotal > 0
        ? Math.min(100, Math.round((dropProgress.bytesDone / dropProgress.bytesTotal) * 100))
        : 0;

    return (
        <div className={styles.frame}>
            {!hideChrome ? (
                <TitleBar
                    sidebarCollapsed={sidebarCollapsed}
                    onToggleSidebar={toggleSidebar}
                    routeLabel={t(currentItem.key)}
                />
            ) : null}

            <DownloadCenter />

            <div className={styles.body}>
                {!hideChrome ? (
                    <nav className={styles.nav} style={{ width: sidebarCollapsed ? 60 : 204 }}>
                        <TabList
                            vertical
                            className={styles.tabList}
                            selectedValue={selected}
                            onTabSelect={(_, data) => void navigate({ to: data.value as string })}
                        >
                            {NAV_ITEMS.map(({ path, key, Icon }) => {
                                const active = selected === path;
                                return (
                                    <Tab
                                        key={path}
                                        value={path}
                                        className={styles.tab}
                                        title={sidebarCollapsed ? t(key) : undefined}
                                        style={{
                                            backgroundColor: active ? 'var(--studio-accent-soft)' : undefined,
                                            color: active ? 'var(--studio-text)' : 'var(--studio-text-muted)',
                                            fontWeight: active ? 600 : 500,
                                            padding: sidebarCollapsed ? '9px 0' : '8px 10px',
                                            justifyContent: sidebarCollapsed ? 'center' : 'flex-start',
                                        }}
                                    >
                                        <span
                                            className={styles.tabInner}
                                            style={{ justifyContent: sidebarCollapsed ? 'center' : 'flex-start' }}
                                        >
                                            <Icon
                                                size={16}
                                                style={{
                                                    color: active ? tokens.colorBrandForeground1 : 'var(--studio-text-muted)',
                                                    flexShrink: 0,
                                                }}
                                            />
                                            {!sidebarCollapsed ? (
                                                <>
                                                    <span style={{ flex: 1 }}>{t(key)}</span>
                                                    {path === '/logs' && runningCount > 0 ? (
                                                        <Badge appearance="filled" color="important" size="small">
                                                            {runningCount}
                                                        </Badge>
                                                    ) : null}
                                                </>
                                            ) : null}
                                        </span>
                                    </Tab>
                                );
                            })}
                        </TabList>
                    </nav>
                ) : null}

                <main className={isViewer ? styles.viewerContent : styles.content}>{children}</main>
            </div>

            {dragOver ? (
                <div className={styles.dropOverlay}>
                    <div className={styles.dropBox}>
                        <Text size={500} weight="semibold" style={{ display: 'block', marginBottom: 6 }}>
                            {t('shell.dropOverlayTitle', '释放以载入模组')}
                        </Text>
                        <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                            {pathname === '/viewer'
                                ? t('shell.dropHintViewer', '支持 EFF 模组包目录')
                                : pathname === '/queue'
                                  ? t('shell.dropHintQueue', '支持 EFMI 模组目录或 .zip / .7z / .rar 压缩包，将自动识别角色并加入队列')
                                  : t('shell.dropHintDefault', '支持 EFMI 模组目录 / 压缩包（单个进入工作台，多个加入队列）及 EFF 安装包')}
                        </Text>
                    </div>
                </div>
            ) : null}

            {dropProgress ? (
                <div className={styles.progressWrap}>
                    <StudioCard tone="info" padding="10px 14px" style={{ boxShadow: '0 8px 24px rgba(0,0,0,0.25)' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 6 }}>
                            <Spinner size="tiny" />
                            <Text size={200} weight="semibold" style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                {dropPhaseLabel(dropProgress.phase)}
                                {dropProgress.total > 1 ? ` (${Math.min(dropProgress.index || 1, dropProgress.total)}/${dropProgress.total})` : ''}
                            </Text>
                        </div>
                        {dropProgress.name ? (
                            <Text size={100} style={{ display: 'block', color: 'var(--studio-text-muted)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', marginBottom: 7 }} title={dropProgress.name}>
                                {dropProgress.name}
                                {dropBytesText ? ` · ${dropBytesText}` : ''}
                            </Text>
                        ) : null}
                        <div className={styles.progressBar}>
                            {dropProgress.bytesTotal > 0 ? (
                                <div className={styles.progressFill} style={{ width: `${dropPct}%` }} />
                            ) : (
                                <div className={styles.progressSlide} />
                            )}
                        </div>
                    </StudioCard>
                </div>
            ) : null}

            {dropToast && !dropProgress ? (
                <div className={styles.toastWrap}>
                    <StudioCard
                        tone={dropToast.tone === 'error' || dropToast.tone === 'warning' ? 'warn' : dropToast.tone === 'success' ? 'ok' : 'info'}
                        padding="9px 12px"
                        style={{ display: 'flex', alignItems: 'center', gap: 10, boxShadow: '0 8px 24px rgba(0,0,0,0.25)' }}
                    >
                        <Text size={200} style={{ flex: 1 }}>
                            {dropToast.message}
                        </Text>
                        <Button size="small" appearance="subtle" icon={<CloseIcon size={12} />} onClick={() => setDropToast(null)} />
                    </StudioCard>
                </div>
            ) : null}
        </div>
    );
}
