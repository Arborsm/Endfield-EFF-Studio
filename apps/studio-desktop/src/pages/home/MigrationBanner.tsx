/** First-run migration banner styled as a StudioCard info strip. */
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Input, Button, Text } from '@fluentui/react-components';
import { call } from '../../rpc/client';
import { useAppStore } from '../../stores/appStore';
import { StudioCard } from '../../components/StudioPrimitives';

interface LauncherState {
    dataRoot: string;
    source: string;
    firstRunDone: boolean;
    inherited: Record<string, boolean>;
    frozen: boolean;
}

export function MigrationBanner() {
    const { t } = useTranslation();
    const backendState = useAppStore((s) => s.backendState);
    const [state, setState] = useState<LauncherState | null>(null);
    const [path, setPath] = useState('');
    const [done, setDone] = useState('');
    const [error, setError] = useState('');
    const [dismissed, setDismissed] = useState(false);

    useEffect(() => {
        if (backendState !== 'ready') return;
        call<LauncherState>('app.launcherState')
            .then(setState)
            .catch(() => setState(null));
    }, [backendState]);

    if (!state || dismissed) return null;
    const hasInheritedData = Object.values(state.inherited ?? {}).some(Boolean);
    const showAdoption = state.source === 'default' && !hasInheritedData;
    if (!showAdoption && !done) return null;

    const adopt = async () => {
        const trimmed = path.trim().replace(/^"|"$/g, '');
        if (!trimmed) return;
        setError('');
        try {
            const result = await call<{ dataRoot: string; requiresRestart: boolean }>(
                'app.setLauncherDataRoot',
                { dataRoot: trimmed },
            );
            setDone(result.dataRoot);
        } catch (err) {
            setError(String(err));
        }
    };

    if (done) {
        return (
            <StudioCard tone="ok" padding="10px 14px" style={{ marginTop: 10 }}>
                <Text weight="semibold" size={300} style={{ display: 'block' }}>
                    {t('home.migrationDoneTitle', 'Data root saved')}
                </Text>
                <Text size={200}>
                    {t('home.migrationDoneBody', 'Restart the application to use {{path}}', { path: done })}
                </Text>
            </StudioCard>
        );
    }

    return (
        <StudioCard tone="info" padding="12px 14px" style={{ marginTop: 10 }}>
            <Text weight="semibold" size={300} style={{ display: 'block', marginBottom: 4 }}>
                {t('home.migrationTitle', 'Fresh data location in use')}
            </Text>
            <Text size={200} style={{ color: 'var(--studio-text-muted)', display: 'block' }}>
                {t(
                    'home.migrationBody',
                    'No existing data was found. If you used an older portable release, enter its directory to inherit dependencies, settings and outputs.',
                )}
            </Text>
            <div style={{ display: 'flex', gap: 8, marginTop: 10, alignItems: 'center', flexWrap: 'wrap' }}>
                <Input
                    size="small"
                    style={{ width: 380, maxWidth: '100%' }}
                    placeholder={t('home.migrationPlaceholder', 'Path to the old portable folder')}
                    value={path}
                    onChange={(e) => setPath(e.target.value)}
                />
                <Button size="small" appearance="primary" disabled={!path.trim()} onClick={() => void adopt()}>
                    {t('home.migrationAdopt', 'Adopt')}
                </Button>
                <Button size="small" appearance="subtle" onClick={() => setDismissed(true)}>
                    {t('common.dismiss', 'Dismiss')}
                </Button>
            </div>
            {error ? (
                <Text size={200} style={{ color: '#F87171', display: 'block', marginTop: 6 }}>
                    {error.slice(0, 140)}
                </Text>
            ) : null}
        </StudioCard>
    );
}
