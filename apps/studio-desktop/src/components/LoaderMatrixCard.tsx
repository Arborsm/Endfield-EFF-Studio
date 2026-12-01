/**
 * Three-ecosystem Loader & Runtime Control Matrix.
 *
 * Explicitly reflects each loader's real runtime semantics:
 * - EFMI (XXMI): launch-time injection (Vanilla vs XXMI launch buttons)
 * - EFF: plugin/eff.dll rename toggle (restart required; shared proxy untouched)
 * - BEM (Better Endfield): runtime.ini CustomModel + BE-owned xinput1_4 proxy safety
 */
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button, Spinner, Switch, Text } from '@fluentui/react-components';
import { call } from '../rpc/client';
import { useAppStore } from '../stores/appStore';
import { ECOSYSTEM_ORDER, ECOSYSTEM_SPECS } from '../ecosystems/registry';
import type { EcosystemId, EcosystemStatusSnapshot, RuntimeStatus } from '../ecosystems/types';
import { StudioCard, StatusPill, type PillTone } from './StudioPrimitives';
import { PlayIcon, RefreshIcon } from './Icons';

export function LoaderMatrixCard({ highlight }: { highlight?: EcosystemId }) {
    const { t } = useTranslation();
    const status = useAppStore((s) => s.ecosystemStatus);
    const setEcosystemStatus = useAppStore((s) => s.setEcosystemStatus);
    const [loading, setLoading] = useState(false);
    const [busyEco, setBusyEco] = useState<string>('');
    const [feedback, setFeedback] = useState<{ tone: 'ok' | 'warn'; text: string } | null>(null);

    const refresh = () => {
        setLoading(true);
        call<EcosystemStatusSnapshot>('ecosystem.status')
            .then((snap) => setEcosystemStatus(snap))
            .catch((err) => setFeedback({ tone: 'warn', text: String(err) }))
            .finally(() => setLoading(false));
    };

    useEffect(() => {
        if (!status) refresh();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    const onToggle = async (eco: EcosystemId, nextEnabled: boolean) => {
        setBusyEco(eco);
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
            setBusyEco('');
        }
    };

    const onLaunch = async (mode: 'vanilla' | 'efmi' | 'bem') => {
        setBusyEco(`launch:${mode}`);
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
            setBusyEco('');
        }
    };

    const pillFor = (rt?: RuntimeStatus): { tone: PillTone; label: string } => {
        if (!rt) return { tone: 'neutral', label: '…' };
        if (rt.ecosystem === 'efmi') {
            return rt.installed
                ? { tone: 'info', label: t('loader.launchMode', '启动时注入') }
                : { tone: 'neutral', label: t('home.missing', '未检测') };
        }
        if (!rt.installed) return { tone: 'neutral', label: t('loader.notInstalled', '未安装') };
        if (rt.enabled) return { tone: 'success', label: t('loader.enabled', '已启用') };
        return { tone: 'warning', label: t('loader.disabled', '已停用') };
    };

    return (
        <StudioCard padding="14px 16px">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10, gap: 8 }}>
                <div>
                    <Text size={400} weight="semibold" style={{ display: 'block' }}>
                        {t('loader.matrixTitle', '三生态加载器与运行时控制')}
                    </Text>
                    <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                        {t('loader.matrixSubtitle', '三套加载器注入语义各自独立，互不覆盖共享代理 DLL')}
                    </Text>
                </div>
                <Button size="small" icon={<RefreshIcon size={13} />} disabled={loading} onClick={refresh}>
                    {t('common.refresh', '刷新')}
                </Button>
            </div>

            {status?.coexistenceWarnings?.includes('eff_and_bem_both_active') ? (
                <StudioCard tone="warn" padding="8px 12px" style={{ marginBottom: 10 }}>
                    <Text size={200}>
                        {t(
                            'loader.coexistenceWarn',
                            '提示：EFF 与 BEM 运行时当前均处于启用状态。两者代理入口不同，但同时替换同一角色模型可能互相覆盖，建议按需只启用一套。',
                        )}
                    </Text>
                </StudioCard>
            ) : null}

            {feedback ? (
                <StudioCard tone={feedback.tone} padding="7px 11px" style={{ marginBottom: 10 }}>
                    <Text size={200}>{feedback.text}</Text>
                </StudioCard>
            ) : null}

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 10 }}>
                {ECOSYSTEM_ORDER.map((eco) => {
                    const spec = ECOSYSTEM_SPECS[eco];
                    const rt = status?.ecosystems?.[eco];
                    const pill = pillFor(rt);
                    const isHighlighted = highlight === eco;
                    return (
                        <div
                            key={eco}
                            style={{
                                border: `1px solid ${isHighlighted ? spec.accentColor + '88' : 'var(--studio-border)'}`,
                                borderRadius: 10,
                                padding: '11px 12px',
                                background: 'var(--studio-card-subtle)',
                                display: 'flex',
                                flexDirection: 'column',
                                gap: 8,
                            }}
                        >
                            <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
                                <span style={{ width: 8, height: 8, borderRadius: '50%', background: spec.accentColor }} />
                                <Text size={300} weight="semibold" style={{ flex: 1 }}>
                                    {spec.shortLabel}
                                </Text>
                                <StatusPill tone={pill.tone}>{pill.label}</StatusPill>
                            </div>

                            <Text size={100} style={{ color: 'var(--studio-text-muted)', minHeight: 30, lineHeight: 1.45 }}>
                                {eco === 'efmi'
                                    ? t('loader.efmiDesc', 'XXMI 启动时注入，无常驻 DLL 开关；通过启动方式区分原版与 EFMI。')
                                    : eco === 'eff'
                                      ? t('loader.effDesc', '仅重命名 plugin/eff.dll，不触碰共享代理 DLL；需重启游戏生效。')
                                      : t('loader.bemDesc', '读写 runtime.ini [CustomModel] 并安全校验 BE 归属的 xinput1_4.dll。')}
                            </Text>

                            <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', marginTop: 'auto' }}>
                                {eco === 'efmi' ? (
                                    <>
                                        <Button
                                            size="small"
                                            appearance="primary"
                                            icon={<PlayIcon size={12} />}
                                            disabled={!rt?.details?.launcherExe || busyEco === 'launch:efmi'}
                                            onClick={() => void onLaunch('efmi')}
                                        >
                                            {t('loader.launchEfmiBtn', 'EFMI 启动')}
                                        </Button>
                                        <Button
                                            size="small"
                                            disabled={!rt?.details?.gameExe || busyEco === 'launch:vanilla'}
                                            onClick={() => void onLaunch('vanilla')}
                                        >
                                            {t('loader.launchVanillaBtn', '原版启动')}
                                        </Button>
                                    </>
                                ) : (
                                    <>
                                        <Switch
                                            checked={Boolean(rt?.enabled)}
                                            disabled={!rt?.installed || busyEco === eco}
                                            label={
                                                busyEco === eco ? (
                                                    <Spinner size="extra-tiny" />
                                                ) : rt?.enabled ? (
                                                    t('loader.enabled', '已启用')
                                                ) : (
                                                    t('loader.disabled', '已停用')
                                                )
                                            }
                                            onChange={(_, data) => void onToggle(eco, data.checked)}
                                        />
                                        {eco === 'bem' && rt?.details?.launcherExe ? (
                                            <Button
                                                size="small"
                                                icon={<PlayIcon size={12} />}
                                                disabled={busyEco === 'launch:bem'}
                                                onClick={() => void onLaunch('bem')}
                                            >
                                                {t('loader.launchBemBtn', '启动 BE')}
                                            </Button>
                                        ) : null}
                                    </>
                                )}
                            </div>
                        </div>
                    );
                })}
            </div>
        </StudioCard>
    );
}
