/** Keybind editor dialog: reads [KeySwitchN] entries of an EFF package and
 * writes key/label edits back through library.saveSwitches. */
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
    Dialog,
    DialogSurface,
    DialogBody,
    DialogTitle,
    DialogContent,
    DialogActions,
    Button,
    Input,
    Checkbox,
    Table,
    TableHeader,
    TableRow,
    TableHeaderCell,
    TableBody,
    TableCell,
    Text,
} from '@fluentui/react-components';
import { call } from '../../rpc/client';

interface SwitchRow {
    section: string;
    variable?: string;
    key?: string;
    label?: string;
    [key: string]: unknown;
}

interface SwitchData {
    ini_path: string;
    key_switch_enabled: boolean;
    switches: SwitchRow[];
}

export function KeybindEditor({
    entry,
    onClose,
}: {
    entry: { folder_name: string; in_mods: boolean };
    onClose: () => void;
}) {
    const { t } = useTranslation();
    const [data, setData] = useState<SwitchData | null>(null);
    const [edits, setEdits] = useState<Record<string, { key?: string; label?: string }>>({});
    const [enabled, setEnabled] = useState(true);
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState('');

    useEffect(() => {
        call<SwitchData>('library.getSwitches', { folder: entry.folder_name, inMods: entry.in_mods })
            .then((result) => {
                setData(result);
                setEnabled(result.key_switch_enabled);
                const initial: Record<string, { key?: string; label?: string }> = {};
                for (const sw of result.switches) {
                    initial[sw.section] = { key: sw.key ?? '', label: sw.label ?? '' };
                }
                setEdits(initial);
            })
            .catch((err) => setError(String(err)));
    }, [entry]);

    const save = async () => {
        if (!data) return;
        setSaving(true);
        try {
            await call('library.saveSwitches', {
                iniPath: data.ini_path,
                edits,
                keySwitchEnabled: enabled,
            });
            onClose();
        } catch (err) {
            setError(String(err));
        } finally {
            setSaving(false);
        }
    };

    return (
        <Dialog open onOpenChange={(_, d) => !d.open && onClose()}>
            <DialogSurface style={{ maxWidth: 720 }}>
                <DialogBody>
                    <DialogTitle>{t('library.keybinds', 'Keybinds')} — {entry.folder_name}</DialogTitle>
                    <DialogContent>
                        {error ? (
                            <Text style={{ color: 'red' }}>{error.slice(0, 200)}</Text>
                        ) : data == null ? (
                            <Text>…</Text>
                        ) : data.switches.length === 0 ? (
                            <Text>{t('library.noSwitches', 'This package has no key switches.')}</Text>
                        ) : (
                            <>
                                <Checkbox
                                    label="key_switch_enabled"
                                    checked={enabled}
                                    onChange={(_, d) => setEnabled(d.checked === true)}
                                />
                                <Table size="extra-small" style={{ marginTop: 8 }}>
                                    <TableHeader>
                                        <TableRow>
                                            <TableHeaderCell>section</TableHeaderCell>
                                            <TableHeaderCell>key</TableHeaderCell>
                                            <TableHeaderCell>label</TableHeaderCell>
                                        </TableRow>
                                    </TableHeader>
                                    <TableBody>
                                        {data.switches.map((sw) => (
                                            <TableRow key={sw.section}>
                                                <TableCell>{sw.variable || sw.section}</TableCell>
                                                <TableCell>
                                                    <Input
                                                        size="small"
                                                        value={edits[sw.section]?.key ?? ''}
                                                        onChange={(e) =>
                                                            setEdits((cur) => ({
                                                                ...cur,
                                                                [sw.section]: { ...cur[sw.section], key: e.target.value },
                                                            }))
                                                        }
                                                    />
                                                </TableCell>
                                                <TableCell>
                                                    <Input
                                                        size="small"
                                                        value={edits[sw.section]?.label ?? ''}
                                                        onChange={(e) =>
                                                            setEdits((cur) => ({
                                                                ...cur,
                                                                [sw.section]: { ...cur[sw.section], label: e.target.value },
                                                            }))
                                                        }
                                                    />
                                                </TableCell>
                                            </TableRow>
                                        ))}
                                    </TableBody>
                                </Table>
                            </>
                        )}
                    </DialogContent>
                    <DialogActions>
                        <Button appearance="secondary" onClick={onClose}>{t('common.cancel')}</Button>
                        <Button appearance="primary" disabled={!data || saving} onClick={() => void save()}>
                            {t('common.confirm', 'Save')}
                        </Button>
                    </DialogActions>
                </DialogBody>
            </DialogSurface>
        </Dialog>
    );
}
