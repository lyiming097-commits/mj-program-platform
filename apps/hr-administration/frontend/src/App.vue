<script setup>
import { onBeforeUnmount, onMounted, ref } from "vue";
import { Network } from "@lucide/vue";
import { loginSessionIdentityKey, PlatformSidebar, PlatformTopBar, startSessionKeepAlive } from "@platform-ui";
import { apiPost } from "@/api";
import OrganizationDirectory from "@/components/OrganizationDirectory.vue";
import {
  LOGIN_SESSION_CHANGE_EVENT,
  clearLoginSession,
  logoutLoginSession,
  saveLoginSession,
  validateLoginSession,
} from "@/session";

const session = ref(null);
const checkingSession = ref(true);
const sessionError = ref("");
const profileBusy = ref(false);
const sidebarItems = [{ id: "organization", label: "组织架构", icon: Network }];
let stopKeepAlive;

function acceptSession(validated) {
  session.value = validated;
  saveLoginSession(validated, { broadcast: false });
}

function handleSessionError(error) {
  if ([401, 403].includes(error.status)) {
    session.value = null;
    clearLoginSession({ broadcast: false });
    window.location.replace("/auth/");
    return;
  }
  sessionError.value = error.message || "登录校验失败";
}

async function checkSession() {
  checkingSession.value = true;
  sessionError.value = "";
  try {
    acceptSession(await validateLoginSession());
  } catch (error) {
    handleSessionError(error);
  } finally {
    checkingSession.value = false;
  }
}

function handleSessionChange(event) {
  if (!session.value || profileBusy.value) return;
  const current = loginSessionIdentityKey(session.value);
  const changed = loginSessionIdentityKey(event.detail?.session);
  if (current !== changed) void checkSession();
}

async function runProfileAction(action) {
  if (profileBusy.value) return;
  profileBusy.value = true;
  sessionError.value = "";
  try {
    if (action === "logout") {
      await logoutLoginSession();
      window.location.replace("/auth/");
    } else {
      await apiPost("/api/auth/proxy/stop");
      await checkSession();
      if (session.value && !sessionError.value) saveLoginSession(session.value);
    }
  } catch (error) {
    sessionError.value = error.message || "账号操作失败";
  } finally {
    profileBusy.value = false;
  }
}

onMounted(() => {
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  void checkSession();
  stopKeepAlive = startSessionKeepAlive({
    shouldRun: () => Boolean(session.value) && !checkingSession.value,
    validate: () => validateLoginSession(),
    onValidated: acceptSession,
    onError: handleSessionError,
  });
});

onBeforeUnmount(() => {
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  stopKeepAlive?.();
});
</script>

<template>
  <div class="hr-app">
    <PlatformTopBar
      :session="session"
      :mobile-context="{ centerTitle: '人事行政系统' }"
      :show-feedback-action="false"
      :proxy-stopping="profileBusy"
      @logout="runProfileAction('logout')"
      @stop-proxy="runProfileAction('stop-proxy')"
    />
    <div class="hr-app-body">
      <PlatformSidebar
        class="hr-sidebar"
        module-title="人事行政系统"
        :module-icon="Network"
        :items="sidebarItems"
        active-item-id="organization"
      />
      <main class="hr-main" aria-label="人事行政系统">
        <p v-if="sessionError" class="hr-session-error" role="alert">
          {{ sessionError }}
          <button v-if="!session" class="hr-button" type="button" @click="checkSession">重试</button>
        </p>
        <p v-if="checkingSession" class="hr-session-state" role="status">正在校验登录…</p>
        <p v-else-if="session && !session.canManagePlatformSettings" class="hr-session-state" role="status">
          当前账号没有平台后台管理权限。
        </p>
        <OrganizationDirectory
          v-else-if="session"
          :key="loginSessionIdentityKey(session)"
        />
      </main>
    </div>
  </div>
</template>
