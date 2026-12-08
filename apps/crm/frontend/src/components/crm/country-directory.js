import { reactive } from 'vue';
import { apiGet } from '@/api';

export const countryDirectory = reactive({ items: [], revision: '', loading: false, error: '', ready: false, preview: false });
let pending;
let loadedAt = 0;

export async function loadCountryDirectory() {
  if (pending) return pending;
  if (countryDirectory.ready && Date.now() - loadedAt < 600000) return countryDirectory;
  countryDirectory.loading = true;
  countryDirectory.error = '';
  pending = apiGet('/api/crm/countries').then(data => {
    if (!data.revision || !Array.isArray(data.items) || !data.items.length) throw new Error('国家目录尚未就绪');
    Object.assign(countryDirectory, { items: data.items, revision: data.revision, ready: true, preview: false });
    loadedAt = Date.now();
    return countryDirectory;
  }).catch(async error => {
    countryDirectory.ready = false;
    // DEV-only visual preview of the exact Auth migration seed. Never authorize
    // writes or mask authentication failures with this unpublished directory.
    if (import.meta.env.DEV && error?.status === 404) {
      const { default: items } = await import('@platform-ui/country-directory-preview.json');
      Object.assign(countryDirectory, { items, revision: '', preview: true, error: '' });
      return countryDirectory;
    }
    countryDirectory.preview = false;
    countryDirectory.error = error?.message || '国家目录加载失败';
    throw error;
  }).finally(() => { pending = null; countryDirectory.loading = false; });
  return pending;
}
