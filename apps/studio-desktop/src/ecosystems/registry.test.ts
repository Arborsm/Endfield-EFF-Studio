import { describe, expect, it } from 'vitest';
import {
  ECOSYSTEM_ORDER,
  ECOSYSTEM_SPECS,
  ecosystemFromPath,
  resolveRouteForEcosystemSwitch,
} from './registry';

describe('ecosystem 3-Tab registry', () => {
  it('defines EFMI, EFF, and BEM in order with asymmetric nav', () => {
    expect(ECOSYSTEM_ORDER).toEqual(['efmi', 'eff', 'bem']);
    expect(ECOSYSTEM_SPECS.efmi.nav.map((n) => n.kind)).toEqual(['overview', 'library']);
    expect(ECOSYSTEM_SPECS.eff.nav.map((n) => n.kind)).toEqual([
      'overview',
      'convert',
      'queue',
      'library',
    ]);
    expect(ECOSYSTEM_SPECS.bem.nav.map((n) => n.kind)).toEqual([
      'overview',
      'convert',
      'queue',
      'library',
    ]);
  });

  it('preserves equivalent sub-view when switching between EFF and BEM', () => {
    expect(resolveRouteForEcosystemSwitch('/workspace', 'bem')).toBe('/eco/bem/convert');
    expect(resolveRouteForEcosystemSwitch('/eco/bem/convert', 'eff')).toBe('/workspace');
    expect(resolveRouteForEcosystemSwitch('/library', 'bem')).toBe('/eco/bem/library');
    expect(resolveRouteForEcosystemSwitch('/eco/eff/library', 'bem')).toBe('/eco/bem/library');
    expect(resolveRouteForEcosystemSwitch('/eco/bem/queue', 'eff')).toBe('/queue');
  });

  it('falls back cleanly to EFMI library when leaving convert/queue for EFMI', () => {
    expect(resolveRouteForEcosystemSwitch('/workspace', 'efmi')).toBe('/eco/efmi/library');
    expect(resolveRouteForEcosystemSwitch('/eco/bem/convert', 'efmi')).toBe('/eco/efmi/library');
    expect(resolveRouteForEcosystemSwitch('/queue', 'efmi')).toBe('/eco/efmi/library');
    expect(resolveRouteForEcosystemSwitch('/', 'efmi')).toBe('/eco/efmi/overview');
  });

  it('stays on shared global pages when switching top-level mode tabs', () => {
    expect(resolveRouteForEcosystemSwitch('/viewer', 'bem')).toBeNull();
    expect(resolveRouteForEcosystemSwitch('/gamebanana', 'efmi')).toBeNull();
    expect(resolveRouteForEcosystemSwitch('/gamebanana/12345', 'bem')).toBeNull();
    expect(resolveRouteForEcosystemSwitch('/deps', 'eff')).toBeNull();
    expect(resolveRouteForEcosystemSwitch('/logs', 'efmi')).toBeNull();
  });

  it('identifies route ownership accurately', () => {
    expect(ecosystemFromPath('/eco/efmi/library')).toBe('efmi');
    expect(ecosystemFromPath('/eco/bem/convert')).toBe('bem');
    expect(ecosystemFromPath('/eco/eff/library')).toBe('eff');
    expect(ecosystemFromPath('/workspace')).toBe('eff');
    expect(ecosystemFromPath('/viewer')).toBeNull();
  });
});
