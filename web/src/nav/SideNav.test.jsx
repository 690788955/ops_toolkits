// @vitest-environment jsdom
import React, {act} from 'react'
import {createRoot} from 'react-dom/client'
import {afterEach, describe, expect, it, vi} from 'vitest'
import SideNav from './SideNav.jsx'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

let mounted = []

afterEach(() => {
  for (const {host, root} of mounted) {
    act(() => root.unmount())
    host.remove()
  }
  mounted = []
})

async function mountNav(overrides = {}) {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const root = createRoot(host)
  mounted.push({host, root})
  const props = {
    activeTab: 'tools',
    onSelectTab: vi.fn(),
    onOpenPlugins: vi.fn(),
    onOpenSsh: vi.fn(),
    onOpenGlobalEnv: vi.fn(),
    onOpenSettings: vi.fn(),
    ...overrides
  }
  await act(async () => { root.render(<SideNav {...props} />) })
  return {host, props}
}

function buttonLabels(buttons) {
  return buttons.map(button => button.querySelector('span')?.textContent)
}

describe('SideNav', () => {
  it('主导航不显示平台设置，其余分区保持原顺序', async () => {
    const {host} = await mountNav()
    const items = [...host.querySelectorAll('.sideNavList .sideNavItem')]
    expect(buttonLabels(items)).toEqual(['工具执行', '工作流', '运行记录', '配置管理'])
    expect(host.querySelector('.sideNavList').textContent).not.toContain('平台设置')
  })

  it('底部四个平台工具保持可见并分别触发原回调', async () => {
    const {host, props} = await mountNav()
    const footer = host.querySelector('.sideNavFooter[aria-label="平台工具"]')
    expect(footer).not.toBeNull()
    const buttons = [...footer.querySelectorAll('.sideNavUtility')]
    expect(buttonLabels(buttons)).toEqual(['操作机', '全局变量', '插件管理', '平台参数'])

    const callbacks = [props.onOpenSsh, props.onOpenGlobalEnv, props.onOpenPlugins, props.onOpenSettings]
    for (let index = 0; index < buttons.length; index += 1) {
      await act(async () => {
        buttons[index].dispatchEvent(new MouseEvent('click', {bubbles: true}))
      })
      expect(callbacks[index]).toHaveBeenCalledTimes(1)
    }
    expect(props.onSelectTab).not.toHaveBeenCalled()
  })
})
