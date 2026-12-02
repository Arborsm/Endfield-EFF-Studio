import { useEffect, useState } from 'react';

export function useViewerPreference<T extends string | boolean | number | null>(
  key: string,
  fallback: T,
) {
  const storageKey = `viewer.preferences.${key}`;
  const [value, setValue] = useState<T>(() => {
    try {
      const raw = localStorage.getItem(storageKey);
      if (raw === null) {
        return fallback;
      }
      const saved: unknown = JSON.parse(raw);
      const matchesType =
        fallback === null
          ? saved === null || typeof saved === 'boolean'
          : typeof saved === typeof fallback;
      return matchesType ? (saved as T) : fallback;
    } catch {
      return fallback;
    }
  });

  useEffect(() => {
    try {
      localStorage.setItem(storageKey, JSON.stringify(value));
    } catch {
      // Storage may be unavailable.
    }
  }, [storageKey, value]);

  return [value, setValue] as const;
}
