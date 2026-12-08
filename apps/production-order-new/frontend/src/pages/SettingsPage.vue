<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from "vue";

import AdminPermissionSettings from "@/components/AdminPermissionSettings.vue";
import ContractTemplateSettings from "@/components/settings/ContractTemplateSettings.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import WorkspaceTabs from "@/components/ui/WorkspaceTabs.vue";

const props = defineProps({
  canManage: Boolean,
  inlineTabs: { type: Boolean, default: false },
  initialView: { type: String, default: "permissions" },
});
const emit = defineEmits(["permissions-saved"]);

const SETTINGS_VIEW_KEY = "settings-view";
const LEGACY_CONTRACT_SETTINGS_VIEW = "contract-template";
const CONTRACT_SETTINGS_VIEW = "contract-settings";
const VIEW_IDS = new Set(["permissions", CONTRACT_SETTINGS_VIEW]);

const activeView = ref(normalizeView(props.initialView) || "permissions");
const permissionSettings = ref(null);
const contractTemplateSettings = ref(null);
const permissionDirty = ref(false);
const permissionBusy = ref(false);
const permissionConfirmOpen = ref(false);
const templateDirty = ref(false);
const templateBusy = ref(false);
const templateConfirmOpen = ref(false);
const discardConfirmOpen = ref(false);
const pendingView = ref("");

const operationBusy = computed(() => (
  activeView.value === "permissions" ? permissionBusy.value : templateBusy.value
));
const childConfirmOpen = computed(() => permissionConfirmOpen.value || templateConfirmOpen.value);
const activeDirty = computed(() => (
  activeView.value === "permissions" ? permissionDirty.value : templateDirty.value
));
const tabs = computed(() => [
  {
    id: "permissions",
    label: "权限分配",
    controls: "production-order-settings-permissions-panel",
    disabled: operationBusy.value || childConfirmOpen.value || discardConfirmOpen.value,
  },
  {
    id: CONTRACT_SETTINGS_VIEW,
    label: "合同设置",
    controls: "production-order-settings-contract-settings-panel",
    disabled: operationBusy.value || childConfirmOpen.value || discardConfirmOpen.value,
  },
]);

function normalizeView(view) {
  const requested = String(view || "");
  if (requested === LEGACY_CONTRACT_SETTINGS_VIEW) return CONTRACT_SETTINGS_VIEW;
  return VIEW_IDS.has(requested) ? requested : "";
}

function syncViewToUrl(view) {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  if (view === "permissions") url.searchParams.delete(SETTINGS_VIEW_KEY);
  else url.searchParams.set(SETTINGS_VIEW_KEY, view);
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(window.history.state, "", next);
}

function viewFromUrl() {
  if (typeof window === "undefined") return "";
  const requested = new URLSearchParams(window.location.search).get(SETTINGS_VIEW_KEY) || "";
  return normalizeView(requested);
}

function applyView(view) {
  const normalized = normalizeView(view);
  if (!normalized) return;
  activeView.value = normalized;
  syncViewToUrl(normalized);
}

function discardCurrentDraft() {
  if (activeView.value === "permissions") {
    permissionSettings.value?.discardAndRefresh?.();
    return;
  }
  contractTemplateSettings.value?.discardAndRefresh?.();
}

function requestViewChange(view) {
  const normalized = normalizeView(view);
  if (
    !VIEW_IDS.has(normalized)
    || normalized === activeView.value
    || operationBusy.value
    || childConfirmOpen.value
  ) return;
  if (activeDirty.value) {
    pendingView.value = normalized;
    discardConfirmOpen.value = true;
    return;
  }
  applyView(normalized);
}

function continueEditing() {
  pendingView.value = "";
  discardConfirmOpen.value = false;
  syncViewToUrl(activeView.value);
}

function confirmViewChange() {
  if (operationBusy.value) return;
  const view = pendingView.value;
  discardCurrentDraft();
  pendingView.value = "";
  discardConfirmOpen.value = false;
  applyView(view);
}

function restoreViewFromUrl() {
  const requested = viewFromUrl() || "permissions";
  if (requested === activeView.value) {
    syncViewToUrl(requested);
    return;
  }
  requestViewChange(requested);
}

onMounted(() => {
  const requested = viewFromUrl();
  applyView(requested || activeView.value);
  window.addEventListener("popstate", restoreViewFromUrl);
});

onBeforeUnmount(() => {
  window.removeEventListener("popstate", restoreViewFromUrl);
});
</script>

<template>
  <div class="settings-page settings-workspace-page">
    <p v-if="!canManage" class="settings-access-message" role="status">
      当前账号没有管理员权限。
    </p>

    <template v-else>
      <WorkspaceTabs
        :model-value="activeView"
        :tabs="tabs"
        aria-label="设置页面"
        url-key="settings-view"
        :sync-url="false"
        :inline="inlineTabs"
        @update:model-value="requestViewChange"
      />

      <div class="settings-workspace-body">
        <section
          v-show="activeView === 'permissions'"
          id="production-order-settings-permissions-panel"
          class="settings-workspace-panel"
          role="tabpanel"
          aria-label="权限分配"
        >
          <AdminPermissionSettings
            ref="permissionSettings"
            @dirty-change="permissionDirty = $event"
            @busy-change="permissionBusy = $event"
            @confirm-open-change="permissionConfirmOpen = $event"
            @saved="emit('permissions-saved', $event)"
          />
        </section>

        <section
          v-show="activeView === CONTRACT_SETTINGS_VIEW"
          id="production-order-settings-contract-settings-panel"
          class="settings-workspace-panel"
          role="tabpanel"
          aria-label="合同设置"
        >
          <ContractTemplateSettings
            ref="contractTemplateSettings"
            :can-manage="canManage"
            @dirty-change="templateDirty = $event"
            @busy-change="templateBusy = $event"
            @confirm-open-change="templateConfirmOpen = $event"
          />
        </section>
      </div>
    </template>

    <UnsavedChangesDialog
      :open="discardConfirmOpen"
      title="是否切换设置页面"
      message="当前设置尚未保存，切换后本次修改不会保留。"
      fallback-focus-selector="[data-tab-scope='settings-view'] [role='tab'][aria-selected='true']"
      @cancel="continueEditing"
      @confirm="confirmViewChange"
    />
  </div>
</template>

<style scoped>
.settings-workspace-page {
  display: flex;
  min-width: 0;
  flex-direction: column;
  overflow: hidden;
}

.settings-workspace-body {
  min-width: 0;
  min-height: 0;
  flex: 1 1 auto;
  overflow: hidden;
  padding: 12px;
}

.settings-workspace-panel {
  width: 100%;
  height: 100%;
  min-width: 0;
  min-height: 0;
}

.settings-access-message {
  display: flex;
  height: 100%;
  min-height: 240px;
  align-items: center;
  justify-content: center;
  margin: 0;
  border: 1px solid #dbe3ee;
  border-radius: 6px;
  background: #fff;
  color: #64748b;
  font-size: 14px;
}
</style>
