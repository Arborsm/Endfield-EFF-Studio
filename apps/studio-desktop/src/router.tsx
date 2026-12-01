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
import { EcosystemOverviewPage } from './pages/overview/EcosystemOverviewPage';
import { UnifiedLibraryView } from './components/UnifiedLibraryView';
import { BemConvertPage } from './pages/bem/BemConvertPage';

const rootRoute = createRootRoute({
    component: () => (
        <Shell>
            <Outlet />
        </Shell>
    ),
});

const homeRoute = createRoute({ getParentRoute: () => rootRoute, path: '/', component: HomePage });
const effOverviewRoute = createRoute({ getParentRoute: () => rootRoute, path: '/eco/eff/overview', component: HomePage });
const efmiOverviewRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: '/eco/efmi/overview',
    component: () => <EcosystemOverviewPage ecosystem="efmi" />,
});
const efmiLibraryRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: '/eco/efmi/library',
    component: () => <UnifiedLibraryView ecosystem="efmi" />,
});
const bemOverviewRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: '/eco/bem/overview',
    component: () => <EcosystemOverviewPage ecosystem="bem" />,
});
const bemConvertRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: '/eco/bem/convert',
    component: BemConvertPage,
});
const bemQueueRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: '/eco/bem/queue',
    component: () => <QueuePage targetEcosystem="bem" />,
});
const bemLibraryRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: '/eco/bem/library',
    component: () => <UnifiedLibraryView ecosystem="bem" />,
});

const depsRoute = createRoute({ getParentRoute: () => rootRoute, path: '/deps', component: DepsPage });
const workspaceRoute = createRoute({ getParentRoute: () => rootRoute, path: '/workspace', component: WorkspacePage });
const queueRoute = createRoute({ getParentRoute: () => rootRoute, path: '/queue', component: () => <QueuePage targetEcosystem="eff" /> });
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

const routeTree = rootRoute.addChildren([
    homeRoute,
    effOverviewRoute,
    efmiOverviewRoute,
    efmiLibraryRoute,
    bemOverviewRoute,
    bemConvertRoute,
    bemQueueRoute,
    bemLibraryRoute,
    workspaceRoute,
    queueRoute,
    libraryRoute,
    viewerRoute,
    gamebananaRoute,
    gamebananaDetailRoute,
    depsRoute,
    logsRoute,
]);

export const router = createRouter({ routeTree });

declare module '@tanstack/react-router' {
    interface Register {
        router: typeof router;
    }
}
