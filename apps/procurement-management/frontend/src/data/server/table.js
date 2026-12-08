import { defaultTableConfig, validTableConfig } from '../../domain/progress-table.js';

function viewSignature(view) {
  return JSON.stringify(view, (_key, value) => value && typeof value === 'object' && !Array.isArray(value)
    ? Object.fromEntries(Object.keys(value).sort().map(key => [key, value[key]])) : value);
}

const prototypePeople = new Set(validTableConfig(defaultTableConfig()).views
  .filter(view => view.id.startsWith('person-')).map(viewSignature));

export function serverTableConfig(saved) {
  const config = validTableConfig(saved);
  const views = config.views
    .filter(view => !prototypePeople.has(viewSignature(view)))
    .map(view => view.id === 'all' && view.label === '2025销售订单汇总表'
      ? { ...view, label: '订单汇总表' } : view);
  if (!views.length) {
    const fallback = serverTableConfig();
    return { ...config, views: fallback.views, active: fallback.active };
  }
  return { ...config, views, active: views.some(view => view.id === config.active)
    ? config.active : views[0].id };
}
