export const EMBED_TYPE = 'mj.procurement.scheduling';
export const EMBED_VERSION = 1;
const keys = ['apsView','apsWorkshop','apsState','apsQ','apsPage','apsRiskPage','apsSize','apsStart','apsEnd','apsPlan','apsSchedule','apsExecution','apsPriority','apsLocked','apsRisk','apsMetric','apsSort','apsGroup','apsDueStart','apsDueEnd','apsFocus','apsZoom','apsPoolSort','apsColumns','apsSheet','apsSheetKind','apsTaskMode','apsMaster','apsMasterPage','apsMasterSize','apsMasterScope','apsCalendarView','apsCalendarDate'];
const base = '/production-scheduling/workshop-scheduling/';
// Keep the public v1 navigation validation aligned with the procurement host.
function validSchedulingValue(key, value) {
  if (key === 'apsTaskMode') return ['master', 'sheet'].includes(value);
  if (key === 'apsMaster' || key === 'apsMasterScope') return /^[\da-f]{8}-[\da-f]{4}-[\da-f]{4}-[\da-f]{4}-[\da-f]{12}$/i.test(value);
  if (key === 'apsMasterPage') return /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value));
  if (key === 'apsMasterSize') return ['20', '50', '100'].includes(value);
  if (key === 'apsCalendarView') return ['week', 'fortnight', 'month', 'custom'].includes(value);
  if (key === 'apsCalendarDate') return /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(Date.parse(value + 'T12:00:00Z')) && new Date(value + 'T12:00:00Z').toISOString().slice(0, 10) === value;
  return true;
}
export function embedSearch(search = '') {
  const source = new URLSearchParams(search), result = new URLSearchParams();
  for (const key of keys) { const value = source.get(key); if (value && value.length <= 1000 && validSchedulingValue(key, value)) result.set(key, value); }
  result.set('apsView', source.get('apsView') === 'gantt' ? 'gantt' : 'tasks');
  result.sort(); return '?' + result;
}

// Transport only: authorization and business commands stay in the original App.
export function createProcurementBridge({ win = window, getState, onNavigate, onPrepareLeave, onResume, onSuspend }) {
  const initial = new URL(win.location.href), instanceId = initial.searchParams.get('embedInstance') || '';
  const enabled = win.parent !== win && initial.searchParams.get('embed') === 'procurement';
  let connected = false, sequence = 0, disposed = false, lastRequest = 0;
  const results = new Map(), pending = new Map();
  let commands = Promise.resolve();
  function send(kind, payload = {}) {
    if (!enabled || !connected || disposed) return;
    win.parent.postMessage({ type: EMBED_TYPE, version: EMBED_VERSION, instanceId, sequence: ++sequence, kind, ...payload }, win.location.origin);
  }
  const publish = () => send('state', { state: getState() });
  async function receive(event) {
    const data = event.data;
    if (!enabled || disposed || event.origin !== win.location.origin || event.source !== win.parent
      || data?.type !== EMBED_TYPE || data.version !== EMBED_VERSION || data.instanceId !== instanceId) return;
    if (data.kind === 'connect') { connected = true; send('connected'); publish(); return; }
    if (!connected || !Number.isSafeInteger(data.requestId) || data.requestId <= 0) return;
    if (pending.has(data.requestId)) { const result=await pending.get(data.requestId); send('result',{requestId:data.requestId,...result}); return; }
    if (results.has(data.requestId)) { send('result', { requestId: data.requestId, ...results.get(data.requestId) }); return; }
    if (data.requestId <= lastRequest) return;
    lastRequest = data.requestId;
    const task=commands.then(async()=>{
    let result;
    try {
      if (data.kind === 'navigate' && typeof data.path === 'string') {
        const target = new URL(data.path, win.location.origin);
        if (target.origin !== win.location.origin || target.pathname !== base || !['tasks','gantt'].includes(target.searchParams.get('apsView'))) throw new Error('无效的排程页面');
        result = await onNavigate(base + embedSearch(target.search));
      } else if (data.kind === 'prepare-leave' && typeof data.discard === 'boolean') result = await onPrepareLeave(data.discard);
      else if (data.kind === 'resume') { onResume(); result = { ok: true }; }
      else if (data.kind === 'suspend' && typeof data.suspended === 'boolean') { onSuspend(data.suspended); result = { ok: true }; }
      else if (data.kind === 'state') result = { ok: true };
      else result = {ok:false,message:'不支持的嵌入操作'};
    } catch (cause) { result = { ok: false, message: cause.message || '嵌入操作失败' }; }
    return result || {ok:true};
    });
    pending.set(data.requestId,task); commands=task.catch(()=>{});
    const result=await task; pending.delete(data.requestId);
    results.set(data.requestId, result);
    if (results.size > 100) results.delete(results.keys().next().value);
    publish(); send('result', { requestId: data.requestId, ...result });
  }
  if (enabled) win.addEventListener('message', receive);
  return {
    enabled, instanceId, publish,
    navigate: path => send('navigate', { path }),
    authRequired: () => send('auth-required'),
    canonicalPath(path) { const url = new URL(path, win.location.origin); const params = new URLSearchParams(embedSearch(url.search)); params.set('embed','procurement'); params.set('embedInstance',instanceId); return base + '?' + params; },
    dispose() { disposed = true; win.removeEventListener('message', receive); },
  };
}
