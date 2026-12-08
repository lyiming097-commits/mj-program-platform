export const PRODUCT_LIFECYCLE_OPTIONS = Object.freeze([
  '待开发',
  '新产品',
  '成熟产品',
  '拟淘汰',
  '淘汰产品',
])

const MAX_MEASUREMENT = 999999999999

function normalizedMeasurement(value) {
  if (value === null || value === undefined || value === '') return ''
  const number = Number(value)
  if (!Number.isFinite(number) || number < 0 || number > MAX_MEASUREMENT) return ''
  return String(Number(number.toFixed(6)))
}

export function normalizeTempProductPackageSize(value) {
  const source = value && typeof value === 'object' && !Array.isArray(value) ? value : {}
  const dimensions = {
    length: normalizedMeasurement(source.length),
    width: normalizedMeasurement(source.width),
    height: normalizedMeasurement(source.height),
  }
  if (!Object.values(dimensions).every(value => value !== '')) {
    return { ...dimensions, volumeM3: '' }
  }
  const volume = Number(dimensions.length) * Number(dimensions.width) * Number(dimensions.height) / 1000000
  const roundedVolume = Math.ceil((volume - 1e-10) * 100) / 100
  return {
    ...dimensions,
    volumeM3: Number.isFinite(roundedVolume) ? String(Number(roundedVolume.toFixed(2))) : '',
  }
}

export function normalizeTempProductGrossWeight(value) {
  return normalizedMeasurement(value)
}

export function normalizeOptionalProductArchiveIds(value) {
  const values = Array.isArray(value) ? value : []
  return [...new Set(values
    .map(item => Number(item?.product_archive_id ?? item?.productArchiveId ?? item?.id ?? item))
    .filter(id => Number.isSafeInteger(id) && id > 0))]
}

export function tempProductOptionalArchiveIds(product = {}) {
  return normalizeOptionalProductArchiveIds(
    product.optional_product_archive_ids
      ?? product.optionalProductArchiveIds
      ?? product.optionalProductIds
      ?? product.optional_products,
  )
}

export function archiveProductOptionLabel(product = {}) {
  const shortName = String(product.name || product.short_name || product.abbr || '').trim()
  const fullName = String(product.full_name || product.fullName || '').trim()
  const model = String(product.model || '').trim()
  const parts = [shortName]
  if (fullName && fullName !== shortName) parts.push(fullName)
  if (model) parts.push(`型号 ${model}`)
  return parts.filter(Boolean).join(' · ') || `产品档案 #${product.product_archive_id || product.id}`
}

export function optionalProductDisplayRows(product = {}, archiveProducts = []) {
  const suppliedRows = Array.isArray(product.optional_products)
    ? product.optional_products
    : (Array.isArray(product.optionalProducts) ? product.optionalProducts : [])
  const candidates = [...archiveProducts, ...suppliedRows]
  const candidateMap = new Map()
  for (const row of candidates) {
    const id = Number(row?.product_archive_id ?? row?.productArchiveId ?? row?.id)
    if (Number.isSafeInteger(id) && id > 0 && !candidateMap.has(id)) candidateMap.set(id, row)
  }
  return tempProductOptionalArchiveIds(product).map(id => ({
    id,
    label: candidateMap.has(id) ? archiveProductOptionLabel(candidateMap.get(id)) : `产品档案 #${id}`,
  }))
}

export function formatTempProductPackageSize(value) {
  const size = normalizeTempProductPackageSize(value)
  const dimensions = [size.length, size.width, size.height]
  if (!dimensions.some(value => value !== '')) return '未填写'
  const dimensionText = dimensions.map(value => value === '' ? '--' : value).join(' × ')
  return size.volumeM3
    ? `${dimensionText} cm（${size.volumeM3} m³）`
    : `${dimensionText} cm`
}

export function formatTempProductGrossWeight(value) {
  const normalized = normalizeTempProductGrossWeight(value)
  return normalized === '' ? '未填写' : `${normalized} kg`
}

export async function loadArchiveProductOptions(api) {
  const pageSize = 100
  const result = []
  const seen = new Set()
  for (let page = 1; page <= 100; page += 1) {
    const response = await api.get('/products', {
      params: {
        source_only: 'true',
        page,
        page_size: pageSize,
      },
    })
    const rows = Array.isArray(response.data?.items) ? response.data.items : []
    for (const row of rows) {
      const id = Number(row?.product_archive_id)
      if (!Number.isSafeInteger(id) || id <= 0 || seen.has(id)) continue
      seen.add(id)
      result.push(row)
    }
    const total = Math.max(Number(response.data?.total) || 0, 0)
    if (!rows.length || page * pageSize >= total) break
  }
  return result
}
