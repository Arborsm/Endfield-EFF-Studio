/** BEM 1.1 option-group, appearance, and BEM 1.5 driver-hotkey preset editor dialog. */
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Button,
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogSurface,
  DialogTitle,
  Input,
  Text,
} from '@fluentui/react-components';
import { StudioSelect } from '../../components/StudioPrimitives';
import { call } from '../../rpc/client';
import type { EcosystemLibraryScanResult } from '../../rpc/schema';
import type {
  AppearanceOption,
  BemDriverMeta,
  BemOptionGroup,
  LibraryItem,
} from './libraryTypes';

function parseKvPairs(raw: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const seg of raw.split('&')) {
    const trimmed = seg.trim();
    if (!trimmed) {
      continue;
    }
    const idx = trimmed.indexOf(':');
    if (idx <= 0) {
      continue;
    }
    out[trimmed.slice(0, idx).trim()] = trimmed.slice(idx + 1).trim();
  }
  return out;
}

function serializeKvPairs(entries: Array<[string, string]>): string {
  return entries
    .filter(([k, v]) => k.trim() !== '' && v.trim() !== '')
    .map(([k, v]) => `${k.trim()}:${v.trim()}`)
    .join('&');
}

export function BemModOptionsDialog({
  target,
  onClose,
  onSaved,
  onError,
}: {
  target: LibraryItem | null;
  onClose: () => void;
  onSaved: (scan?: EcosystemLibraryScanResult) => void;
  onError: (message: string) => void;
}) {
  const { t } = useTranslation();
  const [selectedVal, setSelectedVal] = useState('');
  const [groupSelections, setGroupSelections] = useState<Record<string, string>>({});
  const [driverHotkeys, setDriverHotkeys] = useState<Record<string, string>>({});

  useEffect(() => {
    if (!target) {
      return;
    }
    const groups = (target.meta.option_groups as BemOptionGroup[] | undefined) ?? [];
    const drivers = (target.meta.drivers as BemDriverMeta[] | undefined) ?? [];
    const curRaw = String(
      target.meta.selected_options || target.meta.default_appearance_id || '',
    );
    setSelectedVal(curRaw);

    const parsedOpts = parseKvPairs(curRaw);
    const nextGroups: Record<string, string> = {};
    for (const g of groups) {
      const validChoiceIds = new Set(g.choices.map((c) => c.id));
      const existing = parsedOpts[g.id];
      nextGroups[g.id] =
        existing && validChoiceIds.has(existing)
          ? existing
          : g.default || g.choices[0]?.id || '';
    }
    setGroupSelections(nextGroups);

    const parsedHotkeys = parseKvPairs(String(target.meta.driver_hotkeys || ''));
    const nextHotkeys: Record<string, string> = {};
    for (const d of drivers) {
      nextHotkeys[d.id] = parsedHotkeys[d.id] ?? d.default_hotkey ?? '';
    }
    setDriverHotkeys(nextHotkeys);
  }, [target]);

  if (!target) {
    return null;
  }

  const appearances = (target.meta.appearances as AppearanceOption[] | undefined) ?? [];
  const groups = (target.meta.option_groups as BemOptionGroup[] | undefined) ?? [];
  const drivers = (target.meta.drivers as BemDriverMeta[] | undefined) ?? [];

  const resetOptionDefaults = () => {
    const nextGroups: Record<string, string> = {};
    for (const g of groups) {
      nextGroups[g.id] = g.default || g.choices[0]?.id || '';
    }
    setGroupSelections(nextGroups);
  };

  const savePreset = async () => {
    const payload: {
      packageId: string;
      options?: string;
      appearance?: string;
      driverHotkeys?: string;
    } = { packageId: target.id };

    if (groups.length > 0) {
      payload.options = serializeKvPairs(
        groups.map((g) => [
          g.id,
          groupSelections[g.id] ?? g.default ?? g.choices[0]?.id ?? '',
        ]),
      );
    } else if (appearances.length > 1) {
      payload.appearance = selectedVal;
    }
    if (drivers.length > 0) {
      payload.driverHotkeys = serializeKvPairs(
        drivers.map((d) => [d.id, (driverHotkeys[d.id] ?? '').toUpperCase()]),
      );
    }

    try {
      const res = await call('ecosystem.bem.saveSelection', payload);
      onSaved(res.scan);
    } catch (err) {
      onError(String(err));
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(_ev, d) => {
        if (!d.open) {
          onClose();
        }
      }}
    >
      <DialogSurface style={{ maxWidth: 520 }}>
        <DialogBody>
          <DialogTitle>{target.name}</DialogTitle>
          <DialogContent>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                {t(
                  'bem.presetHint',
                  '选择保存在 runtime.ini 中的默认外观、选项或快捷键绑定：',
                )}
              </Text>

              {groups.length > 0 ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                    }}
                  >
                    <Text size={200} weight="semibold">
                      {t('bem.optionsSection', 'BEM 选项组')} ({groups.length})
                    </Text>
                    <Button size="small" appearance="subtle" onClick={resetOptionDefaults}>
                      {t('bem.resetDefaults', '恢复默认')}
                    </Button>
                  </div>
                  <div
                    style={{
                      maxHeight: 280,
                      overflowY: 'auto',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 8,
                      paddingRight: 4,
                    }}
                  >
                    {groups.map((grp) => (
                      <div
                        key={grp.id}
                        style={{
                          display: 'grid',
                          gridTemplateColumns: 'minmax(120px, 1fr) minmax(150px, 1.2fr)',
                          alignItems: 'center',
                          gap: 8,
                        }}
                      >
                        <Text
                          size={200}
                          title={grp.id}
                          style={{
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {grp.name || grp.id}
                        </Text>
                        <StudioSelect
                          size="small"
                          value={
                            groupSelections[grp.id] ??
                            grp.default ??
                            grp.choices[0]?.id ??
                            ''
                          }
                          onChange={(val) =>
                            setGroupSelections((prev) => ({ ...prev, [grp.id]: val }))
                          }
                          options={grp.choices.map((c) => ({
                            value: c.id,
                            label: c.name || c.id,
                          }))}
                        />
                      </div>
                    ))}
                  </div>
                </div>
              ) : appearances.length > 1 ? (
                <StudioSelect
                  value={selectedVal}
                  onChange={setSelectedVal}
                  options={appearances.map((a) => ({
                    value: a.id,
                    label: a.name || a.id,
                  }))}
                />
              ) : null}

              {drivers.length > 0 ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <Text size={200} weight="semibold">
                    {t(
                      'bem.driverHotkeysSection',
                      'BEM 1.5 驱动快捷键 (driver_hotkeys)',
                    )}
                  </Text>
                  <div
                    style={{
                      maxHeight: 200,
                      overflowY: 'auto',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 8,
                      paddingRight: 4,
                    }}
                  >
                    {drivers.map((drv) => (
                      <div
                        key={drv.id}
                        style={{
                          display: 'grid',
                          gridTemplateColumns: 'minmax(120px, 1fr) 150px',
                          alignItems: 'center',
                          gap: 8,
                        }}
                      >
                        <Text
                          size={200}
                          title={drv.id}
                          style={{
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {drv.name || drv.id}
                        </Text>
                        <Input
                          size="small"
                          value={driverHotkeys[drv.id] ?? ''}
                          placeholder={t('bem.hotkeyPlaceholder', '例如 F7 / CTRL+1')}
                          onChange={(_ev, d) =>
                            setDriverHotkeys((prev) => ({ ...prev, [drv.id]: d.value }))
                          }
                        />
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>
          </DialogContent>
          <DialogActions>
            <Button onClick={onClose}>{t('common.cancel', '取消')}</Button>
            <Button appearance="primary" onClick={() => void savePreset()}>
              {t('common.save', '保存')}
            </Button>
          </DialogActions>
        </DialogBody>
      </DialogSurface>
    </Dialog>
  );
}
