import { inject, provide, ref } from "vue";

export const PROCUREMENT_TOAST = Symbol("procurement-toast");

const DEFAULTS = {
  success: { duration: 4200 },
  info: { duration: 4200 },
  warning: { duration: 0 },
  error: { duration: 0 },
};

const TONES = new Set(Object.keys(DEFAULTS));

export function createProcurementToast() {
  const notices = ref([]);
  let sequence = 0;
  const timers = new Map();

  function dismiss(id) {
    const timer = timers.get(id);
    if (timer) globalThis.clearTimeout(timer);
    timers.delete(id);
    notices.value = notices.value.filter((notice) => notice.id !== id);
  }

  function push(message, tone = "info", options = {}) {
    const text = String(message || "").trim();
    if (!text) return "";
    const normalizedTone = TONES.has(tone) ? tone : "info";
    const existing = notices.value.find((notice) => notice.tone === normalizedTone && notice.message === text);
    if (existing) return existing.id;

    const id = `procurement-toast-${++sequence}`;
    const duration = options.duration ?? DEFAULTS[normalizedTone].duration;
    notices.value = [...notices.value, { id, message: text, tone: normalizedTone }].slice(-4);
    if (duration > 0) {
      timers.set(id, globalThis.setTimeout(() => dismiss(id), duration));
    }
    return id;
  }

  function fromResult(result, options = {}) {
    if (!result) return result;
    const failed = result.ok === false;
    const tone = failed ? "error" : result.refreshRequired ? "warning" : "success";
    const message = result.message || (failed ? options.errorFallback || "操作失败" : options.successFallback || "操作已完成");
    push(message, tone, options);
    return result;
  }

  return {
    notices,
    push,
    success: (message, options) => push(message, "success", options),
    info: (message, options) => push(message, "info", options),
    warning: (message, options) => push(message, "warning", options),
    error: (message, options) => push(message, "error", options),
    fromResult,
    dismiss,
    clear: () => notices.value.forEach((notice) => dismiss(notice.id)),
  };
}

const fallbackToast = createProcurementToast();

export function provideProcurementToast(toast) {
  provide(PROCUREMENT_TOAST, toast);
  return toast;
}

export function useProcurementToast() {
  return inject(PROCUREMENT_TOAST, fallbackToast);
}
