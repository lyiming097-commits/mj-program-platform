const DEFAULT_KEEPALIVE_INTERVAL_MS = 10 * 60 * 1000;

export function loginSessionIdentityKey(session) {
  if (!session) {
    return "signed-out";
  }
  return [
    String(session.sessionId || ""),
    String(session.userId || ""),
    String(session.actorUserId || ""),
    session.isProxying ? "proxy" : "direct",
  ].join(":");
}

export function startSessionKeepAlive({
  validate,
  onValidated = null,
  onError = null,
  shouldRun = null,
  intervalMs = DEFAULT_KEEPALIVE_INTERVAL_MS,
}) {
  let stopped = false;
  let inFlight = null;
  let lastStartedAt = Date.now();
  const normalizedInterval = Math.max(Number(intervalMs) || DEFAULT_KEEPALIVE_INTERVAL_MS, 60_000);

  async function run({ force = false } = {}) {
    if (stopped || inFlight || (shouldRun && !shouldRun())) {
      return inFlight;
    }
    if (!force && Date.now() - lastStartedAt < normalizedInterval) {
      return null;
    }
    lastStartedAt = Date.now();
    inFlight = Promise.resolve()
      .then(() => validate())
      .then((session) => onValidated?.(session))
      .catch((error) => onError?.(error))
      .finally(() => {
        inFlight = null;
      });
    return inFlight;
  }

  const intervalId = window.setInterval(() => run({ force: true }), normalizedInterval);
  const handleFocus = () => run();
  const handleVisibilityChange = () => {
    if (document.visibilityState === "visible") {
      run();
    }
  };
  window.addEventListener("focus", handleFocus);
  document.addEventListener("visibilitychange", handleVisibilityChange);

  return () => {
    stopped = true;
    window.clearInterval(intervalId);
    window.removeEventListener("focus", handleFocus);
    document.removeEventListener("visibilitychange", handleVisibilityChange);
  };
}
