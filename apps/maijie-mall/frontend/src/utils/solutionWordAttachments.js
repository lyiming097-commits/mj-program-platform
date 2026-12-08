export const WORD_ATTACHMENT_ACCEPT = '.doc,.docx'
export const WORD_ATTACHMENT_MAX_BYTES = 30 * 1024 * 1024
export const WORD_DOCUMENT_TYPES = [
  { key: 'application', label: '方案申报书' },
  { key: 'construction', label: '建设方案' },
]
export const DEFAULT_WORD_DOCUMENT_TYPE = 'application'

export function wordDocumentType(file) {
  return WORD_DOCUMENT_TYPES.some(type => type.key === file?.document_type)
    ? file.document_type : DEFAULT_WORD_DOCUMENT_TYPE
}

export function normalizeWordAttachments(value) {
  if (!Array.isArray(value)) return []
  const files = new Map()
  for (const file of value) {
    if (!/^[a-f0-9]{32}$/.test(String(file?.id || ''))) continue
    files.set(file.id, {
      id: file.id,
      name: String(file.name || 'Word 文档'),
      size: Number(file.size) || 0,
      content_type: String(file.content_type || ''),
      document_type: wordDocumentType(file),
    })
  }
  return [...files.values()]
}

export function wordAttachmentsForType(value, documentType) {
  return normalizeWordAttachments(value).filter(file => file.document_type === documentType)
}

export function replaceWordAttachmentsForType(value, documentType, files) {
  return [
    ...normalizeWordAttachments(value).filter(file => file.document_type !== documentType),
    ...wordAttachmentsForType(files, documentType),
  ]
}

export function wordAttachmentSize(size) {
  return size >= 1024 * 1024 ? `${(size / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.ceil(size / 1024))} KB`
}
