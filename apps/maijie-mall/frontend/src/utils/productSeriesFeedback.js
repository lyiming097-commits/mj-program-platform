export const MALL_CATEGORY_PROPOSAL_SOURCE_ID = 'product-category-proposals'
const PATH_FIELDS = ['productDomain', 'categoryA', 'categoryB', 'levelFour']

export function mallSeriesProposalScope(path) {
  if (!Array.isArray(path) || path.length < 1 || path.length > PATH_FIELDS.length
    || path.some(item => item?.is_source === false || !String(item?.name || '').trim())) return null
  return {
    sourceId: MALL_CATEGORY_PROPOSAL_SOURCE_ID,
    productScopeLevel: PATH_FIELDS[path.length - 1],
    ...Object.fromEntries(PATH_FIELDS.slice(0, path.length).map((field, index) => [field, String(path[index].name).trim()])),
  }
}

export function mallSeriesProposalIdentity(scope) {
  return scope ? JSON.stringify([scope.productScopeLevel, ...PATH_FIELDS.map(field => scope[field] || '')]) : ''
}

export function mallSeriesProposalLabel(scope) {
  return scope?.[scope.productScopeLevel] || ''
}

export function mallSeriesProposalParentLabel(scope) {
  return PATH_FIELDS.slice(0, Math.max(0, PATH_FIELDS.indexOf(scope?.productScopeLevel)))
    .map(field => scope[field]).filter(Boolean).join(' / ')
}

export function mallSeriesProposalRecords(items, scope) {
  if (!scope) return []
  // Also filter locally: the unified preview may still use an older Mall API.
  return (Array.isArray(items) ? items : []).filter(item => (
    !item.productArchiveId
    && item.productScopeLevel === scope.productScopeLevel
    && PATH_FIELDS.every(field => String(item.product?.[field] || '') === String(scope[field] || ''))
  ))
}
