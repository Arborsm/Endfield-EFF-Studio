/** Updates card: app.checkUpdates report with per-module status rows. */
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
    makeStyles,
    tokens,
    Card,
    CardHeader,
    Text,
    Badge,
    Button,
    Spinner,
} from '@fluentui/react-components';
import { call } from '../../rpc/client';

const useStyles = makeStyles({
    rows: { display: 'flex', flexDirection: 'column', gap: '6px', marginTop: '8px' },
    row: { display: 'flex', alignItems: 'center', gap: '8px' },
    name: { width: '180px', flexShrink: 0 },
    versions: { flexGrow: 1, opacity: 0.75 },
});

interface ModuleReport {
    key: string;
    name: string;
    local_version: string;
    remote_version: string;
    has_update: boolean;
    status_text: string;
    url: string;
}

interface UpdateReport {
    modules?: ModuleReport[];
    ok?: boolean;
    error?: string;
}

export function UpdatesCard() {
    const styles = useStyles();
    const { t } = useTranslation();
    const [report, setReport] = useState<UpdateReport | null>(null);
    const [checking, setChecking] = useState(false);
    const [failed, setFailed] = useState('');

    const check = useCallback((force: boolean) => {
        setChecking(true);
        setFailed('');
        call<UpdateReport>('app.checkUpdates', { force })
            .then((result) => setReport(result))
            .catch((err) => setFailed(String(err)))
            .finally(() => setChecking(false));
    }, []);

    useEffect(() => {
        check(false);
    }, [check]);

    const modules = report?.modules ?? [];
    const updates = modules.filter((m) => m.has_update);

    return (
        <Card style={{ marginTop: 16 }}>
            <CardHeader
                header={<Text weight="semibold">{t('home.updates', 'Updates')}</Text>}
                action={
                    <Button size="small" disabled={checking} onClick={() => check(true)}>
                        {checking ? <Spinner size="extra-small" /> : t('home.checkUpdates', 'Check now')}
                    </Button>
                }
            />
            {updates.length > 0 ? (
                <Badge color="warning" style={{ marginBottom: 4 }}>
                    {t('home.updatesAvailable', '{{count}} update(s) available', { count: updates.length })}
                </Badge>
            ) : null}
            <div className={styles.rows}>
                {modules.map((m) => (
                    <div key={m.key} className={styles.row}>
                        <Text size={200} className={styles.name}>{m.name}</Text>
                        <Text size={200} className={styles.versions}>
                            {m.local_version} → {m.remote_version}
                        </Text>
                        <Badge size="small" color={m.has_update ? 'warning' : 'success'}>
                            {m.status_text}
                        </Badge>
                    </div>
                ))}
                {!modules.length && !failed ? (
                    <Text size={200} style={{ opacity: 0.6 }}>
                        {checking ? t('home.checkingUpdates', 'checking…') : t('home.noUpdateData', 'no update data yet')}
                    </Text>
                ) : null}
                {failed ? (
                    <Text size={200} style={{ color: tokens.colorPaletteRedForeground1 }}>{failed.slice(0, 120)}</Text>
                ) : null}
            </div>
        </Card>
    );
}
