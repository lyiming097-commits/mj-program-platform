import { readonly, ref } from "vue";

const toastMessage = ref("");
const readonlyToastMessage = readonly(toastMessage);
let toastTimer = null;

function notify(message) {
  const nextMessage = String(message ?? "").trim();
  globalThis.clearTimeout(toastTimer);
  toastTimer = null;
  toastMessage.value = nextMessage;
  if (!nextMessage) return;
  toastTimer = globalThis.setTimeout(() => {
    toastMessage.value = "";
    toastTimer = null;
  }, 2800);
}

export function useDevManagementNotifications() {
  return {
    toastMessage: readonlyToastMessage,
    notify,
  };
}
