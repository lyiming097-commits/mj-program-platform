// A task source returns an opaque locateId, never a URL. Only the mounted task
// iframe may request navigation; the registered destination owns authorization,
// unsaved-change protection and the final location acknowledgment.
export function createTaskLocationBridge({ host = window, items, frame, activate, cancelActivation = () => {} }) {
  let pending = null;
  const post = (target, data) => {
    try { target?.postMessage(data, host.location.origin); }
    catch { /* A closed iframe must not interrupt cleanup or the other reply. */ }
  };
  function finish(ok, message = '') {
    const current = pending;
    if (!current) return;
    pending = null;
    host.clearInterval(current.poll); host.clearTimeout(current.timeout);
    if (!ok) {
      cancelActivation(current.activation);
      post(current.destination, { type: 'mj.task.locate.cancel', requestId: current.requestId });
    }
    post(current.source, { type: 'mj.task.locate.result', requestId: current.requestId, ok, message });
  }
  function handle(event) {
    if (event.origin !== host.location.origin) return false;
    const data = event.data;
    if (data?.type === 'mj.task.locate.result' && pending && event.source === pending.destination
      && data.requestId === pending.requestId) {
      finish(data.ok === true, typeof data.message === 'string' ? data.message.slice(0, 500) : ''); return true;
    }
    if (event.source !== frame('task-management')?.contentWindow) return false;
    if (data?.type === 'mj.task.locate.cancel') {
      if (pending?.requestId === data.requestId) finish(false, '已取消定位');
      return true;
    }
    if (data?.type !== 'mj.task.locate.open') return false;
    if (typeof data.requestId !== 'string' || !/^[a-zA-Z0-9-]{1,80}$/.test(data.requestId)
      || typeof data.appId !== 'string' || !/^[a-z][a-z0-9-]{0,49}$/.test(data.appId)
      || data.appId === 'task-management' || typeof data.locateId !== 'string'
      || !data.locateId.trim() || data.locateId.length > 512 || /[\x00-\x1f]/.test(data.locateId)) return true;
    const item = items().find(row => row.id === data.appId && !row.disabled);
    let allowed = false;
    try {
      const url = new URL(item?.href || '', host.location.origin);
      allowed = Boolean(item && url.origin === host.location.origin && ['http:', 'https:'].includes(url.protocol));
    } catch { /* An invalid registry entry cannot be navigated. */ }
    if (!allowed) {
      post(event.source, { type: 'mj.task.locate.result', requestId: data.requestId, ok: false,
        message: '来源应用未启用或无权访问' }); return true;
    }
    finish(false, '已切换到新的定位请求');
    const current = { source: event.source, requestId: data.requestId, destination: null };
    pending = current;
    current.activation = { pendingAction: null, isActive: () => pending === current,
      cancel: () => { if (pending === current) finish(false, '已取消打开来源'); } };
    activate(data.appId, current.activation);
    if (pending !== current) return true;
    const send = () => {
      if (pending !== current) return;
      const target = frame(data.appId);
      if (!target?.contentWindow) return;
      current.destination = target.contentWindow;
      post(current.destination, { type: 'mj.task.locate', requestId: data.requestId,
        appId: data.appId, locateId: data.locateId });
    };
    current.poll = host.setInterval(send, 300);
    current.timeout = host.setTimeout(() => { if (pending === current) finish(false, '来源系统尚未支持定位或响应超时'); }, 14000);
    send(); return true;
  }
  return { handle, dispose: () => finish(false, '工作区已关闭') };
}
