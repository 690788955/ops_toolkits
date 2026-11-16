import React from 'react'
import {NavIcon} from './icons.jsx'
import {TABS} from './tabs.js'

// 固定左侧菜单：四个分区 + 底部平台工具。
//
// 之前的首页把「分类」当导航、把「tab」当二级切换，一进来看到两层入口很难判断点哪。
// 现在分区固定在最左，分类只在「工具执行」页里作为筛选，职责不重叠。

export function summarizeSsh(sshData) {
  const hosts = Array.isArray(sshData?.hosts) ? sshData.hosts : []
  const enabled = hosts.filter(host => host.enabled)
  const online = enabled.filter(host => host.status === 'online')
  if (hosts.length === 0) return {total: 0, enabled: 0, online: 0, state: 'empty', text: '未配置'}
  return {
    total: hosts.length,
    enabled: enabled.length,
    online: online.length,
    state: enabled.length === 0 ? 'empty' : online.length === enabled.length ? 'online' : online.length === 0 ? 'offline' : 'partial',
    text: `${online.length}/${enabled.length}`
  }
}

export function SideNav({
  activeTab,
  onSelectTab,
  onOpenPlugins,
  onOpenSsh,
  onOpenGlobalEnv,
  onOpenSettings,
  brandName,
  brandSlogan,
  counts = {},
  awaitingCount = 0,
  sshData = null,
  sshError = ''
}) {
  const ssh = summarizeSsh(sshData)
  const sshTitle = sshError
    ? `操作机状态加载失败：${sshError}`
    : ssh.total > 0
      ? `操作机在线 ${ssh.online}/${ssh.enabled}，点击管理`
      : '还没有配置操作机，点击添加'
  return (
    <aside className="sideNav" aria-label="主导航">
      <div className="sideNavBrand">
        <span className="sideNavMark" aria-hidden="true">OPS</span>
        <div className="sideNavBrandText">
          <strong>{brandName || '运维控制台'}</strong>
          <small>{brandSlogan || '运维自动化框架'}</small>
        </div>
      </div>

      <nav className="sideNavList">
        {TABS.map(tab => {
          const count = counts[tab.id] || 0
          const active = tab.id === activeTab
          const awaiting = tab.id === 'runs' && awaitingCount > 0
          return (
            <button
              key={tab.id}
              type="button"
              className={`sideNavItem${active ? ' active' : ''}`}
              aria-current={active ? 'page' : undefined}
              title={tab.description}
              onClick={() => onSelectTab(tab.id)}
            >
              <NavIcon name={tab.icon} />
              <span>{tab.label}</span>
              {awaiting ? (
                <em className="sideNavBadge alert" aria-label={`${awaitingCount} 条待审批`}>{awaitingCount}</em>
              ) : count > 0 ? (
                <em className="sideNavBadge">{count}</em>
              ) : null}
            </button>
          )
        })}
      </nav>

      <div className="sideNavFooter" role="group" aria-label="平台工具">
        <button type="button" className="sideNavUtility" title={sshTitle} onClick={onOpenSsh}>
          <NavIcon name="terminal" />
          <span>操作机</span>
          <span className="sideNavDotWrap">
            <i className={`sideNavDot ${ssh.state}`} aria-hidden="true" />
            <small>{ssh.text}</small>
          </span>
        </button>
        <button type="button" className="sideNavUtility" title="工具和插件脚本可引用的全局变量" onClick={onOpenGlobalEnv}>
          <NavIcon name="env" />
          <span>全局变量</span>
        </button>
        <button type="button" className="sideNavUtility" title="导入、启用或禁用插件" onClick={onOpenPlugins}>
          <NavIcon name="settings" />
          <span>插件管理</span>
        </button>
        <button type="button" className="sideNavUtility" title="平台参数与界面设置" onClick={onOpenSettings}>
          <NavIcon name="sliders" />
          <span>平台参数</span>
        </button>
      </div>
    </aside>
  )
}

export default SideNav