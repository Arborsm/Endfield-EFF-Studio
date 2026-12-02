/** Frontend ecosystem UI registry and asymmetric 3-Tab navigation rules. */
import type { EcosystemId } from './types';

export type SubViewKind = 'overview' | 'convert' | 'queue' | 'library';

export type StaticRoutePath =
  | '/'
  | '/eco/eff/overview'
  | '/eco/eff/library'
  | '/eco/efmi/overview'
  | '/eco/efmi/library'
  | '/eco/bem/overview'
  | '/eco/bem/convert'
  | '/eco/bem/queue'
  | '/eco/bem/library'
  | '/workspace'
  | '/queue'
  | '/library'
  | '/viewer'
  | '/gamebanana'
  | '/deps'
  | '/logs';

export interface EcoNavItem {
  kind: SubViewKind;
  path: StaticRoutePath;
  labelKey: string;
  fallback: string;
}

export interface EcosystemUiSpec {
  id: EcosystemId;
  shortLabel: string;
  nameKey: string;
  fallbackName: string;
  taglineKey: string;
  fallbackTagline: string;
  accentColor: string;
  nav: EcoNavItem[];
}

export const ECOSYSTEM_ORDER: EcosystemId[] = ['efmi', 'eff', 'bem'];

export const ECOSYSTEM_SPECS: Record<EcosystemId, EcosystemUiSpec> = {
  efmi: {
    id: 'efmi',
    shortLabel: 'EFMI',
    nameKey: 'eco.efmi.name',
    fallbackName: 'EFMI (XXMI)',
    taglineKey: 'eco.efmi.tagline',
    fallbackTagline: '原生态源模组管理、XXMI 启动与一键转码入口',
    accentColor: '#38BDF8',
    nav: [
      {
        kind: 'overview',
        path: '/eco/efmi/overview',
        labelKey: 'nav.ecoOverview',
        fallback: '概览与启动',
      },
      {
        kind: 'library',
        path: '/eco/efmi/library',
        labelKey: 'nav.efmiLibrary',
        fallback: 'EFMI 模组管理',
      },
    ],
  },
  eff: {
    id: 'eff',
    shortLabel: 'EFF',
    nameKey: 'eco.eff.name',
    fallbackName: 'EFF',
    taglineKey: 'eco.eff.tagline',
    fallbackTagline: 'Blender 完整重建管线、键位开关与游戏内切换器',
    accentColor: '#F59E0B',
    nav: [
      { kind: 'overview', path: '/', labelKey: 'nav.home', fallback: '概览与运行时' },
      { kind: 'convert', path: '/workspace', labelKey: 'nav.workspace', fallback: '转换工作台' },
      { kind: 'queue', path: '/queue', labelKey: 'nav.queue', fallback: '批量队列' },
      { kind: 'library', path: '/library', labelKey: 'nav.library', fallback: 'EFF 模组库' },
    ],
  },
  bem: {
    id: 'bem',
    shortLabel: 'BEM',
    nameKey: 'eco.bem.name',
    fallbackName: 'BEM (Better Endfield)',
    taglineKey: 'eco.bem.tagline',
    fallbackTagline: '免 Blender 纯 Python 快速转换与 Better Endfield 模组库',
    accentColor: '#A78BFA',
    nav: [
      {
        kind: 'overview',
        path: '/eco/bem/overview',
        labelKey: 'nav.bemOverview',
        fallback: '概览与运行时',
      },
      {
        kind: 'convert',
        path: '/eco/bem/convert',
        labelKey: 'nav.bemConvert',
        fallback: 'BEM 转换',
      },
      { kind: 'queue', path: '/eco/bem/queue', labelKey: 'nav.queue', fallback: '批量队列' },
      {
        kind: 'library',
        path: '/eco/bem/library',
        labelKey: 'nav.bemLibrary',
        fallback: 'BEM 模组库',
      },
    ],
  },
};

export function isEcosystemId(val: unknown): val is EcosystemId {
  return val === 'efmi' || val === 'eff' || val === 'bem';
}

export function isGlobalRoute(pathname: string): boolean {
  return (
    pathname === '/viewer' ||
    pathname.startsWith('/viewer/') ||
    pathname === '/gamebanana' ||
    pathname.startsWith('/gamebanana/') ||
    pathname === '/deps' ||
    pathname === '/logs'
  );
}

/** Infer which ecosystem owns a route, or null for global shared routes. */
export function ecosystemFromPath(pathname: string): EcosystemId | null {
  if (pathname.startsWith('/eco/efmi')) {
    return 'efmi';
  }
  if (pathname.startsWith('/eco/bem')) {
    return 'bem';
  }
  if (
    pathname.startsWith('/eco/eff') ||
    pathname === '/' ||
    pathname === '/workspace' ||
    pathname === '/queue' ||
    pathname === '/library'
  ) {
    return 'eff';
  }
  return null;
}

/** Infer current sub-view kind so switching top-level tabs keeps user in an equivalent view. */
export function subViewFromPath(pathname: string): SubViewKind | null {
  if (pathname === '/' || pathname.endsWith('/overview')) {
    return 'overview';
  }
  if (pathname === '/workspace' || pathname.endsWith('/convert')) {
    return 'convert';
  }
  if (pathname === '/queue' || pathname.endsWith('/queue')) {
    return 'queue';
  }
  if (pathname === '/library' || pathname.endsWith('/library')) {
    return 'library';
  }
  return null;
}

/**
 * Given the user's current route and a target ecosystem tab, return the route
 * to navigate to (or null to stay put on global shared pages like Viewer/GB).
 */
export function resolveRouteForEcosystemSwitch(
  currentPath: string,
  nextEco: EcosystemId,
): StaticRoutePath | null {
  if (isGlobalRoute(currentPath)) {
    return null;
  }
  const spec = ECOSYSTEM_SPECS[nextEco];
  const kind = subViewFromPath(currentPath);
  if (kind) {
    const direct = spec.nav.find((n) => n.kind === kind);
    if (direct) {
      return direct.path;
    }
    if (kind === 'convert' || kind === 'queue') {
      return spec.nav.find((n) => n.kind === 'library')?.path ?? spec.nav[0].path;
    }
  }
  return spec.nav[0].path;
}
