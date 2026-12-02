/** Left-hand EFMI source mod browser card in the EFF Conversion Workspace. */
import { useTranslation } from 'react-i18next';
import { Button, Input, makeStyles, Text } from '@fluentui/react-components';
import {
  ExternalLinkIcon,
  FolderIcon,
  RefreshIcon,
  SearchIcon,
} from '../../components/Icons';
import { StudioCard } from '../../components/StudioPrimitives';
import type { EfmiModEntry } from './types';

const useStyles = makeStyles({
  leftCard: {
    display: 'flex',
    flexDirection: 'column',
    minHeight: 0,
    height: '100%',
  },
  modList: {
    display: 'flex',
    flexDirection: 'column',
    gap: '3px',
    flex: 1,
    minHeight: 0,
    overflow: 'auto',
    marginTop: '8px',
  },
  modItem: {
    padding: '8px 10px',
    borderRadius: '8px',
    cursor: 'pointer',
    border: '1px solid transparent',
    transition: 'background-color 0.12s ease, border-color 0.12s ease',
    ':hover': {
      backgroundColor: 'var(--studio-card-hover)',
    },
  },
  modItemActive: {
    backgroundColor: 'var(--studio-accent-soft)',
    border: '1px solid var(--studio-accent)',
  },
});

export function EfmiModBrowserCard({
  scanDir,
  scanning,
  filteredMods,
  selectedMod,
  modFilter,
  onChangeModFilter,
  onSelectMod,
  onPickScanRootDir,
  onDetectScanDirs,
  onRefresh,
  onOpenDir,
}: {
  scanDir: string;
  scanning: boolean;
  filteredMods: EfmiModEntry[];
  selectedMod: string;
  modFilter: string;
  onChangeModFilter: (next: string) => void;
  onSelectMod: (path: string) => void;
  onPickScanRootDir: () => void;
  onDetectScanDirs: () => void;
  onRefresh: () => void;
  onOpenDir: (path: string) => void;
}) {
  const styles = useStyles();
  const { t } = useTranslation();

  return (
    <StudioCard padding="12px" className={styles.leftCard}>
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 4,
          marginBottom: 6,
        }}
      >
        <Text weight="semibold" size={300}>
          {t('workspace.efmiList', 'EFMI 模组')} ({filteredMods.length})
        </Text>
        <div style={{ display: 'flex', gap: 4 }}>
          <Button
            size="small"
            icon={<FolderIcon size={13} />}
            onClick={onPickScanRootDir}
            title={t('workspace.pickScanDir', '更改扫描目录')}
          />
          <Button
            size="small"
            icon={<SearchIcon size={13} />}
            onClick={onDetectScanDirs}
            title={t('workspace.detectScanDir', '自动探测 XXMI / EFMI 目录')}
          />
          <Button
            size="small"
            icon={<RefreshIcon size={13} />}
            onClick={onRefresh}
            disabled={scanning}
          />
        </div>
      </div>
      {scanDir ? (
        <div style={{ display: 'flex', alignItems: 'center', gap: 4, marginBottom: 6 }}>
          <Text
            size={100}
            title={scanDir}
            style={{
              color: 'var(--studio-text-muted)',
              flex: 1,
              minWidth: 0,
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
          >
            {scanDir}
          </Text>
          <Button
            size="small"
            appearance="subtle"
            icon={<ExternalLinkIcon size={12} />}
            onClick={() => onOpenDir(scanDir)}
            title={t('deps.openDir', '打开所在目录')}
          />
        </div>
      ) : null}
      <Input
        size="small"
        contentBefore={<SearchIcon size={13} />}
        placeholder={t('workspace.filterMods', '筛选模组…')}
        value={modFilter}
        onChange={(e) => onChangeModFilter(e.target.value)}
        style={{ width: '100%' }}
      />
      <div className={styles.modList}>
        {filteredMods.map((mod) => (
          <div
            key={mod.path}
            className={`${styles.modItem} ${mod.path === selectedMod ? styles.modItemActive : ''}`}
            onClick={() => onSelectMod(mod.path)}
            title={mod.path}
          >
            <Text size={200} weight={mod.path === selectedMod ? 'semibold' : 'regular'}>
              {mod.name}
            </Text>
          </div>
        ))}
        {!scanning && filteredMods.length === 0 ? (
          <Text size={200} style={{ color: 'var(--studio-text-muted)', padding: 8 }}>
            {t('workspace.emptyMods', '未找到 EFMI 模组')}
          </Text>
        ) : null}
      </div>
    </StudioCard>
  );
}
