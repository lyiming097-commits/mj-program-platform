import { onBeforeUnmount, ref, watchEffect } from "vue";

const guards = new Map();
let guardSequence = 0;
let pageUnloadBypass = false;
const pendingPageWriteCount = ref(0);

function currentLocation() {
  if (typeof window === "undefined") return "";
  return `${window.location.pathname}${window.location.search}${window.location.hash}`;
}

function resolveValue(source) {
  if (typeof source === "function") return source();
  if (source && typeof source === "object" && "value" in source) return source.value;
  return source;
}

/**
 * Register one editing surface with the application navigation guard.
 * The URL is captured when the surface first becomes dirty so browser Back can
 * restore the exact workspace state before asking whether to leave.
 */
export function useUnsavedChangesGuard(source, {
  message = "当前页面的修改尚未保存，离开后本次修改不会保留。",
} = {}) {
  const token = Symbol("unsaved-changes-guard");
  const entry = {
    dirty: false,
    message,
    returnUrl: "",
    sequence: ++guardSequence,
  };
  guards.set(token, entry);

  const stop = watchEffect(() => {
    const dirty = Boolean(resolveValue(source));
    if (dirty && !entry.dirty) {
      entry.returnUrl = currentLocation();
      entry.sequence = ++guardSequence;
    }
    entry.dirty = dirty;
    if (!dirty) entry.returnUrl = "";
  });

  onBeforeUnmount(() => {
    stop();
    guards.delete(token);
  });
}

export function pendingUnsavedChanges() {
  const active = Array.from(guards.values())
    .filter((entry) => entry.dirty)
    .sort((left, right) => right.sequence - left.sequence);
  if (!active.length) return null;
  return {
    count: active.length,
    message: active[0].message,
    returnUrl: active.find((entry) => entry.returnUrl)?.returnUrl || "",
    blocked: pendingPageWriteCount.value > 0,
  };
}

export function hasUnsavedChanges() {
  return Boolean(pendingUnsavedChanges());
}

export function allowNextPageUnload() {
  pageUnloadBypass = true;
}

export function cancelPageUnloadBypass() {
  pageUnloadBypass = false;
}

export function shouldBypassPageUnload() {
  return pageUnloadBypass;
}

/**
 * Track writes at the shared API boundary. Navigation remains cancellable for
 * an ordinary dirty draft, but cannot discard a page while its write is still
 * in flight and the server outcome is unknown.
 */
export function trackPageWrite(action) {
  pendingPageWriteCount.value += 1;
  const finish = () => {
    pendingPageWriteCount.value = Math.max(0, pendingPageWriteCount.value - 1);
  };
  try {
    return Promise.resolve(action()).finally(finish);
  } catch (reason) {
    finish();
    throw reason;
  }
}
