const DEFAULT_GROUPS = [
  {
    key: 'equipment', code: '一、', name: '通用设备',
    children: [
      { key: 'display', code: '1.1', name: '显示设备' },
      { key: 'console-control', code: '1.2', name: '集控设备' },
      { key: 'sound-reinforcement', code: '1.3', name: '扩声设备' },
      { key: 'recording', code: '1.4', name: '录播设备' },
      { key: 'network', code: '1.5', name: '网络设备' },
    ],
  },
  {
    key: 'special-equipment', code: '二、', name: '专用设备',
    children: [
      { key: 'class-sign', code: '2.1', name: '班牌设备' },
      { key: 'access-control', code: '2.2', name: '门禁设备' },
      { key: 'standardized-exam', code: '2.3', name: '标考设备' },
    ],
  },
  { key: 'system-integration', code: '三、', name: '系统集成', children: [] },
  { key: 'furniture', code: '四、', name: '家具', children: [] },
  { key: 'environment', code: '五、', name: '环境建设', children: [] },
]

const GROUP_ALIASES = {
  设备: 'equipment', 通用设备: 'equipment', 专用设备: 'special-equipment',
  系统集成: 'system-integration', 家具: 'furniture',
  环境设备: 'environment', 环境建设: 'environment', 装修: 'environment',
}
const CHILD_ALIASES = {
  电脑设备: 'computer', 讲台集控: 'console-control', 扩声系统: 'sound-reinforcement',
  录播系统: 'recording', 标考系统: 'standardized-exam',
  '专用设备（班牌、门禁等）': 'special-equipment', 未分类: '',
}
const childLocations = new Map()
for (const group of DEFAULT_GROUPS) for (const child of group.children) {
  CHILD_ALIASES[child.name] = child.key
  childLocations.set(child.key, { group, child })
}
const cleanText = value => String(value || '').trim()
const groupKey = group => GROUP_ALIASES[cleanText(group.name)] || cleanText(group.key)
const childKey = child => CHILD_ALIASES[cleanText(child.name)] ?? cleanText(child.key)

export function cloneDefaultClassroomCategories() {
  return DEFAULT_GROUPS.map(group => ({ ...group, children: group.children.map(child => ({ ...child })) }))
}

export function normalizeClassroomCategories(value) {
  const defaults = cloneDefaultClassroomCategories()
  if (!Array.isArray(value)) return defaults
  const groups = new Map(defaults.map(group => [group.key, group]))
  for (const [groupIndex, rawGroup] of value.entries()) {
    if (!rawGroup || typeof rawGroup !== 'object' || !cleanText(rawGroup.name)) continue
    const key = groupKey(rawGroup) || `group-${groupIndex + 1}`
    let group = groups.get(key)
    if (!group) {
      group = { key, code: cleanText(rawGroup.code), name: cleanText(rawGroup.name), children: [] }
      groups.set(key, group)
    }
    for (const [childIndex, rawChild] of (Array.isArray(rawGroup.children) ? rawGroup.children : []).entries()) {
      if (!rawChild || typeof rawChild !== 'object' || !cleanText(rawChild.name) || cleanText(rawChild.name) === '未分类') continue
      const key = childKey(rawChild) || `category-${groupIndex + 1}-${childIndex + 1}`
      // Retired built-ins must not reappear as custom children in old templates.
      if (group.key === 'equipment' && ['computer', 'special-equipment'].includes(key)) continue
      if (['equipment', 'special-equipment'].includes(group.key) && childLocations.has(key)) continue
      if (!group.children.some(child => child.key === key)) {
        group.children.push({ key, code: cleanText(rawChild.code), name: cleanText(rawChild.name) })
      }
    }
  }
  return [...groups.values()]
}

export function classroomCategoryKey(groupKey, childKey = '') {
  const group = cleanText(groupKey), child = cleanText(childKey)
  return child ? `${group}:${child}` : group
}

export function classroomCategoryAssignment(group, child = null) {
  if (!group) return null
  return { group_key: group.key, group_name: group.name, child_key: child?.key || '', child_name: child?.name || '' }
}

export function isUnassignedClassroomCategory(item, group) {
  const category = fallbackClassroomCategory(item)
  return category.group_key === cleanText(group?.key)
    && (!category.child_key || !(group?.children || []).some(child => child.key === category.child_key))
}

const specialRules = [
  ['class-sign', /班牌/], ['access-control', /门禁|门锁/], ['standardized-exam', /标考/],
]
function sourceText(snapshot, item) {
  const path = Array.isArray(snapshot.category_path) ? snapshot.category_path.join('/')
    : [snapshot.primary_category_name, snapshot.category].filter(Boolean).join('/')
  return { path, source: `${path}/${snapshot.name || item?.product_name || ''}/${snapshot.model || ''}` }
}
function specialCategory(source) {
  const key = specialRules.find(([, pattern]) => pattern.test(source))?.[0]
  const location = childLocations.get(key)
  return classroomCategoryAssignment(DEFAULT_GROUPS[1], location?.child)
}

export function fallbackClassroomCategory(item) {
  const snapshot = item?.snapshot_json || {}
  const { path, source } = sourceText(snapshot, item)
  const saved = snapshot.classroom_category
  if (saved && typeof saved === 'object' && cleanText(saved.group_key)) {
    const key = groupKey({ key: saved.group_key, name: saved.group_name })
    const group = DEFAULT_GROUPS.find(group => group.key === key)
    const child = childKey({ key: saved.child_key, name: saved.child_name })
    if (!group) return {
      group_key: key, group_name: cleanText(saved.group_name),
      child_key: cleanText(saved.child_key), child_name: cleanText(saved.child_name),
    }
    if (['equipment', 'special-equipment'].includes(key)) {
      if (child === 'special-equipment') return specialCategory(source)
      if (key === 'equipment' && child === 'computer') return classroomCategoryAssignment(group)
      const location = childLocations.get(child)
      if (location) return classroomCategoryAssignment(location.group, location.child)
    }
    return { ...classroomCategoryAssignment(group), child_key: child, child_name: child ? cleanText(saved.child_name) : '' }
  }
  if (/家具/.test(path)) return classroomCategoryAssignment(DEFAULT_GROUPS[3])
  if (/装修|配套工程|环境建设|环境设备/.test(path)) return classroomCategoryAssignment(DEFAULT_GROUPS[4])
  if (/线材|附件|安装|调试|服务/.test(path)) return classroomCategoryAssignment(DEFAULT_GROUPS[2])
  if (specialRules.some(([, pattern]) => pattern.test(source)) || /专用设备/.test(path)) return specialCategory(source)
  const rules = [
    ['display', /显示|大屏|投影|电视/], ['console-control', /讲台|中控|集控/],
    ['sound-reinforcement', /扩声|音频|音响|麦克风/], ['recording', /录播/],
    ['network', /网络|交换机|路由器|无线AP|无线接入|无线网|Wi-?Fi/i],
  ]
  const match = rules.find(([, pattern]) => pattern.test(source))?.[0]
  return classroomCategoryAssignment(DEFAULT_GROUPS[0], childLocations.get(match)?.child)
}
