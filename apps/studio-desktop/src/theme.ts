import { webLightTheme, webDarkTheme, type Theme } from '@fluentui/react-components';

export type ThemeMode = 'light' | 'dark' | 'system';

export function resolveTheme(mode: ThemeMode | undefined): Theme {
    const dark =
        mode === 'dark' ||
        ((mode === 'system' || mode == null) &&
            typeof window !== 'undefined' &&
            window.matchMedia?.('(prefers-color-scheme: dark)').matches);
    return dark ? webDarkTheme : webLightTheme;
}

export function isDarkMode(mode: ThemeMode | undefined): boolean {
    return resolveTheme(mode) === webDarkTheme;
}
