export function readWorkspaceUrlParam(key, fallback = "") {
  if (typeof window === "undefined") return fallback;
  const value = new URL(window.location.href).searchParams.get(key);
  return value === null ? fallback : value;
}

export function readWorkspaceUrlPage(key, fallback = 1) {
  const value = Number.parseInt(readWorkspaceUrlParam(key, ""), 10);
  return Number.isFinite(value) && value > 0 ? value : fallback;
}

export function replaceWorkspaceUrlParams(values) {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  Object.entries(values).forEach(([key, rawValue]) => {
    const value = String(rawValue ?? "").trim();
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  });
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(window.history.state, "", next);
}
