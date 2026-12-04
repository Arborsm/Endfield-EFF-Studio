/** Shared GameBanana avatar chip and date formatter. */
import { useState } from 'react';
import i18next from 'i18next';

export function fmtGbDate(ts?: number): string {
  if (!ts) {
    return '';
  }
  try {
    const rawLang = (i18next.language || '').trim();
    const locale = rawLang.toLowerCase().startsWith('zh') ? 'zh-CN' : 'en-US';
    return new Date(ts * 1000).toLocaleDateString(locale, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
    });
  } catch {
    return '';
  }
}

/**
 * GB's default avatar (`/static/img/defaults/avatar.gif`) is an ugly X placeholder —
 * show a crisp letter chip instead, and also fall back on image load failure.
 */
export function GbAvatar({
  url,
  name,
  size = 32,
}: {
  url?: string;
  name?: string;
  size?: number;
}) {
  const [failed, setFailed] = useState(false);
  const isDefault = !url || url.includes('/defaults/avatar');
  const letter = (name || '?').trim().charAt(0).toUpperCase() || '?';
  if (isDefault || failed) {
    return (
      <span
        style={{
          width: size,
          height: size,
          borderRadius: '50%',
          flexShrink: 0,
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          backgroundColor: 'var(--studio-accent-soft)',
          color: 'var(--studio-text)',
          fontSize: size * 0.44,
          fontWeight: 700,
        }}
      >
        {letter}
      </span>
    );
  }
  return (
    <img
      src={url}
      alt=""
      referrerPolicy="no-referrer"
      loading="lazy"
      onError={() => setFailed(true)}
      style={{
        width: size,
        height: size,
        borderRadius: '50%',
        objectFit: 'cover',
        flexShrink: 0,
        backgroundColor: 'var(--studio-card-subtle)',
      }}
    />
  );
}
