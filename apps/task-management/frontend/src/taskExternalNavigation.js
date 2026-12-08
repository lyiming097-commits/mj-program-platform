export function openExternalTaskLocation(location, { host = window, timeoutMs = 15000, signal } = {}) {
  if (!/^[a-z][a-z0-9-]{0,49}$/.test(location?.appId || '') || typeof location?.locateId !== 'string'
    || !location.locateId.trim() || location.locateId.length > 512 || /[\x00-\x1f]/.test(location.locateId)) {
    return Promise.reject(new Error('来源定位信息无效'));
  }
  if (host.parent === host) return Promise.reject(new Error('请从平台首页打开任务系统后定位来源'));
  if (signal?.aborted) return Promise.reject(new Error('已取消定位'));
  return new Promise((resolve, reject) => {
    const requestId = crypto.randomUUID(), origin = host.location.origin;
    const finish = (error) => {
      host.clearTimeout(timer); host.removeEventListener('message', receive);
      signal?.removeEventListener('abort', cancel);
      if (error) reject(error); else resolve();
    };
    const receive = event => {
      if (event.origin !== origin || event.source !== host.parent || event.data?.type !== 'mj.task.locate.result'
        || event.data.requestId !== requestId) return;
      finish(event.data.ok === true ? null : new Error(event.data.message || '来源位置未能打开'));
    };
    const cancel = () => {
      host.parent.postMessage({ type: 'mj.task.locate.cancel', requestId }, origin);
      finish(new Error('已取消定位'));
    };
    const timer = host.setTimeout(() => {
      host.parent.postMessage({ type: 'mj.task.locate.cancel', requestId }, origin);
      finish(new Error('来源系统尚未响应定位，请稍后重试'));
    }, timeoutMs);
    host.addEventListener('message', receive);
    signal?.addEventListener('abort', cancel, { once: true });
    host.parent.postMessage({ type: 'mj.task.locate.open', requestId, ...location }, origin);
  });
}
