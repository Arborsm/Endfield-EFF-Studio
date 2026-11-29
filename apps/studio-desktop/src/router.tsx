import { createRouter, createRootRoute, createRoute, Outlet } from '@tanstack/react-router';
import { Shell } from './components/Shell';
import { HomePage } from './pages/home/HomePage';
import { DepsPage } from './pages/deps/DepsPage';
import { LogsPage } from './pages/logs/LogsPage';
import { WorkspacePage } from './pages/workspace/WorkspacePage';
import { QueuePage } from './pages/queue/QueuePage';
import { LibraryPage } from './pages/library/LibraryPage';
import { ViewerPage } from './pages/viewer/ViewerPage';
import { GamebananaPage } from './pages/gamebanana/GamebananaPage';
import { GbDetailPage } from './pages/gamebanana/GbDetailPage';

const rootRoute = createRootRoute({
    component: () => (
        <Shell>
            <Outlet />
        </Shell>
    ),
});

const homeRoute = createRoute({ getParentRoute: () => rootRoute, path: '/', component: HomePage });
const depsRoute = createRoute({ getParentRoute: () => rootRoute, path: '/deps', component: DepsPage });
const workspaceRoute = createRoute({ getParentRoute: () => rootRoute, path: '/workspace', component: WorkspacePage });
const queueRoute = createRoute({ getParentRoute: () => rootRoute, path: '/queue', component: QueuePage });
const libraryRoute = createRoute({ getParentRoute: () => rootRoute, path: '/library', component: LibraryPage });
const viewerRoute = createRoute({ getParentRoute: () => rootRoute, path: '/viewer', component: ViewerPage });
const gamebananaRoute = createRoute({ getParentRoute: () => rootRoute, path: '/gamebanana', component: GamebananaPage });
const gamebananaDetailRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: '/gamebanana/$modId',
    component: GbDetailPage,
    validateSearch: (search: Record<string, unknown>): { model?: string } => ({
        model: typeof search.model === 'string' && search.model ? search.model : undefined,
    }),
});
const logsRoute = createRoute({ getParentRoute: () => rootRoute, path: '/logs', component: LogsPage });

const routeTree = rootRoute.addChildren([homeRoute, workspaceRoute, queueRoute, libraryRoute, viewerRoute, gamebananaRoute, gamebananaDetailRoute, depsRoute, logsRoute]);

export const router = createRouter({ routeTree });

declare module '@tanstack/react-router' {
    interface Register {
        router: typeof router;
    }
}
