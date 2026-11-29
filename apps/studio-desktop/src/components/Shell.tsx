/** Application shell: Frameless custom TitleBar, collapsible sidebar rail, routed outlet. */
import { useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate, useRouterState } from '@tanstack/react-router';
import {
    makeStyles,
    TabList,
    Tab,
    Badge,
    Text,
    Select,
    Button,
    tokens,
} from '@fluentui/react-components';
import { useAppStore } from '../stores/appStore';
import { useJobStore } from '../stores/jobStore';
import { call } from '../rpc/client';
import { applyLanguage } from '../i18n';
import { isDarkMode, type ThemeMode } from '../theme';
import {
    AppLogoMark,
    HomeIcon,
    ConvertIcon,
    QueueIcon,
    LibraryIcon,
    ViewerIcon,
    GlobeIcon,
    DepsIcon,
    LogsIcon,
    SunIcon,
    MoonIcon,
} from './Icons';
import { StatusPill } from './StudioPrimitives';
import { TitleBar } from './TitleBar';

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
    brand: {
        display: 'flex',
        alignItems: 'center',
        gap: '10px',
        padding: '2px 8px 10px',
        borderBottom: '1px solid var(--studio-border)',
        marginBottom: '2px',
    },
    brandText: {
        display: 'flex',
        flexDirection: 'column',
        minWidth: 0,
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
        flex: 1,
        overflow: 'auto',
        padding: '18px 24px',
        backgroundColor: 'var(--studio-bg)',
        minWidth: 0,
    },
    viewerContent: {
        flex: 1,
        overflow: 'hidden',
        padding: 0,
        position: 'relative',
        minWidth: 0,
    },
    footer: {
        marginTop: 'auto',
        paddingTop: '10px',
        borderTop: '1px solid var(--studio-border)',
        display: 'flex',
        flexDirection: 'column',
        gap: '8px',
    },
    footerRow: {
        display: 'flex',
        alignItems: 'center',
        gap: '6px',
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
    const backendState = useAppStore((s) => s.backendState);
    const settings = useAppStore((s) => s.settings);
    const info = useAppStore((s) => s.info);
    const updateSettings = useAppStore((s) => s.updateSettings);
    const viewerFullscreen = useAppStore((s) => s.viewerFullscreen);
    const jobs = useJobStore((s) => s.jobs);
    const runningCount = Object.values(jobs).filter((j) => j.status === 'running').length;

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

    const currentItem = NAV_ITEMS.find((item) => item.path === pathname) ?? NAV_ITEMS[0];
    const selected = currentItem.path;
    const isViewer = pathname === '/viewer';
    const hideChrome = isViewer && viewerFullscreen;
    const dark = isDarkMode(settings.theme as ThemeMode | undefined);

    const onLanguage = async (lang: string) => {
        applyLanguage(lang);
        updateSettings({ language: lang });
        await call('settings.set', { patch: { language: lang } }).catch(() => undefined);
    };

    const onToggleTheme = async () => {
        const next = dark ? 'light' : 'dark';
        updateSettings({ theme: next });
        await call('settings.set', { patch: { theme: next } }).catch(() => undefined);
    };

    const backendTone = backendState === 'ready' ? 'success' : backendState === 'degraded' ? 'error' : 'warning';

    return (
        <div className={styles.frame}>
            {!hideChrome ? (
                <TitleBar
                    sidebarCollapsed={sidebarCollapsed}
                    onToggleSidebar={toggleSidebar}
                    routeLabel={t(currentItem.key)}
                />
            ) : null}

            <div className={styles.body}>
                {!hideChrome ? (
                    <nav className={styles.nav} style={{ width: sidebarCollapsed ? 60 : 204 }}>
                        {!sidebarCollapsed ? (
                            <div className={styles.brand}>
                                <AppLogoMark size={26} />
                                <div className={styles.brandText}>
                                    <Text size={300} weight="semibold" style={{ lineHeight: 1.15 }}>
                                        Endfield EFF
                                    </Text>
                                    <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
                                        Studio v{info?.version ?? '…'}
                                    </Text>
                                </div>
                            </div>
                        ) : null}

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

                        <div className={styles.footer}>
                            {!sidebarCollapsed ? (
                                <>
                                    <StatusPill tone={backendTone} style={{ width: '100%', height: 24 }}>
                                        {t(`backend.${backendState}`)}
                                    </StatusPill>

                                    <div className={styles.footerRow}>
                                        <Button
                                            size="small"
                                            appearance="subtle"
                                            style={{ flex: 1, justifyContent: 'flex-start', paddingLeft: 8 }}
                                            icon={dark ? <SunIcon size={14} /> : <MoonIcon size={14} />}
                                            onClick={() => void onToggleTheme()}
                                            title={t('shell.toggleTheme', 'Toggle light/dark theme')}
                                        >
                                            {dark ? t('common.light', 'Light') : t('common.dark', 'Dark')}
                                        </Button>
                                        <Select
                                            size="small"
                                            style={{ width: 84 }}
                                            value={(settings.language as string) === 'en' || (settings.language as string) === 'en-US' ? 'en' : 'zh-CN'}
                                            onChange={(e) => void onLanguage(e.target.value)}
                                        >
                                            <option value="zh-CN">中文</option>
                                            <option value="en">EN</option>
                                        </Select>
                                    </div>
                                </>
                            ) : (
                                <Button
                                    size="small"
                                    appearance="subtle"
                                    icon={dark ? <SunIcon size={14} /> : <MoonIcon size={14} />}
                                    onClick={() => void onToggleTheme()}
                                    title={t('shell.toggleTheme', 'Toggle light/dark theme')}
                                />
                            )}
                        </div>
                    </nav>
                ) : null}

                <main className={isViewer ? styles.viewerContent : styles.content}>{children}</main>
            </div>
        </div>
    );
}
