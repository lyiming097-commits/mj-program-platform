// Public embedding contract, v1. Keep in sync with production-scheduling's
// documented procurement-embed contract, without importing App internals.
export const EMBED_TYPE = 'mj.procurement.scheduling';
export const EMBED_VERSION = 1;
export const PROCUREMENT_SCHEDULING_PATH = '/procurement-management/workshop-scheduling/';
export const PRODUCTION_SCHEDULING_PATH = '/production-scheduling/workshop-scheduling/';
export const SCHEDULING_KEYS = ['apsView','apsWorkshop','apsState','apsQ','apsPage','apsRiskPage','apsSize','apsStart','apsEnd','apsPlan','apsSchedule','apsExecution','apsPriority','apsLocked','apsRisk','apsMetric','apsSort','apsGroup','apsDueStart','apsDueEnd','apsFocus','apsZoom','apsPoolSort','apsColumns','apsSheet','apsSheetKind','apsTaskMode','apsMaster','apsMasterPage','apsMasterSize','apsMasterScope','apsCalendarView','apsCalendarDate'];

// Validate the additional navigation state using the public v1 contract.
function validSchedulingValue(key, value) {
  if (key === 'apsTaskMode') return ['master', 'sheet'].includes(value);
  if (key === 'apsMaster' || key === 'apsMasterScope') return /^[\da-f]{8}-[\da-f]{4}-[\da-f]{4}-[\da-f]{4}-[\da-f]{12}$/i.test(value);
  if (key === 'apsMasterPage') return /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value));
  if (key === 'apsMasterSize') return ['20', '50', '100'].includes(value);
  if (key === 'apsCalendarView') return ['week', 'fortnight', 'month', 'custom'].includes(value);
  if (key === 'apsCalendarDate') return /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(Date.parse(value + 'T12:00:00Z')) && new Date(value + 'T12:00:00Z').toISOString().slice(0, 10) === value;
  return true;
}

export function schedulingSearch(search = '') {
  const source = new URLSearchParams(search), result = new URLSearchParams();
  for (const key of SCHEDULING_KEYS) {
    const value = source.get(key);
    if (value && value.length <= 1000 && validSchedulingValue(key, value)) result.set(key, value);
  }
  result.set('apsView', source.get('apsView') === 'gantt' ? 'gantt' : 'tasks');
  result.sort();
  return '?' + result.toString();
}

export function embeddedProductionPath(search, instanceId) {
  const params = new URLSearchParams(schedulingSearch(search));
  params.set('embed', 'procurement'); params.set('embedInstance', instanceId);
  return PRODUCTION_SCHEDULING_PATH + '?' + params;
}

export function procurementSchedulingTarget(path, origin) {
  let url; try { url = new URL(path, origin); } catch { return null; }
  if (url.origin !== origin || url.pathname !== PRODUCTION_SCHEDULING_PATH) return null;
  if (!['tasks', 'gantt'].includes(url.searchParams.get('apsView'))) return null;
  return PROCUREMENT_SCHEDULING_PATH + schedulingSearch(url.search);
}

export function validEmbedMessage(event, frameWindow, origin, instanceId) {
  const data = event.data;
  return event.origin === origin && event.source === frameWindow && data?.type === EMBED_TYPE
    && data.version === EMBED_VERSION && data.instanceId === instanceId
    && Number.isSafeInteger(data.sequence) && data.sequence > 0;
}
