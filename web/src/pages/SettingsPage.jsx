import React from 'react'
import NavIcon from '../nav/icons.jsx'

// 平台设置页：把原来只在侧栏底部或弹窗里能点到的东西摊成卡片。
//
// 每张卡都写清「点进去能做什么」，新用户不用先猜「操作机」到底是什么。

export function settingsCards({sshData = null, sshError = '', catalog = null, hasConfig = false} = {}) {
  const hosts = Array.isArray(sshData?.hosts) ? sshData.hosts : []
  const enabled = hosts.filter(host => host.enabled).length
  const online = hosts.filter(host => host.enabled && host.status === 'online').length
  const tools = catalog?.tools?.length || 0
  const workflows = catalog?.workflows?.length || 0
  return [
    {
      id: 'ssh',
      icon: 'terminal',
      title: '操作机',
      description: '添加需要远程执行命令的 Linux 主机。工具执行和工作流都能把目标切到这些机器上，多台机器会并行执行。',
      status: sshError ? `状态加载失败：${sshError}` : hosts.length === 0 ? '还没有配置操作机，先加一台再试远程执行' : `在线 ${online} / 可用 ${enabled}（共 ${hosts.length} 台）`,
      action: hosts.length === 0 ? '添加操作机' : '管理操作机'
    },
    {
      id: 'env',
      icon: 'env',
      title: '全局变量',
      description: '插件脚本里会引用的公共变量（例如仓库地址、默认路径）。改这里会同时影响所有引用它的工具。',
      status: '与插件脚本共享，修改前请确认引用范围',
      action: '编辑全局变量'
    },
    {
      id: 'plugins',
      icon: 'settings',
      title: '插件管理',
      description: '导入、启用或停用插件，也可以从市场安装。工具和执行它们的脚本都由插件提供。',
      status: tools > 0 ? `当前 ${tools} 个工具、${workflows} 个工作流` : '还没有加载到工具',
      action: '打开插件管理'
    },
    {
      id: 'platform',
      icon: 'sliders',
      title: '平台参数',
      description: '控制台的运行参数与界面偏好，例如日志字号、运行保留策略等。',
      status: '改动立即生效，不需要重启服务',
      action: '打开平台参数'
    },
    {
      id: 'config',
      icon: 'flow',
      title: '配置管理',
      description: '维护插件配置文件、工作流配置和全局配置版本，改动前可以看差异。',
      status: hasConfig ? '当前有可管理的配置文件' : '当前没有可管理的配置文件',
      action: '前往配置管理',
      disabled: !hasConfig
    }
  ]
}

export default function SettingsPage({catalog, sshData, sshError = '', hasConfig = false, onOpenSsh, onOpenGlobalEnv, onOpenPlugins, onOpenSettings, onOpenConfig}) {
  const cards = settingsCards({sshData, sshError, catalog, hasConfig})
  const handlers = new Map([
    ['ssh', onOpenSsh],
    ['env', onOpenGlobalEnv],
    ['plugins', onOpenPlugins],
    ['platform', onOpenSettings],
    ['config', onOpenConfig]
  ])

  return (
    <section className="settingsPage" aria-labelledby="settings-title">
      <header className="catalogHeader">
        <div>
          <h2 id="settings-title">平台设置</h2>
          <p>这里放的是「平时不常改，但改了会影响所有人」的东西。日常执行请回到「工具执行」。</p>
        </div>
      </header>
      <div className="settingsGrid">
        {cards.map(card => (
          <article key={card.id} className={`settingsCard${card.disabled ? ' disabled' : ''}`}>
            <span className="settingsCardIcon" aria-hidden="true"><NavIcon name={card.icon} size={20} /></span>
            <h3>{card.title}</h3>
            <p>{card.description}</p>
            <small>{card.status}</small>
            <button type="button" className="secondary settingsCardAction" disabled={card.disabled} onClick={handlers.get(card.id)}>
              {card.disabled ? '暂无可配置项' : card.action}
            </button>
          </article>
        ))}
      </div>
      <section className="settingsTip">
        <h3>安全提示</h3>
        <p>标着「会修改目标」的工具执行后会影响线上机器。第一次使用时建议优先选择「只读」工具，确认连接与参数都正常，再做变更。</p>
      </section>
    </section>
  )
}