import { computed, inject, provide, ref } from "vue";

export const WAREHOUSE_CONFIRM = Symbol("warehouse-confirm");

const fallbackConfirm = createWarehouseConfirm();

function normalizeDescriptor(descriptor = {}) {
  return {
    title: descriptor.title || "确认操作",
    message: descriptor.message || "确认执行当前操作吗？",
    tone: descriptor.tone === "danger" ? "danger" : "primary",
    confirmText: descriptor.confirmText || "确认",
    cancelText: descriptor.cancelText || "取消",
    summary: Array.isArray(descriptor.summary)
      ? descriptor.summary.filter((item) => item && item.label && item.value !== undefined && item.value !== null && String(item.value).trim() !== "")
      : [],
    error: descriptor.error || "",
  };
}

export function createWarehouseConfirm() {
  const open = ref(false);
  const busy = ref(false);
  const descriptor = ref(normalizeDescriptor());
  let pending = null;
  let accepted = false;

  function close() {
    open.value = false;
    busy.value = false;
    accepted = false;
  }

  function finish(value) {
    if (!pending) return;
    const current = pending;
    pending = null;
    close();
    current(value);
  }

  function request(nextDescriptor) {
    if (open.value || pending) return Promise.resolve(false);
    descriptor.value = normalizeDescriptor(nextDescriptor);
    open.value = true;
    return new Promise((resolve) => {
      pending = resolve;
    });
  }

  function confirm() {
    if (busy.value || !pending) return;
    const current = pending;
    pending = null;
    accepted = true;
    busy.value = true;
    current(true);
  }

  function cancel() {
    if (busy.value) return;
    finish(false);
  }

  function setBusy(value) {
    busy.value = Boolean(value);
    if (!busy.value && accepted) close();
  }

  function release() {
    if (!accepted) return;
    close();
  }

  return {
    open,
    busy,
    descriptor,
    request,
    confirm,
    cancel,
    setBusy,
    release,
    state: computed(() => ({
      open: open.value,
      busy: busy.value,
      descriptor: descriptor.value,
    })),
  };
}

export function provideWarehouseConfirm(confirm) {
  provide(WAREHOUSE_CONFIRM, confirm);
  return confirm;
}

export function useWarehouseConfirm() {
  return inject(WAREHOUSE_CONFIRM, fallbackConfirm);
}
