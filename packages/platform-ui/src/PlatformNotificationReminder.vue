<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { AlertCircle, Check, Download, LoaderCircle, X } from "@lucide/vue";
import { createPlatformApiClient } from "./api-client.js";
import { loginSessionIdentityKey } from "./session-keepalive.js";
import { sanitizeRichHtml } from "./platform-rich-text.js";
import { createPlatformSessionStore } from "./session-store.js";
import { notificationLevel } from "./notification-levels.js";
import { canPreviewNotificationAttachment } from "./notification-attachments.js";
import PlatformActionToast from "./PlatformActionToast.vue";

const props = defineProps({
  preview: { type: Boolean, default: false },
  previewNotice: { type: Object, default: null },
  noticeId: { type: String, default: "" },
});
const emit = defineEmits(["close", "target-finished"]);
const REFRESH_INTERVAL_MS = 45_000;
const apiBaseUrl = typeof window === "undefined" ? "" : window.location.origin;
const sessionStore = createPlatformSessionStore({ apiBaseUrl });
const { apiFetchRaw, apiGet, apiPost } = createPlatformApiClient({ apiBaseUrl, sessionStore, defaultTimeoutMs: 12_000 });
const notice = ref(props.preview ? props.previewNotice : null);
const loading = ref(false);
const saving = ref(false);
const errorMessage = ref("");
const actionButton = ref(null);
const confirmationInput = ref(null);
const enteredStatement = ref("");
const composing = ref(false);
const level = computed(() => notificationLevel(notice.value?.level));
const confirmationStatement = computed(() => notice.value?.confirmationStatement || level.value.statement);
const needsConfirmation = computed(() => !notice.value?.readAt && Boolean(confirmationStatement.value));
const canConfirm = computed(() => !needsConfirmation.value || (!composing.value && enteredStatement.value === confirmationStatement.value));
const previewAttachment = ref(null);
const downloadingId = ref("");
const downloadUrls = new Map();
let attachmentTrigger = null;
let disposed = false;
let dismissedIdentity = "";
let previousFocus = null;
let refreshTimer = null;
let requestSequence = 0;
let requestedNoticeId = props.noticeId;
const targetMessage = ref("");

function finishTarget() {
  if (!requestedNoticeId) return;
  const id = requestedNoticeId;
  requestedNoticeId = "";
  emit("target-finished", id);
}

const currentIdentity = ref(loginSessionIdentityKey(sessionStore.loadLoginSession()));

function openAttachmentPreview(attachment, event) {
  attachmentTrigger = event.currentTarget;
  previewAttachment.value = attachment;
}

async function closeAttachmentPreview() {
  previewAttachment.value = null;
  await nextTick();
  if (attachmentTrigger?.isConnected) attachmentTrigger.focus();
  attachmentTrigger = null;
}

async function downloadAttachment(attachment) {
  if (downloadingId.value) return;
  const identity = currentIdentity.value;
  downloadingId.value = attachment.id;
  errorMessage.value = "";
  try {
    const response = await apiFetchRaw(attachment.url);
    const blob = await response.blob();
    if (disposed || identity !== currentIdentity.value) return;
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = attachment.name;
    document.body.append(link);
    link.click();
    link.remove();
    downloadUrls.set(url, window.setTimeout(() => {
      URL.revokeObjectURL(url);
      downloadUrls.delete(url);
    }, 60_000));
  } catch (error) {
    if (!disposed && identity === currentIdentity.value) errorMessage.value = error instanceof Error ? error.message : "附件下载失败，请重试";
  } finally {
    if (identity === currentIdentity.value) downloadingId.value = "";
  }
}

async function refreshUnread({ force = false } = {}) {
  if (props.preview || saving.value || disposed) return;
  if (document.visibilityState === "hidden" && !force) return;
  const identity = currentIdentity.value;
  if (!identity) {
    notice.value = null;
    return;
  }
  if (dismissedIdentity === identity) return;
  const sequence = ++requestSequence;
  loading.value = !notice.value;
  try {
    const data = await apiGet("/api/org/notices/unread", requestedNoticeId ? { noticeId: requestedNoticeId } : {});
    if (disposed || sequence !== requestSequence || identity !== currentIdentity.value) return;
    if (requestedNoticeId && data?.preferredStatus === "unavailable") {
      targetMessage.value = "此通知已撤回、到期或当前账号无权查看。";
      finishTarget();
    } else if (requestedNoticeId && data?.preferredStatus === undefined) {
      targetMessage.value = "指定通知跳转功能尚未上线，当前显示首页待处理通知。";
      finishTarget();
    }
    const nextNotice = Array.isArray(data?.items) ? data.items[0] || null : null;
    const shouldFocus = Boolean(nextNotice && (!notice.value || notice.value.id !== nextNotice.id || notice.value.confirmationVersion !== nextNotice.confirmationVersion));
    if (!notice.value && nextNotice) previousFocus = document.activeElement;
    notice.value = nextNotice;
    errorMessage.value = "";
    if (shouldFocus) {
      await nextTick();
      (needsConfirmation.value ? confirmationInput.value : actionButton.value)?.focus({ preventScroll: true });
    }
  } catch (error) {
    if (sequence !== requestSequence) return;
    errorMessage.value = error instanceof Error ? error.message : "通知暂时无法加载";
    if (requestedNoticeId && !notice.value) targetMessage.value = errorMessage.value;
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
}

function dismissReminder() {
  if (props.preview) { emit("close"); return; }
  if (saving.value || !window.matchMedia("(min-width: 768px)").matches) return;
  if (level.value.value === "cc" && !notice.value?.readAt) {
    void markAsRead();
    return;
  }
  if (notice.value?.id === requestedNoticeId) finishTarget();
  if (notice.value?.readAt) {
    notice.value = null;
    void refreshUnread({ force: true });
    return;
  }
  // Only dismiss this page visit. The recipient remains unread on the server.
  dismissedIdentity = currentIdentity.value;
  requestSequence += 1;
  loading.value = false;
  errorMessage.value = "";
  notice.value = null;
}

async function markAsRead() {
  if (!notice.value || saving.value || !canConfirm.value) return;
  if (props.preview || notice.value.readAt) { dismissReminder(); return; }
  const identity = currentIdentity.value;
  const currentNotice = notice.value;
  requestSequence += 1;
  saving.value = true;
  errorMessage.value = "";
  try {
    await apiPost(`/api/org/notices/${currentNotice.id}/read`, {
      confirmationVersion: currentNotice.confirmationVersion,
      ...(needsConfirmation.value ? { statement: enteredStatement.value } : {}),
    });
    if (disposed || identity !== currentIdentity.value) return;
    if (currentNotice.id === requestedNoticeId) finishTarget();
    notice.value = null;
    saving.value = false;
    await refreshUnread({ force: true });
  } catch (error) {
    if (disposed || identity !== currentIdentity.value) return;
    if (error?.status === 409) {
      saving.value = false;
      enteredStatement.value = "";
      await refreshUnread({ force: true });
    }
    if (notice.value) errorMessage.value = error instanceof Error ? error.message : "完成状态保存失败，请重试";
  } finally {
    if (identity === currentIdentity.value) saving.value = false;
  }
}

function refreshWhenVisible() {
  if (document.visibilityState === "visible") refreshUnread({ force: true });
}

function handleSessionChange(event) {
  const nextIdentity = loginSessionIdentityKey(event?.detail?.session ?? sessionStore.loadLoginSession());
  currentIdentity.value = nextIdentity;
}

function preventDismiss(event) {
  if (notice.value && !previewAttachment.value && event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    if (props.preview) dismissReminder();
  }
}

function handleDialogKeydown(event) {
  if (event.key !== "Tab") return;
  const root = event.currentTarget;
  const elements = [...(root?.querySelectorAll('button:not([disabled]), input:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])') || [])]
    .filter((element) => element.getClientRects().length > 0);
  const first = elements[0];
  const last = elements.at(-1);
  if (!first) {
    event.preventDefault();
    return;
  }
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

onMounted(() => {
  if (props.preview) {
    previousFocus = document.activeElement;
    document.addEventListener("keydown", preventDismiss, true);
    void nextTick(() => (needsConfirmation.value ? confirmationInput.value : actionButton.value)?.focus({ preventScroll: true }));
    return;
  }
  window.addEventListener("focus", refreshWhenVisible);
  window.addEventListener("pageshow", refreshWhenVisible);
  document.addEventListener("visibilitychange", refreshWhenVisible);
  window.addEventListener("mj-program-login-session-change", handleSessionChange);
  document.addEventListener("keydown", preventDismiss, true);
  refreshTimer = window.setInterval(() => refreshUnread({ force: true }), REFRESH_INTERVAL_MS);
  void refreshUnread({ force: true });
});

onBeforeUnmount(() => {
  disposed = true;
  for (const [url, timer] of downloadUrls) {
    window.clearTimeout(timer);
    URL.revokeObjectURL(url);
  }
  downloadUrls.clear();
  requestSequence += 1;
  window.clearInterval(refreshTimer);
  window.removeEventListener("focus", refreshWhenVisible);
  window.removeEventListener("pageshow", refreshWhenVisible);
  document.removeEventListener("visibilitychange", refreshWhenVisible);
  window.removeEventListener("mj-program-login-session-change", handleSessionChange);
  document.removeEventListener("keydown", preventDismiss, true);
  if (props.preview && previousFocus?.isConnected) previousFocus.focus?.();
});

watch(() => props.previewNotice, (value) => {
  if (props.preview) notice.value = value;
});

watch(() => props.noticeId, (value) => {
  if (value === requestedNoticeId) return;
  requestedNoticeId = value;
  requestSequence += 1;
  dismissedIdentity = "";
  notice.value = null;
  targetMessage.value = "";
  void refreshUnread({ force: true });
});

watch(currentIdentity, (nextIdentity, previousIdentity) => {
  if (nextIdentity === previousIdentity) return;
  requestSequence += 1;
  dismissedIdentity = "";
  targetMessage.value = "";
  previousFocus = null;
  notice.value = null;
  previewAttachment.value = null;
  downloadingId.value = "";
  saving.value = false;
  errorMessage.value = "";
  void refreshUnread({ force: true });
});

watch(notice, (nextNotice, previousNotice) => {
  if (nextNotice?.id !== previousNotice?.id || nextNotice?.level !== previousNotice?.level || nextNotice?.confirmationVersion !== previousNotice?.confirmationVersion) {
    previewAttachment.value = null;
    enteredStatement.value = "";
    composing.value = false;
  }
  if (nextNotice) return;
  if (!previousNotice) return;
  const target = previousFocus;
  previousFocus = null;
  if (target?.isConnected) target.focus?.();
});
</script>

<template>
  <PlatformActionToast :message="targetMessage" tone="info" :duration="5000" @close="targetMessage = ''" />
  <Teleport to="body">
    <div v-if="notice" class="platform-notification-overlay" :class="{ 'is-preview': preview }" role="presentation" :inert="previewAttachment ? true : undefined" :aria-hidden="previewAttachment ? 'true' : undefined" @keydown.capture="handleDialogKeydown">
      <section class="platform-notification-dialog" role="dialog" aria-modal="true" aria-labelledby="platform-notification-title" aria-describedby="platform-notification-description" @click.stop>
        <div v-if="preview" class="platform-notification-preview"><slot name="preview-controls" /><p>发布效果预览；此处操作不会发送通知或写入完成记录。</p></div>
        <header class="platform-notification-header">
          <div class="platform-notification-heading">
            <h2 id="platform-notification-title">{{ notice.title }}</h2>
            <p id="platform-notification-description" class="platform-notification-meta">{{ new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }).format(new Date(notice.publishedAt || notice.createdAt)) }} · {{ notice.createdBy?.name || "通知发布者" }}<template v-if="notice.level === 'cc' || preview"> · {{ level.label }}</template></p>
          </div>
          <button type="button" class="platform-notification-close" aria-label="关闭通知" data-ai-action="notifications.dismiss" :disabled="saving" @click="dismissReminder"><X :size="18" aria-hidden="true" /></button>
        </header>
        <div v-if="notice" class="platform-notification-content">
          <div class="platform-notification-body" v-html="sanitizeRichHtml(notice.contentHtml)" />
          <section v-if="notice.attachments?.length" class="platform-notification-attachments" aria-label="通知附件">
            <h3>附件</h3>
            <ul>
              <li v-for="attachment in notice.attachments" :key="attachment.id">
                <button v-if="canPreviewNotificationAttachment(attachment)" type="button" class="platform-notification-attachment-name is-preview" :title="attachment.name" :aria-label="`预览附件：${attachment.name}`" @click="openAttachmentPreview(attachment, $event)">{{ attachment.name }}</button>
                <span v-else class="platform-notification-attachment-name" :title="attachment.name">{{ attachment.name }}</span>
                <span class="platform-notification-attachment-size">{{ Math.ceil(attachment.size / 1024) }} KB</span>
                <button type="button" class="platform-notification-attachment-download" :disabled="Boolean(downloadingId) || !attachment.url" :aria-label="`下载附件：${attachment.name}`" @click="downloadAttachment(attachment)"><LoaderCircle v-if="downloadingId === attachment.id" class="is-spinning" :size="14" aria-hidden="true" /><Download v-else :size="14" aria-hidden="true" />{{ !attachment.url ? '待上传' : downloadingId === attachment.id ? '下载中' : '下载' }}</button>
              </li>
            </ul>
          </section>
          <section v-if="needsConfirmation" class="platform-notification-confirmation" aria-label="确认声明">
            <p id="notification-confirmation-statement">{{ confirmationStatement }}</p>
            <label for="notification-confirmation-input">确认内容</label>
            <textarea id="notification-confirmation-input" ref="confirmationInput" v-model="enteredStatement" rows="2" placeholder="请输入上方声明，内容需完全一致" :disabled="saving" aria-describedby="notification-confirmation-statement" @compositionstart="composing = true" @compositionend="composing = false" />
          </section>
        </div>
        <div v-if="errorMessage" class="platform-notification-error" role="alert"><AlertCircle :size="16" />{{ errorMessage }}</div>
        <footer class="platform-notification-footer">
          <span v-if="notice.readAt">此通知已完成</span>
          <span v-else-if="level.value === 'cc'">关闭后标记为已读</span>
          <button ref="actionButton" type="button" class="platform-notification-read" data-ai-action="notifications.mark-read" :aria-busy="saving" :disabled="saving || !canConfirm" @click="markAsRead"><LoaderCircle v-if="saving" class="is-spinning" :size="15" /><Check v-else :size="15" />{{ saving ? "正在保存" : notice.readAt ? "查看下一条" : level.action }}</button>
        </footer>
      </section>
    </div>
    <div v-else-if="errorMessage" class="platform-notification-retry" role="status">
      <span>{{ errorMessage }}</span>
      <button type="button" :disabled="loading" @click="refreshUnread({ force: true })">{{ loading ? "正在重试…" : "重试" }}</button>
    </div>
    <slot name="attachment-preview" :attachment="previewAttachment" :close="closeAttachmentPreview" />
  </Teleport>
</template>

<style scoped>
.platform-notification-preview{border-bottom:1px solid var(--mj-border,#e2e8f0);background:var(--mj-surface-soft,#f8fafc);padding:12px 24px}.platform-notification-preview p{margin:8px 0 0;color:var(--mj-muted,#64748b);font-size:12px;line-height:1.6}
.platform-notification-overlay.is-preview{z-index:230}
.platform-notification-confirmation{display:flex;flex-direction:column;gap:8px;margin-top:20px;border-top:1px solid var(--mj-border,#e2e8f0);padding-top:16px}
.platform-notification-confirmation p{margin:0;color:var(--mj-text,#0f172a);font-size:14px;line-height:1.7}.platform-notification-confirmation label{color:var(--mj-muted,#64748b);font-size:12px}
.platform-notification-confirmation textarea{box-sizing:border-box;width:100%;min-height:72px;resize:vertical;border:1px solid var(--mj-border,#e2e8f0);border-radius:8px;background:#fff;padding:10px 12px;color:var(--mj-text,#0f172a);font:inherit;font-size:14px;line-height:1.6}.platform-notification-confirmation textarea:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:2px}
.platform-notification-close{display:none;flex-shrink:0;align-items:center;justify-content:center;width:36px;height:36px;margin-left:auto;border:0;border-radius:50%;background:transparent;color:#64748b;cursor:pointer}.platform-notification-close:hover:not(:disabled){background:#f1f5f9;color:#0f172a}.platform-notification-close:focus-visible{outline:2px solid #2563eb;outline-offset:2px}.platform-notification-close:disabled{cursor:wait;opacity:.6}
.platform-notification-overlay{position:fixed;inset:0;z-index:170;display:flex;align-items:center;justify-content:center;background:rgb(15 23 42 / 48%);padding:24px}.platform-notification-dialog{display:flex;width:min(680px,100%);max-height:min(760px,calc(100dvh - 48px));flex-direction:column;overflow:hidden;border:1px solid #dbe3ed;border-radius:10px;background:#fff;box-shadow:0 20px 64px rgb(15 23 42 / 28%)}.platform-notification-header{display:flex;flex-shrink:0;align-items:flex-start;gap:12px;border-bottom:1px solid #e2e8f0;padding:18px 24px}.platform-notification-heading{flex:1;min-width:0}.platform-notification-content{min-height:0;overflow:auto;padding:22px 24px}.platform-notification-heading h2{margin:0;color:#0f172a;font-size:21px;font-weight:650;line-height:1.4;overflow-wrap:anywhere}.platform-notification-meta{margin:8px 0 0;color:#64748b;font-size:12px}.platform-notification-body{color:#334155;font-size:14px;line-height:1.8}.platform-notification-attachments{margin-top:22px;border-top:1px solid #e2e8f0;padding-top:12px}.platform-notification-attachments h3{margin:0 0 6px;color:#475569;font-size:12px}.platform-notification-attachments ul{margin:0;padding:0;list-style:none}.platform-notification-attachments li{display:flex;min-width:0;align-items:center;gap:12px;border-bottom:1px solid #edf1f5;padding:8px 2px}.platform-notification-attachment-name{min-width:0;flex:1;overflow:hidden;color:#334155;font-size:13px;text-overflow:ellipsis;white-space:nowrap}.platform-notification-attachment-name.is-preview{color:#2563eb;text-decoration:none}.platform-notification-attachment-name.is-preview:hover{text-decoration:underline}.platform-notification-attachment-size{flex-shrink:0;color:#94a3b8;font-size:11px}.platform-notification-attachment-download{display:inline-flex;min-height:30px;flex-shrink:0;align-items:center;gap:4px;border-radius:6px;padding:0 6px;color:#2563eb;font-size:12px;text-decoration:none}.platform-notification-attachment-download:hover{background:#eff6ff}.platform-notification-error{display:flex;align-items:center;gap:7px;margin:0 18px 10px;border:1px solid #fecaca;border-radius:6px;background:#fff1f2;padding:9px 11px;color:#b91c1c;font-size:12px}.platform-notification-footer{display:flex;min-height:58px;flex-shrink:0;align-items:center;justify-content:space-between;gap:12px;border-top:1px solid #e2e8f0;padding:10px 18px;color:#64748b;font-size:12px}.platform-notification-read{display:inline-flex;min-height:36px;flex-shrink:0;align-items:center;justify-content:center;gap:6px;border:1px solid #2563eb;border-radius:6px;background:#2563eb;padding:0 16px;color:#fff;font-size:13px;font-weight:600;cursor:pointer}.platform-notification-read:hover:not(:disabled){background:#1d4ed8}.platform-notification-read:disabled{cursor:not-allowed;opacity:.6}.platform-notification-read[aria-busy=true]{cursor:wait}.is-spinning{animation:notice-spin 1s linear infinite}@keyframes notice-spin{to{transform:rotate(360deg)}}@media(max-width:767px){.platform-notification-overlay{align-items:flex-end;padding:0}.platform-notification-dialog{width:100%;max-height:calc(100dvh - env(safe-area-inset-top,0px));border-radius:12px 12px 0 0;padding-bottom:env(safe-area-inset-bottom,0px)}.platform-notification-content{padding:18px}.platform-notification-heading h2{font-size:19px}.platform-notification-footer{padding:10px 14px}}
.platform-notification-retry{position:fixed;right:16px;bottom:16px;z-index:169;display:flex;max-width:min(480px,calc(100vw - 32px));align-items:center;gap:12px;border:1px solid #fecaca;border-radius:8px;background:#fff;padding:10px 12px;color:#991b1b;font-size:12px;box-shadow:0 8px 24px rgb(15 23 42 / 14%)}.platform-notification-retry button{flex-shrink:0;border:1px solid #fecaca;border-radius:5px;background:#fff7f7;padding:5px 8px;color:#991b1b;font:inherit;cursor:pointer}.platform-notification-retry button:disabled{opacity:.55;cursor:wait}
.platform-notification-attachment-name.is-preview{border:0;background:transparent;padding:0;text-align:left;font-family:inherit;cursor:pointer}.platform-notification-attachment-download{border:0;background:transparent;font-family:inherit;cursor:pointer}.platform-notification-attachment-download:disabled{opacity:.6;cursor:wait}.platform-notification-attachment-name.is-preview:focus-visible,.platform-notification-attachment-download:focus-visible{outline:2px solid #2563eb;outline-offset:2px}
@media(min-width:768px){.platform-notification-close{display:inline-flex}.platform-notification-footer{flex-direction:column;justify-content:center;gap:8px;text-align:center}}
</style>
