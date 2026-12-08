const memoryCache = new Map()
const STORAGE_PREFIX = 'mj-maijie-mall:list-cache:'

function copy(value) {
  if (value == null) return value
  if (typeof structuredClone === 'function') return structuredClone(value)
  return JSON.parse(JSON.stringify(value))
}

function storageKey(key) {
  return `${STORAGE_PREFIX}${key}`
}

export function readListCache(key, maxAgeMs) {
  const now = Date.now()
  const memoryEntry = memoryCache.get(key)
  if (memoryEntry) {
    if (!maxAgeMs || now - memoryEntry.cachedAt <= maxAgeMs) return copy(memoryEntry.value)
    memoryCache.delete(key)
  }

  if (typeof window === 'undefined') return null
  try {
    const raw = window.sessionStorage.getItem(storageKey(key))
    if (!raw) return null
    const entry = JSON.parse(raw)
    if (!entry || !entry.cachedAt || (maxAgeMs && now - entry.cachedAt > maxAgeMs)) {
      window.sessionStorage.removeItem(storageKey(key))
      return null
    }
    memoryCache.set(key, entry)
    return copy(entry.value)
  } catch {
    return null
  }
}

export function writeListCache(key, value) {
  const entry = { cachedAt: Date.now(), value: copy(value) }
  memoryCache.set(key, entry)
  if (typeof window === 'undefined') return
  try {
    window.sessionStorage.setItem(storageKey(key), JSON.stringify(entry))
  } catch {
    // Private browsing and full sessionStorage should not block the API refresh.
  }
}

export function clearListCache(key) {
  memoryCache.delete(key)
  if (typeof window === 'undefined') return
  try { window.sessionStorage.removeItem(storageKey(key)) } catch {}
}

export function clearListCachePrefix(prefix) {
  for (const key of memoryCache.keys()) if (key.startsWith(prefix)) memoryCache.delete(key)
  if (typeof window === 'undefined') return
  try {
    for (const key of Object.keys(window.sessionStorage)) {
      if (key.startsWith(storageKey(prefix))) window.sessionStorage.removeItem(key)
    }
  } catch {}
}
