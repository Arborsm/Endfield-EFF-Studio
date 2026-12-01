/** Inspect results summary: component/draw counts and styled switch table. */
import { useTranslation } from 'react-i18next';
import {
    makeStyles,
    Text,
    Table,
    TableHeader,
    TableRow,
    TableHeaderCell,
    TableBody,
    TableCell,
} from '@fluentui/react-components';
import type { InspectResult } from './types';
import { StatusPill } from '../../components/StudioPrimitives';

const useStyles = makeStyles({
    summary: { display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' },
    tableWrap: {
        maxHeight: '210px',
        overflow: 'auto',
        borderRadius: '8px',
        border: '1px solid var(--studio-border)',
        backgroundColor: 'var(--studio-card-subtle)',
    },
});

export function InspectPanel({ inspect }: { inspect: InspectResult }) {
    const styles = useStyles();
    const { t } = useTranslation();
    const switches = inspect.switches ?? [];

    return (
        <div>
            <div className={styles.summary}>
                <StatusPill tone="neutral">
                    {t('workspace.components', 'Components')}: {inspect.components ?? 0}
                </StatusPill>
                <StatusPill tone="neutral">
                    {t('workspace.draws', 'Draws')}: {inspect.draws ?? 0}
                </StatusPill>
                <StatusPill tone="info">TTL: {inspect.ttl_draws ?? 0}</StatusPill>
                <StatusPill tone="success">
                    {t('workspace.switches', 'Switches')}: {switches.length}
                </StatusPill>
            </div>
            {switches.length > 0 ? (
                <div className={styles.tableWrap} style={{ marginTop: 8 }}>
                    <Table size="extra-small">
                        <TableHeader>
                            <TableRow>
                                <TableHeaderCell>{t('workspace.colVar', '变量')}</TableHeaderCell>
                                <TableHeaderCell>{t('workspace.colKey', '按键')}</TableHeaderCell>
                                <TableHeaderCell>{t('workspace.colValues', '取值')}</TableHeaderCell>
                                <TableHeaderCell>{t('workspace.colDefault', '默认')}</TableHeaderCell>
                                <TableHeaderCell>{t('workspace.colHint', '说明')}</TableHeaderCell>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {switches.map((sw) => (
                                <TableRow key={sw.variable}>
                                    <TableCell>
                                        <Text size={200} weight="semibold">
                                            {sw.label || sw.variable}
                                        </Text>
                                        {sw.label && <div><Text size={100}>{sw.variable}</Text></div>}
                                    </TableCell>
                                    <TableCell>
                                        <StatusPill tone="neutral">{sw.default_eff_key || sw.source_key || '—'}</StatusPill>
                                    </TableCell>
                                    <TableCell>{sw.values.join('/')}</TableCell>
                                    <TableCell>{sw.default_val}</TableCell>
                                    <TableCell>
                                        <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
                                            {sw.hint}
                                        </Text>
                                    </TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </div>
            ) : null}
        </div>
    );
}
