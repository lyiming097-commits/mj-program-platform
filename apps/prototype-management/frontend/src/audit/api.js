import { apiGet } from '../api';
// The shared client owns authentication and timeouts. Cancellation discards its
// result locally without changing the shared platform package.
function cancelable(promise, signal) {
 if (!signal) return promise;
 return new Promise((resolve, reject) => {
  const abort = () => reject(new DOMException('查询已取消', 'AbortError'));
  if (signal.aborted) { promise.catch(() => {}); abort(); return; }
  signal.addEventListener('abort', abort, { once:true });
  promise.then(value => { if (!signal.aborted) resolve(value); }, error => { if (!signal.aborted) reject(error); }).finally(() => signal.removeEventListener('abort', abort));
 });
}
const root='/api/prototype-management/audit/';
export const auditApi = {
 list(params, signal) { return cancelable(apiGet(root, params), signal); },
 detail(id, signal) { return cancelable(apiGet(root+encodeURIComponent(id)+'/'), signal); },
 options(signal) { return cancelable(apiGet(root+'options/'), signal); },
};
