export const CLASSROOM_DESIGN_DOCUMENT_TYPES = Object.freeze([
  { key: 'rendering', label: '效果图' },
  { key: 'topology', label: '系统拓扑' },
  { key: 'strong_current', label: '强电接线图' },
  { key: 'weak_current', label: '弱电接线图' },
])

export function normalizeClassroomDesignDocuments(value) {
  const result = {}
  for (const { key } of CLASSROOM_DESIGN_DOCUMENT_TYPES) {
    const files = Array.isArray(value?.[key]) ? value[key] : []
    result[key] = files.filter(file => typeof file?.url === 'string' && file.url.trim())
      .map(file => ({ name: String(file.name || '图片'), url: file.url, size: Number(file.size) || 0 }))
  }
  return result
}
