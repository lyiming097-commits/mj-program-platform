<script setup>
import { onBeforeUnmount, onMounted } from "vue";
import { loginSessionIdentityKey, startSessionKeepAlive } from "@platform-ui";
import {
  LOGIN_SESSION_CHANGE_EVENT,
  clearLoginSession,
  hasLoginSessionIdentity,
  loadLoginSession,
  saveLoginSession,
  validateLoginSession,
} from "@/session";

const props = defineProps({ workspace: Boolean });
const DESKTOP_VALIDATION_TIMEOUT_MS = 15_000;
const DESKTOP_VALIDATION_RETRY_MS = 5_000;
let currentIdentityKey = loginSessionIdentityKey(loadLoginSession());
let currentIdentityEstablished = hasLoginSessionIdentity(loadLoginSession());
let stopSessionKeepAlive = null;
let validationController = null;
let retryTimer = null;
let disposed = false;

function isDesktopWorkspace() {
  return props.workspace && window.matchMedia("(min-width: 768px)").matches;
}

function requestWorkspaceLeave(action) {
  const detail = { action, handled: false };
  window.dispatchEvent(new CustomEvent("mj-crm-request-leave", { detail }));
  if (!detail.handled) action();
}

function handleSessionChange(event) {
  const nextSession = event?.detail?.session ?? loadLoginSession();
  const nextIdentityKey = loginSessionIdentityKey(nextSession);
  if (currentIdentityEstablished && nextIdentityKey !== currentIdentityKey) {
    requestWorkspaceLeave(() => window.location.reload());
    return;
  }
  currentIdentityKey = nextIdentityKey;
  currentIdentityEstablished = hasLoginSessionIdentity(nextSession);
}

function redirectToLogin(error) {
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  clearLoginSession();
  const params = new URLSearchParams();
  const message = error instanceof Error ? error.message : "登录已失效";
  if (message) params.set("error", message);
  window.location.href = params.toString() ? `/auth/?${params.toString()}` : "/auth/";
}

function isSessionRejected(error) {
  return [401, 403].includes(Number(error?.status || 0));
}

async function validateSession() {
  const session = loadLoginSession();
  if (!isDesktopWorkspace()) return validateLoginSession(session);
  const controller = new AbortController();
  validationController = controller;
  const timeout = window.setTimeout(() => controller.abort(), DESKTOP_VALIDATION_TIMEOUT_MS);
  const startedIdentity = loginSessionIdentityKey(session);
  function checkIdentity(validated = null) {
    const latest = loadLoginSession();
    const latestIdentity = loginSessionIdentityKey(latest);
    if (startedIdentity === latestIdentity || (
      !hasLoginSessionIdentity(session) &&
      validated && latestIdentity === loginSessionIdentityKey({ ...session, ...validated })
    )) return;
    const error = new Error("登录身份已切换");
    error.code = "AUTH_SESSION_CHANGED";
    throw error;
  }
  try {
    const validated = await validateLoginSession(session, { signal: controller.signal }).catch(error => {
      checkIdentity();
      throw error;
    });
    checkIdentity(validated);
    return validated;
  } finally {
    window.clearTimeout(timeout);
    validationController = null;
  }
}

async function initializeSession() {
  try {
    const validated = await validateSession();
    if (disposed) return;
    const session = { ...(loadLoginSession() || {}), ...validated };
    currentIdentityKey = loginSessionIdentityKey(session);
    currentIdentityEstablished = hasLoginSessionIdentity(session);
    saveLoginSession(session);
    stopSessionKeepAlive = startSessionKeepAlive({
      shouldRun: () => Boolean(loadLoginSession()),
      validate: validateSession,
      onValidated: (validatedSession) => {
        if (disposed) return;
        const nextSession = { ...(loadLoginSession() || {}), ...validatedSession };
        const nextIdentityKey = loginSessionIdentityKey(nextSession);
        if (currentIdentityEstablished && nextIdentityKey !== currentIdentityKey) {
          requestWorkspaceLeave(() => window.location.reload());
          return;
        }
        currentIdentityKey = nextIdentityKey;
        currentIdentityEstablished = hasLoginSessionIdentity(nextSession);
        saveLoginSession(nextSession, { broadcast: false });
      },
      onError: (error) => {
        if (!disposed && isSessionRejected(error)) redirectToLogin(error);
      },
    });
  } catch (error) {
    if (disposed || error?.code === "AUTH_SESSION_CHANGED") return;
    if (!isDesktopWorkspace() || isSessionRejected(error)) {
      redirectToLogin(error);
      return;
    }
    retryTimer = window.setTimeout(initializeSession, DESKTOP_VALIDATION_RETRY_MS);
  }
}

onMounted(() => {
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  initializeSession();
});

onBeforeUnmount(() => {
  disposed = true;
  window.clearTimeout(retryTimer);
  validationController?.abort();
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  stopSessionKeepAlive?.();
});
</script>
