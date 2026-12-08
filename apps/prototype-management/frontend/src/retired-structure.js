// Retired bookmarks must never restore a removed workspace or its editor state.
export function normalizeRetiredLocation(path, session = {}) {
  const url = new URL(path, window.location.origin);
  const pathname = url.pathname.replace(/\/+$/, '');
  const retired = /^\/prototype-management\/(software-requirements|settings\/general)(\/|$)/.test(pathname);
  if (retired) {
    const general = pathname.startsWith('/prototype-management/settings/general');
    if (general && session?.canManageApp) return '/prototype-management/settings/schools/';
    if (general && session?.canViewApp) return '/prototype-management/settings/linked-accounts/';
    return '/prototype-management/';
  }
  url.searchParams.delete('tree_edit');
  return url.pathname + url.search + url.hash;
}

export function clearRetiredStructureDrafts() {
  for (const name of ['localStorage', 'sessionStorage']) {
    try {
      const storage = window[name];
      for (const key of Object.keys(storage)) {
        if ((key.startsWith('mj-prototype-management.software-requirements.') || key.startsWith('mj-prototype-management.mind-map-expansion.v1:'))) storage.removeItem(key);
      }
    } catch { /* Storage can be unavailable; navigation must remain usable. */ }
  }
}
