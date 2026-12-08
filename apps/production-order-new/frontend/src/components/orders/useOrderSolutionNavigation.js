import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { loginSessionIdentityKey } from '@platform-ui/session-keepalive.js';
import { LOGIN_SESSION_CHANGE_EVENT, loadLoginSession } from '@/session';
import { loadOpportunitySolutionProducts } from '@/api/crmParityApi';

function solutionDestination(value) {
  const url = new URL(value || '/maijie-mall/', window.location.origin);
  const schemeHash = /^#\/opportunity\/[A-Za-z0-9_-]+\/solution(?:\/[A-Za-z0-9_-]+)?$/;
  if (!['http:', 'https:'].includes(url.protocol)
    || url.origin !== window.location.origin
    || url.username || url.password || url.search
    || url.pathname !== '/maijie-mall/'
    || !['', '#/'].includes(url.hash) && !schemeHash.test(url.hash)) {
    throw new Error('方案地址无效，请稍后重试或联系管理员');
  }
  return url.href;
}

let workspaceRequestId = 0;

// Match CRM: let the Portal activate its Mall workspace while retaining this order frame.
export function useOrderSolutionNavigation({ recordId, opportunityId, disabled }) {
  const opening = ref(false);
  const error = ref('');
  let requestVersion = 0;
  let cancelWorkspaceRequest = null;
  let identity = loginSessionIdentityKey(loadLoginSession());
  const contextKey = () => JSON.stringify([recordId(), opportunityId()]);

  function cancelPending() {
    requestVersion += 1;
    cancelWorkspaceRequest?.();
    opening.value = false;
    error.value = '';
  }

  function handleSessionChange() {
    const next = loginSessionIdentityKey(loadLoginSession());
    if (next !== identity) cancelPending();
    identity = next;
  }

  function openWorkspace(url) {
    if (!window.frameElement?.hasAttribute('data-portal-embed')) {
      window.location.assign(url);
      return Promise.resolve();
    }
    const requestId = `order-solution-${Date.now()}-${++workspaceRequestId}`;
    return new Promise((resolve, reject) => {
      const controller = new AbortController();
      let finished = false;
      let messageSent = false;
      const finish = (ok, message = '', cancelHost = false) => {
        if (finished) return;
        finished = true;
        window.clearTimeout(timer);
        window.removeEventListener('message', onResult);
        cancelWorkspaceRequest = null;
        if (cancelHost) {
          controller.abort();
          if (messageSent) window.parent.postMessage({
            type: 'mj.portal.app.open.cancel', appId: 'maijie-mall', requestId,
          }, window.location.origin);
        }
        if (ok) resolve();
        else reject(new Error(message || '无法打开方案系统，请重试'));
      };
      function onResult(event) {
        if (event.source !== window.parent || event.origin !== window.location.origin
          || event.data?.type !== 'mj.portal.app.open.result' || event.data.requestId !== requestId) return;
        finish(event.data.ok, event.data.message);
      }
      const timer = window.setTimeout(() => finish(false, '门户未响应，方案未打开，请刷新首页后重试', true), 10000);
      cancelWorkspaceRequest = () => finish(false, '', true);
      window.addEventListener('message', onResult);
      let handled = false;
      try {
        handled = !window.frameElement.dispatchEvent(new CustomEvent('mj.portal.app.open', {
          bubbles: true, cancelable: true,
          detail: { appId: 'maijie-mall', url, requestId, signal: controller.signal, reply: finish },
        }));
      } catch {
        // Older Portal shells use the same-origin message channel.
      }
      if (!handled && !finished) {
        messageSent = true;
        window.parent.postMessage({ type: 'mj.portal.app.open', appId: 'maijie-mall', url, requestId }, window.location.origin);
      }
    });
  }

  async function openSolution(event) {
    if (event?.detail > 1 || disabled() || opening.value || !opportunityId()) return;
    error.value = '';
    opening.value = true;
    const version = ++requestVersion;
    const context = contextKey();
    const sessionIdentity = loginSessionIdentityKey(loadLoginSession());
    const linkedId = opportunityId();
    try {
      const response = await loadOpportunitySolutionProducts(linkedId);
      if (version !== requestVersion || context !== contextKey()
        || sessionIdentity !== loginSessionIdentityKey(loadLoginSession())) return;
      const target = solutionDestination(response?.projectDetailUrl);
      await openWorkspace(target);
    } catch (cause) {
      if (version === requestVersion) error.value = cause?.message || '方案读取失败，请重试';
    } finally {
      if (version === requestVersion) {
        opening.value = false;
      }
    }
  }

  watch(contextKey, cancelPending, { flush: 'sync' });
  onMounted(() => window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange));
  onBeforeUnmount(() => {
    window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
    cancelPending();
  });
  return { opening, error, openSolution };
}
