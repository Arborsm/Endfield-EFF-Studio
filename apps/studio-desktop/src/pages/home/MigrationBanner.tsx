/** First-run migration banner: when the backend fell back to a fresh
 * default data root (no portable inheritance, no launcher config), offer to
 * adopt an existing portable root so dependencies/work/settings carry over. */
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
    makeStyles,
    tokens,
    MessageBar,
    MessageBarBody,
    MessageBarTitle,
    Input,
    Button,
    Text,
} from '@fluentui/react-components';
import { call } from '../../rpc/client';

const useStyles = makeStyles({
    bar: { marginTop: '12px' },
    row: { display: 'flex', gap: '8px', marginTop: '8px', alignItems: 'center' },
});

interface LauncherState {
    dataRoot: string;
    source: string;
    firstRunDone: boolean;
    inherited: Record<string, boolean>;
    frozen: boolean;
}

export function MigrationBanner() {
    const styles = useStyles();
    const { t } = useTranslation();
    const [state, setState] = useState<LauncherState | null>(null);
    const [path, setPath] = useState('');
    const [done, setDone] = useState('');
    const [error, setError] = useState('');
    const [dismissed, setDismissed] = useState(false);

    useEffect(() => {
        call<LauncherState>('app.launcherState')
            .then(setState)
            .catch(() => setState(null));
    }, []);

    if (!state || dismissed) return null;
    // Only relevant when nothing was inherited: portable installs already
    // carry their data, and a configured launcher root is a deliberate choice.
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
            <MessageBar intent="success" className={styles.bar}>
                <MessageBarBody>
                    <MessageBarTitle>{t('home.migrationDoneTitle', 'Data root saved')}</MessageBarTitle>
                    {t('home.migrationDoneBody', 'Restart the application to use {{path}}', { path: done })}
                </MessageBarBody>
            </MessageBar>
        );
    }

    return (
        <MessageBar intent="info" className={styles.bar}>
            <MessageBarBody>
                <MessageBarTitle>{t('home.migrationTitle', 'Fresh data location in use')}</MessageBarTitle>
                <Text size={200}>
                    {t(
                        'home.migrationBody',
                        'No existing data was found. If you used an older portable release, enter its directory to inherit dependencies, settings and outputs.',
                    )}
                </Text>
                <div className={styles.row}>
                    <Input
                        size="small"
                        style={{ width: 380 }}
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
                    <Text size={200} style={{ color: tokens.colorPaletteRedForeground1 }}>{error.slice(0, 140)}</Text>
                ) : null}
            </MessageBarBody>
        </MessageBar>
    );
}
