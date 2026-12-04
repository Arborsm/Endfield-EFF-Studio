/** Legacy portable-data notice styled as a StudioCard info strip. */
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button, Text } from '@fluentui/react-components';
import { StudioCard } from '../../components/StudioPrimitives';
import { call } from '../../rpc/client';
import type { LauncherState } from '../../rpc/schema';
import { useAppStore } from '../../stores/appStore';

export function MigrationBanner() {
  const { t } = useTranslation();
  const backendState = useAppStore((s) => s.backendState);
  const [state, setState] = useState<LauncherState | null>(null);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => {
    if (backendState !== 'ready') {
      return;
    }
    call('app.launcherState')
      .then(setState)
      .catch(() => setState(null));
  }, [backendState]);

  if (!state || dismissed) {
    return null;
  }
  const legacyPath = state.suggestedDataRoot || '';
  const hasInheritedData = Object.values(state.inherited ?? {}).some(Boolean);
  if (state.source !== 'default' || !legacyPath || hasInheritedData) {
    return null;
  }

  return (
    <StudioCard tone="info" padding="12px 14px" style={{ marginTop: 10 }}>
      <Text weight="semibold" size={300} style={{ display: 'block', marginBottom: 4 }}>
        {t('home.migrationTitle', 'Legacy portable data detected')}
      </Text>
      <Text size={200} style={{ color: 'var(--studio-text-muted)', display: 'block' }}>
        {t(
          'home.migrationBody',
          'Studio now uses the fixed per-user data directory {{path}}. An older portable data directory was found at {{legacyPath}}; it cannot be adopted as a whole. To reuse large tools, open the Dependencies page and set individual dependency paths instead. Those choices are stored in the current data directory.',
          { path: state.dataRoot, legacyPath },
        )}
      </Text>
      <div style={{ display: 'flex', gap: 8, marginTop: 10, justifyContent: 'flex-end' }}>
        <Button size="small" appearance="subtle" onClick={() => setDismissed(true)}>
          {t('common.dismiss', 'Dismiss')}
        </Button>
      </div>
    </StudioCard>
  );
}
