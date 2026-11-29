import { createRouter, createRootRoute, createRoute, Outlet } from '@tanstack/react-router';
import { Shell } from './components/Shell';
import { HomePage } from './pages/home/HomePage';
import { DepsPage } from './pages/deps/DepsPage';
import { LogsPage } from './pages/logs/LogsPage';

const rootRoute = createRootRoute({
    component: () => (
        <Shell>
            <Outlet />
        </Shell>
    ),
});

const homeRoute = createRoute({ getParentRoute: () => rootRoute, path: '/', component: HomePage });
const depsRoute = createRoute({ getParentRoute: () => rootRoute, path: '/deps', component: DepsPage });
const logsRoute = createRoute({ getParentRoute: () => rootRoute, path: '/logs', component: LogsPage });

const routeTree = rootRoute.addChildren([homeRoute, depsRoute, logsRoute]);

export const router = createRouter({ routeTree });

declare module '@tanstack/react-router' {
    interface Register {
        router: typeof router;
    }
}
