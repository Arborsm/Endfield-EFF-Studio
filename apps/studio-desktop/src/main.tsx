import { StrictMode, useEffect } from 'react';
import { createRoot } from 'react-dom/client';
import { RouterProvider } from '@tanstack/react-router';
import { FluentProvider } from '@fluentui/react-components';
import { router } from './router';
import { initRpc } from './rpc/client';
import { bootstrapRpc } from './rpc/events';
import { useAppStore } from './stores/appStore';
import { isDarkMode, resolveTheme, type ThemeMode } from './theme';
import './i18n';
import './styles/studio.css';

function Root() {
    const themeSetting = useAppStore((s) => s.settings.theme) as ThemeMode | undefined;
    const dark = isDarkMode(themeSetting);

    useEffect(() => {
        const root = document.documentElement;
        root.dataset.studioTheme = dark ? 'dark' : 'light';
        root.style.backgroundColor = dark ? '#13161c' : '#f3f5f9';
        root.style.colorScheme = dark ? 'dark' : 'light';
    }, [dark]);

    return (
        <FluentProvider theme={resolveTheme(themeSetting)} style={{ height: '100%' }}>
            <RouterProvider router={router} />
        </FluentProvider>
    );
}

void initRpc().then(() => void bootstrapRpc());

createRoot(document.getElementById('root')!).render(
    <StrictMode>
        <Root />
    </StrictMode>,
);
