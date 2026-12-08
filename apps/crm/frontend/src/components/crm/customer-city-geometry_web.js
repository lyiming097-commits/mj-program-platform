// Bundled static URLs only. Boundary data is fetched on demand, never from an external map service at runtime.
// Small boundaries (e.g. Shanghai) must also be real same-origin files: the
// production page permits same-origin fetches, not inlined data: URLs.
const assets = import.meta.glob('./data/cities/[0-9]*.json', { query: '?url&no-inline', import: 'default', eager: true });
const cache = new Map();

export function loadCityGeometry(provinceCode) {
  const code = String(provinceCode);
  const url = assets[`./data/cities/${code}.json`];
  if (!url) return Promise.reject(new Error('暂无市级边界'));
  if (!cache.has(code)) {
    const pending = fetch(url).then(response => {
      if (!response.ok) throw new Error('市级边界加载失败');
      return response.json();
    }).then(data => {
      if (data.type !== 'FeatureCollection' || !Array.isArray(data.features) || !data.outline) throw new Error('市级边界格式错误');
      return data;
    }).catch(error => {
      cache.delete(code);
      throw error;
    });
    cache.set(code, pending);
  }
  return cache.get(code);
}
