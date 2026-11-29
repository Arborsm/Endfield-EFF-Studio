/** Home: environment summary from env.probe, backend info, shortcuts. */
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from '@tanstack/react-router';
import {
    makeStyles,

    Card,
    CardHeader,
    Text,
    Badge,
    Button,
    Spinner,
} from '@fluentui/react-components';
import { call } from '../../rpc/client';
import { UpdatesCard } from './UpdatesCard';
import { MigrationBanner } from './MigrationBanner';
import { useAppStore } from '../../stores/appStore';

const useStyles = makeStyles({
    grid: {
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 1fr))',
        gap: '12px',
        marginTop: '16px',
    },
    card: { minHeight: '88px' },
    row: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' },
    meta: { marginTop: '24px', display: 'flex', flexDirection: 'column', gap: '4px' },
});

type EnvInfo = Record<string, Record<string, unknown> & { ok?: boolean }>;

const COMPONENT_KEYS: Array<[string, string]> = [
    ['blender', 'home.blender'],
    ['eff_addon', 'home.addon'],
    ['shared_tools', 'home.sharedTools'],
    ['animestudio', 'home.animeStudio'],
    ['game_dir', 'home.gameDir'],
];

export function HomePage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const navigate = useNavigate();
    const info = useAppStore((s) => s.info);
    const [env, setEnv] = useState<EnvInfo | null>(null);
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
        return () => {
            cancelled = true;
        };
    }, []);

    return (
        <div>
            <Text as="h1" size={600} weight="semibold">
                {t('home.title')}
            </Text>
            <div className={styles.grid}>
                {COMPONENT_KEYS.map(([key, labelKey]) => {
                    const entry = env?.[key];
                    const ok = entry?.ok === true;
                    return (
                        <Card key={key} className={styles.card}>
                            <CardHeader
                                header={<Text weight="semibold">{t(labelKey)}</Text>}
                                action={
                                    env == null ? (
                                        failed ? (
                                            <Badge color="danger">{t('home.missing')}</Badge>
                                        ) : (
                                            <Spinner size="extra-small" />
                                        )
                                    ) : (
                                        <Badge color={ok ? 'success' : 'danger'}>
                                            {t(ok ? 'home.ok' : 'home.missing')}
                                        </Badge>
                                    )
                                }
                            />
                            <Text size={200} style={{ opacity: 0.75, wordBreak: 'break-all' }}>
                                {typeof entry?.path === 'string' && entry.path
                                    ? entry.path
                                    : typeof entry?.version === 'string'
                                      ? entry.version
                                      : ' '}
                            </Text>
                        </Card>
                    );
                })}
            </div>
            <div style={{ marginTop: 16 }}>
                <Button appearance="primary" onClick={() => void navigate({ to: '/deps' })}>
                    {t('home.goDeps')}
                </Button>
            </div>
            <MigrationBanner />
            <UpdatesCard />
            {info ? (
                <div className={styles.meta}>
                    <Text size={200}>
                        {t('home.version')}: {info.version} · Python {info.python}
                        {info.frozen ? ' (frozen)' : ' (dev)'}
                    </Text>
                    <Text size={200} style={{ wordBreak: 'break-all', opacity: 0.7 }}>
                        {t('home.dataRoot')}: {info.dataRoot}
                    </Text>
                    <Text size={200} style={{ wordBreak: 'break-all', opacity: 0.7 }}>
                        {t('home.resourceRoot')}: {info.resourceRoot}
                    </Text>
                </div>
            ) : null}
        </div>
    );
}
