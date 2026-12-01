/** Unified Endfield Studio Home Dashboard: 3-loader operational deck (EFMI / EFF / BEM) + toolchain health + version radar. */
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from '@tanstack/react-router';
import { makeStyles, Text, Button, Spinner, Switch } from '@fluentui/react-components';
import { call } from '../../rpc/client';
import { UpdatesCard } from './UpdatesCard';
import { MigrationBanner } from './MigrationBanner';
import { useAppStore } from '../../stores/appStore';
import { ECOSYSTEM_ORDER, ECOSYSTEM_SPECS } from '../../ecosystems/registry';
import type { EcosystemId, EcosystemScanResult, EcosystemStatusSnapshot, RuntimeStatus } from '../../ecosystems/types';
import { PageContainer, PageHeader, StudioCard, StatusPill, type PillTone } from '../../components/StudioPrimitives';
import { DepsIcon, GlobeIcon, HomeIcon, PlayIcon, RefreshIcon, ViewerIcon } from '../../components/Icons';

const useStyles = makeStyles({
    loaderGrid: {
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
        gap: '14px',
        marginTop: '14px',
    },
    loaderCard: {
        display: 'flex',
        flexDirection: 'column',
        gap: '12px',
        height: '100%',
    },
    loaderTop: {
        display: 'flex',
        alignItems: 'center',
        gap: '8px',
    },
    modMetricRow: {
        display: 'flex',
        alignItems: 'baseline',
        justifyContent: 'space-between',
        gap: '8px',
        padding: '8px 10px',
        borderRadius: '8px',
        backgroundColor: 'var(--studio-card-subtle)',
        fontVariantNumeric: 'tabular-nums',
    },
    controlRow: {
        display: 'flex',
        alignItems: 'center',
        gap: '8px',
        flexWrap: 'wrap',
        minHeight: '32px',
    },
    linksRow: {
        display: 'flex',
        alignItems: 'center',
        gap: '4px',
        flexWrap: 'wrap',
        marginTop: 'auto',
        paddingTop: '10px',
        borderTop: '1px solid var(--studio-border)',
    },
    lowerCols: {
        display: 'grid',
        gridTemplateColumns: 'minmax(320px, 5fr) minmax(380px, 7fr)',
        gap: '14px',
        marginTop: '14px',
        alignItems: 'stretch',
        '@media (max-width: 960px)': {
            gridTemplateColumns: '1fr',
        },
    },
    envRow: {
        display: 'flex',
        alignItems: 'flex-start',
        gap: '10px',
        padding: '10px 0',
    },
    envSep: {
        height: '1px',
        backgroundColor: 'var(--studio-border)',
    },
    chips: {
        display: 'flex',
        flexWrap: 'wrap',
        gap: '5px',
        marginTop: '6px',
    },
    footerMeta: {
        padding: '9px 14px',
        borderRadius: '8px',
        backgroundColor: 'var(--studio-card-subtle)',
        border: '1px solid var(--studio-border)',
        display: 'flex',
        flexWrap: 'wrap',
        gap: '6px 18px',
        fontVariantNumeric: 'tabular-nums',
    },
});

type EnvInfo = Record<
    string,
    Record<string, unknown> & { ok?: boolean; path?: string; version?: string; installed?: boolean; disabled?: boolean }
>;

interface ModCounts {
    active: number;
    total: number;
    conflicts: number;
    loaded: boolean;
}

const EFF_TOOLS: Array<[string, string]> = [
    ['eff_runtime', 'deps.effRuntime'],
    ['eff_switcher', 'deps.effSwitcher'],
    ['blender', 'home.blender'],
    ['eff_addon', 'home.addon'],
    ['shared_tools', 'home.sharedTools'],
    ['animestudio', 'home.animeStudio'],
    ['eff_index', 'deps.index'],
];

export function HomePage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const navigate = useNavigate();
    const info = useAppStore((s) => s.info);
    const backendState = useAppStore((s) => s.backendState);
    const ecosystemStatus = useAppStore((s) => s.ecosystemStatus);
    const setEcosystemStatus = useAppStore((s) => s.setEcosystemStatus);

    const [env, setEnv] = useState<EnvInfo | null>(null);
    const [modCounts, setModCounts] = useState<Record<EcosystemId, ModCounts>>({
        efmi: { active: 0, total: 0, conflicts: 0, loaded: false },
        eff: { active: 0, total: 0, conflicts: 0, loaded: false },
        bem: { active: 0, total: 0, conflicts: 0, loaded: false },
    });
    const [refreshing, setRefreshing] = useState(false);
    const [busyAction, setBusyAction] = useState('');
    const [feedback, setFeedback] = useState<{ tone: 'ok' | 'warn'; text: string } | null>(null);

    const refreshAll = useCallback(() => {
        setRefreshing(true);
        const pEnv = call<{ env: EnvInfo }>('env.probe')
            .then((res) => setEnv(res.env))
            .catch(() => undefined);
        const pStatus = call<EcosystemStatusSnapshot>('ecosystem.status')
            .then((snap) => setEcosystemStatus(snap))
            .catch(() => undefined);
        const pEff = call<{ entries?: unknown[]; active_count?: number; conflict_chars?: string[] }>('library.scan', {})
            .then((res) =>
                setModCounts((prev) => ({
                    ...prev,
                    eff: {
                        active: res.active_count ?? 0,
                        total: res.entries?.length ?? 0,
                        conflicts: res.conflict_chars?.length ?? 0,
                        loaded: true,
                    },
                })),
            )
            .catch(() => undefined);
        const pEfmi = call<EcosystemScanResult>('ecosystem.mods.scan', { ecosystem: 'efmi', force: false })
            .then((res) =>
                setModCounts((prev) => ({
                    ...prev,
                    efmi: {
                        active: res.active_count ?? 0,
                        total: res.entries?.length ?? 0,
                        conflicts: res.conflict_chars?.length ?? 0,
                        loaded: true,
                    },
                })),
            )
            .catch(() => undefined);
        const pBem = call<EcosystemScanResult>('ecosystem.mods.scan', { ecosystem: 'bem', force: false })
            .then((res) =>
                setModCounts((prev) => ({
                    ...prev,
                    bem: {
                        active: res.active_count ?? 0,
                        total: res.entries?.length ?? 0,
                        conflicts: res.conflict_chars?.length ?? 0,
                        loaded: true,
                    },
                })),
            )
            .catch(() => undefined);

        void Promise.all([pEnv, pStatus, pEff, pEfmi, pBem]).finally(() => setRefreshing(false));
    }, [setEcosystemStatus]);

    useEffect(() => {
        if (backendState !== 'ready') return;
        refreshAll();
    }, [backendState, refreshAll]);

    const onToggleRuntime = async (eco: 'eff' | 'bem', nextEnabled: boolean) => {
        setBusyAction(`toggle:${eco}`);
        setFeedback(null);
        try {
            await call('ecosystem.toggleRuntime', { ecosystem: eco, enabled: nextEnabled });
            const snap = await call<EcosystemStatusSnapshot>('ecosystem.status');
            setEcosystemStatus(snap);
            setFeedback({
                tone: 'ok',
                text:
                    eco === 'eff'
                        ? t('loader.effToggled', '已切换 eff.dll 状态（不影响共享代理，重启游戏生效）')
                        : t('loader.bemToggled', '已更新 BEM 运行时状态（重启游戏生效）'),
            });
        } catch (err) {
            setFeedback({ tone: 'warn', text: String(err) });
        } finally {
            setBusyAction('');
        }
    };

    const onLaunch = async (mode: 'vanilla' | 'efmi' | 'bem') => {
        setBusyAction(`launch:${mode}`);
        setFeedback(null);
        try {
            await call('ecosystem.launchGame', { mode });
            setFeedback({
                tone: 'ok',
                text:
                    mode === 'efmi'
                        ? t('loader.launchedEfmi', '已通过 XXMI Launcher (EFMI) 启动游戏')
                        : mode === 'bem'
                          ? t('loader.launchedBem', '已启动 Better Endfield')
                          : t('loader.launchedVanilla', '已启动原版终末地'),
            });
        } catch (err) {
            setFeedback({ tone: 'warn', text: String(err) });
        } finally {
            setBusyAction('');
        }
    };

    const pillForRuntime = (eco: EcosystemId, rt?: RuntimeStatus): { tone: PillTone; label: string } => {
        if (!rt) return { tone: 'neutral', label: '…' };
        if (eco === 'efmi') {
            return rt.installed
                ? { tone: 'info', label: t('loader.launchMode', '启动时注入') }
                : { tone: 'neutral', label: t('loader.notInstalled', '未安装') };
        }
        if (!rt.installed) return { tone: 'neutral', label: t('loader.notInstalled', '未安装') };
        if (rt.enabled) return { tone: 'success', label: t('loader.enabled', '已启用') };
        return { tone: 'warning', label: t('loader.disabled', '已停用') };
    };

    const gameOk = env?.game_dir?.ok === true;
    const effReadyCount = EFF_TOOLS.filter(([key]) => env?.[key]?.ok === true).length;

    return (
        <PageContainer>
            <PageHeader
                title={t('home.dashboardTitle', '终末地模组控制中心')}
                icon={<HomeIcon size={20} />}
                badge={
                    <StatusPill tone={env == null ? 'neutral' : gameOk ? 'success' : 'warning'}>
                        {env == null
                            ? t('home.checking', '检查中…')
                            : gameOk
                              ? t('home.gameReady', '游戏目录就绪')
                              : t('home.warnGameMissing', '未定位游戏目录')}
                    </StatusPill>
                }
                actions={
                    <>
                        <Button
                            appearance="primary"
                            icon={<ViewerIcon size={14} />}
                            onClick={() => void navigate({ to: '/viewer' })}
                        >
                            {t('nav.viewer', '3D 查看器')}
                        </Button>
                        <Button icon={<GlobeIcon size={14} />} onClick={() => void navigate({ to: '/gamebanana' })}>
                            GameBanana
                        </Button>
                        <Button icon={<DepsIcon size={14} />} onClick={() => void navigate({ to: '/deps' })}>
                            {t('home.goDeps', '依赖与设置')}
                        </Button>
                        <Button
                            appearance="subtle"
                            icon={refreshing ? <Spinner size="extra-small" /> : <RefreshIcon size={14} />}
                            disabled={refreshing}
                            title={t('common.refresh', '刷新')}
                            onClick={refreshAll}
                        />
                    </>
                }
            />

            <MigrationBanner />

            {env && !gameOk ? (
                <StudioCard tone="warn" padding="10px 14px" style={{ marginTop: 10 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                        <Text size={200} style={{ flex: 1 }}>
                            {t('home.gameDirHint', '请在依赖页选择终末地游戏目录 (Endfield.exe)，以启用运行时探测与转换。')}
                        </Text>
                        <Button size="small" appearance="primary" onClick={() => void navigate({ to: '/deps' })}>
                            {t('home.fixDeps', '前往配置')}
                        </Button>
                    </div>
                </StudioCard>
            ) : null}

            {ecosystemStatus?.coexistenceWarnings?.includes('eff_and_bem_both_active') ? (
                <StudioCard tone="info" padding="9px 14px" style={{ marginTop: 10 }}>
                    <Text size={200}>
                        {t(
                            'loader.coexistenceNote',
                            '当前 EFF 与 BEM 均处于启用状态——两者代理入口相互独立、可兼容共存，仅需避免同时启用同一角色的重复替换包。',
                        )}
                    </Text>
                </StudioCard>
            ) : null}

            {feedback ? (
                <StudioCard tone={feedback.tone} padding="8px 14px" style={{ marginTop: 10 }}>
                    <Text size={200}>{feedback.text}</Text>
                </StudioCard>
            ) : null}

            {/* Primary Band: 3-Loader Operational Deck */}
            <div className={styles.loaderGrid}>
                {ECOSYSTEM_ORDER.map((eco) => {
                    const spec = ECOSYSTEM_SPECS[eco];
                    const rt = ecosystemStatus?.ecosystems?.[eco];
                    const pill = pillForRuntime(eco, rt);
                    const counts = modCounts[eco];

                    return (
                        <StudioCard key={eco} padding="15px 16px" className={styles.loaderCard}>
                            <div className={styles.loaderTop}>
                                <span
                                    style={{
                                        width: 9,
                                        height: 9,
                                        borderRadius: '50%',
                                        background: spec.accentColor,
                                        flexShrink: 0,
                                    }}
                                />
                                <Text size={400} weight="semibold" style={{ flex: 1 }}>
                                    {t(spec.nameKey, spec.fallbackName)}
                                </Text>
                                <StatusPill tone={pill.tone}>{pill.label}</StatusPill>
                            </div>

                            <Text size={200} style={{ color: 'var(--studio-text-muted)', lineHeight: 1.45 }}>
                                {eco === 'efmi'
                                    ? t('loader.efmiDesc', 'XXMI 启动时注入，无常驻 DLL 开关；通过启动方式区分原版与 EFMI。')
                                    : eco === 'eff'
                                      ? t('loader.effDesc', '仅重命名 plugin/eff.dll，不触碰共享代理 DLL；需重启游戏生效。')
                                      : t('loader.bemDesc', '读写 runtime.ini [CustomModel] 并安全校验 BE 归属的 xinput1_4.dll。')}
                            </Text>

                            <div className={styles.modMetricRow}>
                                <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                                    {t('home.installedModsLabel', '已启用 / 模组总数')}
                                </Text>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                                    <Text size={300} weight="semibold">
                                        {counts.loaded ? `${counts.active} / ${counts.total}` : '—'}
                                    </Text>
                                    {counts.conflicts > 0 ? (
                                        <StatusPill tone="warning">
                                            {t('home.conflictCount', '{{count}} 冲突', { count: counts.conflicts })}
                                        </StatusPill>
                                    ) : null}
                                </div>
                            </div>

                            <div className={styles.controlRow}>
                                {eco === 'efmi' ? (
                                    rt?.installed ? (
                                        <>
                                            <Button
                                                size="small"
                                                appearance="primary"
                                                icon={<PlayIcon size={12} />}
                                                disabled={!rt?.details?.launcherExe || busyAction === 'launch:efmi'}
                                                onClick={() => void onLaunch('efmi')}
                                            >
                                                {t('loader.launchEfmiBtn', 'EFMI 启动')}
                                            </Button>
                                            <Button
                                                size="small"
                                                disabled={!rt?.details?.gameExe || busyAction === 'launch:vanilla'}
                                                onClick={() => void onLaunch('vanilla')}
                                            >
                                                {t('loader.launchVanillaBtn', '原版启动')}
                                            </Button>
                                        </>
                                    ) : (
                                        <Button size="small" appearance="primary" onClick={() => void navigate({ to: '/deps' })}>
                                            {t('home.installXxmi', '安装 XXMI')}
                                        </Button>
                                    )
                                ) : rt?.installed ? (
                                    <>
                                        <Switch
                                            checked={Boolean(rt.enabled)}
                                            disabled={busyAction === `toggle:${eco}`}
                                            label={
                                                busyAction === `toggle:${eco}` ? (
                                                    <Spinner size="extra-tiny" />
                                                ) : rt.enabled ? (
                                                    t('loader.enabled', '已启用')
                                                ) : (
                                                    t('loader.disabled', '已停用')
                                                )
                                            }
                                            onChange={(_, d) => void onToggleRuntime(eco, d.checked)}
                                        />
                                        {eco === 'bem' && rt?.details?.launcherExe ? (
                                            <Button
                                                size="small"
                                                icon={<PlayIcon size={12} />}
                                                disabled={busyAction === 'launch:bem'}
                                                onClick={() => void onLaunch('bem')}
                                            >
                                                {t('loader.launchBemBtn', '启动 BE')}
                                            </Button>
                                        ) : null}
                                    </>
                                ) : (
                                    <Button size="small" appearance="primary" onClick={() => void navigate({ to: '/deps' })}>
                                        {eco === 'eff'
                                            ? t('home.installEff', '安装 EFF 运行时')
                                            : t('home.installBe', '安装 Better Endfield')}
                                    </Button>
                                )}
                            </div>

                            <div className={styles.linksRow}>
                                {spec.nav
                                    .filter((item) => item.kind !== 'overview')
                                    .map((item) => (
                                        <Button
                                            key={item.path}
                                            size="small"
                                            appearance="subtle"
                                            onClick={() => void navigate({ to: item.path as '/' })}
                                        >
                                            {t(item.labelKey, item.fallback)}
                                        </Button>
                                    ))}
                            </div>
                        </StudioCard>
                    );
                })}
            </div>

            {/* Secondary Band: Unified Toolchain Health | Version Radar */}
            <div className={styles.lowerCols}>
                <StudioCard padding="14px 16px" style={{ display: 'flex', flexDirection: 'column' }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 }}>
                        <Text size={400} weight="semibold">
                            {t('home.toolchainTitle', '环境与工具链总览')}
                        </Text>
                        <Button size="small" appearance="subtle" onClick={() => void navigate({ to: '/deps' })}>
                            {t('home.manageDeps', '管理依赖')}
                        </Button>
                    </div>

                    {/* Game Dir */}
                    <div className={styles.envRow}>
                        <div style={{ flex: 1, minWidth: 0 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                <Text size={200} weight="semibold">
                                    {t('home.gameDir', '游戏目录')}
                                </Text>
                                <StatusPill tone={env == null ? 'neutral' : gameOk ? 'success' : 'error'}>
                                    {env == null ? '…' : t(gameOk ? 'home.ok' : 'home.missing')}
                                </StatusPill>
                            </div>
                            <Text
                                size={100}
                                style={{
                                    color: 'var(--studio-text-muted)',
                                    wordBreak: 'break-all',
                                    display: 'block',
                                    marginTop: 3,
                                }}
                            >
                                {env?.game_dir?.path || t('home.gameDirHint', '请在依赖页选择终末地游戏目录')}
                            </Text>
                        </div>
                    </div>

                    <div className={styles.envSep} />

                    {/* EFMI Toolchain */}
                    <div className={styles.envRow}>
                        <div style={{ flex: 1, minWidth: 0 }}>
                            <Text size={200} weight="semibold">
                                EFMI (XXMI)
                            </Text>
                            <div className={styles.chips}>
                                <StatusPill tone={env == null ? 'neutral' : env.xxmi_launcher?.ok ? 'success' : 'warning'}>
                                    XXMI Launcher: {env == null ? '…' : env.xxmi_launcher?.ok ? (env.xxmi_launcher.version || t('home.ok')) : t('loader.notInstalled', '未安装')}
                                </StatusPill>
                            </div>
                        </div>
                    </div>

                    <div className={styles.envSep} />

                    {/* EFF Toolchain */}
                    <div className={styles.envRow}>
                        <div style={{ flex: 1, minWidth: 0 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                <Text size={200} weight="semibold">
                                    EFF
                                </Text>
                                <StatusPill tone={env == null ? 'neutral' : effReadyCount === EFF_TOOLS.length ? 'success' : 'warning'}>
                                    {env == null ? '…' : `${effReadyCount}/${EFF_TOOLS.length}`}
                                </StatusPill>
                            </div>
                            <div className={styles.chips}>
                                {EFF_TOOLS.map(([key, labelKey]) => {
                                    const entry = env?.[key];
                                    const ok = entry?.ok === true;
                                    const disabled = entry?.disabled === true;
                                    return (
                                        <StatusPill
                                            key={key}
                                            tone={env == null ? 'neutral' : disabled ? 'neutral' : ok ? 'success' : 'warning'}
                                            title={entry?.path || entry?.version || ''}
                                        >
                                            {t(labelKey)}: {env == null ? '…' : disabled ? t('loader.disabled', '已停用') : t(ok ? 'home.ok' : 'home.missing')}
                                        </StatusPill>
                                    );
                                })}
                            </div>
                        </div>
                    </div>

                    <div className={styles.envSep} />

                    {/* BEM Toolchain */}
                    <div className={styles.envRow} style={{ paddingBottom: 2 }}>
                        <div style={{ flex: 1, minWidth: 0 }}>
                            <Text size={200} weight="semibold">
                                BEM (Better Endfield)
                            </Text>
                            <div className={styles.chips}>
                                <StatusPill tone={env == null ? 'neutral' : env.be_runtime?.ok ? 'success' : 'warning'}>
                                    Better Endfield: {env == null ? '…' : env.be_runtime?.ok ? (env.be_runtime.version || t('home.ok')) : t('loader.notInstalled', '未安装')}
                                </StatusPill>
                                <StatusPill tone={env == null ? 'neutral' : env.bem_tools?.ok ? 'success' : 'warning'}>
                                    BEM-Tools: {env == null ? '…' : env.bem_tools?.ok ? (env.bem_tools.version || t('home.ok')) : t('loader.notInstalled', '未安装')}
                                </StatusPill>
                            </div>
                        </div>
                    </div>
                </StudioCard>

                <UpdatesCard />
            </div>

            {info ? (
                <div style={{ marginTop: 'auto', paddingTop: 14 }}>
                    <div className={styles.footerMeta}>
                        <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
                            Endfield Studio {info.version} · Python {info.python}
                            {info.frozen ? ' (frozen)' : ' (dev)'}
                        </Text>
                        <Text size={100} style={{ color: 'var(--studio-text-muted)', wordBreak: 'break-all' }}>
                            {t('home.dataRoot')}: {info.dataRoot}
                        </Text>
                    </div>
                </div>
            ) : null}
        </PageContainer>
    );
}
