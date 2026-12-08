// List pages are independent from the entity/workspace cache used by commands.
import { validateListResponse } from './listResponse.js';

export const querySignature = value => JSON.stringify(value, (_, entry) => entry && typeof entry === 'object' && !Array.isArray(entry)
  ? Object.fromEntries(Object.keys(entry).sort().map(key => [key, entry[key]])) : entry);

export const LIST_CACHE_TTL_MS = 60_000;

export function createPagedQueries({
  api,
  company,
  generation,
  reactive = value => value,
  accept,
  cacheTtlMs = LIST_CACHE_TTL_MS,
  now = () => Date.now(),
}) {
  const slots = reactive({});
  const pending = new Map();
  const stable = querySignature;
  function slot(name) {
    return slots[name] ||= {
      items: [], pagination: { page: 1, pageSize: 50, total: 0 }, summary: {}, facets: {},
      loading: false, error: '', loaded: false, hasResult: false,
      updatedAt: 0, ticket: 0,
    };
  }
  const isFresh = target => target.hasResult && !target.error && target.updatedAt > 0 && now() - target.updatedAt < cacheTtlMs;
  const read = async (resource, params) => validateListResponse(await api.list(resource, params), { paginated: true });
  async function page(name, resource, filters = {}, { force = false } = {}) {
    const target = slot(name);
    const params = JSON.parse(stable({ ...filters, companyId: company(), page: filters.page || 1, pageSize: filters.pageSize || 50 }));
    const key = stable([resource, params, target.revision || 0]);
    const pendingKey = name + ':' + key;
    if (pending.has(pendingKey)) return pending.get(pendingKey);
    if (!force && target.key === key && isFresh(target)) {
      // Returning to a cached view must end the composable's scheduled loading
      // state and cancel a different query that may still be in flight.
      target.ticket++;
      for (const key of pending.keys()) if (key.startsWith(name + ':')) pending.delete(key);
      Object.assign(target, { params, loading: false, error: '', loaded: true });
      return target;
    }
    const scope = generation(), ticket = ++target.ticket;
    target.loading = true; target.error = '';
    target.resource = resource; target.params = params;
    const active = () => scope === generation() && ticket === target.ticket;
    const request = (async () => {
      try {
        let response = await read(resource, params);
        const total = Number(response.pagination.total);
        const last = Math.max(1, Math.ceil(total / params.pageSize));
        if (params.page > last) {
          params.page = last;
          response = await read(resource, params);
        }
        if (!active()) return null;
        await accept?.(resource, response.items || []);
        if (!active()) return null;
        Object.assign(target, response, {
          key: stable([resource, params, target.revision || 0]),
          loaded: true,
          hasResult: true,
          error: '',
          updatedAt: now(),
          params,
        });
        return target;
      } catch (error) {
        if (active()) {
          target.error = error.message || '列表加载失败';
          target.loaded = false;
        }
        throw error;
      } finally {
        if (active()) target.loading = false;
        if (pending.get(pendingKey) === request) pending.delete(pendingKey);
      }
    })();
    pending.set(pendingKey, request);
    return request;
  }
  async function refresh(affected = () => true) {
    const reads=[];
    for(const [name,value] of Object.entries(slots)) {
      if(!value.resource || !affected(value.resource))continue;
      value.ticket++; value.revision=(value.revision || 0)+1;
      value.key=''; value.loaded=false;
      if(value.observers>0)reads.push(page(name,value.resource,{...value.params,page:value.pagination.page},{force:true}));
    }
    const results = await Promise.allSettled(reads);
    const failure = results.find(result => result.status === 'rejected');
    if (failure) throw failure.reason;
  }
  function clear() {
    pending.clear();
    for (const name of Object.keys(slots)) { slots[name].ticket += 1; delete slots[name]; }
  }
  function invalidate(name) {
    const target=slot(name);
    target.ticket++;
    Object.assign(target, {
      key: '', loading: true, error: '',
      loaded: false, updatedAt: 0,
    });
    for(const key of pending.keys())if(key.startsWith(name+':'))pending.delete(key);
  }
  function observe(name) {
    const target=slot(name);target.observers=(target.observers || 0)+1;
    return ()=>{target.observers=Math.max(0,(target.observers || 0)-1);};
  }
  async function exportAll(resource, filters = {}) {
    const scope = generation(), companyId = company();
    const snapshot = JSON.parse(stable(filters));
    const items = [];
    let count = 0;
    do {
      const response = await read(resource, { ...snapshot, companyId, page: ++count, pageSize: 200 });
      if (scope !== generation()) throw new Error('公司或登录身份已变化，请重新导出');
      items.push(...(response.items || []));
      if (!response.items.length || items.length >= Number(response.pagination.total)) return items;
    } while (true);
  }
  return { slots, slot, page, refresh, clear, invalidate, observe, exportAll };
}
