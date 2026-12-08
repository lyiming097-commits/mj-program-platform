<script setup>
import { onBeforeUnmount, onMounted } from "vue";
import { startSessionKeepAlive } from "@platform-ui";
import { productArchiveIdentityKey } from "@/api";
import {
  clearLoginSession,
  LOGIN_SESSION_CHANGE_EVENT,
  loadLoginSession,
  saveLoginSession,
  validateLoginSession,
} from "@/session";

let identityKey = productArchiveIdentityKey(loadLoginSession());
let stopKeepAlive = null;

function requestWorkspaceLeave(action) {
  const detail = { action, handled: false };
  window.dispatchEvent(new CustomEvent("mj-product-archive-request-leave", { detail }));
  if (!detail.handled) action();
}

function redirectToLogin(error) {
  clearLoginSession();
  const params = new URLSearchParams();
  const message = error instanceof Error ? error.message : "登录已失效";
  if (message) params.set("error", message);
  window.location.assign(params.toString() ? `/auth/?${params.toString()}` : "/auth/");
}

function handleSessionChange(event) {
  const nextIdentityKey = productArchiveIdentityKey(event?.detail?.session ?? loadLoginSession());
  if (identityKey && nextIdentityKey !== identityKey) {
    requestWorkspaceLeave(() => window.location.reload());
    return;
  }
  identityKey = nextIdentityKey;
}

async function validateAndStore() {
  const nextSession = { ...(loadLoginSession() || {}), ...await validateLoginSession() };
  const nextIdentityKey = productArchiveIdentityKey(nextSession);
  if (identityKey && nextIdentityKey !== identityKey) {
    identityKey = nextIdentityKey;
    saveLoginSession(nextSession, { broadcast: false });
    requestWorkspaceLeave(() => window.location.reload());
    return nextSession;
  }
  identityKey = nextIdentityKey;
  saveLoginSession(nextSession, { broadcast: false });
  return nextSession;
}

onMounted(async () => {
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  try {
    await validateAndStore();
    stopKeepAlive = startSessionKeepAlive({
      shouldRun: () => Boolean(loadLoginSession()),
      validate: validateAndStore,
      onError: (error) => {
        if ([401, 403].includes(Number(error?.status || 0))) redirectToLogin(error);
      },
    });
  } catch (error) {
    redirectToLogin(error);
  }
});

onBeforeUnmount(() => {
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  stopKeepAlive?.();
});
</script>
