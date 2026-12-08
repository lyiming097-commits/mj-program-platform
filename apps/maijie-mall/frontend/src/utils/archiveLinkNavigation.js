export function archiveLinkNavigation(value, { origin, userAgent = '', platform = '', portalEmbedded = false, portalDingTalk = false } = {}) {
  const raw = String(value || '').trim()
  if (!raw || raw.startsWith('//')) return null

  let target
  try {
    target = new URL(raw, origin)
  } catch {
    return null
  }
  if (target.username || target.password) return null
  if (target.protocol !== 'https:' && !(target.protocol === 'http:' && target.origin === origin)) return null

  const client = String(platform || '').toLowerCase()
  const mobile = /android|iphone|ipad|ipod|mobile|harmonyos/i.test(userAgent)
  const desktopDingTalk = !mobile && (
    portalDingTalk || client === 'pc' || (!client && /dingtalk/i.test(userAgent) && /windows|macintosh|mac os x/i.test(userAgent))
  )
  if (desktopDingTalk) {
    // Open AliDocs from a new workbench page so its own document navigation
    // does not get handed to the system browser by the AppLink dispatcher.
    const destination = origin && target.hostname === 'alidocs.dingtalk.com' && target.protocol === 'https:'
      ? new URL(`/maijie-mall/open-alidoc.html#${encodeURIComponent(target.href)}`, origin).href
      : target.href
    const link = new URL('https://applink.dingtalk.com/page/link')
    link.searchParams.set('url', destination)
    link.searchParams.set('targetDesktop', 'workbench')
    return { href: link.href, ...(portalEmbedded ? { target: '_top' } : {}) }
  }
  return { href: target.href, target: '_blank', rel: 'noopener noreferrer' }
}
