/** Per-mod profile editor: character override, physics mode, and per-variable switch overrides. */
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
    makeStyles,
    Text,
    Button,
    Input,
    Field,
    Table,
    TableHeader,
    TableRow,
    TableHeaderCell,
    TableBody,
    TableCell,
} from '@fluentui/react-components';
import { StudioSelect } from '../../components/StudioPrimitives';
import type { InspectResult, ModProfile } from './types';

const useStyles = makeStyles({
    form: { display: 'flex', flexDirection: 'column', gap: '14px', paddingTop: '8px' },
    grid: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px 16px' },
    tableWrap: {
        maxHeight: '42vh',
        overflow: 'auto',
        borderRadius: '8px',
        border: '1px solid var(--studio-border)',
        backgroundColor: 'var(--studio-card-subtle)',
    },
    actions: { display: 'flex', gap: '8px', marginTop: '4px' },
});

interface SwitchOverrideRow {
    key: string;
    label: string;
    defaultValue: string;
}

export function ProfileEditor({
    inspect,
    onSave,
    onCancel,
}: {
    inspect: InspectResult;
    onSave: (profile: ModProfile) => void;
    onCancel: () => void;
}) {
    const styles = useStyles();
    const { t } = useTranslation();
    const existing = inspect.profile ?? {};

    const [character, setCharacter] = useState<string>((existing.character as string) ?? '');
    const [physics, setPhysics] = useState<string>((existing.physics as string) ?? '');

    const initialRows = useMemo(() => {
        const overrides = (existing.switch_overrides ?? {}) as Record<string, Record<string, unknown>>;
        const rows: Record<string, SwitchOverrideRow> = {};
        for (const sw of inspect.switches ?? []) {
            const o = overrides[sw.variable] ?? {};
            rows[sw.variable] = {
                key: (o.key as string) ?? '',
                label: (o.label as string) ?? '',
                defaultValue: o.default != null ? String(o.default) : '',
            };
        }
        return rows;
    }, [inspect, existing]);

    const [rows, setRows] = useState<Record<string, SwitchOverrideRow>>(initialRows);

    const updateRow = (variable: string, patch: Partial<SwitchOverrideRow>) => {
        setRows((current) => ({ ...current, [variable]: { ...current[variable], ...patch } }));
    };

    const save = () => {
        const profile: ModProfile = { ...existing };
        if (character.trim()) profile.character = character.trim();
        else delete profile.character;
        if (physics) profile.physics = physics;
        else delete profile.physics;

        const overrides: Record<string, Record<string, unknown>> = {};
        for (const [variable, row] of Object.entries(rows)) {
            const entry: Record<string, unknown> = {};
            if (row.key.trim()) entry.key = row.key.trim();
            if (row.label.trim()) entry.label = row.label.trim();
            if (row.defaultValue.trim() !== '' && !Number.isNaN(Number(row.defaultValue))) {
                entry.default = Number(row.defaultValue);
            }
            if (Object.keys(entry).length > 0) overrides[variable] = entry;
        }
        if (Object.keys(overrides).length > 0) profile.switch_overrides = overrides;
        else delete profile.switch_overrides;
        onSave(profile);
    };

    return (
        <div className={styles.form}>
            <div className={styles.grid}>
                <Field label={t('workspace.character', 'Character')}>
                    <Input
                        value={character}
                        placeholder={inspect.detected_character ?? ''}
                        onChange={(e) => setCharacter(e.target.value)}
                    />
                </Field>
                <Field label={t('workspace.physicsMode', '物理模式')}>
                    <StudioSelect
                        value={physics}
                        onChange={(val) => setPhysics(val)}
                        options={[
                            { value: '', label: t('workspace.physicsDefault', '管线默认') },
                            { value: 'off', label: t('workspace.physicsOff', '关闭') },
                            { value: 'inherit', label: t('workspace.physicsInherit', '继承角色物理') },
                        ]}
                    />
                </Field>
            </div>

            <Text weight="semibold" size={300}>
                {t('workspace.switchOverrides', '按键与默认值覆盖')}
            </Text>
            <div className={styles.tableWrap}>
                <Table size="extra-small">
                    <TableHeader>
                        <TableRow>
                            <TableHeaderCell>{t('workspace.colVar', '变量')}</TableHeaderCell>
                            <TableHeaderCell>{t('workspace.colKey', '按键')}</TableHeaderCell>
                            <TableHeaderCell>{t('workspace.colLabel', '名称')}</TableHeaderCell>
                            <TableHeaderCell>{t('workspace.colDefault', '默认')}</TableHeaderCell>
                        </TableRow>
                    </TableHeader>
                    <TableBody>
                        {(inspect.switches ?? []).map((sw) => {
                            const row = rows[sw.variable] ?? { key: '', label: '', defaultValue: '' };
                            return (
                                <TableRow key={sw.variable}>
                                    <TableCell>
                                        <Text size={200}>{sw.variable}</Text>
                                    </TableCell>
                                    <TableCell>
                                        <Input
                                            size="small"
                                            value={row.key}
                                            placeholder={sw.default_eff_key ?? ''}
                                            onChange={(e) => updateRow(sw.variable, { key: e.target.value })}
                                        />
                                    </TableCell>
                                    <TableCell>
                                        <Input
                                            size="small"
                                            value={row.label}
                                            onChange={(e) => updateRow(sw.variable, { label: e.target.value })}
                                        />
                                    </TableCell>
                                    <TableCell>
                                        <Input
                                            size="small"
                                            value={row.defaultValue}
                                            placeholder={String(sw.default_val)}
                                            onChange={(e) => updateRow(sw.variable, { defaultValue: e.target.value })}
                                        />
                                    </TableCell>
                                </TableRow>
                            );
                        })}
                    </TableBody>
                </Table>
            </div>

            <div className={styles.actions}>
                <Button appearance="primary" onClick={save}>
                    {t('common.confirm', 'Save')}
                </Button>
                <Button onClick={onCancel}>{t('common.cancel')}</Button>
            </div>
        </div>
    );
}
