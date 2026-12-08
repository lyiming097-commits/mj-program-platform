import { apiGet } from '../api'

const galleryCache = new Map()
const GALLERY_CACHE_MAX_AGE_MS = 5 * 60 * 1000

// Strip list limits from old snapshots, retaining the image slot and revision.
function productImageVariantUrl(value, variant) {
  const url = String(value || '').trim()
  if (!url.startsWith('/api/maijie-mall/product-archive-products/')) return url
  const parsed = new URL(url, 'http://mall.local')
  parsed.searchParams.delete('width')
  parsed.searchParams.delete('original')
  parsed.searchParams.set('variant', variant)
  parsed.searchParams.set('image_quality', variant === 'original' ? 'original-v1' : 'detail-v2')
  return `${parsed.pathname}${parsed.search}${parsed.hash}`
}

export const productImagePreviewUrl = value => productImageVariantUrl(value, 'original')
export const productImageDetailUrl = value => productImageVariantUrl(value, 'detail')

function cacheKey(productId) {
  return String(productId)
}

export async function loadProductArchiveGallery(productId, { refresh = false } = {}) {
  const normalizedId = String(productId || '').trim()
  if (!normalizedId) return {
    cover: '',
    coverPreview: '',
    supplemental: [],
    supplementalPreviews: [],
    archiveProduct: null,
  }

  const key = cacheKey(normalizedId)
  const cached = galleryCache.get(key)
  if (refresh || !cached || Date.now() - cached.cachedAt > GALLERY_CACHE_MAX_AGE_MS) {
    const query = refresh ? `?refresh=1&_=${Date.now()}` : ''
    const request = apiGet(`/api/maijie-mall/product-archive-products/${encodeURIComponent(normalizedId)}/detail${query}`)
      .then((response) => {
        const item = response?.data || response?.item
        if (!item || String(item.id || '') !== normalizedId || response?.success === false || response?.ok === false) {
          throw new Error('产品档案返回无效')
        }
        const entries = [
          {
            thumbnail: String(item.imageThumb || '').trim(),
            preview: productImagePreviewUrl(item.imagePreview || item.imageThumb),
          },
          ...(Array.isArray(item.detailImageThumbs) ? item.detailImageThumbs : [])
            .map((thumbnail, index) => ({
              thumbnail: String(thumbnail || '').trim(),
              preview: productImagePreviewUrl(item.detailImagePreviews?.[index] || thumbnail),
            })),
          ...(Array.isArray(item.otherImageThumbs) ? item.otherImageThumbs : [])
            .map((thumbnail, index) => ({
              thumbnail: String(thumbnail || '').trim(),
              preview: productImagePreviewUrl(item.otherImagePreviews?.[index] || thumbnail),
            })),
        ].filter(entry => entry.thumbnail)
        const first = entries[0] || { thumbnail: '', preview: '' }
        return {
          // URLs are prepared here; originals are fetched only for the active
          // image after the user opens the image viewer.
          cover: first.thumbnail,
          coverPreview: first.preview || first.thumbnail,
          supplemental: entries.slice(1).map(entry => entry.thumbnail),
          supplementalPreviews: entries.slice(1).map(entry => entry.preview || entry.thumbnail),
          archiveProduct: item,
        }
      })
      // Keep the mall's synchronized cover usable during a temporary archive
      // outage, but do not retain a failed request and block the next retry.
      .catch(error => {
        if (galleryCache.get(key)?.request === request) galleryCache.delete(key)
        return {
          cover: '', coverPreview: '', supplemental: [], supplementalPreviews: [],
          archiveProduct: null, errorStatus: Number(error?.status) || 0,
        }
      })
    galleryCache.set(key, { request, cachedAt: Date.now() })
  }
  return galleryCache.get(key).request
}

// Keep the archive measurements in a namespaced snapshot so solution/cart
// rows remain stable even if the product archive is edited later.
export function archiveMeasurementSnapshot(archiveProduct) {
  const source = archiveProduct && typeof archiveProduct === 'object' ? archiveProduct : {}
  const measurements = {}
  const fields = {
    packageSize: ['packageSize', 'package_size'],
    grossWeight: ['grossWeight', 'gross_weight'],
    netWeight: ['netWeight', 'net_weight', 'productNetWeight'],
    productSize: ['productSize', 'product_size', 'size', 'dimensions'],
  }
  for (const [target, keys] of Object.entries(fields)) {
    const value = keys
      .map(key => source[key])
      .find(value => value !== undefined && value !== null && value !== '')
    if (value !== undefined && value !== null && value !== '') measurements[target] = value
  }
  return Object.keys(measurements).length ? { product_archive: measurements } : {}
}
