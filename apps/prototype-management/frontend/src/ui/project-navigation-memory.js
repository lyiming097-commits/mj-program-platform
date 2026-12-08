/** Only committed business locations are remembered; drafts and credentials never enter storage. */
export function createProjectNavigationMemory({ key, paths, listKeys, detailKeys, storage = () => window.sessionStorage }) {
  const allowed = new Set([...listKeys, ...detailKeys]);
  let identity = null;
  let state = { last: 'school', locations: {}, view: 'cards', scrolls: {}, projectView: 'all', projectLocations: {} };
  function access(callback) { try { return callback(storage()); } catch { /* Storage can be unavailable. Keep in-memory navigation. */ } }
  function parse(location) {
    try {
      const url = new URL(location, 'https://prototype.invalid');
      if (url.origin !== 'https://prototype.invalid') return null;
      const type = Object.keys(paths).find(type => paths[type].replace(/\/+$/, '') === url.pathname.replace(/\/+$/, ''));
      if (!type) return null;
      const query = new URLSearchParams();
      for (const [name, value] of url.searchParams) {
        if (allowed.has(name)) query.append(name, value);
      }
      if (listKeys.includes('view') && !['cards', 'table'].includes(query.get('view'))) query.set('view', state.view);
      const list = new URLSearchParams([...query].filter(([name]) => listKeys.includes(name)));
      list.sort();
      return { type, url: paths[type] + (query.size ? '?' + query.toString() : ''), list: list.toString() };
    } catch { return null; }
  }
  const persist = () => { if (identity) access(storage => storage.setItem(key, JSON.stringify({ version: 1, identity, ...state }))); };
  function setIdentity(next) {
    next = next || '';
    if (identity === next) return;
    if (identity) access(storage => storage.removeItem(key));
    identity = next;
    state = { last: 'school', locations: {}, view: 'cards', scrolls: {}, projectView: 'all', projectLocations: {} };
    if (!identity) return;
    access(storage => {
      const saved = JSON.parse(storage.getItem(key) || 'null');
      if (!saved) return;
      if (saved.version !== 1 || saved.identity !== identity) { storage.removeItem(key); return; }
      state.view = saved.view === 'table' ? 'table' : 'cards';
      state.projectView = ['drafts','mine','all'].includes(saved.projectView) ? saved.projectView : 'all';
      for (const view of ['drafts','mine','all']) {
        const parsed = saved.projectLocations?.[view] && parse(saved.projectLocations[view]);
        if (parsed) state.projectLocations[view] = parsed.url;
      }
      state.scrolls = saved.scrolls && typeof saved.scrolls === 'object' ? Object.fromEntries(Object.entries(saved.scrolls).slice(-30).map(([key,value]) => [key,position(value)])) : {};
      for (const type of Object.keys(paths)) {
        const entry = saved.locations?.[type], parsed = entry && parse(entry.url);
        if (parsed?.type === type) state.locations[type] = { ...parsed, scroll: position(entry.scroll) };
      }
      if (Object.hasOwn(paths, saved.last)) state.last = saved.last;
    });
  }
  function position(value) {
    const number = input => Number.isFinite(Number(input)) ? Math.max(0, Number(input)) : 0;
    return { top: number(value?.top), left: number(value?.left) };
  }
  function remember(location) {
    const parsed = parse(location);
    if (!identity || !parsed) return;
    const previous = state.locations[parsed.type];
    const view = new URL(parsed.url, 'https://prototype.invalid').searchParams.get('view');
    if (view === 'cards' || view === 'table') state.view = view;
    state.locations[parsed.type] = { ...parsed, scroll: state.scrolls[parsed.type + ':' + parsed.list] || (previous?.list === parsed.list ? previous.scroll : position()) };
    const projectView = new URL(parsed.url, 'https://prototype.invalid').searchParams.get('project_view');
    if (['drafts','mine','all'].includes(projectView)) {
      state.projectView = projectView;
      const list = new URL(parsed.url, 'https://prototype.invalid');
      for (const key of [...list.searchParams.keys()]) if (!listKeys.includes(key)) list.searchParams.delete(key);
      state.projectLocations[projectView] = list.pathname + '?' + list.searchParams.toString();
    }
    state.last = parsed.type;
    persist();
  }
  function saveScroll(location, element) {
    const parsed = parse(location), entry = parsed && state.locations[parsed.type];
    if (!identity || !element || !entry || entry.list !== parsed.list) return;
    entry.scroll = position({ top: element.scrollTop, left: element.scrollLeft });
    state.scrolls[parsed.type + ':' + parsed.list] = entry.scroll;
    state.scrolls = Object.fromEntries(Object.entries(state.scrolls).slice(-30));
    persist();
  }
  function restoreScroll(location, element) {
    const parsed = parse(location), entry = parsed && state.locations[parsed.type];
    if (!element || !entry || entry.list !== parsed.list) return;
    element.scrollTop = entry.scroll.top;
    element.scrollLeft = entry.scroll.left;
  }
  return {
    setIdentity, remember, saveScroll, restoreScroll,
    preferredProjectView: location => {
      const view = new URL(location, 'https://prototype.invalid').searchParams.get('project_view');
      return view && ['drafts','mine','all'].includes(view) ? view : state.projectView;
    },
    projectQuery: view => Object.fromEntries(new URL(state.projectLocations[view] || paths.school, 'https://prototype.invalid').searchParams),
    preferredView: location => { const view = new URL(location, 'https://prototype.invalid').searchParams.get('view'); return view && ['cards','table'].includes(view) ? view : state.view; },
    type: location => parse(location)?.type || '',
    target: type => state.locations[type]?.url || paths[type],
    recent: types => types.includes(state.last) ? state.last : types.includes('school') ? 'school' : types[0],
    clear() { access(storage => storage.removeItem(key)); state = { last: 'school', locations: {}, view: 'cards', scrolls: {}, projectView: 'all', projectLocations: {} }; },
  };
}
