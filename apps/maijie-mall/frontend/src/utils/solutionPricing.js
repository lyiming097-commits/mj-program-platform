export function pricingNumber(value) {
  const result = Number(value)
  return Number.isFinite(result) ? result : 0
}

export function productOwnership(item) {
  const snapshot = item?.snapshot_json || item || {}
  const brand = String(snapshot.brand || item?.brand || '').trim()
  return ['迈杰', '优学', '宝诺', '定制'].some(keyword => brand.includes(keyword)) ? '自有' : '外购'
}

export function salesMarginRate(item) {
  const actual = pricingNumber(item?.actual_factory_unit_price)
  const a1 = pricingNumber(item?.a1_unit_price ?? item?.cost_price)
  return actual > 0 ? ((actual - a1) / actual) * 100 : 0
}

function pricingOverride(item, key) {
  const snapshot = item?.snapshot_json || {}
  const override = item?.[key] ?? snapshot.pricing_overrides?.[key]
  if (override === null || override === undefined || override === '') return null
  const parsed = Number(override)
  return Number.isFinite(parsed) ? parsed : null
}

export function proposedBidUnitPrice(item) {
  const explicitPrice = pricingOverride(item, 'proposed_bid_unit_price')
  if (explicitPrice !== null) return explicitPrice
  const actual = pricingNumber(item?.actual_factory_unit_price)
  const rate = pricingNumber(item?.dealer_margin_rate)
  return rate < 100 ? actual / (1 - rate / 100) : 0
}

export function proposedBudgetUnitPrice(item) {
  const explicitPrice = pricingOverride(item, 'proposed_budget_unit_price')
  if (explicitPrice !== null) return explicitPrice
  const bid = proposedBidUnitPrice(item)
  const rate = pricingNumber(item?.budget_audit_margin_rate)
  return rate < 100 ? bid / (1 - rate / 100) : 0
}
