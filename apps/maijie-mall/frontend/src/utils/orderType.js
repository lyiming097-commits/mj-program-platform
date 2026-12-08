const PRODUCT_ORDER_TYPES = new Set(['产品销售', '产品业务', '产品订单'])

export function isProductOrderType(value) {
  return PRODUCT_ORDER_TYPES.has(String(value ?? '').trim())
}
