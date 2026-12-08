import { clearListCachePrefix } from './listCache'

export const CARD_COVER_CHANGED = 'mall:card-cover-changed'

export function isClassroomBoardCommodity(product) {
  if (!product?.is_commodity) return false
  return [product.primary_category_name, product.category_name, product.mall_catalog_name,
    ...(product.category_path || []).map(item => typeof item === 'string' ? item : item?.name),
  ].some(name => String(name || '').trim() === '教室板书系列产品')
}

export function cardCoverSlot(url, archiveId) {
  try {
    const parsed = new URL(url, 'http://mall.local')
    if (parsed.pathname.replace(/\/$/, '') !== `/api/maijie-mall/product-archive-products/${archiveId}/image`) return null
    const slot = parsed.searchParams.get('slot') || 'cover'
    return /^(cover|detail-[1-4]|other-[1-9]\d*)$/.test(slot) ? slot : null
  } catch { return null }
}

export function effectiveCardCoverSlot(product, urls) {
  const slots = urls.map(url => cardCoverSlot(url, product?.product_archive_id)).filter(Boolean)
  if (slots.includes(product?.card_cover_slot)) return product.card_cover_slot
  if (slots.length === 1) return slots[0]
  return slots.includes('cover') ? 'cover' : null
}

function memberCover(product) {
  // Older production APIs have no mall cover fields yet. Read only their
  // synchronized gallery; never fetch every variant's complete archive detail.
  if (Object.hasOwn(product, 'card_cover_image_url')) return product.card_cover_image_url
  const urls = Array.isArray(product?.image_urls) ? product.image_urls.filter(Boolean) : [product?.image_url].filter(Boolean)
  const slot = effectiveCardCoverSlot(product, urls)
  if (!slot) return null
  return urls.find(url => cardCoverSlot(url, product.product_archive_id) === slot) || null
}

export function boardCardCoverUrls(product) {
  const members = product.commodity_products?.length ? [...product.commodity_products] : [product]
  members.sort((left, right) => Number(Number(right.id) === Number(product.id)) - Number(Number(left.id) === Number(product.id)))
  const seenProducts = new Set()
  return members.flatMap(member => {
    if (seenProducts.has(Number(member.id))) return []
    seenProducts.add(Number(member.id))
    const cover = memberCover(member)
    return cover ? [cover] : []
  })
}

export function publishCardCoverChange(product) {
  clearListCachePrefix('products:')
  window.dispatchEvent(new CustomEvent(CARD_COVER_CHANGED, { detail: product }))
}
