/** Card 2 of the EFF Conversion Workspace: essential install/texture options and collapsible advanced flags. */
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Button,
  Checkbox,
  Field,
  Input,
  makeStyles,
  Text,
} from '@fluentui/react-components';
import {
  ChevronDownIcon,
  ChevronRightIcon,
  ExternalLinkIcon,
  FolderIcon,
  SearchIcon,
} from '../../components/Icons';
import { StudioCard, StudioSelect } from '../../components/StudioPrimitives';
import type { ConvertOptions } from './types';

const useStyles = makeStyles({
  essRow: {
    display: 'grid',
    gridTemplateColumns: 'minmax(0, 1fr) 235px',
    gap: '12px',
    alignItems: 'end',
  },
  advGrid: {
    display: 'grid',
    gridTemplateColumns: 'repeat(auto-fill, minmax(175px, 1fr))',
    gap: '6px 14px',
    marginTop: '8px',
  },
});

export function WorkspaceOptionsCard({
  options,
  settings,
  onPatchOptions,
  onDetectInstall,
  onPickDirectory,
  onOpenDir,
}: {
  options: ConvertOptions;
  settings: Record<string, unknown>;
  onPatchOptions: (patch: Partial<ConvertOptions>) => void;
  onDetectInstall: () => void;
  onPickDirectory: (
    title: string,
    initialDir: string | undefined,
    onPicked: (path: string) => void,
  ) => void;
  onOpenDir: (path: string) => void;
}) {
  const styles = useStyles();
  const { t } = useTranslation();
  const [advOpen, setAdvOpen] = useState(false);

  const lodSet = useMemo(() => {
    const parts = String(options.lods || '0,1,2,3')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    return new Set(parts.length ? parts : ['0']);
  }, [options.lods]);

  const toggleLod = (idx: number) => {
    const next = new Set(lodSet);
    const key = String(idx);
    if (next.has(key) && next.size > 1) {
      next.delete(key);
    } else {
      next.add(key);
    }
    const ordered = ['0', '1', '2', '3'].filter((k) => next.has(k));
    onPatchOptions({ lods: ordered.join(',') });
  };

  const advSummary = useMemo(() => {
    const lods = ['0', '1', '2', '3'].filter((k) => lodSet.has(k));
    const lodLabel = `LOD${lods.join(',') || '0'}`;
    const flags: string[] = [];
    if (options.switches !== false) {
      flags.push('Switch');
    }
    if (options.colors !== false) {
      flags.push(t('workspace.summaryColors', '颜色'));
    }
    if (options.ttl !== false) {
      flags.push('TTL');
    }
    if (options.audit) {
      flags.push(t('workspace.summaryAudit', '审计'));
    }
    if (options.physics === 'inherit') {
      flags.push(t('workspace.summaryPhysics', '物理'));
    }
    return `${lodLabel} · ${flags.join('/') || t('workspace.summaryStatic', '仅静态')}`;
  }, [lodSet, options, t]);

  const defaultInstallPlaceholder =
    typeof settings.install_dir === 'string' && settings.install_dir
      ? settings.install_dir
      : t('workspace.installDirPlaceholder', '留空则仅导出到 outputs/exports');
  const defaultOutPlaceholder =
    typeof settings.out_dir === 'string' ? settings.out_dir : '';

  return (
    <StudioCard
      padding="14px 16px"
      style={{ display: 'flex', flexDirection: 'column', gap: 10 }}
    >
      <div className={styles.essRow}>
        <Field label={t('workspace.installDir', '安装目录')}>
          <div style={{ display: 'flex', gap: 5, alignItems: 'center' }}>
            <Input
              size="small"
              style={{ flex: 1 }}
              value={options.installDir ?? ''}
              placeholder={defaultInstallPlaceholder}
              onChange={(e) => onPatchOptions({ installDir: e.target.value })}
            />
            <Button
              size="small"
              icon={<SearchIcon size={13} />}
              onClick={onDetectInstall}
              title={t('workspace.detectInstall', '自动探测游戏 mod_library')}
            />
            <Button
              size="small"
              icon={<FolderIcon size={13} />}
              onClick={() =>
                onPickDirectory(
                  t('workspace.pickInstallTitle', '选择安装目标目录'),
                  options.installDir,
                  (p) => onPatchOptions({ installDir: p }),
                )
              }
              title={t('deps.browse', '浏览…')}
            />
            <Button
              size="small"
              icon={<ExternalLinkIcon size={13} />}
              disabled={!options.installDir?.trim()}
              onClick={() => onOpenDir(options.installDir || '')}
              title={t('deps.openDir', '打开所在目录')}
            />
          </div>
        </Field>
        <Field label={t('workspace.textureSize', '纹理尺寸')}>
          <StudioSelect
            size="small"
            value={String(options.maxTextureSize ?? 0)}
            onChange={(val) => onPatchOptions({ maxTextureSize: Number(val) })}
            options={[
              { value: '0', label: t('workspace.texOriginal', '保持原尺寸') },
              { value: '4096', label: t('workspace.tex4k', '不超过 4096 (4K)') },
              { value: '-1', label: t('workspace.texHalf', '仅超 2K 贴图减半') },
              { value: '2048', label: t('workspace.tex2k', '不超过 2048 (2K)') },
              { value: '1024', label: t('workspace.tex1k', '不超过 1024 (1K)') },
            ]}
          />
        </Field>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        <Button
          size="small"
          icon={advOpen ? <ChevronDownIcon size={14} /> : <ChevronRightIcon size={14} />}
          onClick={() => setAdvOpen((v) => !v)}
        >
          {t('workspace.advancedOptions', '高级选项')}
        </Button>
        <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
          {advSummary}
        </Text>
      </div>

      {advOpen ? (
        <div style={{ paddingTop: 8, borderTop: '1px solid var(--studio-border)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
            <Text size={200} style={{ color: 'var(--studio-text-muted)', marginRight: 4 }}>
              LODs
            </Text>
            {[0, 1, 2, 3].map((lod) => {
              const active = lodSet.has(String(lod));
              return (
                <Button
                  key={lod}
                  size="small"
                  appearance={active ? 'primary' : 'secondary'}
                  onClick={() => toggleLod(lod)}
                >
                  LOD{lod}
                </Button>
              );
            })}
          </div>

          <div className={styles.advGrid}>
            <Checkbox
              label={t('workspace.optSwitches', '生成按键开关')}
              checked={options.switches !== false}
              onChange={(_ev, d) => onPatchOptions({ switches: d.checked === true })}
            />
            <Checkbox
              label={t('workspace.optColors', '颜色变体')}
              checked={options.colors !== false}
              onChange={(_ev, d) => onPatchOptions({ colors: d.checked === true })}
            />
            <Checkbox
              label={t('workspace.optTtl', 'TTL 透明材质')}
              checked={options.ttl !== false}
              onChange={(_ev, d) => onPatchOptions({ ttl: d.checked === true })}
            />
            <Checkbox
              label={t('workspace.optPhysics', '继承物理骨骼')}
              checked={options.physics === 'inherit'}
              onChange={(_ev, d) =>
                onPatchOptions({ physics: d.checked === true ? 'inherit' : 'off' })
              }
            />
            <Checkbox
              label={t('workspace.optAudit', '导出审计报告')}
              checked={options.audit === true}
              onChange={(_ev, d) => onPatchOptions({ audit: d.checked === true })}
            />
            <Checkbox
              label={t('workspace.optNoDownload', '禁止自动下载')}
              checked={options.allowDownload === false}
              onChange={(_ev, d) => onPatchOptions({ allowDownload: d.checked !== true })}
            />
          </div>

          <div
            className={styles.essRow}
            style={{ gridTemplateColumns: '1fr 1fr', marginTop: 10 }}
          >
            <Field label={t('workspace.outDir', '自定义输出目录 (可选)')}>
              <div style={{ display: 'flex', gap: 5 }}>
                <Input
                  size="small"
                  style={{ flex: 1 }}
                  value={options.out ?? ''}
                  placeholder={defaultOutPlaceholder}
                  onChange={(e) => onPatchOptions({ out: e.target.value || undefined })}
                />
                <Button
                  size="small"
                  icon={<FolderIcon size={13} />}
                  onClick={() =>
                    onPickDirectory(
                      t('workspace.outDir', '自定义输出目录 (可选)'),
                      options.out,
                      (p) => onPatchOptions({ out: p }),
                    )
                  }
                />
              </div>
            </Field>
            <Field label={t('workspace.effDir', '自定义 EFF 源 (可选)')}>
              <div style={{ display: 'flex', gap: 5 }}>
                <Input
                  size="small"
                  style={{ flex: 1 }}
                  value={options.eff ?? ''}
                  onChange={(e) => onPatchOptions({ eff: e.target.value || undefined })}
                />
                <Button
                  size="small"
                  icon={<FolderIcon size={13} />}
                  onClick={() =>
                    onPickDirectory(
                      t('workspace.pickEffDirTitle', '选择官方 .eff 源目录'),
                      options.eff,
                      (p) => onPatchOptions({ eff: p }),
                    )
                  }
                />
              </div>
            </Field>
          </div>
        </div>
      ) : null}
    </StudioCard>
  );
}
