import { describe, expect, it } from 'vitest'
import zhCN from '../../product/locales/zh-CN.json'
import enUS from '../../product/locales/en-US.json'
import { MODULE_DEPENDENCIES, MODULE_ORDER } from '../../core/contracts'

type Tree = Record<string, unknown>
function keys(tree: Tree, prefix = ''): string[] {
  return Object.entries(tree).flatMap(([key, value]) => {
    const full = prefix ? `${prefix}.${key}` : key
    return value && typeof value === 'object' && !Array.isArray(value) ? keys(value as Tree, full) : [full]
  })
}

describe('installer locales', () => {
  it('keeps zh-CN and en-US key sets in sync', () => {
    expect(keys(zhCN as Tree).sort()).toEqual(keys(enUS as Tree).sort())
  })

  it('covers every module dependency label', () => {
    const zh = zhCN as unknown as { modules: { deps: Record<string, string> } }
    for (const moduleId of MODULE_ORDER) {
      for (const dependency of MODULE_DEPENDENCIES[moduleId]) {
        expect(zh.modules.deps[dependency.key], dependency.key).toBeTruthy()
      }
    }
  })
})
