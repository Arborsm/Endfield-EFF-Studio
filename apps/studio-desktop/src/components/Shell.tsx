/** Application shell: navigation rail, backend status, routed outlet. */
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate, useRouterState } from '@tanstack/react-router';
import {
    makeStyles,
    tokens,
    TabList,
    Tab,
    Badge,
    Text,
    Select,
} from '@fluentui/react-components';
import { useAppStore } from '../stores/appStore';
import { useJobStore } from '../stores/jobStore';
import { call } from '../rpc/client';
import { applyLanguage } from '../i18n';

const useStyles = makeStyles({
    root: { display: 'flex', height: '100vh', overflow: 'hidden' },
    nav: {
        width: '180px',
        display: 'flex',
        flexDirection: 'column',
        borderRight: `1px solid ${tokens.colorNeutralStroke2}`,
        padding: '8px 0',
        gap: '4px',
        flexShrink: 0,
    },
    brand: {
        padding: '8px 16px 12px',
        fontWeight: 600,
        fontSize: '15px',
    },
    content: { flex: 1, overflow: 'auto', padding: '16px 20px' },
    footer: {
        marginTop: 'auto',
        padding: '8px 16px',
        display: 'flex',
        flexDirection: 'column',
        gap: '6px',
    },
});

const NAV_ITEMS = [
    { path: '/', key: 'nav.home' },
    { path: '/workspace', key: 'nav.workspace' },
    { path: '/queue', key: 'nav.queue' },
    { path: '/library', key: 'nav.library' },
    { path: '/viewer', key: 'nav.viewer' },
    { path: '/gamebanana', key: 'nav.gamebanana' },
    { path: '/deps', key: 'nav.deps' },
    { path: '/logs', key: 'nav.logs' },
] as const;

export function Shell({ children }: { children: ReactNode }) {
    const styles = useStyles();
    const { t } = useTranslation();
    const navigate = useNavigate();
    const pathname = useRouterState({ select: (s) => s.location.pathname });
    const backendState = useAppStore((s) => s.backendState);
    const settings = useAppStore((s) => s.settings);
    const jobs = useJobStore((s) => s.jobs);
    const runningCount = Object.values(jobs).filter((j) => j.status === 'running').length;

    const selected = NAV_ITEMS.find((item) => item.path === pathname)?.path ?? '/';

    const onLanguage = async (lang: string) => {
        applyLanguage(lang);
        await call('settings.set', { patch: { language: lang } }).catch(() => undefined);
    };

    return (
        <div className={styles.root}>
            <nav className={styles.nav}>
                <div className={styles.brand}>EFMI→EFF Studio</div>
                <TabList
                    vertical
                    selectedValue={selected}
                    onTabSelect={(_, data) => void navigate({ to: data.value as string })}
                >
                    {NAV_ITEMS.map((item) => (
                        <Tab key={item.path} value={item.path}>
                            {t(item.key)}
                            {item.path === '/logs' && runningCount > 0 ? (
                                <Badge appearance="filled" color="important" size="small" style={{ marginLeft: 6 }}>
                                    {runningCount}
                                </Badge>
                            ) : null}
                        </Tab>
                    ))}
                </TabList>
                <div className={styles.footer}>
                    <Badge
                        appearance="outline"
                        color={backendState === 'ready' ? 'success' : backendState === 'degraded' ? 'danger' : 'warning'}
                    >
                        {t(`backend.${backendState}`)}
                    </Badge>
                    <Select
                        size="small"
                        value={(settings.language as string) || 'zh-CN'}
                        onChange={(e) => void onLanguage(e.target.value)}
                    >
                        <option value="zh-CN">中文</option>
                        <option value="en">English</option>
                    </Select>
                    <Text size={100} style={{ opacity: 0.6 }}>
                        v{(useAppStore.getState().info?.version as string) ?? '…'}
                    </Text>
                </div>
            </nav>
            <main className={styles.content}>{children}</main>
        </div>
    );
}
