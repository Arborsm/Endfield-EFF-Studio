import {
    createDarkTheme,
    createLightTheme,
    type BrandVariants,
    type Theme,
} from '@fluentui/react-components';

export type ThemeMode = 'light' | 'dark' | 'auto' | 'system';

const ENDFIELD_BRAND: BrandVariants = {
    10: '#061229',
    20: '#0C214A',
    30: '#12316E',
    40: '#174091',
    50: '#1D4ED8',
    60: '#2259E2',
    70: '#2563EB',
    80: '#3B82F6',
    90: '#60A5FA',
    100: '#93C5FD',
    110: '#BFDBFE',
    120: '#DBEAFE',
    130: '#EFF6FF',
    140: '#F5F9FF',
    150: '#FAFCFF',
    160: '#FFFFFF',
};

const FONT_STACK = '"Segoe UI Variable", "Segoe UI", "Microsoft YaHei UI", system-ui, sans-serif';

export const studioDarkTheme: Theme = {
    ...createDarkTheme(ENDFIELD_BRAND),
    colorNeutralBackground1: '#13161C',
    colorNeutralBackground2: '#1C2029',
    colorNeutralBackground3: '#252A36',
    colorNeutralBackground4: '#141820',
    colorNeutralStroke1: '#2B3140',
    colorNeutralStroke2: '#2B3140',
    colorNeutralForeground1: '#F1F5F9',
    colorNeutralForeground2: '#CBD5E1',
    colorNeutralForeground3: '#8E96A4',
    fontFamilyBase: FONT_STACK,
    borderRadiusMedium: '8px',
    borderRadiusLarge: '10px',
};

export const studioLightTheme: Theme = {
    ...createLightTheme(ENDFIELD_BRAND),
    colorNeutralBackground1: '#F3F5F9',
    colorNeutralBackground2: '#FFFFFF',
    colorNeutralBackground3: '#EEF2F7',
    colorNeutralBackground4: '#E3E7F0',
    colorNeutralStroke1: '#DCE1EB',
    colorNeutralStroke2: '#E3E7F0',
    colorNeutralForeground1: '#111827',
    colorNeutralForeground2: '#334155',
    colorNeutralForeground3: '#525866',
    fontFamilyBase: FONT_STACK,
    borderRadiusMedium: '8px',
    borderRadiusLarge: '10px',
};

export function isDarkMode(mode: ThemeMode | undefined): boolean {
    if (mode === 'light') return false;
    if (mode === 'dark' || mode == null) return true;
    return typeof window !== 'undefined' && window.matchMedia?.('(prefers-color-scheme: dark)').matches;
}

export function resolveTheme(mode: ThemeMode | undefined): Theme {
    return isDarkMode(mode) ? studioDarkTheme : studioLightTheme;
}
