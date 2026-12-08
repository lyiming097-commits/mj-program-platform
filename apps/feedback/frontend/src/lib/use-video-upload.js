import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { AUTH_FAILURE_CODES } from "@platform-ui/api-client.js";
import { loginSessionIdentityKey } from "@platform-ui/session-keepalive.js";
import { apiDelete } from "@/api";
import { API_BASE_URL } from "@/config";
import * as sessionStore from "@/session";
import { createProgressUploadClient } from "./progress-upload.js";

const { upload } = createProgressUploadClient({
  apiBaseUrl: API_BASE_URL, sessionStore, identityKey: loginSessionIdentityKey,
  authFailureCodes: AUTH_FAILURE_CODES,
});

export function useVideoUpload(file) {
  // Keep the mobile form's existing upload-on-save behavior.
  const enabled = window.matchMedia("(min-width: 768px)").matches;
  const uploadId = ref("");
  const status = ref("");
  const progress = ref(0);
  const error = ref("");
  const uploading = computed(() => ["uploading", "processing"].includes(status.value));
  const ready = computed(() => !enabled || !file.value || Boolean(uploadId.value));
  let controller;
  let sequence = 0;
  let identity = loginSessionIdentityKey(sessionStore.loadLoginSession() || {});

  function discard(id) {
    if (id) void apiDelete(`/api/feedback/video-uploads/${id}`).catch(() => {});
  }

  function reset() {
    sequence++;
    controller?.abort();
    controller = null;
    discard(uploadId.value);
    uploadId.value = "";
    status.value = "";
    progress.value = 0;
    error.value = "";
  }

  async function start() {
    reset();
    if (!enabled || !file.value) return;
    const current = sequence;
    controller = new AbortController();
    const data = new FormData();
    data.append("file", file.value, file.value.name);
    status.value = "uploading";
    try {
      const result = await upload("/api/feedback/video-uploads", data, {
        timeoutMs: 30 * 60 * 1000,
        signal: controller.signal,
        onProgress: ({ loaded, total, phase }) => {
          if (sequence !== current) return;
          status.value = phase;
          progress.value = total > 0 ? Math.min(100, Math.round(loaded / total * 100)) : 0;
        },
      });
      if (sequence !== current) {
        discard(result?.uploadId);
        return;
      }
      if (!result?.uploadId) throw new Error("视频上传结果无效，请重试");
      uploadId.value = result.uploadId;
      progress.value = 100;
      status.value = "uploaded";
    } catch (failure) {
      if (sequence !== current) return;
      status.value = "failed";
      error.value = failure.message || "视频上传失败，请重试";
    } finally {
      if (sequence === current) controller = null;
    }
  }

  function bindingFailed(failure) {
    if (!String(failure?.code || "").startsWith("VIDEO_UPLOAD_")) return;
    reset();
    status.value = "failed";
    error.value = failure.message || "请重新上传视频";
  }

  function identityChanged() {
    const next = loginSessionIdentityKey(sessionStore.loadLoginSession() || {});
    if (identity !== next) {
      reset();
      if (file.value) {
        status.value = "failed";
        error.value = "登录身份已切换，请重新上传视频";
      }
    }
    identity = next;
  }
  onMounted(() => window.addEventListener(sessionStore.LOGIN_SESSION_CHANGE_EVENT, identityChanged));
  onBeforeUnmount(() => {
    reset();
    window.removeEventListener(sessionStore.LOGIN_SESSION_CHANGE_EVENT, identityChanged);
  });

  return { enabled, uploadId, status, progress, error, uploading, ready, start, reset, bindingFailed };
}
