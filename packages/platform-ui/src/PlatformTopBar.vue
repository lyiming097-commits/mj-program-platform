<script setup>
import { backdropDismiss as vBackdropDismiss } from "./backdrop-dismiss.js";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  CircleCheck,
  LoaderCircle,
  LogOut,
  Menu,
  MessageSquarePlus,
  UserCheck,
  UserRoundX,
} from "@lucide/vue";
import { createPlatformApiClient } from "./api-client.js";
import { registerPlatformAppTab } from "./app-tab-navigation.js";
import {
  inferPlatformFeedbackAppId,
  normalizePlatformFeedbackContext,
  PLATFORM_FEEDBACK_CREATE_EVENT,
  PLATFORM_FEEDBACK_CREATED_EVENT,
} from "./feedback-source.js";
import PlatformFeedbackDrawer from "./PlatformFeedbackDrawer.vue";
import PlatformSuggestionReminder from "./PlatformSuggestionReminder.vue";
import { loginSessionIdentityKey } from "./session-keepalive.js";
import { createPlatformSessionStore } from "./session-store.js";

const FEEDBACK_SUMMARY_REFRESH_INTERVAL_MS = 60_000;
const FEEDBACK_WORKFLOW_CHANGED_EVENT = "platform-feedback-workflow-changed";
const FEEDBACK_CONFIRMATION_URL = "/feedback/?scope=all&view=confirm";
const FEEDBACK_IN_PROGRESS_URL = "/feedback/?scope=assigned&stage=processing";
const apiBaseUrl = typeof window === "undefined" ? "" : window.location.origin;
const sessionStore = createPlatformSessionStore({ apiBaseUrl });
const desktopViewport = typeof window === "undefined" ? null : window.matchMedia("(min-width: 768px)");
const isDesktopViewport = ref(desktopViewport?.matches ?? false);
const { apiGet } = createPlatformApiClient({
  apiBaseUrl,
  sessionStore,
  defaultTimeoutMs: 10_000,
});

const props = defineProps({
  brandTitle: { type: String, default: "迈杰教育科技" },
  session: { type: Object, default: null },
  settingItems: { type: Array, default: () => [] },
  showLogoutAction: { type: Boolean, default: true },
  showFeedbackAction: { type: Boolean, default: true },
  feedbackNavigationInWorkspace: { type: Boolean, default: false },
  showMenuButton: { type: Boolean, default: false },
  feedbackAppId: { type: String, default: undefined },
  suggestionAppId: { type: String, default: "" },
  mobileContext: { type: Object, default: null },
  proxyStopping: { type: Boolean, default: false },
  closeKey: { type: [Number, String], default: 0 },
  fixed: { type: Boolean, default: false },
});

const emit = defineEmits([
  "center-click",
  "logout",
  "navigate",
  "stop-proxy",
  "toggle-menu",
  "profile-open-change",
  "feedback-workspace-navigate",
  "suggestion-workspace-navigate",
]);

const profileMenuOpen = ref(false);
const feedbackDrawerOpen = ref(false);
const feedbackContext = ref({
  appId: "",
  sourceId: "",
  sourceTypeLabel: "",
  sourceLabel: "",
  initialTitle: "",
  titleHint: "",
});
const feedbackToastMessage = ref("");
const feedbackTaskSummary = ref({
  awaitingConfirmationCount: null,
  inProgressCount: null,
});
const userAvatarLoadFailed = ref(false);
const rootRef = ref(null);
const profileButtonRef = ref(null);
let feedbackToastTimer = null;
let feedbackSummaryTimer = null;
let feedbackSummaryRequestSequence = 0;
let unregisterAppTab = null;

function normalizedText(value) {
  return String(value || "").trim();
}

function looksLikeUserId(value) {
  return /^[0-9A-Za-z_-]{12,}$/.test(normalizedText(value));
}

const userId = computed(() => normalizedText(props.session?.userId));
const userDisplayName = computed(() => {
  const displayName = normalizedText(props.session?.nick || props.session?.name);
  if (displayName && displayName !== userId.value && !looksLikeUserId(displayName)) {
    return displayName;
  }
  return props.session?.canUseSystemAdmin ? "系统管理员" : "已登录用户";
});
const userAvatarUrl = computed(() => (
  props.session?.avatarUrl || props.session?.avatar || props.session?.avatar_url || ""
));
const hasUserAvatar = computed(() => Boolean(userAvatarUrl.value && !userAvatarLoadFailed.value));
const userInitial = computed(() => String(userDisplayName.value || "迈").trim().slice(0, 1) || "迈");
const isProxying = computed(() => Boolean(props.session?.isProxying));
const actorDisplay = computed(() => (
  props.session?.actorDisplay || props.session?.actorName || props.session?.actorUserId || ""
));
const leftTitle = computed(() => props.mobileContext?.leftTitle || props.brandTitle);
const centerTitle = computed(() => props.mobileContext?.centerTitle || "");
const showMobileContext = computed(() => Boolean(props.mobileContext));
const sessionIdentity = computed(() => loginSessionIdentityKey(props.session));
const inferredFeedbackAppId = inferPlatformFeedbackAppId({
  baseUrl: import.meta.env.BASE_URL,
  pathname: typeof window === "undefined" ? "" : window.location.pathname,
});
const configuredFeedbackAppId = computed(() => (
  props.feedbackAppId === undefined ? inferredFeedbackAppId : normalizedText(props.feedbackAppId)
));

function normalizedTaskCount(value) {
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed >= 0 ? parsed : null;
}

function taskCountText(value) {
  return value === null ? "--" : String(value);
}

function taskCountDescription(value) {
  return value === null ? "数量暂不可用" : `${value} 条`;
}

async function refreshFeedbackTaskSummary({ reset = false } = {}) {
  if (!props.showFeedbackAction) return;
  if (reset) {
    feedbackTaskSummary.value = {
      awaitingConfirmationCount: null,
      inProgressCount: null,
    };
  }
  const sequence = ++feedbackSummaryRequestSequence;
  try {
    const data = await apiGet("/api/feedback/task-summary");
    if (sequence !== feedbackSummaryRequestSequence) return;
    feedbackTaskSummary.value = {
      awaitingConfirmationCount: normalizedTaskCount(data?.awaitingConfirmationCount),
      inProgressCount: normalizedTaskCount(data?.inProgressCount),
    };
  } catch {
    if (sequence !== feedbackSummaryRequestSequence) return;
    feedbackTaskSummary.value = {
      awaitingConfirmationCount: null,
      inProgressCount: null,
    };
  }
}

function handleFeedbackSummaryRefresh() {
  refreshFeedbackTaskSummary();
}

function handleVisibilityChange() {
  if (document.visibilityState === "visible") refreshFeedbackTaskSummary();
}

function toggleProfileMenu() {
  profileMenuOpen.value = !profileMenuOpen.value;
  emit("profile-open-change", profileMenuOpen.value);
}

function closeProfileMenu() {
  if (!profileMenuOpen.value) {
    return;
  }
  profileMenuOpen.value = false;
  emit("profile-open-change", false);
}

function handleAvatarError() {
  userAvatarLoadFailed.value = true;
}

function handleDocumentClick(event) {
  if (rootRef.value?.contains(event.target)) {
    return;
  }
  closeProfileMenu();
}

function handleProfileEscape(event) {
  if (!isDesktopViewport.value || !profileMenuOpen.value || event.key !== "Escape" || event.defaultPrevented) return;
  event.preventDefault();
  event.stopPropagation();
  closeProfileMenu();
  profileButtonRef.value?.focus();
}

function navigate(item) {
  closeProfileMenu();
  emit("navigate", item);
}

function logout() {
  closeProfileMenu();
  emit("logout");
}

function stopProxy() {
  if (props.proxyStopping) {
    return;
  }
  closeProfileMenu();
  emit("stop-proxy");
}

function openFeedback(context = {}) {
  closeProfileMenu();
  if (feedbackDrawerOpen.value) return;
  const detail = context && typeof context === "object" ? context : {};
  feedbackContext.value = {
    ...normalizePlatformFeedbackContext({
      appId: configuredFeedbackAppId.value,
      sourceId: detail.sourceId,
    }),
    sourceTypeLabel: normalizedText(detail.sourceTypeLabel),
    sourceLabel: normalizedText(detail.sourceLabel),
    initialTitle: normalizedText(detail.initialTitle).slice(0, 200),
    titleHint: normalizedText(detail.titleHint).slice(0, 200),
  };
  feedbackDrawerOpen.value = true;
}

function openFeedbackFromTopBar() {
  openFeedback();
}

function handleFeedbackTaskClick(event, path) {
  closeProfileMenu();
  if (!props.feedbackNavigationInWorkspace || !isDesktopViewport.value
    || event.defaultPrevented || event.button !== 0
    || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  emit("feedback-workspace-navigate", path);
}

function handleFeedbackCreateRequest(event) {
  openFeedback(event?.detail);
}

function handleFeedbackCreated(item) {
  feedbackToastMessage.value = item?.id ? "保存成功，提议已提交" : "提议已提交";
  window.clearTimeout(feedbackToastTimer);
  feedbackToastTimer = window.setTimeout(() => {
    feedbackToastMessage.value = "";
    feedbackToastTimer = null;
  }, 3200);
  window.dispatchEvent(new CustomEvent(PLATFORM_FEEDBACK_CREATED_EVENT, { detail: item }));
}

watch(userAvatarUrl, () => {
  userAvatarLoadFailed.value = false;
});

watch(() => props.closeKey, () => {
  closeProfileMenu();
});

watch(sessionIdentity, (nextIdentity, previousIdentity) => {
  if (nextIdentity === previousIdentity) return;
  refreshFeedbackTaskSummary({ reset: true });
});

onMounted(() => {
  desktopViewport?.addEventListener("change", handleDesktopViewportChange);
  unregisterAppTab = registerPlatformAppTab(import.meta.env.BASE_URL);
  document.addEventListener("click", handleDocumentClick);
  document.addEventListener("keydown", handleProfileEscape);
  document.addEventListener("visibilitychange", handleVisibilityChange);
  window.addEventListener(PLATFORM_FEEDBACK_CREATE_EVENT, handleFeedbackCreateRequest);
  window.addEventListener(PLATFORM_FEEDBACK_CREATED_EVENT, handleFeedbackSummaryRefresh);
  window.addEventListener(FEEDBACK_WORKFLOW_CHANGED_EVENT, handleFeedbackSummaryRefresh);
  window.addEventListener("focus", handleFeedbackSummaryRefresh);
  feedbackSummaryTimer = window.setInterval(
    handleFeedbackSummaryRefresh,
    FEEDBACK_SUMMARY_REFRESH_INTERVAL_MS,
  );
  refreshFeedbackTaskSummary();
});

onBeforeUnmount(() => {
  desktopViewport?.removeEventListener("change", handleDesktopViewportChange);
  unregisterAppTab?.();
  feedbackSummaryRequestSequence += 1;
  document.removeEventListener("click", handleDocumentClick);
  document.removeEventListener("keydown", handleProfileEscape);
  document.removeEventListener("visibilitychange", handleVisibilityChange);
  window.removeEventListener(PLATFORM_FEEDBACK_CREATE_EVENT, handleFeedbackCreateRequest);
  window.removeEventListener(PLATFORM_FEEDBACK_CREATED_EVENT, handleFeedbackSummaryRefresh);
  window.removeEventListener(FEEDBACK_WORKFLOW_CHANGED_EVENT, handleFeedbackSummaryRefresh);
  window.removeEventListener("focus", handleFeedbackSummaryRefresh);
  window.clearInterval(feedbackSummaryTimer);
  window.clearTimeout(feedbackToastTimer);
});

function handleDesktopViewportChange(event) {
  isDesktopViewport.value = event.matches;
}
</script>

<template>
  <header
    ref="rootRef"
    class="platform-topbar"
    :class="{
      'platform-topbar-mobile-context': showMobileContext,
      'has-feedback-task-nav': showFeedbackAction,
      'is-fixed': fixed,
    }"
  >
    <div class="platform-topbar-left" :class="{ 'platform-topbar-left-context': showMobileContext }">
      <button
        v-if="showMenuButton && !showMobileContext"
        type="button"
        class="platform-topbar-menu-button"
        aria-label="打开导航菜单"
        @click.stop="emit('toggle-menu')"
      >
        <Menu class="platform-topbar-menu-icon" />
      </button>

      <button
        v-if="showMobileContext"
        type="button"
        class="platform-topbar-module-trigger"
        :aria-label="`打开${leftTitle}模块菜单`"
        @click.stop="emit('toggle-menu')"
      >
        <Menu class="platform-topbar-module-menu-icon" aria-hidden="true" />
        <span class="platform-topbar-module-title">{{ leftTitle }}</span>
      </button>

      <div v-else class="platform-topbar-brand" :title="brandTitle">
        {{ brandTitle }}
      </div>
    </div>

    <slot name="workspace" />

    <button
      v-if="centerTitle"
      type="button"
      class="platform-topbar-center"
      :disabled="!mobileContext?.menuEvent"
      @click.stop="emit('center-click')"
    >
      <span class="platform-topbar-center-title">{{ centerTitle }}</span>
    </button>

    <div class="platform-topbar-right">
      <PlatformSuggestionReminder v-if="showFeedbackAction && isDesktopViewport && suggestionAppId"
        :app-id="suggestionAppId" :api-get="apiGet" :identity="sessionIdentity" :close-key="closeKey"
        @navigate="emit('suggestion-workspace-navigate', $event)" />
      <nav
        v-if="showFeedbackAction"
        class="platform-topbar-task-nav"
        aria-label="我的提议任务"
      >
        <a
          :href="FEEDBACK_CONFIRMATION_URL"
          class="platform-topbar-task-link"
          data-ai-action="feedback.tasks.awaiting-confirmation.open"
          title="查看等我确认任务"
          :aria-label="`等我确认，${taskCountDescription(feedbackTaskSummary.awaitingConfirmationCount)}`"
          @click="handleFeedbackTaskClick($event, FEEDBACK_CONFIRMATION_URL)"
        >
          <CircleCheck class="platform-topbar-task-icon" aria-hidden="true" />
          <span class="platform-topbar-task-label">等我确认</span>
          <span class="platform-topbar-task-count" aria-live="polite">
            {{ taskCountText(feedbackTaskSummary.awaitingConfirmationCount) }}
          </span>
        </a>
        <a
          :href="FEEDBACK_IN_PROGRESS_URL"
          class="platform-topbar-task-link"
          data-ai-action="feedback.tasks.in-progress.open"
          title="查看进行中任务"
          :aria-label="`进行中，${taskCountDescription(feedbackTaskSummary.inProgressCount)}`"
          @click="handleFeedbackTaskClick($event, FEEDBACK_IN_PROGRESS_URL)"
        >
          <LoaderCircle class="platform-topbar-task-icon" aria-hidden="true" />
          <span class="platform-topbar-task-label">进行中</span>
          <span class="platform-topbar-task-count" aria-live="polite">
            {{ taskCountText(feedbackTaskSummary.inProgressCount) }}
          </span>
        </a>
        <button
          type="button"
          class="platform-topbar-feedback-button"
          data-platform-feedback-action
          data-ai-action="feedback.create.open"
          title="打开我要提议"
          aria-label="我要提议，打开新增抽屉"
          @click.stop="openFeedbackFromTopBar"
        >
          <MessageSquarePlus class="platform-topbar-feedback-icon" />
          <span class="platform-topbar-feedback-label">我要提议</span>
        </button>
      </nav>

      <div class="platform-topbar-profile" @click.stop>
      <button ref="profileButtonRef" type="button" class="platform-topbar-profile-button" :aria-expanded="profileMenuOpen" @click.stop="toggleProfileMenu">
        <div class="platform-topbar-profile-copy">
          <div class="platform-topbar-profile-name">{{ userDisplayName }}</div>
          <div class="platform-topbar-profile-id">{{ userId || "迈杰教育科技" }}</div>
        </div>
        <span class="platform-topbar-avatar" :class="{ 'is-fallback': !hasUserAvatar }">
          <img
            v-if="hasUserAvatar"
            :src="userAvatarUrl"
            :alt="userDisplayName"
            class="platform-topbar-avatar-image"
            referrerpolicy="no-referrer"
            @error="handleAvatarError"
          />
          <span v-else>{{ userInitial }}</span>
        </span>
      </button>

      <div v-if="profileMenuOpen" class="platform-profile-mask" v-backdrop-dismiss="closeProfileMenu" />
      <div v-if="profileMenuOpen" class="platform-profile-menu">
        <div class="platform-profile-card">
          <div class="platform-profile-card-avatar" :class="{ 'is-fallback': !hasUserAvatar }">
            <img
              v-if="hasUserAvatar"
              :src="userAvatarUrl"
              :alt="userDisplayName"
              class="platform-topbar-avatar-image"
              referrerpolicy="no-referrer"
              @error="handleAvatarError"
            />
            <span v-else>{{ userInitial }}</span>
          </div>
          <div class="platform-profile-card-copy">
            <div class="platform-profile-card-name">{{ userDisplayName }}</div>
            <div class="platform-profile-card-id">{{ userId || "迈杰教育科技" }}</div>
            <div v-if="isProxying" class="platform-profile-proxy">
              由 {{ actorDisplay || "原账号" }} 代理
            </div>
          </div>
        </div>

        <button
          v-for="item in settingItems"
          :key="item.id || item.path || item.label"
          type="button"
          class="platform-profile-action"
          @click="navigate(item)"
        >
          <span class="platform-profile-action-icon">
            <component :is="item.icon" class="platform-profile-icon" />
          </span>
          <span class="platform-profile-action-label">{{ item.label }}</span>
        </button>

        <div v-if="isProxying || showLogoutAction" class="platform-profile-divider" />

        <button
          v-if="isProxying"
          type="button"
          class="platform-profile-action platform-profile-action-warning"
          :disabled="proxyStopping"
          @click="stopProxy"
        >
          <span class="platform-profile-action-icon">
            <UserRoundX v-if="!proxyStopping" class="platform-profile-icon" />
            <UserCheck v-else class="platform-profile-icon" />
          </span>
          <span class="platform-profile-action-label">{{ proxyStopping ? "退出中..." : "退出代理" }}</span>
        </button>

        <button
          v-if="showLogoutAction"
          type="button"
          class="platform-profile-action platform-profile-action-danger"
          @click="logout"
        >
          <span class="platform-profile-action-icon">
            <LogOut class="platform-profile-icon" />
          </span>
          <span class="platform-profile-action-label">退出登录</span>
        </button>
      </div>
      </div>
    </div>
  </header>

    <PlatformFeedbackDrawer
    v-model:open="feedbackDrawerOpen"
    :app-id="feedbackContext.appId"
    :source-id="feedbackContext.sourceId"
    :source-type-label="feedbackContext.sourceTypeLabel"
    :source-label="feedbackContext.sourceLabel"
    :initial-title="feedbackContext.initialTitle"
    :title-hint="feedbackContext.titleHint"
    @created="handleFeedbackCreated"
    />

  <Teleport to="body">
    <div v-if="feedbackToastMessage" class="platform-feedback-toast" role="status" aria-live="polite">
      {{ feedbackToastMessage }}
    </div>
  </Teleport>
</template>

<style scoped>
.platform-topbar {
  position: relative;
  z-index: 40;
  display: flex;
  height: 56px;
  min-height: 56px;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid #e2e8f0;
  background: #ffffff;
  padding: 0 16px;
  color: #0f172a;
}

.platform-feedback-toast {
  position: fixed;
  top: 72px;
  right: 24px;
  z-index: 1250;
  max-width: min(360px, calc(100vw - 32px));
  border: 1px solid #bbf7d0;
  border-radius: 8px;
  background: #f0fdf4;
  box-shadow: 0 12px 28px rgba(15, 23, 42, 0.14);
  color: #166534;
  font-size: 14px;
  font-weight: 650;
  line-height: 1.45;
  padding: 11px 14px;
}

.platform-topbar.is-fixed {
  position: fixed;
  inset: 0 0 auto;
}

.platform-topbar-mobile-context {
  display: grid;
  grid-template-columns: minmax(76px, 1fr) minmax(0, auto) minmax(60px, 1fr);
  gap: 8px;
}

.platform-topbar-left,
.platform-topbar-right {
  min-width: 0;
}

.platform-topbar-right {
  display: flex;
  align-items: center;
  gap: 10px;
}

.platform-topbar-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.platform-topbar-task-nav {
  display: inline-flex;
  height: 36px;
  flex-shrink: 0;
  align-items: stretch;
  overflow: hidden;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #ffffff;
}

.platform-topbar-task-link,
.platform-topbar-feedback-button {
  position: relative;
  display: inline-flex;
  min-width: 0;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 0;
  background: #ffffff;
  color: #334155;
  cursor: pointer;
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0;
  text-decoration: none;
  transition: background 0.14s ease, color 0.14s ease;
}

.platform-topbar-task-link {
  gap: 6px;
  padding: 0 10px;
}

.platform-topbar-task-link + .platform-topbar-task-link,
.platform-topbar-feedback-button {
  border-left: 1px solid #e2e8f0;
}

.platform-topbar-task-link:hover,
.platform-topbar-task-link:focus-visible {
  background: #f8fafc;
  color: #1d4ed8;
}

.platform-topbar-task-count {
  display: inline-flex;
  min-width: 20px;
  height: 20px;
  align-items: center;
  justify-content: center;
  border-radius: 5px;
  background: #f1f5f9;
  padding: 0 5px;
  color: #475569;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  line-height: 20px;
}

.platform-topbar-task-link:hover .platform-topbar-task-count,
.platform-topbar-task-link:focus-visible .platform-topbar-task-count {
  background: #dbeafe;
  color: #1d4ed8;
}

.platform-topbar-left-context {
  grid-column: 1;
  justify-self: start;
}

.platform-topbar-brand {
  min-width: 0;
  overflow: hidden;
  color: #0f172a;
  font-size: 18px;
  font-weight: 800;
  line-height: 1.2;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.platform-topbar-menu-button {
  display: none;
  height: 36px;
  width: 36px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: #475569;
}

.platform-topbar-menu-button:hover {
  background: #f1f5f9;
  color: #0f172a;
}

.platform-topbar-menu-icon {
  height: 20px;
  width: 20px;
}

.platform-topbar-feedback-button {
  gap: 7px;
  background: #eff6ff;
  padding: 0 12px;
  color: #1d4ed8;
}

.platform-topbar-feedback-button:hover,
.platform-topbar-feedback-button:focus-visible {
  background: #dbeafe;
  color: #1e40af;
}

.platform-topbar-feedback-icon {
  height: 17px;
  width: 17px;
}

.platform-topbar-module-trigger,
.platform-topbar-center {
  border: 0;
  background: transparent;
  padding: 0;
}

.platform-topbar-module-menu-icon,
.platform-topbar-task-icon {
  display: none;
}

.platform-topbar-module-title {
  display: inline-flex;
  max-width: 76px;
  min-height: 28px;
  align-items: center;
  overflow: hidden;
  border-radius: 8px;
  background: #f1f5f9;
  padding: 0 9px;
  color: #334155;
  font-size: 13px;
  font-weight: 800;
  line-height: 16px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.platform-topbar-center {
  grid-column: 2;
  justify-self: center;
  max-width: min(44vw, 192px);
  color: #0f172a;
}

.platform-topbar-center-title {
  position: relative;
  display: inline-flex;
  max-width: 100%;
  min-height: 32px;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  color: #0f172a;
  font-size: 16px;
  font-weight: 900;
  line-height: 18px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.platform-topbar-center-title::after {
  content: "";
  position: absolute;
  left: 50%;
  bottom: 2px;
  width: 22px;
  height: 3px;
  border-radius: 999px;
  background: #2563eb;
  transform: translateX(-50%);
}

.platform-topbar-profile {
  position: relative;
}

.platform-topbar-profile-button {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 48px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  padding: 4px 8px;
  cursor: pointer;
}

.platform-topbar-profile-button:hover {
  background: #f8fafc;
}

.platform-topbar-profile-copy {
  min-width: 0;
  max-width: 220px;
  text-align: right;
}

.platform-topbar-profile-name,
.platform-topbar-profile-id {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.platform-topbar-profile-name {
  color: #0f172a;
  font-size: 14px;
  font-weight: 600;
  line-height: 20px;
}

.platform-topbar-profile-id {
  color: rgba(30, 58, 138, 0.7);
  font-size: 12px;
  line-height: 16px;
}

.platform-topbar-avatar,
.platform-profile-card-avatar {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  background: #dbeafe;
  color: #2563eb;
  font-weight: 800;
}

.platform-topbar-avatar {
  height: 40px;
  width: 40px;
  border-radius: 16px;
  font-size: 20px;
}

.platform-profile-card-avatar {
  height: 44px;
  width: 44px;
  border-radius: 8px;
  font-size: 20px;
}

.platform-topbar-avatar-image {
  height: 100%;
  width: 100%;
  object-fit: cover;
}

.platform-profile-mask {
  position: fixed;
  inset: 56px 0 0;
  z-index: 45;
  display: none;
  background: rgba(15, 23, 42, 0.18);
}

.platform-profile-menu {
  position: absolute;
  right: 0;
  top: calc(100% + 8px);
  z-index: 60;
  width: 288px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #ffffff;
  padding: 12px;
  text-align: left;
  box-shadow: 0 18px 42px rgba(15, 23, 42, 0.18);
}

@media (min-width: 768px) {
  /* Clicks inside embedded apps do not bubble to the top bar's document. */
  .platform-profile-mask {
    display: block;
    inset: 0;
    background: transparent;
  }

  .platform-topbar-profile-button {
    position: relative;
    z-index: 60;
  }
}

.platform-profile-card {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 8px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
  padding: 10px 12px;
}

.platform-profile-card-copy {
  min-width: 0;
}

.platform-profile-card-name,
.platform-profile-card-id,
.platform-profile-proxy {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.platform-profile-card-name {
  color: #0f172a;
  font-size: 14px;
  font-weight: 700;
  line-height: 20px;
}

.platform-profile-card-id {
  color: #64748b;
  font-size: 12px;
  font-weight: 500;
}

.platform-profile-proxy {
  margin-top: 2px;
  color: #d97706;
  font-size: 12px;
  font-weight: 600;
}

.platform-profile-action {
  display: flex;
  height: 40px;
  width: 100%;
  align-items: center;
  gap: 12px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  padding: 0 12px;
  color: #334155;
  cursor: pointer;
  text-align: left;
}

.platform-profile-action:hover {
  background: #f8fafc;
}

.platform-profile-action-icon {
  display: flex;
  height: 28px;
  width: 28px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  background: #f1f5f9;
  color: #475569;
}

.platform-profile-icon {
  height: 16px;
  width: 16px;
}

.platform-profile-action-label {
  min-width: 0;
  overflow: hidden;
  color: inherit;
  font-size: 14px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.platform-profile-divider {
  margin: 8px 0;
  border-top: 1px solid #f1f5f9;
}

.platform-profile-action-warning {
  color: #b45309;
}

.platform-profile-action-warning .platform-profile-action-icon {
  background: #fff7ed;
  color: #d97706;
}

.platform-profile-action-danger {
  color: #be123c;
}

.platform-profile-action-danger .platform-profile-action-icon {
  background: #fff1f2;
  color: #e11d48;
}

.platform-profile-action:disabled {
  cursor: wait;
  opacity: 0.7;
}

@media (max-width: 767px) {
  .platform-topbar {
    height: calc(46px + env(safe-area-inset-top));
    min-height: calc(46px + env(safe-area-inset-top));
    padding: env(safe-area-inset-top) 12px 0;
  }

  .platform-topbar-menu-button {
    display: inline-flex;
  }

  .platform-topbar-brand {
    max-width: 160px;
    font-size: 16px;
  }

  .platform-topbar.has-feedback-task-nav .platform-topbar-brand {
    display: none;
  }

  .platform-topbar-mobile-context.has-feedback-task-nav {
    grid-template-columns: 36px minmax(0, 1fr) auto;
    gap: 6px;
  }

  .platform-topbar-mobile-context.has-feedback-task-nav .platform-topbar-right {
    grid-column: 3;
  }

  .platform-topbar-mobile-context.has-feedback-task-nav .platform-topbar-module-trigger {
    display: inline-flex;
    height: 36px;
    width: 36px;
    align-items: center;
    justify-content: center;
    border-radius: 8px;
    color: #475569;
  }

  .platform-topbar-mobile-context.has-feedback-task-nav .platform-topbar-module-trigger:hover,
  .platform-topbar-mobile-context.has-feedback-task-nav .platform-topbar-module-trigger:focus-visible {
    background: #f1f5f9;
    color: #0f172a;
  }

  .platform-topbar-mobile-context.has-feedback-task-nav .platform-topbar-module-menu-icon {
    display: block;
    height: 20px;
    width: 20px;
  }

  .platform-topbar-mobile-context.has-feedback-task-nav .platform-topbar-module-title {
    display: none;
  }

  .platform-topbar-mobile-context.has-feedback-task-nav .platform-topbar-center {
    min-width: 0;
    max-width: none;
  }

  .platform-topbar-profile-copy {
    display: none;
  }

  .platform-topbar-right {
    grid-column: 3;
    justify-self: end;
    gap: 6px;
  }

  .platform-topbar-feedback-button {
    width: 36px;
    padding: 0;
  }

  .platform-topbar-task-link {
    gap: 4px;
    padding: 0 7px;
    font-size: 12px;
  }

  .platform-topbar-task-count {
    min-width: 18px;
    height: 18px;
    padding: 0 4px;
    font-size: 10px;
    line-height: 18px;
  }

  .platform-topbar-feedback-label {
    display: none;
  }

  .platform-topbar-profile-button {
    min-height: 42px;
    padding: 2px;
  }

  .platform-topbar-avatar {
    height: 40px;
    width: 40px;
    border-radius: 16px;
    background: #0f172a;
    color: #ffffff;
    font-size: 14px;
  }

  .platform-profile-mask {
    display: block;
  }

  .platform-profile-menu {
    width: min(288px, calc(100vw - 16px));
  }
}

@media (max-width: 359px) {
  .platform-topbar {
    padding-right: 8px;
    padding-left: 8px;
  }

  .platform-topbar-right {
    gap: 4px;
  }

  .platform-topbar-task-link {
    gap: 3px;
    padding: 0 6px;
  }

  .platform-topbar-task-label {
    display: none;
  }

  .platform-topbar-task-icon {
    display: block;
    height: 15px;
    width: 15px;
  }

  .platform-topbar-feedback-button {
    width: 32px;
  }

  .platform-topbar-profile-button {
    min-height: 38px;
  }

  .platform-topbar-avatar {
    height: 36px;
    width: 36px;
    border-radius: 12px;
  }
}

@media (min-width: 768px) {
  .platform-topbar-task-count,
  .platform-topbar-task-link:hover .platform-topbar-task-count,
  .platform-topbar-task-link:focus-visible .platform-topbar-task-count {
    --platform-feedback-count-background: #fef9c3;
    --platform-feedback-count-color: var(--mj-danger, #dc2626);
    background: var(--platform-feedback-count-background);
    color: var(--platform-feedback-count-color);
  }

  .platform-topbar-mobile-context {
    display: flex;
  }

  .platform-topbar-module-title {
    max-width: none;
    min-height: auto;
    background: transparent;
    padding: 0;
    color: #0f172a;
    font-size: 18px;
    line-height: 1.2;
  }

  .platform-topbar-center {
    display: none;
  }
}
</style>
