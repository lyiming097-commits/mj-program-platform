export const LECTERN_LENGTH_UNSUPPORTED = '不支持此长度，易造成整体比例失衡，影响外观效果'
export const LECTERN_LENGTH_UNAVAILABLE = '暂时无法确认讲台支持的长度，请重试'

// A length belongs to the commodity, independently of accessories/other fields.
export function lecternLengthAvailability(isLectern, archive, products) {
  if (!isLectern) return { field: null, options: [], unavailable: false }
  if (!archive || !Array.isArray(archive.commodityFields)) return { field: null, options: [], unavailable: true }
  const field = archive.commodityFields.find(field => (
    field?.enabled !== false && String(field?.label || field?.name || '').trim() === '长度'
  ))
  if (!field) return { field: null, options: [], unavailable: false }
  const rows = (products || []).map(product => (
    product.commodity_values || product.commodityValues || product.commodity?.commodityValues || {}
  ))
  const complete = rows.length > 0 && rows.every(values => String(values[field.key] || '').trim())
  const options = (Array.isArray(field.options) ? field.options : []).filter(option => option && option.enabled !== false).map(option => ({
    ...option,
    status: rows.some(values => String(values[field.key] || '') === String(option.key))
      ? 'supported' : complete ? 'unsupported' : 'unknown',
  }))
  return { field, options, unavailable: options.some(option => option.status === 'unknown') }
}
