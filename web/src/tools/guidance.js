// 工具执行页的「怎么填」层：把 catalog 里的参数元数据翻译成
// 目的说明、危险程度、引导步骤、字段提示与校验结果。
//
// 这里刻意不碰 React 与网络：纯函数便于单测，也方便别的页面复用同一套判断。
// 危险程度的判断只看插件声明的元数据（confirm、tags、参数选项、执行入口），
// 不靠工具 id 写死分支——新插件只要按契约声明，页面就会自动给出对应提示。

const WRITE_TAGS = new Set(['push', 'deploy', 'rollback', 'restore', 'restart', 'write', 'uninstall', 'upgrade', 'install', 'delete'])
const READ_TAGS = new Set(['readonly', 'check', 'diff', 'inspect', 'status', 'query', 'report', 'health', 'log'])
const FILLED = value => value !== undefined && value !== null && String(value).trim() !== ''

// 引导手册：第一次打开控制台的人需要的不是「工具列表」，而是先知道自己在做什么。
// 顺序即页面上的步骤顺序；每个场景选中后立即把工具搜出来、把分类切过去。
export const INTENTS = [
  {
    id: 'config',
    title: '下发或更新配置文件',
    summary: '把插件里维护好的配置写到目标机器，写入前可先做一次差异检查。',
    tags: ['config', 'deploy', 'push'],
    category: 'config',
    tools: ['config.deploy.check', 'config.deploy.push', 'config.deploy.rollback'],
    keywords: '配置文件 下发 部署 差异 回滚'
  },
  {
    id: 'docker',
    title: '操作 Docker 容器',
    summary: '进入容器执行命令，或在宿主机上跑脚本、比对文件。',
    tags: ['docker'],
    category: 'docker',
    tools: ['docker.exec.run', 'docker.exec.bash', 'docker.exec.shell'],
    keywords: 'docker 容器 镜像 exec bash'
  },
  {
    id: 'k3s',
    title: '检查或修复 k3s 集群',
    summary: '先看状态与日志定位问题，再重启服务或做 etcd 快照。',
    tags: ['k3s', 'kubectl', 'etcd'],
    category: 'k3s',
    tools: ['k3s.status', 'k3s.diagnose', 'k3s.logs', 'k3s.service', 'k3s.etcd_snapshot'],
    keywords: 'k3s 集群 kubectl etcd 巡检 诊断'
  },
  {
    id: 'helm',
    title: '用 Helm 发布或回滚',
    summary: '查询版本、添加仓库，或安装升级/回滚 release。',
    tags: ['helm', 'chart', 'release'],
    category: 'helm',
    tools: ['k3s.helm_query', 'k3s.helm_deploy', 'k3s.helm_rollback'],
    keywords: 'helm chart release 安装 升级 回滚'
  },
  {
    id: 'system',
    title: '查看本机系统状态',
    summary: 'CPU、内存、磁盘等只读巡检，不改动机器。',
    tags: ['system', 'health', 'resource'],
    category: 'system',
    tools: ['plugin.system-check.info'],
    keywords: '系统 资源 检查 cpu 内存 磁盘'
  }
]

// 工具的能力摘要：危险程度 + 一句话告诉你执行后会发生什么。
export function describeToolRisk(tool) {
  const tags = new Set(tool?.tags || [])
  const params = tool?.parameters || []
  const entry = String(tool?.execution?.entry || '')
  const hasConfirm = Boolean(tool?.confirm?.required)
  const writeParam = params.some(param => Array.isArray(param.options) && param.options.includes('yes') && param.options.includes('no') && String(param.default ?? '').toLowerCase() === 'no')
  const writesScript = /\.(sh|ps1|bash)$/i.test(entry)
  const isWriteTagged = [...tags].some(tag => WRITE_TAGS.has(tag))
  const isReadTagged = [...tags].some(tag => READ_TAGS.has(tag))

  let level = 'safe'
  if (hasConfirm || isWriteTagged) {
    level = 'danger'
  } else if (writesScript || writeParam || tags.has('exec') || tags.has('shell') || (!isReadTagged && params.length > 0)) {
    level = 'caution'
  }

  const labels = {
    safe: { level, label: '只读', hint: '不会修改目标机器上的文件或服务。' },
    caution: { level, label: '会执行命令', hint: '会在目标机器上实际执行脚本或命令，请先确认参数。' },
    danger: { level, label: '会修改目标', hint: '会写入文件、重启服务或改变环境，请务必核对参数。' }
  }
  const base = labels[level]
  return {
    ...base,
    confirmMessage: tool?.confirm?.message || '',
    hasConfirm
  }
}

// 参数分组只依赖参数自身：布尔和 yes/no 选项属于「开关」，其余是需要在目标机器上
// 真实填出来的「路径 / 命令 / 名称」。分组让一长串参数（helm 有 11 个）不再糊成一片。
export function groupParameters(parameters = []) {
  const fields = []
  const switches = []
  parameters.forEach(param => {
    if (isSwitchParam(param)) switches.push(param)
    else fields.push(param)
  })
  return { fields, switches }
}

export function isSwitchParam(param) {
  if (!param) return false
  if (param.type === 'bool') return true
  const options = Array.isArray(param.options) ? param.options : []
  return options.length === 2 && options.includes('yes') && options.includes('no')
}

// 单个字段提示：占位符 + 小字说明 + 是否可省略 + 是否敏感。
export function parameterHint(param) {
  const options = Array.isArray(param.options) ? param.options : []
  const defaultValue = param?.default === undefined || param?.default === null ? '' : String(param.default)
  let placeholder = ''
  if (options.length > 0) placeholder = defaultValue ? `默认 ${defaultValue}` : '请选择'
  else if (param?.type === 'file') placeholder = '选择本机文件上传'
  else if (param?.type === 'bool') placeholder = ''
  else if (param?.sensitive) placeholder = '留空表示不修改'
  else placeholder = `填写${param?.description || param?.name || ''}`

  const notes = []
  if (isSwitchParam(param) && options.length > 0) {
    notes.push(defaultValue ? `默认 ${defaultValue}` : '可选')
  } else if (defaultValue && options.length === 0) {
    notes.push(`默认 ${defaultValue}`)
  }
  if (param?.sensitive) notes.push('可能是敏感值，会在日志中被处理')
  if (!param?.required) notes.push('可留空')
  return {
    placeholder,
    note: notes.join(' · '),
    optional: !param?.required,
    sensitive: Boolean(param?.sensitive)
  }
}

// 内联校验：返回 { paramName: 错误文案 }，页面据此在字段下方直接说明怎么改。
export function validateToolForm(tool, params = {}) {
  const errors = {}
  ;(tool?.parameters || []).forEach(param => {
    const raw = params?.[param.name]
    const value = raw === undefined || raw === null ? '' : String(raw).trim()
    if (param.required && value === '') {
      errors[param.name] = `「${param.description || param.name}」是必填项，请填写后再执行。`
      return
    }
    if (value !== '' && Array.isArray(param.options) && param.options.length > 0 && !param.options.includes(value)) {
      errors[param.name] = `只能从「${param.options.join(' / ')}」中选择。`
      return
    }
    if (value !== '' && param.type === 'file' && !value) {
      errors[param.name] = '文件参数需要先上传或填写路径。'
    }
  })
  return errors
}

// 执行目标校验：本机与操作机至少要选一个。
export function validateTargets({runLocal = true, runHosts = [], hosts = []} = {}) {
  const hostIDs = new Set((hosts || []).map(host => host.id))
  const missingHosts = (runHosts || []).filter(id => !hostIDs.has(id))
  const errors = []
  if (!runLocal && (runHosts || []).length === 0) errors.push('请至少选择一个执行目标：本机或一台操作机。')
  if (missingHosts.length > 0) errors.push(`已选择的操作机不存在：${missingHosts.join('、')}，请重新选择。`)
  return errors
}

// 执行前的三个关卡，页面上以步骤条形式展示，填完一项自动点亮下一项。
export function buildGuidedSteps({tool, params, runLocal = true, runHosts = [], hosts = []} = {}) {
  const fieldErrors = validateToolForm(tool, params)
  const targetErrors = validateTargets({runLocal, runHosts, hosts})
  const fieldTotal = (tool?.parameters || []).length
  const fieldFilled = (tool?.parameters || []).filter(param => FILLED(params?.[param.name])).length
  return [
    {
      id: 'target',
      title: '选择执行目标',
      hint: runLocal && runHosts.length === 0 ? '默认在你的控制台主机执行' : `已选 ${(runLocal ? 1 : 0) + runHosts.length} 个目标`,
      done: targetErrors.length === 0,
      errors: targetErrors
    },
    {
      id: 'params',
      title: fieldTotal === 0 ? '确认无需参数' : '填写参数',
      hint: fieldTotal === 0 ? '这个工具不需要任何参数，直接执行即可' : `已填 ${fieldFilled}/${fieldTotal} 项`,
      done: Object.keys(fieldErrors).length === 0,
      errors: Object.values(fieldErrors)
    },
    {
      id: 'run',
      title: '执行并查看日志',
      hint: tool?.confirm?.required ? `执行前会要求确认：${tool.confirm.message || '该操作需要确认'}` : '结果与实时日志会显示在右侧',
      done: false,
      errors: []
    }
  ]
}

// 从「我想做什么」筛工具：先按场景工具 id，再按标签，最后退回关键词匹配。
export function toolsForIntent(intent, tools = []) {
  if (!intent) return tools
  const ids = new Set(intent.tools || [])
  const primary = tools.filter(tool => ids.has(tool.id))
  if (primary.length > 0) return primary
  const tags = new Set(intent.tags || [])
  const byTag = tools.filter(tool => (tool.tags || []).some(tag => tags.has(tag)))
  if (byTag.length > 0) return byTag
  const keyword = String(intent.keywords || '').split(/\s+/).filter(Boolean)
  if (keyword.length === 0) return tools
  return tools.filter(tool => {
    const haystack = `${tool.name || ''} ${tool.description || ''} ${tool.id || ''}`
    return keyword.some(word => haystack.includes(word))
  })
}

// 页面顶部的「接下来做什么」：空列表、未选工具、还有错误各说各的一句话。
export function nextStepHint({tool, errors = {}, entries = [], hasCatalog = true} = {}) {
  if (!hasCatalog) return '正在加载工具清单…'
  if (entries.length === 0) return '没有匹配的工具：换一个关键词，或点左上角清空筛选。'
  if (!tool) return '先在左侧挑一个工具，右侧会按步骤告诉你要填什么。'
  if (Object.keys(errors).length > 0) return '还有必填项没填完，红框处就是需要补的地方。'
  return '参数已就绪，确认执行目标后点「开始执行」。'
}