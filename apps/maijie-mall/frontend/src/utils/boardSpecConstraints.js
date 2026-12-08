const compact = value => String(value || '').replace(/\s+/g, '')
const commodityName = value => compact(value).replace(/[（(]上架中[，,]非终版[）)]$/, '')
const dimension = value => compact(value).toLowerCase().replace(/[×x＊]/g, '*')

// These are business relationships, independent of which standard products
// currently exist. An otherwise valid combination may still be a custom order.
const screenBoardSizes = {
  大屏配套板: { 86: ['2m*1.2m'], 98: ['2.2m*1.4m'] },
  幕布配套板: {
    120: ['1.8m*1.2m'],
    150: ['2m*1.2m'],
    180: ['2m*1.2m'],
  },
  LED配套板: { 136: ['90寸'], 163: ['96寸'], 190: ['101寸'], 244: ['112寸'], 298: ['123寸'] },
}

export function boardScreenConstraint(commodity, groups) {
  if (![commodity?.shortName, commodity?.name].map(commodityName).includes('大屏配套板')) return null
  const source = ['大屏尺寸', '屏幕尺寸'].map(label => groups.find(group => compact(group.label) === label)).find(Boolean)
  if (!source) return null
  return {
    groupKey: source.key,
    options: source.options.filter(option => !/^110(?:寸|英寸|[（(]|$)/.test(compact(option.label))),
  }
}

export function boardSpecConstraints(commodity, groups, selections) {
  const names = [commodity?.shortName, commodity?.name].map(commodityName)
  const name = names.find(value => value === '单书写板' || screenBoardSizes[value])
  if (!name) return []
  // The archive renamed this field to 大屏尺寸; older snapshots still use 屏幕尺寸.
  const sourceLabels = name === '单书写板' ? ['款式'] : name === '大屏配套板' ? ['大屏尺寸', '屏幕尺寸'] : ['屏幕尺寸']
  const source = sourceLabels.map(label => groups.find(group => compact(group.label) === label)).find(Boolean)
  const selected = source?.options.find(option => option.key === selections[source.key])
  let rules
  if (name === '单书写板') {
    const style = compact(selected?.label)
    if (['固定单板', '微动单板'].includes(style)) {
      rules = [{ label: '结构', accepts: value => value === '单板' }]
    } else if (['立柱式-联动升降', '立柱式-独立升降', '壁挂式'].includes(style)) {
      rules = [
        { label: '结构', accepts: value => value !== '单板' },
        { label: '书写板尺寸', accepts: value => value === '92寸' },
      ]
    } else return []
  } else {
    // Custom screen dimensions keep the existing custom flow; do not give
    // them a standard size or pair options by their editable display order.
    const screenSize = compact(selected?.label).match(/^(\d+)(?:寸|英寸|[（(]|$)/)?.[1]
    const allowed = screenBoardSizes[name][screenSize]
    if (!allowed) return []
    rules = [{ label: '书写板尺寸', accepts: value => allowed.includes(value) }]
  }
  return rules.flatMap(({ label, accepts }) => {
    const target = groups.find(group => compact(group.label) === label)
    return target ? [{
      groupKey: target.key,
      label: target.label,
      options: target.options.filter(option => accepts(dimension(option.label))),
    }] : []
  })
}

export function applyBoardSpecConstraint(constraint, selections) {
  if (!constraint) return
  if (!constraint.options.some(option => option.key === selections[constraint.groupKey])) {
    selections[constraint.groupKey] = constraint.options[0]?.key || ''
  }
}
