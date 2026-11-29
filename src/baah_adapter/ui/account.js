const panel = connectPanel()
const byId = id => document.getElementById(id)
const controls = [...document.querySelectorAll('input, select, textarea')]
const labels = [...document.querySelectorAll('[data-label]')]
let state
let info = {}
let scriptId
let updating = false
let savedLocale
let optionsVersion = 0
let labelsVersion = 0

function report(error) {
  byId('error').textContent = error.message
}

function setBusy(busy) {
  updating = busy
  byId('fields').disabled = updating || !state || state.locked || state.busy
}

async function localize() {
  const version = ++labelsVersion
  const keys = labels.map(label => label.dataset.label)
  const { locale, messages } = await panel.translate(keys)
  if (version !== labelsVersion) return
  document.documentElement.lang = locale
  for (const label of labels) label.textContent = messages[label.dataset.label]
}

function updateState(next) {
  state = next
  setBusy(updating)
  const revision = [state.locale, state.i18nRevision].join('/')
  if (savedLocale !== revision) {
    savedLocale = revision
    void localize().catch(report)
  }
}

function readTags(encoded) {
  try {
    const value = JSON.parse(encoded)
    return Array.isArray(value) ? value : []
  } catch {
    // 旧版 Info.Tag 也可能是生成标签失败的错误文本。
    return []
  }
}

function showConfig({ config }) {
  info = config.Info
  for (const control of controls) {
    if (control.id !== 'ConfigName' && control !== document.activeElement) {
      control.value = info[control.id] ?? ''
    }
  }
  replaceNames(
    [...byId('ConfigName').options]
      .filter(option => !option.disabled)
      .map(option => ({ label: option.label, value: option.value })),
    info.ConfigName ?? ''
  )
  const tags = readTags(info.Tag).map(tag => {
    const badge = document.createElement('span')
    badge.textContent = tag.text
    badge.dataset.color = tag.color
    return badge
  })
  byId('tags').replaceChildren(...tags)
  const date = config.Data?.LastProxyDate || ''
  // 代理按东四区游戏日结算；不同系统时区均展示同一个日期。
  byId('LastProxyDate').value = date.includes('T')
    ? new Date(Date.parse(date) + 4 * 3600000).toISOString().slice(0, 10)
    : date
  byId('ProxyTimes').value = String(config.Data?.ProxyTimes ?? 0)
}

async function request(method, path, body) {
  const response = await panel.request(method, path, body)
  if (!response.ok || response.data?.code !== 200) {
    throw new Error(response.data?.message || ('HTTP ' + response.status))
  }
  return response.data
}

function replaceNames(items, selected) {
  const control = byId('ConfigName')
  selected ??= control.value || info.ConfigName || ''
  const options = items.map(item => new Option(item.label, item.value))
  // 保留已保存但文件暂不可用的绑定，避免列表刷新时误选第一份配置。
  if (selected && !items.some(item => item.value === selected)) {
    const missing = new Option(selected, selected)
    missing.disabled = true
    options.unshift(missing)
  }
  control.replaceChildren(byId('config-placeholder'), ...options)
  control.value = selected
}

async function refreshNames() {
  const version = ++optionsVersion
  try {
    const response = await request('GET', '/config-names?scriptId=' + encodeURIComponent(scriptId))
    if (version === optionsVersion) replaceNames(response.data || [])
  } catch (error) {
    if (version === optionsVersion) report(error)
  }
}

async function save(control) {
  const field = control.id
  let value = control.value
  if (field === 'Status') value = value === 'true'
  if (field === 'RemainedDay') value = value === '' ? -1 : Number(value)
  if (field === 'ConfigName' && ![...control.options].some(item => item.value === value && !item.disabled)) {
    control.value = info.ConfigName || ''
    return
  }
  if (!control.reportValidity()) {
    control.value = info[field] ?? ''
    return
  }
  if (value === info[field]) return
  setBusy(true)
  byId('error').textContent = ''
  try {
    const result = await panel.saveConfig([{ group: 'Info', field, value }])
    if (!result.ok) throw new Error(result.message)
    info[field] = value
  } catch (error) {
    control.value = info[field] ?? ''
    report(error)
  } finally {
    setBusy(false)
  }
}

async function generate() {
  setBusy(true)
  byId('error').textContent = ''
  try {
    const { configName } = await request('POST', '/config/create-recommended', { scriptId })
    ++optionsVersion
    const options = byId('ConfigName')
    const existing = [...options.options].find(item => item.value === configName)
    if (existing) {
      existing.disabled = false
    } else {
      options.append(new Option(configName, configName))
    }
    const { messages } = await panel.translate([{ key: 'panel.created', params: { name: configName } }])
    await panel.notify('success', messages['panel.created'])
  } catch (error) {
    report(error)
  } finally {
    setBusy(false)
  }
}

async function start() {
  const context = await panel.getContext()
  scriptId = context.target.scriptId
  panel.onStateChange(updateState)
  panel.onConfigReloaded(showConfig)
  updateState(context)
  showConfig(context)
  for (const control of controls) control.addEventListener('change', () => void save(control))
  byId('ConfigName').addEventListener('focus', refreshNames)
  byId('generate').addEventListener('click', generate)
  await refreshNames()
}

void start().catch(report)
