<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { loginSessionIdentityKey } from "@platform-ui";

import { loadCurrentCrmPermission } from "@/api/crmParityApi";
import CrmContractList from "@/components/crm-parity/CrmContractList_web.vue";
import CrmExpensePanel from "@/components/crm-parity/CrmExpensePanel_web.vue";
import CrmInvoiceApplicationPanel from "@/components/crm-parity/CrmInvoiceApplicationPanel_web.vue";
import CrmShipmentPanel from "@/components/crm-parity/CrmShipmentPanel_web.vue";
import { useUnsavedChangesGuard } from "@/composables/useUnsavedChangesGuard";
import { loadLoginSession } from "@/session";

const props = defineProps({
  suspended: Boolean,
  page: {
    type: String,
    required: true,
    validator: (value) => ["orders", "shipping", "invoice", "payment", "expense"].includes(value),
  },
});

const activeComponentRef = ref(null);
const financeLauncherRef = ref(null);
const financeLauncherKind = ref("");
const financeLauncherRequest = ref(null);
const permissionLoading = ref(true);
const permissionError = ref("");
const permissionDenied = ref(false);
const permissionRetry = ref(0);
let permissionRequest = null;
let disposed = false;
const crmPermission = ref({
  canAccessCrm: false,
  canManageCrm: false,
  permission: "",
});
const canAccessCrm = computed(() => Boolean(crmPermission.value?.canAccessCrm));

const pageComponent = computed(() => {
  if (props.page === "orders") return CrmContractList;
  if (props.page === "shipping") return CrmShipmentPanel;
  if (props.page === "expense") return CrmExpensePanel;
  return CrmInvoiceApplicationPanel;
});

const componentProps = computed(() => ({
  crmPermission: crmPermission.value,
  ...(props.page === 'orders' ? { suspended: props.suspended } : {}),
  ...(props.page === "invoice" || props.page === "payment" ? { financeKind: props.page } : {}),
}));
const activeComponentListeners = computed(() => (
  props.page === "orders" ? { "finance-request": handleFinanceRequest } : {}
));
const financeLauncherComponent = computed(() => (
  financeLauncherKind.value === "expense" ? CrmExpensePanel : CrmInvoiceApplicationPanel
));
const financeLauncherProps = computed(() => ({
  crmPermission: crmPermission.value,
  drawerOnly: true,
  ...(["invoice", "payment"].includes(financeLauncherKind.value)
    ? { financeKind: financeLauncherKind.value }
    : {}),
}));

function financeNoun(kind) {
  if (kind === "payment") return "收款";
  if (kind === "expense") return "费用";
  return "开票";
}

useUnsavedChangesGuard(
  () => Boolean(
    activeComponentRef.value?.hasPendingChanges?.()
    || financeLauncherRef.value?.hasPendingChanges?.(),
  ),
  { message: "当前页面的修改尚未保存，离开后本次修改不会保留。" },
);

async function handleFinanceRequest(request) {
  const kind = String(request?.kind || "");
  const action = String(request?.action || "");
  if (!["invoice", "payment", "expense"].includes(kind) || !["create", "detail"].includes(action)) {
    request?.onError?.(new Error("财务操作参数不完整"));
    return;
  }
  financeLauncherRequest.value = request;
  financeLauncherKind.value = kind;
  await nextTick();
  try {
    const method = action === "detail" ? "openDetail" : "openCreate";
    const payload = action === "detail" ? request.record : request.contract;
    const opened = await financeLauncherRef.value?.[method]?.(payload);
    if (!opened) throw new Error(`${financeNoun(kind)}页面打开失败`);
    request.onOpened?.();
  } catch (reason) {
    request.onError?.(reason);
    financeLauncherRequest.value = null;
  }
}

function handleFinanceSaved(saved) {
  financeLauncherRequest.value?.onSaved?.(saved);
}

function handleFinanceClosed() {
  financeLauncherRequest.value?.onClosed?.();
  financeLauncherRequest.value = null;
}

async function refreshCrmPermission() {
  if (disposed || permissionRequest) return;
  const controller = new AbortController();
  permissionRequest = controller;
  const identity = loginSessionIdentityKey(loadLoginSession());
  const isCurrent = () => !disposed && !controller.signal.aborted
    && permissionRequest === controller && identity === loginSessionIdentityKey(loadLoginSession());
  permissionLoading.value = true;
  permissionError.value = "";
  permissionDenied.value = false;
  permissionRetry.value = 0;
  try {
    // Retry only this read. A service failure must never grant access or be
    // presented as an authorization decision; actual denials stop immediately.
    for (let attempt = 0; attempt < 3 && isCurrent(); attempt += 1) {
      try {
        const permission = await loadCurrentCrmPermission({ signal: controller.signal });
        if (!isCurrent()) return;
        crmPermission.value = permission;
        permissionDenied.value = !permission.canAccessCrm;
        return;
      } catch (reason) {
        if (!isCurrent()) return;
        const status = Number(reason?.status || 0);
        const transient = reason?.name !== "AbortError" && reason?.code !== "AUTH_SESSION_CHANGED"
          && ([408, 429, 500, 502, 503, 504].includes(status)
            || (!status && (reason instanceof TypeError || /请求超时/.test(reason?.message || ""))));
        if (transient && attempt < 2) {
          permissionRetry.value = attempt + 1;
          await waitForPermissionRetry(800 * (attempt + 1), controller.signal);
          continue;
        }
        crmPermission.value = { canAccessCrm: false, canManageCrm: false, permission: "" };
        permissionDenied.value = status === 403;
        permissionError.value = reason instanceof Error ? reason.message : "CRM权限校验失败";
        return;
      }
    }
  } finally {
    if (isCurrent()) permissionLoading.value = false;
    if (permissionRequest === controller) permissionRequest = null;
  }
}

function waitForPermissionRetry(delay, signal) {
  return new Promise((resolve) => {
    const finish = () => {
      window.clearTimeout(timer);
      signal.removeEventListener("abort", finish);
      resolve();
    };
    const timer = window.setTimeout(finish, delay);
    signal.addEventListener("abort", finish, { once: true });
    if (signal.aborted) finish();
  });
}

onMounted(refreshCrmPermission);
onBeforeUnmount(() => {
  disposed = true;
  permissionRequest?.abort();
});
</script>

<template>
  <section
    class="h-full min-h-0 overflow-hidden bg-slate-100 text-slate-900"
    :class="page === 'orders' ? 'p-3 sm:p-4' : 'p-0'"
    :data-crm-parity-page="page"
  >
    <div
      v-if="permissionLoading"
      class="flex h-full min-h-0 items-center justify-center text-sm text-slate-500"
      role="status"
    >
      {{ permissionRetry ? `CRM 服务响应较慢，正在自动重试（${permissionRetry}/2）...` : "正在校验CRM权限..." }}
    </div>
    <div
      v-else-if="!canAccessCrm"
      class="flex h-full min-h-0 items-center justify-center p-4"
    >
      <div class="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 text-center shadow-sm">
        <h2 class="text-base font-semibold text-slate-900">{{ permissionDenied ? "暂无CRM访问权限" : "暂时无法校验 CRM 权限" }}</h2>
        <p class="mt-2 text-sm text-slate-500">{{ permissionError || "请联系CRM管理员启用你所在部门。" }}</p>
        <button
          type="button"
          class="mt-5 inline-flex h-9 items-center justify-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-600 hover:bg-slate-50"
          @click="refreshCrmPermission"
        >
          {{ permissionDenied ? "重新校验" : "重试" }}
        </button>
      </div>
    </div>
    <component
      v-else
      :is="pageComponent"
      ref="activeComponentRef"
      v-bind="componentProps"
      v-on="activeComponentListeners"
    />
    <component
      v-if="canAccessCrm && financeLauncherKind"
      :key="`finance-launcher-${financeLauncherKind}`"
      :is="financeLauncherComponent"
      ref="financeLauncherRef"
      v-bind="financeLauncherProps"
      @closed="handleFinanceClosed"
      @saved="handleFinanceSaved"
    />
  </section>
</template>
