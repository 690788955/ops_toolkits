import React, {useEffect, useRef, useState} from 'react'
import NavIcon from '../nav/icons.jsx'
import {sshHostStatusLabel} from '../SshHostsModal.jsx'

// 执行目标选择器：本机 + 操作机可以同时选，选中即并行执行。
//
// 旧实现藏在「执行配置」里的一个下拉里，第一次用的人往往没注意到就点了执行。
// 现在它是第 2 步的独立一栏，摘要一直可见，展开后是勾选列表。

export function summarizeTargets({runLocal = true, runHosts = [], hosts = []} = {}) {
  const hostMap = new Map((hosts || []).map(host => [host.id, host]))
  const selectedNames = (runHosts || []).map(id => hostMap.get(id)?.name || id)
  const lines = []
  if (runLocal) lines.push('本机')
  selectedNames.forEach(name => lines.push(name))
  const summary = lines.length === 0 ? '未选择执行目标' : lines.join(' + ')
  return {summary, selectedNames, empty: lines.length === 0}
}

export default function TargetPicker({
  hosts = [],
  runLocal = true,
  setRunLocal,
  runHosts = [],
  setRunHosts,
  disabled = false,
  onOpenSsh
}) {
  const [open, setOpen] = useState(false)
  const wrapRef = useRef(null)
  const {summary, empty} = summarizeTargets({runLocal, runHosts, hosts})
  const enabledHosts = hosts.filter(host => host.enabled)

  useEffect(() => {
    if (!open) return undefined
    function onOutside(event) {
      if (!wrapRef.current?.contains(event.target)) setOpen(false)
    }
    function onEscape(event) {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onOutside)
    document.addEventListener('keydown', onEscape)
    return () => {
      document.removeEventListener('mousedown', onOutside)
      document.removeEventListener('keydown', onEscape)
    }
  }, [open])

  function toggleHost(id) {
    setRunHosts(current => current.includes(id) ? current.filter(item => item !== id) : [...current, id])
  }

  const offlineSelected = (runHosts || []).some(id => (hosts.find(host => host.id === id)?.status || '') !== 'online')

  return (
    <div className={`targetPicker${empty ? ' needsAttention' : ''}`} ref={wrapRef}>
      <button
        type="button"
        className={open ? 'targetTrigger open' : 'targetTrigger'}
        disabled={disabled}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen(current => !current)}
      >
        <span className="targetTriggerIcon" aria-hidden="true"><NavIcon name="target" /></span>
        <span className="targetTriggerText">
          <strong>{summary}</strong>
          <small>
            {runLocal && runHosts.length === 0 && '在控制台所在机器执行，不会连接远程主机'}
            {!runLocal && runHosts.length === 0 && '请至少选择一个执行目标'}
            {runHosts.length > 0 && `${runLocal ? '本机 + ' : ''}${runHosts.length} 台操作机，将并行执行`}
          </small>
        </span>
        <span className="targetTriggerCaret" aria-hidden="true">{open ? '▴' : '▾'}</span>
      </button>

      {empty && <p className="targetWarning" role="alert">还没有选择执行目标：勾选下方「本机」或至少一台操作机。</p>}
      {!empty && offlineSelected && <p className="targetNotice">部分操作机显示离线，执行时会实时尝试建立连接。</p>}

      {open && (
        <div className="targetPopover" role="dialog" aria-label="选择执行目标">
          <label className={runLocal ? 'targetChoice active' : 'targetChoice'}>
            <input type="checkbox" checked={runLocal} onChange={() => setRunLocal(!runLocal)} />
            <span>
              <strong>本机执行</strong>
              <small>在控制台所在机器运行，可与操作机同时选中并行执行。</small>
            </span>
          </label>
          <div className="targetPopoverHead">
            <span>操作机</span>
            <span>{enabledHosts.length} 台可用 / 共 {hosts.length} 台</span>
          </div>
          {hosts.length === 0 ? (
            <div className="empty small">
              还没有配置操作机。
              {onOpenSsh && <button type="button" className="linkButton" onClick={() => { setOpen(false); onOpenSsh() }}>去添加操作机</button>}
            </div>
          ) : (
            <div className="targetOptionList">
              {hosts.map(host => {
                const checked = runHosts.includes(host.id)
                return (
                  <label key={host.id} className={['targetChoice', checked ? 'active' : '', host.enabled ? '' : 'disabled'].filter(Boolean).join(' ')}>
                    <input type="checkbox" checked={checked} disabled={!host.enabled} onChange={() => toggleHost(host.id)} />
                    <span>
                      <strong>{host.name || host.id}</strong>
                      <small>{host.user}@{host.address}:{host.port} · {sshHostStatusLabel(host.status)}{host.enabled ? '' : ' · 已停用'}</small>
                    </span>
                  </label>
                )
              })}
            </div>
          )}
          <div className="targetPopoverFoot">
            <button type="button" className="secondary" disabled={enabledHosts.length === 0} onClick={() => setRunHosts(enabledHosts.map(host => host.id))}>全选操作机</button>
            <button type="button" className="secondary" disabled={runLocal && runHosts.length === 0} onClick={() => { setRunLocal(true); setRunHosts([]) }}>仅本机</button>
            <button type="button" className="primary" onClick={() => setOpen(false)}>完成</button>
          </div>
        </div>
      )}
    </div>
  )
}