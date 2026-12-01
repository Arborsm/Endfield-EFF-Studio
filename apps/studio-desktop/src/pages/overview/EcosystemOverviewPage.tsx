/** Mode Overview page for EFMI and BEM ecosystems (includes Loader Matrix & quick actions). */
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from '@tanstack/react-router';
import { Button, Text } from '@fluentui/react-components';
import { call } from '../../rpc/client';
import { useAppStore } from '../../stores/appStore';
import { ECOSYSTEM_SPECS } from '../../ecosystems/registry';
import type { EcosystemScanResult } from '../../ecosystems/types';
import { LoaderMatrixCard } from '../../components/LoaderMatrixCard';
import { PageContainer, PageHeader, StatusPill, StudioCard } from '../../components/StudioPrimitives';
import { ConvertIcon, DepsIcon, GlobeIcon, HomeIcon, LibraryIcon, ViewerIcon } from '../../components/Icons';

export function EcosystemOverviewPage({ ecosystem }: { ecosystem: 'efmi' | 'bem' }) {
    const { t } = useTranslation();
    const navigate = useNavigate();
    const status = useAppStore((s) => s.ecosystemStatus?.ecosystems?.[ecosystem]);
    const [scan, setScan] = useState<EcosystemScanResult | null>(null);
    const spec = ECOSYSTEM_SPECS[ecosystem];

    useEffect(() => {
        let cancelled = false;
        call<EcosystemScanResult>('ecosystem.mods.scan', { ecosystem })
            .then((res) => {
                if (!cancelled) setScan(res);
            })
            .catch(() => undefined);
        return () => {
            cancelled = true;
        };
    }, [ecosystem]);

    const libPath = ecosystem === 'efmi' ? '/eco/efmi/library' : '/eco/bem/library';

    return (
        <PageContainer>
            <PageHeader
                title={t(spec.nameKey, spec.fallbackName)}
                icon={<HomeIcon size={20} style={{ color: spec.accentColor }} />}
                badge={
                    <StatusPill tone={status?.enabled ? 'success' : status?.installed ? 'info' : 'warning'}>
                        {status == null
                            ? t('home.checking', '检查中…')
                            : status.enabled
                              ? t('loader.ready', '就绪')
                              : status.installed
                                ? t('loader.disabled', '已停用')
                                : t('loader.notInstalled', '未安装')}
                    </StatusPill>
                }
                actions={
                    <>
                        {ecosystem === 'bem' ? (
                            <Button
                                appearance="primary"
                                icon={<ConvertIcon size={15} />}
                                onClick={() => void navigate({ to: '/eco/bem/convert' as '/' })}
                            >
                                {t('nav.bemConvert', 'BEM 快速转换')}
                            </Button>
                        ) : null}
                        <Button
                            appearance={ecosystem === 'efmi' ? 'primary' : 'secondary'}
                            icon={<LibraryIcon size={15} />}
                            onClick={() => void navigate({ to: libPath as '/' })}
                        >
                            {ecosystem === 'efmi'
                                ? t('nav.efmiLibrary', 'EFMI 模组管理')
                                : t('nav.bemLibrary', 'BEM 模组库')}
                        </Button>
                        <Button icon={<ViewerIcon size={15} />} onClick={() => void navigate({ to: '/viewer' })}>
                            {t('nav.viewer', '3D 查看器')}
                        </Button>
                        <Button icon={<GlobeIcon size={15} />} onClick={() => void navigate({ to: '/gamebanana' })}>
                            {t('nav.gamebanana', 'GameBanana')}
                        </Button>
                    </>
                }
            />

            <Text size={200} style={{ color: 'var(--studio-text-muted)', display: 'block', marginTop: 4, marginBottom: 14 }}>
                {t(spec.taglineKey, spec.fallbackTagline)}
            </Text>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                <LoaderMatrixCard highlight={ecosystem} />

                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 14 }}>
                    <StudioCard padding="14px 16px">
                        <Text size={400} weight="semibold" style={{ display: 'block', marginBottom: 8 }}>
                            {ecosystem === 'efmi'
                                ? t('efmi.overviewModsTitle', 'EFMI 模组状态')
                                : t('bem.overviewModsTitle', 'BEM 模组状态')}
                        </Text>
                        <div style={{ display: 'flex', gap: 18, alignItems: 'baseline', marginBottom: 8 }}>
                            <div>
                                <Text size={600} weight="bold">
                                    {scan?.active_count ?? 0}
                                </Text>
                                <Text size={200} style={{ color: 'var(--studio-text-muted)', marginLeft: 5 }}>
                                    {t('loader.enabled', '已启用')}
                                </Text>
                            </div>
                            <div>
                                <Text size={600} weight="bold">
                                    {scan?.entries?.length ?? 0}
                                </Text>
                                <Text size={200} style={{ color: 'var(--studio-text-muted)', marginLeft: 5 }}>
                                    {t('library.totalMods', '总数')}
                                </Text>
                            </div>
                        </div>
                        <Text size={100} style={{ color: 'var(--studio-text-muted)', wordBreak: 'break-all', display: 'block', marginBottom: 10 }}>
                            {status?.root_path || scan?.dir || t('deps.notConfigured', '尚未配置目录')}
                        </Text>
                        <Button size="small" onClick={() => void navigate({ to: libPath as '/' })}>
                            {t('home.manageMods', '管理模组')}
                        </Button>
                    </StudioCard>

                    <StudioCard padding="14px 16px">
                        <Text size={400} weight="semibold" style={{ display: 'block', marginBottom: 8 }}>
                            {ecosystem === 'efmi'
                                ? t('efmi.overviewTipsTitle', 'EFMI 模式说明')
                                : t('bem.overviewTipsTitle', 'BEM 工具链与优势')}
                        </Text>
                        <Text size={200} style={{ color: 'var(--studio-text-muted)', display: 'block', lineHeight: 1.6, marginBottom: 10 }}>
                            {ecosystem === 'efmi'
                                ? t(
                                      'efmi.overviewTipsBody',
                                      'EFMI 是源模组生态本身，不设转换页。你可以在这里统一启停（DISABLED 前缀）、通过 XXMI 启动、在 3D 查看器直接预览，或一键将任意 EFMI 模组转码到 EFF / BEM。',
                                  )
                                : t(
                                      'bem.overviewTipsBody',
                                      'BEM 转换主路径无需 Blender，直接走纯 Python 缓冲直通与合并骨架 vb2 重映射，秒级生成跨 Windows / Android 的 .bem 替换包。',
                                  )}
                        </Text>
                        <Button size="small" icon={<DepsIcon size={13} />} onClick={() => void navigate({ to: '/deps' })}>
                            {t('home.goDeps', '配置路径与工具')}
                        </Button>
                    </StudioCard>
                </div>
            </div>
        </PageContainer>
    );
}
