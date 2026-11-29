/** Studio Home Page: compact 2-column dashboard matching PySide6 HomePage parity. */
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from '@tanstack/react-router';
import { makeStyles, Text, Button, Spinner } from '@fluentui/react-components';
import { call } from '../../rpc/client';
import { UpdatesCard } from './UpdatesCard';
import { MigrationBanner } from './MigrationBanner';
import { useAppStore } from '../../stores/appStore';
import { PageContainer, StudioCard, StatusPill, type PillTone } from '../../components/StudioPrimitives';
import { AppLogoMark, ConvertIcon, LibraryIcon, DepsIcon } from '../../components/Icons';

const useStyles = makeStyles({
    header: {
        display: 'flex',
        alignItems: 'center',
        gap: '10px',
        flexWrap: 'wrap',
        marginBottom: '12px',
    },
    cols: {
        display: 'grid',
        gridTemplateColumns: 'minmax(330px, 4fr) minmax(400px, 6fr)',
        gap: '14px',
        marginTop: '12px',
        alignItems: 'stretch',
    },
    checklist: {
        display: 'flex',
        flexDirection: 'column',
    },
    stepRow: {
        display: 'flex',
        alignItems: 'center',
        gap: '12px',
        padding: '12px 0',
    },
    stepSep: {
        height: '1px',
        backgroundColor: 'var(--studio-border)',
    },
    coreChips: {
        display: 'flex',
        flexWrap: 'wrap',
        gap: '5px',
        marginTop: '6px',
    },
    footerMeta: {
        padding: '10px 14px',
        borderRadius: '8px',
        backgroundColor: 'var(--studio-card-subtle)',
        border: '1px solid var(--studio-border)',
        display: 'flex',
        flexWrap: 'wrap',
        gap: '8px 20px',
    },
});

type EnvInfo = Record<string, Record<string, unknown> & { ok?: boolean; path?: string; version?: string; installed?: boolean; needs_update?: boolean }>;

interface LibSummary {
    entries?: unknown[];
    active_count?: number;
    conflict_chars?: string[];
}

const CORE_COMPONENTS: Array<[string, string]> = [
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
    const [env, setEnv] = useState<EnvInfo | null>(null);
    const [lib, setLib] = useState<LibSummary | null>(null);
    const [failed, setFailed] = useState(false);

    useEffect(() => {
        let cancelled = false;
        call<{ env: EnvInfo }>('env.probe')
            .then((result) => {
                if (!cancelled) setEnv(result.env);
            })
            .catch(() => {
                if (!cancelled) setFailed(true);
            });
        call<LibSummary>('library.scan', {})
            .then((result) => {
                if (!cancelled) setLib(result);
            })
            .catch(() => undefined);
        return () => {
            cancelled = true;
        };
    }, []);

    const gameOk = env?.game_dir?.ok === true;
    const rtOk = env?.eff_runtime?.ok;
    const swOk = env?.eff_switcher?.ok;
    const hasRuntimeSignals = env?.eff_runtime != null || env?.eff_switcher != null;
    const runtimeOk = hasRuntimeSignals ? Boolean(rtOk && swOk) : gameOk;

    const coreReadyCount = CORE_COMPONENTS.filter(([key]) => env?.[key]?.ok === true).length;
    const coreAllOk = env != null && coreReadyCount === CORE_COMPONENTS.length;
    const totalMods = lib?.entries?.length ?? 0;
    const activeMods = lib?.active_count ?? 0;
    const conflicts = lib?.conflict_chars?.length ?? 0;

    const readySteps =
        (gameOk ? 1 : 0) +
        (runtimeOk ? 1 : 0) +
        (coreAllOk ? 1 : 0) +
        (lib != null && conflicts === 0 ? 1 : 0);

    const warnings: string[] = [];
    if (env && !gameOk) warnings.push(t('home.warnGameMissing', '未定位游戏目录'));
    if (env && !coreAllOk) {
        warnings.push(t('home.warnCoreMissing', '转换工具缺少 {{count}} 项', { count: CORE_COMPONENTS.length - coreReadyCount }));
    }
    if (conflicts > 0) {
        warnings.push(t('home.warnConflicts', '有 {{count}} 个角色存在激活模组冲突', { count: conflicts }));
    }

    const overallTone: PillTone = env == null ? 'neutral' : readySteps === 4 && warnings.length === 0 ? 'success' : 'warning';
    const overallText =
        env == null
            ? failed
                ? t('home.missing')
                : t('home.checking', '检查中…')
            : readySteps === 4 && warnings.length === 0
              ? t('home.allReady', '环境就绪')
              : t('home.readyFraction', '{{count}}/4 已就绪', { count: readySteps });

    return (
        <PageContainer>
            <div className={styles.header}>
                <AppLogoMark size={32} />
                <Text as="h1" size={600} weight="semibold" style={{ margin: 0 }}>
                    Endfield EFF Studio
                </Text>
                <StatusPill tone="info">v{info?.version ?? '…'}</StatusPill>
                <StatusPill tone={overallTone}>{overallText}</StatusPill>
                <div style={{ flex: 1 }} />
                <Button
                    appearance="primary"
                    icon={<ConvertIcon size={15} />}
                    onClick={() => void navigate({ to: '/workspace' })}
                >
                    {t('home.goConvert', '开始转换')}
                </Button>
                <Button icon={<LibraryIcon size={15} />} onClick={() => void navigate({ to: '/library' })}>
                    {t('nav.library')}
                </Button>
                <Button icon={<DepsIcon size={15} />} onClick={() => void navigate({ to: '/deps' })}>
                    {t('home.goDeps')}
                </Button>
            </div>

            <MigrationBanner />

            {warnings.length > 0 ? (
                <StudioCard tone="warn" padding="10px 14px" style={{ marginTop: 10 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                        <Text size={200} style={{ flex: 1 }}>
                            {warnings.join(' · ')}
                        </Text>
                        <Button size="small" appearance="primary" onClick={() => void navigate({ to: '/deps' })}>
                            {t('home.fixDeps', '前往配置')}
                        </Button>
                    </div>
                </StudioCard>
            ) : null}

            <div className={styles.cols}>
                <StudioCard padding="14px 16px">
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 }}>
                        <Text size={400} weight="semibold">
                            {t('home.title')}
                        </Text>
                        {env == null && !failed ? <Spinner size="extra-small" /> : null}
                    </div>

                    <div className={styles.checklist}>
                        {/* 1. Game dir */}
                        <div className={styles.stepRow}>
                            <div style={{ flex: 1, minWidth: 0 }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                    <Text weight="semibold" size={300}>
                                        {t('home.gameDir')}
                                    </Text>
                                    <StatusPill tone={env == null ? 'neutral' : gameOk ? 'success' : 'error'}>
                                        {env == null ? '…' : t(gameOk ? 'home.ok' : 'home.missing')}
                                    </StatusPill>
                                </div>
                                <Text size={200} style={{ color: 'var(--studio-text-muted)', wordBreak: 'break-all', display: 'block', marginTop: 2 }}>
                                    {env?.game_dir?.path || t('home.gameDirHint', '请在依赖页选择终末地游戏目录')}
                                </Text>
                            </div>
                            <Button size="small" onClick={() => void navigate({ to: '/deps' })}>
                                {t('home.configure', '配置')}
                            </Button>
                        </div>

                        <div className={styles.stepSep} />

                        {/* 2. Runtime & Switcher */}
                        <div className={styles.stepRow}>
                            <div style={{ flex: 1, minWidth: 0 }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                    <Text weight="semibold" size={300}>
                                        {t('home.runtimeTitle', 'EFF 运行时与插件')}
                                    </Text>
                                    <StatusPill tone={env == null ? 'neutral' : runtimeOk ? 'success' : 'warning'}>
                                        {env == null ? '…' : t(runtimeOk ? 'home.ok' : 'home.missing')}
                                    </StatusPill>
                                </div>
                                <Text size={200} style={{ color: 'var(--studio-text-muted)', display: 'block', marginTop: 2 }}>
                                    {runtimeOk
                                        ? t('home.runtimeReady', '游戏 plugin 与转换目录就绪')
                                        : t('home.runtimeMissing', '请确保游戏目录与 EFF 插件可用')}
                                </Text>
                            </div>
                            <Button size="small" onClick={() => void navigate({ to: '/deps' })}>
                                {t('home.check', '检查')}
                            </Button>
                        </div>

                        <div className={styles.stepSep} />

                        {/* 3. Core converter toolchain */}
                        <div className={styles.stepRow}>
                            <div style={{ flex: 1, minWidth: 0 }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                    <Text weight="semibold" size={300}>
                                        {t('home.coreToolchain', '转换核心工具')}
                                    </Text>
                                    <StatusPill tone={env == null ? 'neutral' : coreAllOk ? 'success' : 'warning'}>
                                        {env == null ? '…' : `${coreReadyCount}/${CORE_COMPONENTS.length}`}
                                    </StatusPill>
                                </div>
                                <div className={styles.coreChips}>
                                    {CORE_COMPONENTS.map(([key, labelKey]) => {
                                        const ok = env?.[key]?.ok === true;
                                        return (
                                            <StatusPill
                                                key={key}
                                                tone={env == null ? 'neutral' : ok ? 'success' : failed ? 'error' : 'warning'}
                                                title={env?.[key]?.path || env?.[key]?.version || ''}
                                            >
                                                {t(labelKey)}: {env == null ? '…' : t(ok ? 'home.ok' : 'home.missing')}
                                            </StatusPill>
                                        );
                                    })}
                                </div>
                            </div>
                            <Button size="small" onClick={() => void navigate({ to: '/deps' })}>
                                {t('deps.install', '安装')}
                            </Button>
                        </div>

                        <div className={styles.stepSep} />

                        {/* 4. Mod library */}
                        <div className={styles.stepRow} style={{ paddingBottom: 4 }}>
                            <div style={{ flex: 1, minWidth: 0 }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                    <Text weight="semibold" size={300}>
                                        {t('nav.library')}
                                    </Text>
                                    <StatusPill tone={conflicts > 0 ? 'warning' : totalMods > 0 ? 'success' : 'neutral'}>
                                        {conflicts > 0
                                            ? t('home.conflictCount', '{{count}} 冲突', { count: conflicts })
                                            : t('home.modCount', '{{count}} 个模组', { count: totalMods })}
                                    </StatusPill>
                                </div>
                                <Text size={200} style={{ color: 'var(--studio-text-muted)', display: 'block', marginTop: 2 }}>
                                    {t('home.activeModsSummary', '当前已激活 {{count}} 个模组', { count: activeMods })}
                                </Text>
                            </div>
                            <Button size="small" onClick={() => void navigate({ to: '/library' })}>
                                {t('home.manage', '管理')}
                            </Button>
                        </div>
                    </div>
                </StudioCard>

                <UpdatesCard />
            </div>

            {info ? (
                <div style={{ marginTop: 'auto', paddingTop: 14 }}>
                    <div className={styles.footerMeta}>
                        <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                            {t('home.version')}: {info.version} · Python {info.python}
                            {info.frozen ? ' (frozen)' : ' (dev)'}
                        </Text>
                        <Text size={200} style={{ color: 'var(--studio-text-muted)', wordBreak: 'break-all' }}>
                            {t('home.dataRoot')}: {info.dataRoot}
                        </Text>
                        <Text size={200} style={{ color: 'var(--studio-text-muted)', wordBreak: 'break-all' }}>
                            {t('home.resourceRoot')}: {info.resourceRoot}
                        </Text>
                    </div>
                </div>
            ) : null}
        </PageContainer>
    );
}
