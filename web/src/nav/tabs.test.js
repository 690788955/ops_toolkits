import {describe, expect, it} from 'vitest'
import {DEFAULT_TAB, TABS, isKnownTab, tabFromHash, tabMeta} from './tabs.js'

describe('主导航分区', () => {
  it('只保留工具执行、工作流、运行记录、配置管理，顺序不变', () => {
    expect(TABS.map(tab => tab.id)).toEqual(['tools', 'workflows', 'runs', 'config'])
    expect(TABS.map(tab => tab.label)).toEqual(['工具执行', '工作流', '运行记录', '配置管理'])
    expect(isKnownTab('settings')).toBe(false)
    expect(tabMeta('settings')).toEqual(TABS[0])
  })

  it('旧平台设置 hash 与其它未知 hash 一样回落到工具执行', () => {
    expect(DEFAULT_TAB).toBe('tools')
    expect(tabFromHash('#settings')).toBe('tools')
    expect(tabFromHash('#settings?from=bookmark')).toBe('tools')
    expect(tabFromHash('#unknown')).toBe('tools')
    expect(tabFromHash('#config')).toBe('config')
  })
})
