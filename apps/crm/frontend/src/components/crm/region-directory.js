import { reactive, onMounted } from 'vue';
import { apiGet, apiPost } from '@/api';
import { matchesDirectorySearchKeyword } from '@platform-ui/directory-search.js';

export const regionDirectory = reactive({ items: [], revision: '', fetchedAt: '', checkedAt: '', canRefresh: false, loading: false, error: '' });
export const provinces = reactive([]);
export const cities = reactive({});
let pending = null;
let loadedAt = 0;

export function useRegionDirectory() {
  onMounted(() => { loadRegionDirectory().catch(() => {}); });
  return regionDirectory;
}

export function applyRegionDirectory(data) {
  if (!Array.isArray(data?.items) || !data.items.length || !data.revision) throw new Error('后台区域快照尚未就绪');
  regionDirectory.items = data.items;
  for (const field of ['revision', 'fetchedAt', 'checkedAt', 'canRefresh']) regionDirectory[field] = data[field];
  provinces.splice(0, provinces.length, ...data.items.map(row => row.name));
  Object.keys(cities).forEach(key => delete cities[key]);
  data.items.forEach(row => { cities[row.name] = (row.cities || []).map(city => city.name); });
  loadedAt = Date.now();
  return data;
}

export async function loadRegionDirectory({ refresh = false } = {}) {
  if (pending) return pending;
  if (!refresh && regionDirectory.items.length && Date.now() - loadedAt < 10 * 60 * 1000) return { ...regionDirectory, canEdit: false };
  regionDirectory.loading = true;
  regionDirectory.error = '';
  pending = (refresh ? apiPost('/api/crm/regions', { refresh: true }) : apiGet('/api/crm/regions'))
    .then(applyRegionDirectory)
    .catch(error => { regionDirectory.error = error?.message || '区域加载失败，请重试'; throw error; })
    .finally(() => { pending = null; regionDirectory.loading = false; });
  return pending;
}

export function regionRows(level = 'province', province = '', city = '') {
  const parents = regionDirectory.items.filter(row => !province || [row.name, row.code].includes(province));
  if (level === 'province') return parents;
  const children = parents.flatMap(row => row.cities || []).filter(row => !city || [row.name, row.code].includes(city));
  return level === 'city' ? children : children.flatMap(row => row.districts || []);
}

export function regionOptions(level = 'province', province = '', city = '') {
  return regionRows(level, province, city).map(row => ({ ...row, value: row.name, label: row.name }));
}

export function canonicalProvinceName(value) {
  const name = String(value || '').trim();
  const exact = regionDirectory.items.find(row => row.code === name || row.name === name);
  if (exact) return exact.name;
  return '';
}

export function isMunicipality(value) {
  const name = canonicalProvinceName(value);
  const row = regionDirectory.items.find(item => item.name === name);
  return row?.cities?.length === 1 && row.cities[0].name === row.name;
}

export function matchesRegion(keyword, name, level = 'province', province = '') {
  const rows = regionRows(level, province).filter(row => row.name === name);
  return rows.some(row => matchesDirectorySearchKeyword(keyword, { names: row.name, ids: row.code,
    pinyin: row.pinyin, pinyinInitials: row.pinyinInitials }));
}
