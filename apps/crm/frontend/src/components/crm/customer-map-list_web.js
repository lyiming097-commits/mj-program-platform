import { expandVisitParticipants, uniqueDailyCustomerVisits } from './visit-counting_web.js';

export const MAP_COOPERATION_OPTIONS = [
  { value: 'current', label: '当前商机' },
  { value: 'year', label: '当年成交' },
  { value: 'historical', label: '历史成交' },
  { value: 'all', label: '全部成交' },
];

export function mapCustomerAmount(row, mode) {
  if (mode === 'year') return row.thisYearRevenue;
  if (mode === 'all') return row.historicalRevenue;
  if (mode === 'historical') {
    const cents = value => Math.round((Number(value) || 0) * 100);
    return (cents(row.historicalRevenue) - cents(row.thisYearRevenue)) / 100;
  }
  return row.currentRevenue;
}

export function countMapCustomerVisits(items = []) {
  const years = {};
  const visits = uniqueDailyCustomerVisits(expandVisitParticipants(items.filter(visit => !visit.deleted && !visit.deletedAt)));
  let total = 0;
  for (const visit of visits) {
    const date = String(visit.startTime || visit.date || '');
    if (!/^\d{4}-\d{2}-\d{2}/.test(date)) continue;
    const year = date.slice(0, 4);
    years[year] = (years[year] || 0) + 1;
    total += 1;
  }
  return { total, years };
}

// Read only the visible page, with bounded concurrency and per-customer caching.
// No customer or visit permissions are inferred from the map filters.
export function createMapVisitCounter(load, onChange, concurrency = 3) {
  const records = new Map();
  let queue = [];
  let active = 0;
  let disposed = false;
  const publish = (id, record) => {
    if (disposed) return;
    if (record) records.set(id, record);
    else records.delete(id);
    onChange(id, record);
  };
  function drain() {
    while (!disposed && active < concurrency && queue.length) {
      const id = queue.shift();
      active += 1;
      publish(id, { status: 'loading' });
      Promise.resolve().then(() => load(id)).then(items => {
        publish(id, { status: 'ready', ...countMapCustomerVisits(items) });
      }, error => {
        publish(id, { status: 'error', message: error?.message || '拜访次数加载失败' });
      }).finally(() => { active -= 1; drain(); });
    }
  }
  function enqueue(id) {
    if (disposed || !id || records.has(id)) return;
    publish(id, { status: 'queued' });
    queue.push(id);
  }
  return {
    show(ids) {
      if (disposed) return;
      const visible = new Set(ids.map(String).filter(Boolean));
      for (const id of queue) if (!visible.has(id)) publish(id, null);
      queue = queue.filter(id => visible.has(id));
      for (const id of visible) enqueue(id);
      drain();
    },
    retry(id) {
      if (disposed || records.get(id)?.status !== 'error') return;
      records.delete(id);
      enqueue(id);
      drain();
    },
    dispose() { disposed = true; queue = []; },
  };
}
