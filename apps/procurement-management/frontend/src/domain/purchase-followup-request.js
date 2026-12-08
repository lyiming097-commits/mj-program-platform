import { PLAN_TABS } from './purchase-plan.js';

/** Shared by the startup handoff and the mounted arrival list. */
export function followupRequest(search, account, query, kind = 'all') {
  const params = new URLSearchParams(search);
  let filters;
  try { filters = JSON.parse(params.get('planFilters') || '{}'); } catch { filters = {}; }
  if (!filters || Array.isArray(filters) || typeof filters !== 'object') filters = {};
  const status = params.get('planStatus') || 'follow';
  return {
    ledgerId: account === 'all' ? null : account || null,
    page: Math.max(1, Number(params.get('page')) || 1),
    pageSize: [20, 50, 100].includes(Number(params.get('pageSize'))) ? Number(params.get('pageSize')) : 20,
    ...(kind !== 'all' ? { kind } : {}),
    status: PLAN_TABS.some(([id]) => id === status) && (kind !== 'outsource' || !['pendingInspection', 'inspection', 'returns'].includes(status)) ? status : 'follow',
    scope: params.get('planScope') || 'all', q: query ?? params.get('q') ?? '', filters,
    group: params.get('planGroup') || '', sort: params.get('planSort') || 'risk',
    timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  };
}
