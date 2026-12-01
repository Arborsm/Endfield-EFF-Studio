/** Custom frameless Windows title bar with sidebar collapse toggle, route pill, theme/language switchers, and caption controls. */
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { getCurrentWindow } from '@tauri-apps/api/window';
import { call } from '../rpc/client';
import { useLanguageToggle } from '../i18n/useLanguageToggle';
import { useAppStore } from '../stores/appStore';
import { isDarkMode, type ThemeMode } from '../theme';
import {
    AppLogoMark,
    CloseIcon,
    DownloadIcon,
    MaximizeWinIcon,
    MinimizeWinIcon,
    MoonIcon,
    RestoreWinIcon,
    SidebarToggleIcon,
    SunIcon,
} from './Icons';
import { activeDownloads, useDownloadStore } from '../stores/downloadStore';

const isTauri = () => typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;

export function TitleBar({
    sidebarCollapsed,
    onToggleSidebar,
    routeLabel,
}: {
    sidebarCollapsed: boolean;
    onToggleSidebar: () => void;
    routeLabel: string;
}) {
    const { t } = useTranslation();
    const settings = useAppStore((s) => s.settings);
    const backendState = useAppStore((s) => s.backendState);
    const updateSettings = useAppStore((s) => s.updateSettings);
    const [maximized, setMaximized] = useState(false);
    const dlRecords = useDownloadStore((s) => s.records);
    const dlPanelOpen = useDownloadStore((s) => s.panelOpen);
    const setDlPanelOpen = useDownloadStore((s) => s.setPanelOpen);
    const dlActiveCount = activeDownloads(dlRecords).length;

    const dark = isDarkMode(settings.theme as ThemeMode | undefined);

    useEffect(() => {
        if (!isTauri()) return;
        const win = getCurrentWindow();
        let unlisten: (() => void) | undefined;
        win.isMaximized().then(setMaximized).catch(() => undefined);
        win.onResized(() => {
            win.isMaximized().then(setMaximized).catch(() => undefined);
        })
            .then((fn) => {
                unlisten = fn;
            })
            .catch(() => undefined);
        return () => {
            if (unlisten) unlisten();
        };
    }, []);

    const onMinimize = () => {
        if (isTauri()) void getCurrentWindow().minimize();
    };

    const onToggleMaximize = () => {
        if (!isTauri()) return;
        const win = getCurrentWindow();
        win.toggleMaximize()
            .then(() => win.isMaximized().then(setMaximized))
            .catch(() => undefined);
    };

    const onClose = () => {
        if (isTauri()) void getCurrentWindow().close();
    };

    const onToggleTheme = async () => {
        const next = dark ? 'light' : 'dark';
        updateSettings({ theme: next });
        await call('settings.set', { patch: { theme: next } }).catch(() => undefined);
    };

    const { isEn, toggleLanguage } = useLanguageToggle();

    const dotColor =
        backendState === 'ready' ? '#10B981' : backendState === 'degraded' ? '#EF4444' : '#F59E0B';

    return (
        <header className="studio-titlebar" data-testid="studio-titlebar">
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, height: '100%' }}>
                <button
                    type="button"
                    className="wf-icon-btn"
                    onClick={onToggleSidebar}
                    title={sidebarCollapsed ? t('shell.expandSidebar', '展开侧栏') : t('shell.collapseSidebar', '收起侧栏')}
                    aria-label={t('shell.toggleSidebar', '切换侧栏')}
                >
                    <SidebarToggleIcon size={15} />
                </button>
                <div
                    data-tauri-drag-region
                    onDoubleClick={onToggleMaximize}
                    style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 8,
                        height: '100%',
                        paddingRight: 10,
                        cursor: 'default',
                    }}
                >
                    <AppLogoMark size={18} />
                    <span style={{ fontSize: 12.5, fontWeight: 700, letterSpacing: '0.01em' }}>
                        Endfield Studio
                    </span>
                    <span
                        style={{
                            fontSize: 11,
                            padding: '1px 7px',
                            borderRadius: 999,
                            background: 'var(--studio-accent-soft)',
                            color: 'var(--studio-text)',
                            fontWeight: 500,
                        }}
                    >
                        {routeLabel}
                    </span>
                </div>
            </div>

            <div
                data-tauri-drag-region
                onDoubleClick={onToggleMaximize}
                style={{ flex: 1, height: '100%' }}
            />

            <div style={{ display: 'flex', alignItems: 'center', height: '100%' }}>
                <div
                    title={t(`backend.${backendState}`)}
                    style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 5,
                        padding: '0 8px',
                        fontSize: 11,
                        color: 'var(--studio-text-muted)',
                    }}
                >
                    <span style={{ width: 7, height: 7, borderRadius: '50%', background: dotColor }} />
                    <span>{t(`backend.${backendState}`)}</span>
                </div>

                <button
                    type="button"
                    className="wf-icon-btn"
                    style={{ width: 32, height: 30, position: 'relative' }}
                    onClick={() => setDlPanelOpen(!dlPanelOpen)}
                    title={t('gb.dl.title', '下载管理')}
                    aria-label={t('gb.dl.title', '下载管理')}
                >
                    <DownloadIcon size={14} />
                    {dlActiveCount > 0 ? (
                        <span
                            style={{
                                position: 'absolute',
                                top: 1,
                                right: 1,
                                minWidth: 13,
                                height: 13,
                                borderRadius: 7,
                                background: 'var(--studio-gold)',
                                color: '#111827',
                                fontSize: 9,
                                fontWeight: 800,
                                display: 'flex',
                                alignItems: 'center',
                                justifyContent: 'center',
                                padding: '0 3px',
                            }}
                        >
                            {dlActiveCount}
                        </span>
                    ) : null}
                </button>

                <button
                    type="button"
                    className="wf-icon-btn"
                    style={{ width: 34, height: 28, fontSize: 11, fontWeight: 700 }}
                    onClick={() => void toggleLanguage()}
                    title={t('common.language', '语言')}
                >
                    {isEn ? 'EN' : '中'}
                </button>

                <button
                    type="button"
                    className="wf-icon-btn"
                    style={{ width: 32, height: 30, marginRight: 4 }}
                    onClick={() => void onToggleTheme()}
                    title={t('shell.toggleTheme', '切换深浅主题')}
                >
                    {dark ? <SunIcon size={14} /> : <MoonIcon size={14} />}
                </button>

                <button
                    type="button"
                    className="studio-win-btn"
                    onClick={onMinimize}
                    aria-label={t('shell.minimize', '最小化')}
                >
                    <MinimizeWinIcon size={13} />
                </button>
                <button
                    type="button"
                    className="studio-win-btn"
                    onClick={onToggleMaximize}
                    aria-label={maximized ? t('shell.restore', '还原') : t('shell.maximize', '最大化')}
                >
                    {maximized ? <RestoreWinIcon size={12} /> : <MaximizeWinIcon size={12} />}
                </button>
                <button
                    type="button"
                    className="studio-win-btn studio-win-btn-close"
                    onClick={onClose}
                    aria-label={t('common.close', '关闭')}
                >
                    <CloseIcon size={13} />
                </button>
            </div>
        </header>
    );
}
