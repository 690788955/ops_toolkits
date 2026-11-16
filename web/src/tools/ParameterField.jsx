import React, {useId, useState} from 'react'
import FileUploadInput from '../FileUploadInput.jsx'
import {parameterHint} from './guidance.js'

// 单个参数输入。
//
// 相比旧版所有字段排成一列，这里把「标签 / 输入 / 说明 / 错误」固定成四行：
// 用户不用猜 placeholder 里那串英文是不是字段名，错误也会贴在对应输入框下面。

export function isYesNoParam(param) {
  const options = Array.isArray(param?.options) ? param.options : []
  return options.length === 2 && options.includes('yes') && options.includes('no')
}

export function parseBoolValue(value) {
  if (typeof value === 'boolean') return value
  const text = String(value ?? '').trim().toLowerCase()
  return text === 'true' || text === 'yes' || text === '1' || text === 'on'
}

function FieldLabel({param, htmlFor, error}) {
  const label = param.description || param.name
  return (
    <label htmlFor={htmlFor}>
      <span className="paramLabel">
        <strong>{label}</strong>
        <span className={`paramBadge ${param.required ? 'required' : 'optional'}`}>{param.required ? '必填' : '可留空'}</span>
        <code className="paramKey">{param.name}</code>
      </span>
    </label>
  )
}

function SwitchField({param, value, onChange, error, disabled, onoff}) {
  const hint = parameterHint(param)
  return (
    <div className={`paramField switch${error ? ' hasError' : ''}`}>
      <div className="switchLabelRow">
        <strong>{param.description || param.name}</strong>
        <code className="paramKey">{param.name}</code>
      </div>
      {onoff ? (
        <label className="switchControl">
          <input type="checkbox" checked={parseBoolValue(value)} disabled={disabled} onChange={event => onChange(event.target.checked)} />
          <span className="switchTrack" aria-hidden="true"><span className="switchThumb" /></span>
          <span className="switchState">{parseBoolValue(value) ? '开启' : '关闭'}</span>
        </label>
      ) : (
        <div className="segmented" role="group" aria-label={param.description || param.name}>
          {(param.options || []).map(option => (
            <button
              key={option}
              type="button"
              className={String(value ?? '') === option ? 'active' : ''}
              disabled={disabled}
              aria-pressed={String(value ?? '') === option}
              onClick={() => onChange(option)}
            >
              {option}
            </button>
          ))}
        </div>
      )}
      {error
        ? <p className="paramError" role="alert">{error}</p>
        : hint.note ? <p className="paramHint">{hint.note}</p> : null}
    </div>
  )
}

function FileField({param, value, onChange, error, disabled}) {
  const hint = parameterHint(param)
  return (
    <div className={`paramField${error ? ' hasError' : ''}`}>
      <FieldLabel param={param} error={error} />
      <FileUploadInput value={value ?? ''} onChange={onChange} disabled={disabled} />
      {hint.note && !error && <p className="paramHint">{hint.note}</p>}
      {error && <p className="paramError" role="alert">{error}</p>}
    </div>
  )
}

export default function ParameterField({param, value, onChange, error, disabled = false, index = 0}) {
  const id = useId()
  const [revealed, setRevealed] = useState(false)
  const hint = parameterHint(param)
  const inputID = `${id}-input`
  const label = param.description || param.name

  if (param.type === 'bool') {
    return <SwitchField param={param} value={value} onChange={onChange} error={error} disabled={disabled} onoff />
  }

  if (isYesNoParam(param)) {
    return <SwitchField param={param} value={value} onChange={onChange} error={error} disabled={disabled} onoff={false} />
  }

  if (param.type === 'file') {
    return <FileField param={param} value={value} onChange={onChange} error={error} disabled={disabled} />
  }

  if (Array.isArray(param.options) && param.options.length > 0) {
    return (
      <div className={`paramField${error ? ' hasError' : ''}`}>
        <FieldLabel param={param} htmlFor={inputID} />
        <select id={inputID} aria-required={param.required || undefined} aria-invalid={error ? 'true' : undefined} value={value ?? ''} disabled={disabled} onChange={event => onChange(event.target.value)}>
          <option value="">{hint.placeholder}</option>
          {param.options.map(option => <option key={option} value={option}>{option || '（空）'}</option>)}
        </select>
        {hint.note && !error && <p className="paramHint">{hint.note}</p>}
        {error && <p className="paramError" role="alert">{error}</p>}
      </div>
    )
  }

  const sensitive = Boolean(param.sensitive)
  return (
    <div className={`paramField${error ? ' hasError' : ''}`}>
      <FieldLabel param={param} htmlFor={inputID} />
      <div className={sensitive ? 'paramInputRow' : undefined}>
        <input
          id={inputID}
          type={sensitive && !revealed ? 'password' : 'text'}
          autoComplete="off"
          aria-label={label}
          aria-required={param.required || undefined}
          aria-invalid={error ? 'true' : undefined}
          value={value ?? ''}
          disabled={disabled}
          placeholder={hint.placeholder}
          onChange={event => onChange(event.target.value)}
        />
        {sensitive && (
          <button type="button" className="secondary paramReveal" onClick={() => setRevealed(current => !current)} aria-pressed={revealed}>
            {revealed ? '隐藏' : '显示'}
          </button>
        )}
      </div>
      {hint.note && !error && <p className="paramHint">{hint.note}</p>}
      {error && <p className="paramError" role="alert">{error}</p>}
      <span className="paramOrder" aria-hidden="true">{String(index + 1).padStart(2, '0')}</span>
    </div>
  )
}