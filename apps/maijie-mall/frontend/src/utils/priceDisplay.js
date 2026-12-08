export function positivePriceValue(value) {
  if (value === null || value === undefined || value === '') return null
  const price = Number(value)
  return Number.isFinite(price) && price > 0 ? price : null
}

// A present-but-null display_price means the selected price tier is unpriced;
// do not fall back to guide_price and accidentally render ¥0.00 or a stale tier.
export function productDisplayPrice(product) {
  if (!product || typeof product !== 'object') return null
  if (Object.prototype.hasOwnProperty.call(product, 'display_price')) {
    return positivePriceValue(product.display_price)
  }
  return positivePriceValue(product.guide_price)
}

// Preview uses the production API, which may still include zero-priced members
// in its aggregate. Derive card prices from the returned member prices so the
// lowest positive price also works before the backend change is deployed.
// Concrete product/detail prices must continue to use productDisplayPrice.
export function commodityDisplayPrice(product) {
  const members = product?.commodity_products
  if (!Array.isArray(members) || !members.length) return productDisplayPrice(product)
  const prices = members.map(productDisplayPrice).filter(price => price !== null)
  return prices.length ? Math.min(...prices) : null
}
