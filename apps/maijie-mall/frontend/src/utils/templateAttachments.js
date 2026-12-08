import { CLASSROOM_DESIGN_DOCUMENT_TYPES, normalizeClassroomDesignDocuments } from './classroomDesignDocuments.js'
import { normalizeWordAttachments } from './solutionWordAttachments.js'

// An explicitly empty shared field is authoritative: never revive old room data.
export function sharedTemplateDesignDocuments(payload) {
  const groups = Object.hasOwn(payload || {}, 'templateDesignDocuments')
    ? [payload.templateDesignDocuments]
    : Object.values(payload?.roomDesignDocuments || {})
  const result = normalizeClassroomDesignDocuments({})
  const seen = Object.fromEntries(CLASSROOM_DESIGN_DOCUMENT_TYPES.map(({ key }) => [key, new Set()]))
  for (const group of groups) {
    const documents = normalizeClassroomDesignDocuments(group)
    for (const { key } of CLASSROOM_DESIGN_DOCUMENT_TYPES) {
      for (const file of documents[key]) {
        if (seen[key].has(file.url)) continue
        seen[key].add(file.url)
        result[key].push(file)
      }
    }
  }
  return result
}

export function sharedTemplateWordAttachments(payload) {
  const groups = Object.hasOwn(payload || {}, 'templateWordAttachments')
    ? [payload.templateWordAttachments]
    : Object.values(payload?.roomWordAttachments || {})
  const result = new Map()
  for (const files of groups) {
    for (const file of normalizeWordAttachments(files)) {
      if (!result.has(file.id)) result.set(file.id, file)
    }
  }
  return [...result.values()]
}
