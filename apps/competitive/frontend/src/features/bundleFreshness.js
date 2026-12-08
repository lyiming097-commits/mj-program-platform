const APP_PATH = "/competitive/";
const BUNDLE_PATTERN = /\/competitive\/assets\/index-[^/]+\.js(?:[?#].*)?$/;
const BUNDLE_HTML_PATTERN = /\/competitive\/assets\/index-[^/"']+\.js/;
const CHECK_QUERY = "__competitive_bundle_check";
const MIN_CHECK_INTERVAL_MS = 30_000;

function loadedBundlePath() {
  const script = [...document.scripts].find((element) => (
    element.src && BUNDLE_PATTERN.test(element.src)
  ));
  return script ? new URL(script.src, window.location.href).pathname : "";
}

export function startBundleFreshnessCheck() {
  let checkPromise = null;
  let reloading = false;
  let disposed = false;
  let lastCheckedAt = 0;

  async function ensureCurrentBundle({ force = false } = {}) {
    const now = Date.now();
    if (!force && now - lastCheckedAt < MIN_CHECK_INTERVAL_MS) return true;
    const currentBundle = loadedBundlePath();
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
        const html = await response.text();
        const match = html.match(BUNDLE_HTML_PATTERN);
        if (!match || disposed) return true;
        const nextBundle = new URL(match[0], window.location.href).pathname;
        if (nextBundle === currentBundle) return true;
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

  function handleVisibilityChange() {
    if (document.visibilityState === "visible") void ensureCurrentBundle();
  }

  window.addEventListener("pageshow", handlePageShow);
  document.addEventListener("visibilitychange", handleVisibilityChange);
  void ensureCurrentBundle({ force: true });

  return () => {
    disposed = true;
    window.removeEventListener("pageshow", handlePageShow);
    document.removeEventListener("visibilitychange", handleVisibilityChange);
  };
}
