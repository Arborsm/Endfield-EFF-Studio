/** Application shell: Frameless custom TitleBar, collapsible sidebar rail, global drag-drop, routed outlet. */
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate, useRouterState } from '@tanstack/react-router';
import { getCurrentWebviewWindow } from '@tauri-apps/api/webviewWindow';
import {
    makeStyles,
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
import { ECOSYSTEM_ORDER, ECOSYSTEM_SPECS, ecosystemFromPath, type SubViewKind } from '../ecosystems/registry';
import type { EcosystemId, EcosystemStatusSnapshot } from '../ecosystems/types';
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
        gap: '4px',
        flexShrink: 0,
        overflowY: 'auto',
        overflowX: 'hidden',
        transition: 'width 0.16s ease',
    },
    groupHeader: {
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: '6px',
        padding: '8px 10px 3px',
        fontSize: '10.5px',
        fontWeight: 700,
        letterSpacing: '0.06em',
        textTransform: 'uppercase',
        color: 'var(--studio-text-muted)',
        userSelect: 'none',
    },
    navBtn: {
        display: 'flex',
        alignItems: 'center',
        gap: '9px',
        width: '100%',
        border: 'none',
        borderRadius: '8px',
        background: 'transparent',
        fontSize: '13px',
        cursor: 'pointer',
        textAlign: 'left',
        transition: 'background-color 0.12s ease, color 0.12s ease',
        ':hover': {
            backgroundColor: 'var(--studio-card-subtle)',
        },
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

const SUBVIEW_ICONS: Record<SubViewKind, typeof HomeIcon> = {
    overview: HomeIcon,
    convert: ConvertIcon,
    queue: QueueIcon,
    library: LibraryIcon,
};

const GLOBAL_NAV_ITEMS = [
    { path: '/viewer', key: 'nav.viewer', fallback: '3D 查看器', Icon: ViewerIcon },
    { path: '/gamebanana', key: 'nav.gamebanana', fallback: 'GameBanana', Icon: GlobeIcon },
    { path: '/deps', key: 'nav.deps', fallback: '依赖与设置', Icon: DepsIcon },
    { path: '/logs', key: 'nav.logs', fallback: '任务与日志', Icon: LogsIcon },
] as const;

export function Shell({ children }: { children: ReactNode }) {
    const styles = useStyles();
    const { t } = useTranslation();
    const navigate = useNavigate();
    const pathname = useRouterState({ select: (s) => s.location.pathname });
    const settings = useAppStore((s) => s.settings);
    const backendState = useAppStore((s) => s.backendState);
    const activeEcosystem = useAppStore((s) => s.activeEcosystem);
    const setActiveEcosystem = useAppStore((s) => s.setActiveEcosystem);
    const ecosystemStatus = useAppStore((s) => s.ecosystemStatus);
    const setEcosystemStatus = useAppStore((s) => s.setEcosystemStatus);
    const viewerFullscreen = useAppStore((s) => s.viewerFullscreen);
    const setViewerTarget = useAppStore((s) => s.setViewerTarget);
    const setPendingWorkspaceMod = useAppStore((s) => s.setPendingWorkspaceMod);
    const setPendingBemMod = useAppStore((s) => s.setPendingBemMod);
    const dropToast = useAppStore((s) => s.dropToast);
    const setDropToast = useAppStore((s) => s.setDropToast);
    const dropProgress = useAppStore((s) => s.dropProgress);
    const setDropProgress = useAppStore((s) => s.setDropProgress);
    const jobs = useJobStore((s) => s.jobs);
    const runningCount = Object.values(jobs).filter((j) => j.status === 'running').length;

    const [dragOver, setDragOver] = useState(false);
    const pathnameRef = useRef(pathname);
    pathnameRef.current = pathname;
    const activeEcosystemRef = useRef(activeEcosystem);
    activeEcosystemRef.current = activeEcosystem;
    const settingsRef = useRef(settings);
    settingsRef.current = settings;
    const tRef = useRef(t);
    tRef.current = t;

    // Keep activeEcosystem synchronized when navigating directly to a loader-owned route.
    useEffect(() => {
        if (pathname === '/') return;
        const owner = ecosystemFromPath(pathname);
        if (owner && owner !== activeEcosystem) {
            setActiveEcosystem(owner);
        }
    }, [pathname, activeEcosystem, setActiveEcosystem]);

    // Probe 3-ecosystem status once backend is ready and listen for live updates.
    useEffect(() => {
        if (backendState !== 'ready') return;
        call<EcosystemStatusSnapshot>('ecosystem.status')
            .then((snap) => setEcosystemStatus(snap))
            .catch(() => undefined);
    }, [backendState, setEcosystemStatus]);

    useEffect(() => {
        return onNotification('ecosystem.status.changed', (params) => {
            if (params && typeof params === 'object' && 'ecosystems' in params) {
                setEcosystemStatus(params as EcosystemStatusSnapshot);
            }
        });
    }, [setEcosystemStatus]);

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

                                // Default: ecosystem-aware routing across EFMI / EFF / BEM
                                const eco = activeEcosystemRef.current;
                                const dropRes = await call<{
                                    outcomes: Array<{
                                        kind: string;
                                        path: string;
                                        staged?: string[];
                                        imported?: unknown[];
                                        reason?: string;
                                        error?: string;
                                    }>;
                                }>('ecosystem.drop', { paths, ecosystem: eco });
                                let importedEff = 0;
                                let importedBem = 0;
                                let importedEfmi = 0;
                                const stagedDirs: string[] = [];
                                const failures: DropUnknownEntry[] = [];
                                for (const o of dropRes.outcomes ?? []) {
                                    if (o.kind === 'eff') importedEff += o.imported?.length ?? 0;
                                    else if (o.kind === 'bem' || o.kind === 'bem_bundle') importedBem += o.imported?.length ?? 0;
                                    else if (o.kind === 'efmi_imported') importedEfmi += o.imported?.length ?? 0;
                                    else if (o.kind === 'efmi') stagedDirs.push(...(o.staged ?? []));
                                    else if (o.kind === 'error' || o.kind === 'missing' || o.kind === 'unknown') {
                                        failures.push({
                                            path: o.path,
                                            name: o.path.replace(/.*[\\/]/, ''),
                                            reason: o.error || o.reason || o.kind,
                                        });
                                    }
                                }
                                const parts: string[] = [];
                                if (importedEff) parts.push(tr('library.dropImported', '已导入 {{count}} 个 EFF 包', { count: importedEff }));
                                if (importedBem) parts.push(tr('library.dropImportedBem', '已导入 {{count}} 个 BEM 包', { count: importedBem }));
                                if (importedEfmi) parts.push(tr('library.dropImportedEfmi', '已部署 {{count}} 个 EFMI 模组', { count: importedEfmi }));
                                if (stagedDirs.length === 1) {
                                    if (eco === 'bem') {
                                        setPendingBemMod(stagedDirs[0]);
                                        parts.push(
                                            tr('shell.dropBemOne', '已载入 BEM 转换工作台：{{name}}', {
                                                name: stagedDirs[0].replace(/.*[\\/]/, ''),
                                            }),
                                        );
                                        if (!importedBem && !importedEff) void navigate({ to: '/eco/bem/convert' as '/' });
                                    } else {
                                        setPendingWorkspaceMod(stagedDirs[0]);
                                        parts.push(
                                            tr('shell.dropWorkspaceOne', '已载入 EFMI 模组：{{name}}', {
                                                name: stagedDirs[0].replace(/.*[\\/]/, ''),
                                            }),
                                        );
                                        if (!importedEff) void navigate({ to: '/workspace' });
                                    }
                                } else if (stagedDirs.length > 1) {
                                    await call('queue.ingest', {
                                        paths: stagedDirs,
                                        installDir,
                                        targetEcosystem: eco === 'bem' ? 'bem' : 'eff',
                                    });
                                    parts.push(
                                        tr('library.dropStaged', '已将 {{count}} 个 EFMI 模组加入转换队列', {
                                            count: stagedDirs.length,
                                        }),
                                    );
                                    if (!importedEff && !importedBem) {
                                        void navigate({ to: (eco === 'bem' ? '/eco/bem/queue' : '/queue') as '/' });
                                    }
                                }
                                if (failures.length) {
                                    parts.push(dropUnknownSummary(tr, failures));
                                }
                                setDropToast({
                                    tone: importedEff || importedBem || importedEfmi || stagedDirs.length ? 'success' : 'warning',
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

    const loaderGroups = ECOSYSTEM_ORDER.map((eco) => {
        const spec = ECOSYSTEM_SPECS[eco];
        return {
            eco,
            spec,
            items: spec.nav
                .filter((item) => item.kind !== 'overview')
                .map((item) => ({
                    path: item.path,
                    key: item.labelKey,
                    fallback: item.fallback,
                    Icon: SUBVIEW_ICONS[item.kind],
                    accent: spec.accentColor,
                    ecoLabel: spec.shortLabel,
                })),
        };
    });

    const homeNavItem = { path: '/', key: 'nav.home', fallback: '主页', Icon: HomeIcon, accent: tokens.colorBrandForeground1, ecoLabel: '' };
    const allNavItems = [
        homeNavItem,
        ...loaderGroups.flatMap((g) => g.items),
        ...GLOBAL_NAV_ITEMS.map((item) => ({ ...item, accent: tokens.colorBrandForeground1, ecoLabel: '' })),
    ];
    const currentItem =
        allNavItems.find((item) => item.path === pathname) ??
        allNavItems.find((item) => item.path !== '/' && pathname.startsWith(`${item.path}/`)) ??
        homeNavItem;
    const selected = currentItem.path;
    const isViewer = pathname === '/viewer';
    const hideChrome = isViewer && viewerFullscreen;

    const loaderStatusBadge = (eco: EcosystemId): { color: string; title: string } => {
        const rt = ecosystemStatus?.ecosystems?.[eco];
        if (!rt) return { color: 'var(--studio-text-muted)', title: '' };
        if (eco === 'efmi') {
            return rt.installed
                ? { color: '#38BDF8', title: t('loader.launchMode', '启动时注入') }
                : { color: '#64748B', title: t('loader.notInstalled', '未安装') };
        }
        if (!rt.installed) return { color: '#64748B', title: t('loader.notInstalled', '未安装') };
        if (rt.enabled) return { color: '#10B981', title: t('loader.enabled', '已启用') };
        return { color: '#F59E0B', title: t('loader.disabled', '已停用') };
    };

    const renderNavButton = (
        item: { path: string; key: string; fallback: string; Icon: typeof HomeIcon; accent: string; ecoLabel?: string },
        extraBadge?: number,
    ) => {
        const active = selected === item.path;
        const label = t(item.key, item.fallback);
        const tooltip = sidebarCollapsed
            ? item.ecoLabel
                ? `${item.ecoLabel} · ${label}`
                : label
            : undefined;
        const badgeTitle = extraBadge && extraBadge > 0
            ? t('shell.runningJobs', '{{count}} 个任务正在运行', { count: extraBadge })
            : undefined;
        return (
            <button
                key={item.path}
                type="button"
                aria-current={active ? 'page' : undefined}
                title={badgeTitle ? (tooltip ? `${tooltip} · ${badgeTitle}` : badgeTitle) : tooltip}
                className={styles.navBtn}
                onClick={() => void navigate({ to: item.path as '/' })}
                style={{
                    backgroundColor: active ? 'var(--studio-accent-soft)' : undefined,
                    color: active ? 'var(--studio-text)' : 'var(--studio-text-muted)',
                    fontWeight: active ? 600 : 500,
                    padding: sidebarCollapsed ? '8px 0' : '7px 10px',
                    justifyContent: sidebarCollapsed ? 'center' : 'flex-start',
                }}
            >
                <item.Icon
                    size={15}
                    style={{
                        color: active ? item.accent : 'var(--studio-text-muted)',
                        flexShrink: 0,
                    }}
                />
                {!sidebarCollapsed ? (
                    <>
                        <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            {label}
                        </span>
                        {extraBadge && extraBadge > 0 ? (
                            <Badge appearance="filled" color="informative" size="small">
                                {extraBadge}
                            </Badge>
                        ) : null}
                    </>
                ) : null}
            </button>
        );
    };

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
                    <nav className={styles.nav} aria-label={t('shell.primaryNav', '主导航')} style={{ width: sidebarCollapsed ? 58 : 210 }}>
                        {renderNavButton(homeNavItem)}

                        {loaderGroups.map(({ eco, spec, items }) => {
                            const st = loaderStatusBadge(eco);
                            return (
                                <div key={eco} style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                                    {sidebarCollapsed ? (
                                        <div style={{ height: 1, background: 'var(--studio-border)', margin: '5px 8px' }} />
                                    ) : (
                                        <div className={styles.groupHeader} title={st.title || spec.fallbackName}>
                                            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                                                <span
                                                    style={{
                                                        width: 6,
                                                        height: 6,
                                                        borderRadius: '50%',
                                                        background: spec.accentColor,
                                                        flexShrink: 0,
                                                    }}
                                                />
                                                <span>{spec.shortLabel}</span>
                                            </span>
                                            {st.title ? (
                                                <span
                                                    style={{
                                                        width: 6,
                                                        height: 6,
                                                        borderRadius: '50%',
                                                        background: st.color,
                                                        opacity: 0.9,
                                                    }}
                                                />
                                            ) : null}
                                        </div>
                                    )}
                                    {items.map((item) => renderNavButton(item))}
                                </div>
                            );
                        })}

                        <div style={{ height: 1, background: 'var(--studio-border)', margin: '6px 6px 2px' }} />

                        {!sidebarCollapsed ? (
                            <div className={styles.groupHeader} style={{ paddingTop: 4 }}>
                                <span>{t('shell.sharedSection', '共享工具')}</span>
                            </div>
                        ) : null}
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                            {GLOBAL_NAV_ITEMS.map((item) =>
                                renderNavButton(
                                    { ...item, accent: tokens.colorBrandForeground1 },
                                    item.path === '/logs' ? runningCount : undefined,
                                ),
                            )}
                        </div>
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
                                ? t('shell.dropHintViewer', '支持 EFF / BEM (.bem) / EFMI 模组预览')
                                : pathname === '/queue' || pathname === '/eco/bem/queue'
                                  ? t('shell.dropHintQueue', '支持 EFMI 模组目录或 .zip / .7z / .rar 压缩包，将自动识别角色并加入队列')
                                  : t('shell.dropHintDefault', '支持 EFMI 模组、EFF 安装包及 .bem / BEM-ZIP 包（按当前模式自动分流）')}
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
