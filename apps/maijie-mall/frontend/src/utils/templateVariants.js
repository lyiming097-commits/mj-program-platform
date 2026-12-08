export function groupTemplateVariants(templates, selections = {}) {
  const groups = new Map()
  for (const template of templates) {
    // Scope/category safeguards also keep stale responses from hiding rows.
    const key = template.variant_group_id
      ? `${template.scope}:${template.category_id}:${template.business_type}:${template.variant_group_id}`
      : `template:${template.id}`
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key).push(template)
  }
  return [...groups].map(([key, variants]) => {
    const selected = variants.find(row => Number(row.id) === Number(selections[key])) || variants[0]
    return {
      ...selected,
      variant_key: key,
      variant_display_name: variants.length > 1 ? selected.variant_group_name || selected.name : selected.name,
      variants,
    }
  })
}

const equipmentLines = value => String(value || '').split(/\r?\n/).map(line => line.trim()).filter(Boolean)

function commonSequence(a, b) {
  // Intros have a 4000-character limit. Bound quadratic work for unusually
  // fragmented pasted text while still retaining valid common anchors.
  if (a.length * b.length > 40000) {
    let cursor = 0
    return a.filter(line => {
      const index = b.indexOf(line, cursor)
      if (index < 0) return false
      cursor = index + 1
      return true
    })
  }
  const dp = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1))
  for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--) {
    dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1])
  }
  const common = []
  let i = 0, j = 0
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) { common.push(a[i]); i++; j++ }
    else if (dp[i + 1][j] >= dp[i][j + 1]) i++
    else j++
  }
  return common
}

export function templateEquipmentChoices(templates) {
  if (!templates.length) return []
  const lists = templates.map(row => equipmentLines(row.main_equipment))
  const anchors = lists.slice(1).reduce((common, lines) => commonSequence(common, lines), lists[0])
  const cursors = lists.map(() => 0)
  const result = []
  function append(values) {
    const options = []
    values.forEach((text, index) => {
      let option = options.find(item => item.text === text)
      if (!option) { option = { text, label: text || '不配置此设备', templateIds: [] }; options.push(option) }
      option.templateIds.push(templates[index].id)
    })
    result.push({ key: result.length, values: Object.fromEntries(templates.map((row, index) => [row.id, values[index]])), options })
  }
  for (const anchor of [...anchors, null]) {
    const blocks = lists.map((lines, index) => {
      const end = anchor === null ? lines.length : lines.indexOf(anchor, cursors[index])
      const block = lines.slice(cursors[index], end)
      cursors[index] = end + 1
      return block
    })
    const length = Math.max(0, ...blocks.map(block => block.length))
    for (let index = 0; index < length; index++) append(blocks.map(block => block[index] || ''))
    if (anchor !== null) append(templates.map(() => anchor))
  }
  return result
}

export function templateForEquipmentChoice(row, value, currentId) {
  const ids = row.options.find(option => option.text === value)?.templateIds || []
  return ids.find(id => Number(id) === Number(currentId)) || ids[0] || null
}
