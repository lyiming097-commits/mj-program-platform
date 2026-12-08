import { productDisplayPrice } from './priceDisplay.js'

const SERIES_FAMILIES = new Set(['音频类', '录播类'])
const text = value => String(value ?? '').trim()

export function brandSeriesIdentity(product) {
  const path = product?.category_path || []
  if (path[0] !== '合作设备' || !SERIES_FAMILIES.has(path[1]) || !text(product.brand)) return ''
  return `brand-series:${product.category_id}:${text(product.brand).toLocaleLowerCase()}`
}

function concreteProducts(cards) {
  const seen = new Set()
  return cards.flatMap(card => card.commodity_products?.length ? card.commodity_products : [card])
    .filter(product => {
      if (!Number(product.id) || seen.has(Number(product.id))) return false
      seen.add(Number(product.id))
      return true
    })
}

export function groupBrandSeries(cards) {
  const groups = new Map()
  const result = []
  for (const card of cards) {
    const key = brandSeriesIdentity(card)
    if (!key) { result.push(card); continue }
    if (!groups.has(key)) {
      const brand = text(card.brand).toLowerCase() === 'itc' ? 'itc' : text(card.brand)
      const series = {
        ...card, id: key, name: `${brand}系列`, short_name: `${brand}系列`,
        full_name: '', brand, model: '', product_archive_id: null,
        commodity: null, commodity_info: null, commodity_products: [],
        is_commodity: false, is_brand_series: true, series_products: [],
      }
      groups.set(key, series)
      result.push(series)
    }
    const series = groups.get(key)
    series.series_products.push(...concreteProducts([card]))
  }
  for (const series of groups.values()) {
    series.series_products = concreteProducts(series.series_products)
    series.full_name = `${series.category_name} · ${series.series_products.length}项设备`
    const prices = series.series_products.map(productDisplayPrice).filter(value => value !== null)
    series.display_price = prices.length ? Math.min(...prices) : null
    series.guide_price = null
    series.image_urls = [...new Set(series.series_products.flatMap(p => p.image_urls?.length ? p.image_urls : [p.image_url]).filter(Boolean))]
    series.image_url = series.image_urls[0] || ''
  }
  return result
}

function familyScopes(categories, selectedId) {
  let selected = null
  const families = []
  function visit(nodes, inside = false, path = []) {
    for (const node of nodes || []) {
      const active = inside || String(node.id) === String(selectedId)
      const names = [...path, node.name]
      if (String(node.id) === String(selectedId)) selected = names
      if (names[0] === '合作设备' && SERIES_FAMILIES.has(node.name) && (!selectedId || active)) families.push(node.id)
      visit(node.children, active, names)
    }
  }
  visit(categories)
  const withinFamily = selected?.[0] === '合作设备' && SERIES_FAMILIES.has(selected[1])
  return { relevant: !selectedId || families.length > 0 || withinFamily, ids: withinFamily ? [selectedId] : families }
}

async function allPages(api, params, isCurrent) {
  const items = []
  let syncing = false
  for (let page = 1; page <= 100; page += 1) {
    if (!isCurrent()) return null
    const response = await api.get('/products', { params: { ...params, page, page_size: 100, ...(page > 1 ? { refresh_catalog: undefined } : {}) } })
    const data = response.data
    const rows = data?.items || []
    items.push(...rows)
    syncing ||= Boolean(data?.syncing)
    if (items.length >= Number(data?.total || 0)) return { items, syncing }
    if (!rows.length) throw new Error('商品目录尚未完整加载，请重试')
  }
  throw new Error('商品目录过大，请选择具体分类后重试')
}

// Group the complete matching result before pagination. The server still owns
// product visibility, prices and keyword matching. A matching component opens
// its complete series, including components outside the search result.
export async function loadBrandSeriesListing(api, params, { enabled, categories = [], isCurrent = () => true } = {}) {
  const scopes = familyScopes(categories, params.category_id)
  if (!enabled || !scopes.relevant || params.discount || params.custom || params.commodity_only) return api.get('/products', { params })
  const original = await allPages(api, params, isCurrent)
  if (!original || !isCurrent()) return { data: { items: [], total: 0 } }
  let cards = original.items
  if (text(params.keyword) && scopes.ids.length) {
    const families = []
    for (const categoryId of scopes.ids) {
      const response = await allPages(api, { ...params, keyword: undefined, refresh_catalog: undefined, category_id: categoryId }, isCurrent)
      if (!response) return { data: { items: [], total: 0 } }
      families.push(...response.items)
    }
    const matchedIds = new Set(concreteProducts(original.items).map(p => Number(p.id)))
    const keyword = text(params.keyword).toLocaleLowerCase()
    const series = groupBrandSeries(families).filter(p => p.is_brand_series && (
      `${p.name} ${p.brand}`.toLocaleLowerCase().includes(keyword)
      || p.series_products.some(member => matchedIds.has(Number(member.id)))
    ))
    cards = [...original.items.filter(p => !brandSeriesIdentity(p)), ...series]
  } else cards = groupBrandSeries(cards)
  if (['asc', 'desc'].includes(params.price_order)) cards.sort((a, b) => {
    const left = productDisplayPrice(a), right = productDisplayPrice(b)
    if (left === null) return right === null ? 0 : 1
    if (right === null) return -1
    return (left - right) * (params.price_order === 'desc' ? -1 : 1)
  })
  const start = (Number(params.page || 1) - 1) * Number(params.page_size || 20)
  return { data: { items: cards.slice(start, start + Number(params.page_size || 20)), total: cards.length, syncing: original.syncing } }
}

export function brandSeriesSelections(series, selectedIds) {
  const ids = new Set(selectedIds.map(Number))
  return (series?.series_products || []).filter(p => ids.has(Number(p.id))).map(product => ({
    product, quantity: 1, unitPrice: Number(product.guide_price || 0),
    snapshot: {
      ...product, name: product.name, product_archive_id: product.product_archive_id,
      kingdeeCode: product.kingdee_code || '',
      brand_series: { key: series.id, name: series.name, category_id: series.category_id },
    },
  }))
}
