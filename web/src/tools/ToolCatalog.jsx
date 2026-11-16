import React, {useMemo, useState} from 'react'
import NavIcon from '../nav/icons.jsx'
import {describeToolRisk, INTENTS, toolsForIntent} from './guidance.js'

// 「我想做什么」优先的工具选择区。
//
// 旧版一进来就是 24 个工具 + 40 多个标签，用户要先自己翻译业务需求；
// 这里第一层给了五个场景卡片，第二层才是按分类/关键词筛出的工具列表。

const PAGE_SIZE_OPTIONS = [10, 20, 50]

export function RiskChip({risk, compact = false}) {
  return (
    <span className={`riskChip ${risk.level}${compact ? ' compact' : ''}`} title={risk.hint}>
      <i aria-hidden="true" />
      {risk.label}
    </span>
  )
}

// 场景卡接受的条目是 INTENTS 里的静态定义；可用工具数为 0 时置灰但保留，
// 说明「这个场景需要先装插件」，而不是从页面上凭空消失让人怀疑自己点错了。
function IntentCard({intent, matchedCount, active, onSelect}) {
  return (
    <button
      type="button"
      className={`intentCard${active ? ' active' : ''}${matchedCount === 0 ? ' unavailable' : ''}`}
      aria-pressed={active}
      onClick={() => onSelect(active ? null : intent)}
      title={matchedCount === 0 ? '当前没有匹配这个场景的可用工具' : intent.summary}
    >
      <strong>{intent.title}</strong>
      <p>{intent.summary}</p>
      <small>{matchedCount === 0 ? '当前没有可用工具' : `${matchedCount} 个工具`}</small>
    </button>
  )
}

export default function ToolCatalog({
  tools = [],
  entries = [],
  totalEntries = 0,
  selectedId = '',
  onSelect,
  searchText,
  setSearchText,
  activeTag,
  setActiveTag,
  availableTags = [],
  activeCategory = '',
  categories = [],
  onSelectCategory
}) {
  const [activeIntent, setActiveIntent] = useState(null)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)

  const intentCounts = useMemo(() => {
    const counts = {}
    INTENTS.forEach(intent => { counts[intent.id] = toolsForIntent(intent, tools).length })
    return counts
  }, [tools])

  const intentTools = useMemo(() => {
    if (!activeIntent) return null
    const ids = new Set(toolsForIntent(activeIntent, tools).map(tool => tool.id))
    return ids
  }, [activeIntent, tools])

  const filteredEntries = useMemo(() => {
    if (!intentTools) return entries
    return entries.filter(entry => intentTools.has(entry.id))
  }, [entries, intentTools])

  const totalPages = Math.max(1, Math.ceil(filteredEntries.length / pageSize))
  const safePage = Math.min(page, totalPages)
  const visibleEntries = filteredEntries.slice((safePage - 1) * pageSize, safePage * pageSize)

  function pickIntent(intent) {
    setActiveIntent(intent)
    setPage(1)
    if (intent && onSelectCategory) onSelectCategory(intent.category || '')
  }

  function resetFilters() {
    setActiveIntent(null)
    setSearchText('')
    setActiveTag('')
    setPage(1)
    if (onSelectCategory) onSelectCategory('')
  }

  const filtersActive = Boolean(activeIntent || searchText || activeTag)

  return (
    <section className="catalogCard" aria-labelledby="tool-catalog-title">
      <header className="catalogHeader">
        <div>
          <h2 id="tool-catalog-title">第 1 步 · 选择工具</h2>
          <p>先说你要做什么，再挑具体工具。拿不准就先点只读工具看看状态。</p>
        </div>
        <span className="catalogCount">{filteredEntries.length} / {totalEntries} 个工具</span>
      </header>

      <div className="intentGrid" role="group" aria-label="按场景挑选工具">
        {INTENTS.map(intent => (
          <IntentCard
            key={intent.id}
            intent={intent}
            matchedCount={intentCounts[intent.id]}
            active={activeIntent?.id === intent.id}
            onSelect={pickIntent}
          />
        ))}
      </div>

      <div className="catalogFilters">
        <div className="searchBox">
          <NavIcon name="search" size={16} />
          <input
            value={searchText}
            placeholder="搜索工具名称、说明、ID 或标签"
            aria-label="搜索工具"
            onChange={event => { setSearchText(event.target.value); setPage(1) }}
          />
        </div>
        <select
          className="categorySelect"
          value={activeCategory}
          aria-label="按分类筛选"
          onChange={event => { onSelectCategory?.(event.target.value); setPage(1) }}
        >
          <option value="">全部分类</option>
          {categories.map(category => (
            <option key={category.id} value={category.id} disabled={category.disabled}>
              {category.name || category.id}{category.disabled ? '（已停用）' : ''}
            </option>
          ))}
        </select>
        {filtersActive && (
          <button type="button" className="secondary catalogReset" onClick={resetFilters}>清空筛选</button>
        )}
      </div>

      {availableTags.length > 0 && (
        <div className="tagFilters compact" role="group" aria-label="按标签筛选">
          <button type="button" className={activeTag === '' ? 'tagChip active' : 'tagChip'} onClick={() => { setActiveTag(''); setPage(1) }}>全部</button>
          {availableTags.map(tag => (
            <button key={tag} type="button" className={activeTag === tag ? 'tagChip active' : 'tagChip'} onClick={() => { setActiveTag(tag); setPage(1) }}>{tag}</button>
          ))}
        </div>
      )}

      <ul className="toolList">
        {visibleEntries.map(entry => {
          const risk = describeToolRisk(entry)
          const active = selectedId === entry.id
          return (
            <li key={entry.id}>
              <button
                type="button"
                className={`toolCard${active ? ' active' : ''}`}
                aria-current={active ? 'true' : undefined}
                onClick={() => onSelect(entry)}
              >
                <span className="toolCardHead">
                  <strong>{entry.name || entry.id}</strong>
                  <RiskChip risk={risk} compact />
                </span>
                <span className="toolCardDesc">{entry.description || '暂无说明'}</span>
                <span className="toolCardMeta">
                  <code>{entry.id}</code>
                  <span>{(entry.parameters || []).length === 0 ? '无需参数' : `${(entry.parameters || []).length} 个参数`}</span>
                  {entry.confirm?.required && <span className="toolCardConfirm">执行前需确认</span>}
                </span>
              </button>
            </li>
          )
        })}
        {filteredEntries.length === 0 && (
          <li className="empty">没有匹配的工具。换一个关键词，或点「清空筛选」回到全部工具。</li>
        )}
      </ul>

      {filteredEntries.length > 0 && (
        <footer className="paginationBar">
          <label>
            <span>每页</span>
            <select value={pageSize} onChange={event => { setPageSize(Number(event.target.value)); setPage(1) }}>
              {PAGE_SIZE_OPTIONS.map(size => <option key={size} value={size}>{size}</option>)}
            </select>
          </label>
          <div className="paginationControls">
            <button type="button" className="secondary paginationButton" disabled={safePage <= 1} onClick={() => setPage(current => Math.max(1, current - 1))}>上一页</button>
            <span>{safePage} / {totalPages}</span>
            <button type="button" className="secondary paginationButton" disabled={safePage >= totalPages} onClick={() => setPage(current => Math.min(totalPages, current + 1))}>下一页</button>
          </div>
        </footer>
      )}
    </section>
  )
}