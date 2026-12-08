export type PortalEntry = {
  action: 'start' | 'handle' | 'detail' | 'records' | 'workspace'
  id: string
  scope: 'pending' | 'mine' | 'processed' | 'copied'
}

// Only Portal-marked same-origin frames share the platform shell. Hidden tabs
// may have a zero-width viewport, so viewport size cannot identify embedding.
export function isPortalEmbedded(): boolean {
  try {
    return window.parent !== window
      && window.frameElement?.getAttribute('data-portal-embed') === 'true'
  } catch {
    return false
  }
}

export function isPortalRecordPreview(): boolean {
  if (!isPortalEmbedded()) return false
  const entry = readPortalEntry()
  return window.frameElement?.getAttribute('data-portal-approval-record') === 'true'
    && new URL(window.location.href).searchParams.get('portalDisplay') === 'record'
    && (entry?.action === 'start' || entry?.action === 'detail' || entry?.action === 'handle')
}

export function readPortalEntry(path = window.location.href): PortalEntry | null {
  const url = new URL(path, window.location.origin)
  if (url.origin !== window.location.origin || url.pathname !== '/form-designer/') return null
  const action = url.searchParams.get('portalAction')
  if (!['start', 'handle', 'detail', 'records', 'workspace'].includes(action || '')) return null
  const scope = url.searchParams.get('scope') || 'pending'
  if (!['pending', 'mine', 'processed', 'copied'].includes(scope)) return null
  const id = url.searchParams.get(action === 'start' ? 'workflowId' : 'recordId') || ''
  if (['start', 'handle', 'detail'].includes(action!) && (!id || id.length > 160)) return null
  return { action, id, scope } as PortalEntry
}
