import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { RouterProvider } from '@tanstack/react-router';
import { FluentProvider } from '@fluentui/react-components';
import { router } from './router';
import { initRpc } from './rpc/client';
import { bootstrapRpc } from './rpc/events';
import { useAppStore } from './stores/appStore';
import { resolveTheme, type ThemeMode } from './theme';
import './i18n';

function Root() {
    const themeSetting = useAppStore((s) => s.settings.theme) as ThemeMode | undefined;
    return (
        <FluentProvider theme={resolveTheme(themeSetting)}>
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
