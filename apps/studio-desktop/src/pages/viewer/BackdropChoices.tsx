import { useTranslation } from 'react-i18next';
import { BACKDROP_PRESETS } from './types';

export interface BackdropChoicesProps {
  id: string;
  color: string;
  select: (id: string) => void;
  custom: (color: string) => void;
}

export function BackdropChoices({ id, color, select, custom }: BackdropChoicesProps) {
  const { t } = useTranslation();
  return (
    <div className="wf-swatches">
      {BACKDROP_PRESETS.map((preset) => (
        <button
          type="button"
          key={preset.id}
          aria-pressed={id === preset.id}
          onClick={() => select(preset.id)}
        >
          <span
            className={`wf-swatch wf-swatch-${preset.id}`}
            style={{ backgroundColor: preset.css.startsWith('#') ? preset.css : undefined }}
          >
            {id === preset.id ? '✓' : ''}
          </span>
          {t(preset.labelKey, preset.fallback)}
        </button>
      ))}
      <label className="wf-custom-swatch">
        <span className="wf-swatch">
          {id === 'custom' ? '✓' : ''}
          <input
            type="color"
            aria-label={t('viewer.backdrop.custom')}
            value={color}
            onChange={(event) => custom(event.target.value)}
          />
        </span>
        {t('viewer.backdrop.custom')}
      </label>
    </div>
  );
}
