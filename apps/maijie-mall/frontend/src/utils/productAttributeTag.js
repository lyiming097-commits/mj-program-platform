const PRODUCT_ATTRIBUTE_TAGS = Object.freeze({
  主推: Object.freeze({ label: '主推', tone: 'star', textColor: '#DC2626', backgroundColor: '#FEE2E2' }),
  次推: Object.freeze({ label: '次推', tone: 'recommended', textColor: '#2563EB', backgroundColor: '#DBEAFE' }),
  备选: Object.freeze({ label: '备选', tone: 'economy', textColor: '#0F766E', backgroundColor: '#CCFBF1' }),
  待评估: Object.freeze({ label: '待评估', tone: 'pending', textColor: '#475569', backgroundColor: '#F1F5F9' }),
  经济型商品: Object.freeze({ label: '经济型商品', tone: 'economy', textColor: '#0F766E', backgroundColor: '#CCFBF1' }),
  推荐产品: Object.freeze({ label: '推荐产品', tone: 'recommended', textColor: '#FFFFFF', backgroundColor: '#2563EB' }),
  推荐商品: Object.freeze({ label: '推荐商品', tone: 'recommended', textColor: '#2563EB', backgroundColor: '#DBEAFE' }),
  流量产品: Object.freeze({ label: '流量产品', tone: 'traffic', textColor: '#FFFFFF', backgroundColor: '#15803D' }),
  流量商品: Object.freeze({ label: '性价比王', tone: 'traffic', textColor: '#15803D', backgroundColor: '#DCFCE7' }),
  性价比王: Object.freeze({ label: '性价比王', tone: 'traffic', textColor: '#15803D', backgroundColor: '#DCFCE7' }),
  明星产品: Object.freeze({ label: '明星产品', tone: 'star', textColor: '#FFFFFF', backgroundColor: '#DC2626' }),
  明星商品: Object.freeze({ label: '明星商品', tone: 'star', textColor: '#DC2626', backgroundColor: '#FEE2E2' }),
})

function normalizedColor(value) {
  const color = String(value || '').trim().toUpperCase()
  return /^#[0-9A-F]{6}$/.test(color) ? color : ''
}

export function productAttributeTag(value, apiTextColor = '', apiBackgroundColor = '') {
  const tag = PRODUCT_ATTRIBUTE_TAGS[String(value || '').trim()] || null
  if (!tag) return null
  return {
    ...tag,
    textColor: normalizedColor(apiTextColor) || tag.textColor,
    backgroundColor: normalizedColor(apiBackgroundColor) || tag.backgroundColor,
  }
}
