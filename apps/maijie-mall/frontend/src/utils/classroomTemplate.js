import { sharedTemplateDesignDocuments, sharedTemplateWordAttachments } from './templateAttachments.js'

export function templateClassroom(payload) {
  const items = Array.isArray(payload?.items) ? payload.items : []
  const names = new Set(items.map(row => String(row?.classroom_type || '默认教室').trim()))
  for (const room of payload?.extraClassrooms || []) {
    const name = String(room?.name || '').trim()
    if (name) names.add(name)
  }
  if (!names.size) {
    for (const name of Object.keys(payload?.roomCounts || {})) {
      if (name.trim()) names.add(name.trim())
    }
  }
  if (names.size !== 1) throw new Error('公司模板需要包含且仅包含一间教室')
  const sourceName = [...names][0]
  return {
    sourceName,
    items: items.filter(row => String(row?.classroom_type || '默认教室').trim() === sourceName),
    discount: payload?.roomDiscounts?.[sourceName] ?? 1,
    categories: payload?.roomCategoryConfigs?.[sourceName],
    deletedFixedItems: payload?.roomDeletedFixedItems?.[sourceName] || [],
    wordAttachments: sharedTemplateWordAttachments(payload),
    designDocuments: sharedTemplateDesignDocuments(payload),
  }
}

export function uniqueClassroomName(sourceName, existingNames) {
  const used = new Set(existingNames)
  if (!used.has(sourceName)) return sourceName
  for (let index = 2; ; index += 1) {
    const suffix = `（${index}）`
    const candidate = `${sourceName.slice(0, 100 - suffix.length)}${suffix}`
    if (!used.has(candidate)) return candidate
  }
}

export function copyTemplateClassroomItems(rows, classroomName, solutionId, newId) {
  return rows.map(row => {
    const copy = JSON.parse(JSON.stringify(row))
    delete copy.lineage_key
    return {
      ...copy,
      id: newId(),
      solution_id: solutionId,
      classroom_type: classroomName,
    }
  })
}
