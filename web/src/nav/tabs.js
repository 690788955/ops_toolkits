// 左侧固定菜单的四个分区与 hash 路由的唯一事实来源。
//
// 这里刻意保持「纯函数」：App、导航组件和测试都用同一份映射，
// 新增页面只需要在 TABS 里加一条，菜单与 hash 同步会自动跟随。

export const TABS = [
  {
    id: 'tools',
    label: '工具执行',
    title: '工具执行',
    description: '选一个工具，按步骤填参数，执行结果和实时日志就在这里。',
    icon: 'play'
  },
  {
    id: 'workflows',
    label: '工作流',
    title: '工作流',
    description: '把多个工具节点串成一次编排，这里可以画布编辑、保存与运行。',
    icon: 'flow'
  },
  {
    id: 'runs',
    label: '运行记录',
    title: '运行记录',
    description: '所有工具与工作流的执行历史，待审批的运行也在这里处理。',
    icon: 'history'
  },
  {
    id: 'config',
    label: '配置管理',
    title: '配置管理',
    description: '管理插件配置、工作流配置与全局环境，改动前可查看差异。',
    icon: 'settings'
  },
  {
    id: 'settings',
    label: '平台设置',
    title: '平台设置',
    description: '操作机、全局变量、插件与平台参数集中在这里。',
    icon: 'sliders'
  }
]

export const DEFAULT_TAB = 'tools'

export function isKnownTab(tab) {
  return TABS.some(item => item.id === tab)
}

// hash 形如 #tools、#workflows?run=<id>；未知 hash 一律回落到工具页，
// 避免旧书签或手写链接把页面锁死在空白分区。
export function tabFromHash(hash) {
  const raw = String(hash || '').replace(/^#/, '')
  const [tab] = raw.split('?')
  return isKnownTab(tab) ? tab : DEFAULT_TAB
}

export function tabMeta(tab) {
  return TABS.find(item => item.id === tab) || TABS.find(item => item.id === DEFAULT_TAB)
}

// 工作流深链会把 run ID 带回来，其它分区的 hash 一律写成裸 #tab。
export function hashForTab(tab, linkedRunID = '') {
  if (tab === 'workflows' && linkedRunID) return `#workflows?run=${encodeURIComponent(linkedRunID)}`
  return `#${tab}`
}

// 菜单角标：工具/工作流/配置给出可操作条目数，运行记录只突出待审批数。
export function tabCounts({toolCount = 0, workflowCount = 0, configCount = 0, awaitingCount = 0, hasConfig = true} = {}) {
  return {
    tools: toolCount,
    workflows: workflowCount,
    runs: awaitingCount,
    config: hasConfig ? configCount : 0
  }
}