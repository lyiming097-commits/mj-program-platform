import { nextTick } from "vue";
import { isNavigationFailure, NavigationFailureType } from "vue-router";

// Portal owns tabs; Mall owns routing, permission guards and draft protection.
// A document load or hash assignment is not a successful SPA navigation.
export function installPortalNavigation(router) {
  if (window.parent === window || window.frameElement?.id !== "portal-frame-maijie-mall") {
    return { dispose: () => {}, captureNavigation: () => () => true };
  }
  let active = null;
  let currentGuardRoute = null;

  function captureNavigation(to) {
    currentGuardRoute = to;
    const owner = active?.navigating && to.fullPath === router.resolve(active.path).fullPath ? active : null;
    // Vue Router can turn a late guard redirect into a fresh navigation even
    // after its original push was superseded. Check before returning a redirect.
    return () => currentGuardRoute === to && (!owner || active === owner);
  }

  function finish(request, ok, message = "") {
    if (active !== request) return;
    active = null;
    const result = {
      type: "mj.portal.mall.navigate.result", requestId: request.id,
      ok, message, path: router.currentRoute.value.fullPath,
    };
    if (request.reply) request.reply(result);
    else window.parent.postMessage(result, window.location.origin);
  }

  function cancelActive(message = "已取消打开商城方案") {
    const request = active;
    if (!request) return;
    finish(request, false, message);
    if (request.navigating) {
      // Public Vue Router navigation to the current route supersedes an async
      // pending push without changing the current page or its working draft.
      void router.push(router.currentRoute.value.fullPath).catch(() => {});
    }
  }

  async function navigate(request) {
    try {
      await router.isReady();
      if (active !== request) return;
      if (request.mode === "navigate") {
        request.navigating = true;
        const failure = await router.push(request.path);
        request.navigating = false;
        if (active !== request) return;
        if (failure && !isNavigationFailure(failure, NavigationFailureType.duplicated)) {
          finish(request, false, "商城页面切换未完成，请先处理当前页面后重试");
          return;
        }
      }
      await nextTick();
      if (active !== request) return;
      const current = router.currentRoute.value;
      if (current.fullPath !== router.resolve(request.path).fullPath) {
        finish(request, false, current.path === "/access-denied"
          ? "暂无目标商城页面访问权限" : "商城未能打开目标方案，请重试");
        return;
      }
      finish(request, true);
    } catch {
      finish(request, false, "商城方案加载失败，请重试");
    }
  }

  function receive(data, reply = null) {
    if (!data || typeof data.requestId !== "string" || !data.requestId || data.requestId.length > 100) return;
    if (data.type === "mj.portal.mall.navigate.cancel") {
      if (active?.id === data.requestId) cancelActive();
      return true;
    }
    if (data.type !== "mj.portal.mall.navigate" || !["verify", "navigate"].includes(data.mode)
      || typeof data.path !== "string"
      || !(data.path === "/mall" || /^\/opportunity\/[^/?#]+\/solution(?:\/[^/?#]+)?(?:\?[^#]*)?$/.test(data.path))) return;
    if (active?.id === data.requestId) {
      if (reply) active.reply = reply;
      return true;
    }
    cancelActive("已由新的商城打开请求替代");
    const request = { id: data.requestId, path: data.path, mode: data.mode, navigating: false, reply };
    active = request;
    void navigate(request);
    return true;
  }

  function handleMessage(event) {
    if (event.origin !== window.location.origin || event.source !== window.parent) return;
    receive(event.data);
  }

  function handleDirect(event) {
    const detail = event.detail;
    if (event.target !== window || detail?.origin !== window.location.origin
      || detail?.source !== window.parent || typeof detail?.reply !== "function") return;
    // Same-origin DOM delivery survives embedded clients dropping window messages.
    // It accepts a request synchronously, but only Router completion replies success.
    if (receive(detail.data, detail.reply)) event.preventDefault();
  }

  window.addEventListener("message", handleMessage);
  window.addEventListener("mj.portal.mall.navigation", handleDirect);
  return {
    captureNavigation,
    dispose() {
      window.removeEventListener("message", handleMessage);
      window.removeEventListener("mj.portal.mall.navigation", handleDirect);
      cancelActive();
    },
  };
}
