export const PRODUCT_QUANTITY_MIN = 0.001
export const PRODUCT_QUANTITY_STEP = 0.1
export const SOLUTION_QUANTITY_MIN = 0
export const SOLUTION_QUANTITY_STEP = 1

function finiteQuantity(value) {
  if (value === null || value === undefined || value === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

export function normalizeProductQuantity(value, fallback = 1) {
  const parsed = finiteQuantity(value)
  const fallbackValue = finiteQuantity(fallback)
  const quantity = parsed !== null && parsed > 0
    ? parsed
    : (fallbackValue !== null && fallbackValue > 0 ? fallbackValue : 1)
  return Math.max(Number(quantity.toFixed(3)), PRODUCT_QUANTITY_MIN)
}

export function normalizeSolutionQuantity(value, fallback = 1) {
  const parsed = finiteQuantity(value)
  const fallbackValue = finiteQuantity(fallback)
  const quantity = parsed !== null && parsed >= 0
    ? parsed
    : (fallbackValue !== null && fallbackValue >= 0 ? fallbackValue : 1)
  return Number(quantity.toFixed(3))
}

export function formatProductQuantity(value) {
  const quantity = Number(value)
  if (!Number.isFinite(quantity)) return '0'
  return quantity.toLocaleString('zh-CN', { maximumFractionDigits: 3 })
}
