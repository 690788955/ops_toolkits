import React, {useEffect, useMemo, useState} from 'react'
import NavIcon from '../nav/icons.jsx'
import ParameterField from './ParameterField.jsx'
import TargetPicker from './TargetPicker.jsx'
import {buildGuidedSteps, describeToolRisk, groupParameters, nextStepHint, validateToolForm} from './guidance.js'

// 第 2 步：告诉用户「这个工具会做什么、该填哪几个、填错会怎样」。
//
// 布局固定为 目标 → 参数 → 执行 三段，步骤条始终在最上面。
// 校验错误既出现在字段下方，也汇总在右下角的执行按钮旁，避免用户滚动来回找。

function StepBar({steps}) {
  return (
    <ol className="stepBar" aria-label="执行步骤">
      {steps.map((step, index) => (
        <li key={step.id} className={`stepBarItem${step.done ? ' done' : ''}${step.errors.length > 0 ? ' invalid' : ''}`}>
          <span className="stepBarIndex" aria-hidden="true">{step.done ? <NavIcon name="check" size={13} /> : index + 1}</span>
          <span className="stepBarText">
            <strong>{step.title}</strong>
            <small>{step.hint}</small>
          </span>
        </li>
      ))}
    </ol>
  )
}

function ToolIntro({tool, risk}) {
  return (
    <section className="toolIntro">
      <div className="toolIntroHead">
        <div>
          <h2>{tool.name || tool.id}</h2>
          <code className="toolIntroId">{tool.id}</code>
        </div>
        <span className={`riskChip ${risk.level}`} title={risk.hint}>
          <i aria-hidden="true" />
          {risk.label}
        </span>
      </div>
      <p className="toolIntroDesc">{tool.description || '这个工具没有写说明，执行前请先确认插件文档。'}</p>
      <dl className="toolFacts">
        <div>
          <dt>执行后会发生什么</dt>
          <dd>{risk.hint}</dd>
        </div>
        {risk.confirmMessage && (
          <div>
            <dt>执行前确认</dt>
            <dd>{risk.confirmMessage}</dd>
          </div>
        )}
        {tool.source?.type === 'plugin' && (
          <div>
            <dt>来源插件</dt>
            <dd>{tool.source.plugin_name || tool.source.plugin_id}{tool.source.plugin_version ? `@${tool.source.plugin_version}` : ''}</dd>
          </div>
        )}
        {tool.execution?.timeout && (
          <div>
            <dt>超时上限</dt>
            <dd>{tool.execution.timeout}</dd>
          </div>
        )}
      </dl>
    </section>
  )
}

function EmptySelection({onClearSelection, emptyToolCount}) {
  if (emptyToolCount === 0) {
    return (
      <section className="card runCard runEmpty">
        <h2>还没有可用工具</h2>
        <p>当前分类下没有找到工具。左侧换成「全部分类」，或先在「插件管理」里导入插件。</p>
      </section>
    )
  }
  return (
    <section className="card runCard runEmpty">
      <h2>第 2 步 · 填写参数</h2>
      <p>从左边选择一个工具后，这里会说明它做什么、每个参数怎么填、执行前要不要确认。</p>
      <ul className="runEmptyHints">
        <li><strong>不确定就先选只读工具</strong><span>标着「只读」的工具不会改动目标机器，适合先看看现状。</span></li>
        <li><strong>参数带「必填」标记</strong><span>没填完时执行按钮会禁用，并在字段下方说明缺什么。</span></li>
        <li><strong>执行目标默认本机</strong><span>需要并发到多台机器时，在第 2 步里额外勾选操作机。</span></li>
      </ul>
      {onClearSelection && <button type="button" className="secondary" onClick={onClearSelection}>清除当前选择</button>}
    </section>
  )
}

export default function ToolRunPanel({
  selected,
  params = {},
  setParams,
  runLocal = true,
  setRunLocal,
  runHosts = [],
  setRunHosts,
  hosts = [],
  onOpenSsh,
  isRunning = false,
  submitAttempted = false,
  onSubmit,
  onCancel,
  isCancelling = false,
  onClearSelection,
  emptyToolCount = 0
}) {
  const [touchedFields, setTouchedFields] = useState(() => ({}))
  const [showAllSwitches, setShowAllSwitches] = useState(false)

  useEffect(() => {
    setTouchedFields({})
    setShowAllSwitches(false)
  }, [selected?.id])

  const risk = useMemo(() => (selected ? describeToolRisk(selected) : null), [selected])
  const errors = useMemo(() => validateToolForm(selected, params), [selected, params])
  const steps = useMemo(() => (selected ? buildGuidedSteps({tool: selected, params, runLocal, runHosts, hosts}) : []), [selected, params, runLocal, runHosts, hosts])
  const groups = useMemo(() => groupParameters(selected?.parameters || []), [selected])
  const hint = nextStepHint({tool: selected, errors, entries: selected ? [selected] : [], hasCatalog: true})

  if (!selected) {
    return <EmptySelection onClearSelection={onClearSelection} emptyToolCount={emptyToolCount} />
  }

  const visibleError = name => (submitAttempted || touchedFields[name] ? errors[name] : '')
  const errorCount = Object.keys(errors).length
  const ready = errorCount === 0 && !isRunning
  const defaultSwitches = groups.switches.filter(param => param.required || String(param.default ?? '').toLowerCase() === 'yes')
  const shownSwitches = showAllSwitches ? groups.switches : defaultSwitches
  const hiddenSwitchCount = groups.switches.length - shownSwitches.length

  function updateParam(name, value) {
    setTouchedFields(current => ({...current, [name]: true}))
    setParams({...params, [name]: value})
  }

  return (
    <section className="card runCard runPanel" aria-labelledby="run-panel-title">
      <header className="runPanelHead">
        <div>
          <span className="stepLabel">第 2 步</span>
          <h2 id="run-panel-title">填写参数</h2>
        </div>
        <button type="button" className="secondary" onClick={onClearSelection}>换一个工具</button>
      </header>

      <StepBar steps={steps} />
      <ToolIntro tool={selected} risk={risk} />
      <p className="runNextHint" role="status">{hint}</p>

      <section className="formSection" aria-labelledby="form-target-title">
        <h3 id="form-target-title">执行目标</h3>
        <TargetPicker
          hosts={hosts}
          runLocal={runLocal}
          setRunLocal={setRunLocal}
          runHosts={runHosts}
          setRunHosts={setRunHosts}
          disabled={isRunning}
          onOpenSsh={onOpenSsh}
        />
      </section>

      <section className="formSection" aria-labelledby="form-params-title">
        <h3 id="form-params-title">参数 <small>{groups.fields.length} 项必填/可填{groups.switches.length > 0 ? `，${groups.switches.length} 个开关` : ''}</small></h3>
        {groups.fields.length === 0 && groups.switches.length === 0 && (
          <p className="empty small">这个工具不需要任何参数，确认执行目标后直接点「开始执行」。</p>
        )}
        <div className="paramList">
          {groups.fields.map((param, index) => (
            <ParameterField
              key={param.name}
              param={param}
              index={index}
              value={params[param.name]}
              onChange={value => updateParam(param.name, value)}
              error={visibleError(param.name)}
              disabled={isRunning}
            />
          ))}
          {shownSwitches.map((param, index) => (
            <ParameterField
              key={param.name}
              param={param}
              index={groups.fields.length + index}
              value={params[param.name]}
              onChange={value => updateParam(param.name, value)}
              error={visibleError(param.name)}
              disabled={isRunning}
            />
          ))}
        </div>
        {groups.switches.length > 0 && (
          <div className="switchToggleRow">
            <button type="button" className="linkButton" onClick={() => setShowAllSwitches(value => !value)} aria-expanded={showAllSwitches}>
              {showAllSwitches ? '只看默认开启的开关' : `显示全部 ${groups.switches.length} 个开关`}
            </button>
            {!showAllSwitches && <small>按默认值展示，其余 {hiddenSwitchCount} 个开关展开后可改。</small>}
          </div>
        )}
      </section>

      {risk.hasConfirm && (
        <div className="confirmNotice" role="note">
          <NavIcon name="shield" size={16} />
          <span>执行前浏览器会弹出二次确认：{risk.confirmMessage || '该操作会改变目标机器，确认继续吗？'}</span>
        </div>
      )}

      <footer className="runPanelFoot">
        <div className="runPanelFootText">
          {errorCount > 0
            ? <span className="runPanelErrors" role="alert">还有 {errorCount} 项需要补充：{Object.values(errors).join(' ')}</span>
            : <span className="runPanelReady">参数已就绪，点右侧按钮开始执行。</span>}
        </div>
        <div className="runPanelActions">
          {onCancel && (
            <button type="button" className="secondary danger" disabled={isCancelling} onClick={onCancel}>
              {isCancelling ? '取消中...' : '取消执行'}
            </button>
          )}
          <button type="button" className="primary runButton" disabled={!ready} onClick={onSubmit}>
            {isRunning ? '执行中...' : '开始执行'}
          </button>
        </div>
      </footer>
    </section>
  )
}