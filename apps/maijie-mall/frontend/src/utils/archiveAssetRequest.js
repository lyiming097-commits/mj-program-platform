const ARCHIVE_ASSET_PATH = /^\/api\/maijie-mall\/product-archive-products\/\d+\/asset\/?$/
const PREVIEWABLE_EXTENSIONS = /\.(?:pdf|png|jpe?g|gif|webp|bmp|svg|txt)$/i

export function productArchiveAssetRequestPath(value, origin = globalThis.location?.origin || '') {
  const raw = String(value || '').trim()
  if (!raw || raw.startsWith('//') || !origin) return ''
  try {
    const target = new URL(raw, origin)
    const expectedOrigin = new URL(origin).origin
    if (target.origin !== expectedOrigin || target.username || target.password) return ''
    if (!ARCHIVE_ASSET_PATH.test(target.pathname)) return ''
    return `${target.pathname}${target.search}`
  } catch {
    return ''
  }
}

export function isPreviewableArchiveAsset(contentType, filename = '') {
  const type = String(contentType || '').toLowerCase()
  return type === 'application/pdf'
    || type.startsWith('image/')
    || type.startsWith('text/')
    || PREVIEWABLE_EXTENSIONS.test(String(filename || '').split(/[?#]/, 1)[0])
}
