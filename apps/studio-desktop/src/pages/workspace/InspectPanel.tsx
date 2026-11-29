/** Inspect results summary: component/draw counts and the switch table. */
import { useTranslation } from 'react-i18next';
import {
    makeStyles,
    tokens,
    Text,
    Table,
    TableHeader,
    TableRow,
    TableHeaderCell,
    TableBody,
    TableCell,
} from '@fluentui/react-components';
import type { InspectResult } from './types';

const useStyles = makeStyles({
    summary: { display: 'flex', gap: '16px', flexWrap: 'wrap' },
    tableWrap: {
        maxHeight: '220px',
        overflow: 'auto',
        borderRadius: tokens.borderRadiusMedium,
        border: `1px solid ${tokens.colorNeutralStroke2}`,
    },
});

export function InspectPanel({ inspect }: { inspect: InspectResult }) {
    const styles = useStyles();
    const { t } = useTranslation();
    const switches = inspect.switches ?? [];

    return (
        <div>
            <div className={styles.summary}>
                <Text size={200}>
                    {t('workspace.components', 'Components')}: <strong>{inspect.components ?? 0}</strong>
                </Text>
                <Text size={200}>
                    {t('workspace.draws', 'Draws')}: <strong>{inspect.draws ?? 0}</strong>
                </Text>
                <Text size={200}>
                    TTL: <strong>{inspect.ttl_draws ?? 0}</strong>
                </Text>
                <Text size={200}>
                    {t('workspace.switches', 'Switches')}: <strong>{switches.length}</strong>
                </Text>
            </div>
            {switches.length > 0 ? (
                <div className={styles.tableWrap} style={{ marginTop: 8 }}>
                    <Table size="extra-small">
                        <TableHeader>
                            <TableRow>
                                <TableHeaderCell>variable</TableHeaderCell>
                                <TableHeaderCell>key</TableHeaderCell>
                                <TableHeaderCell>values</TableHeaderCell>
                                <TableHeaderCell>default</TableHeaderCell>
                                <TableHeaderCell>hint</TableHeaderCell>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {switches.map((sw) => (
                                <TableRow key={sw.variable}>
                                    <TableCell>{sw.variable}</TableCell>
                                    <TableCell>{sw.default_eff_key || sw.source_key || '—'}</TableCell>
                                    <TableCell>{sw.values.join('/')}</TableCell>
                                    <TableCell>{sw.default_val}</TableCell>
                                    <TableCell>
                                        <Text size={100} style={{ opacity: 0.7 }}>{sw.hint}</Text>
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
