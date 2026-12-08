const APP_PATH = "/maijie-mall/";
const BUNDLE_PATTERN = /\/maijie-mall\/assets\/index-[^/]+\.js(?:[?#].*)?$/;
const BUNDLE_HTML_PATTERN = /\/maijie-mall\/assets\/index-[^/"']+\.js/;
const CHECK_QUERY = "__maijie_mall_bundle_check";
const MIN_CHECK_INTERVAL_MS = 30_000;

export function findLoadedBundlePath(scripts, locationHref) {
  const script = [...scripts].find((element) => (
    element.src && BUNDLE_PATTERN.test(element.src)
  ));
  return script ? new URL(script.src, locationHref).pathname : "";
}

export function findBundlePathInHtml(html, locationHref) {
  const match = String(html || "").match(BUNDLE_HTML_PATTERN);
  return match ? new URL(match[0], locationHref).pathname : "";
}

export function startBundleFreshnessCheck() {
  let checkPromise = null;
  let reloading = false;
  let disposed = false;
  let lastCheckedAt = 0;

  async function ensureCurrentBundle({ force = false } = {}) {
    const now = Date.now();
    if (!force && now - lastCheckedAt < MIN_CHECK_INTERVAL_MS) return true;

    const currentBundle = findLoadedBundlePath(document.scripts, window.location.href);
    if (!currentBundle || reloading || disposed) return !reloading;
    if (checkPromise) return checkPromise;
    lastCheckedAt = now;

    checkPromise = fetch(`${APP_PATH}?${CHECK_QUERY}=${now}`, {
      cache: "no-store",
      credentials: "same-origin",
      headers: { Accept: "text/html" },
    })
      .then(async (response) => {
        if (!response.ok || disposed) return true;
        const nextBundle = findBundlePathInHtml(await response.text(), window.location.href);
        if (!nextBundle || nextBundle === currentBundle || disposed) return true;
        reloading = true;
        window.location.reload();
        return false;
      })
      .catch(() => true)
      .finally(() => {
        checkPromise = null;
      });

    return checkPromise;
  }

  function handlePageShow() {
    void ensureCurrentBundle({ force: true });
  }

  function handleFocus() {
    void ensureCurrentBundle();
  }

  function handleVisibilityChange() {
    if (document.visibilityState === "visible") void ensureCurrentBundle();
  }

  window.addEventListener("pageshow", handlePageShow);
  window.addEventListener("focus", handleFocus);
  document.addEventListener("visibilitychange", handleVisibilityChange);
  void ensureCurrentBundle({ force: true });

  return () => {
    disposed = true;
    window.removeEventListener("pageshow", handlePageShow);
    window.removeEventListener("focus", handleFocus);
    document.removeEventListener("visibilitychange", handleVisibilityChange);
  };
}
