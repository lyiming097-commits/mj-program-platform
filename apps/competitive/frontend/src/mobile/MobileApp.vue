<script setup>
import { computed, onMounted, shallowRef } from "vue";
import { ClipboardCheck, FileStack, LayoutDashboard, Settings } from "lucide-vue-next";

import { useAppContext } from "@/composables/useAppContext";
import AppToast from "@/shared/AppToast.vue";
import AppConfirmDialog from "@/shared/AppConfirmDialog.vue";
import MobileAuditPage from "@/mobile/pages/MobileAuditPage.vue";
import MobileBoardPage from "@/mobile/pages/MobileBoardPage.vue";
import MobileCollectionPage from "@/mobile/pages/MobileCollectionPage.vue";
import MobileExpiryDrawer from "@/mobile/components/MobileExpiryDrawer.vue";
import MobileSettingsPage from "@/mobile/pages/MobileSettingsPage.vue";

const page = shallowRef("board");
const toast = shallowRef("");
const expiryOpen = shallowRef(false);
const auditEditing = shallowRef(false);
const settingsDirty = shallowRef(false);
const pendingPage = shallowRef("");
let toastTimer;
const { access, accessReady, expiry, loading, error, refreshContext, refreshMetrics, refreshExpiry } = useAppContext();

const navItems = computed(() => [
  { id: "board", label: "看板", icon: LayoutDashboard, visible: true },
  { id: "collection", label: "采集", icon: FileStack, visible: access.value.canCollect },
  { id: "audit", label: "审核", icon: ClipboardCheck, visible: access.value.canReview },
  { id: "settings", label: "设置", icon: Settings, visible: access.value.canManage },
].filter((item) => item.visible));

function notify(message) {
  toast.value = message;
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => { toast.value = ""; }, 2200);
}

async function openExpiry() {
  expiryOpen.value = true;
  try { await refreshExpiry(); } catch (reason) { notify(reason.message || "到期任务加载失败"); }
}

async function handleChanged(message) {
  await refreshMetrics();
  notify(message);
}

function requestPage(nextPage) {
  if (nextPage === page.value) return;
  if ((page.value === "audit" && auditEditing.value)
    || (page.value === "settings" && settingsDirty.value)) {
    pendingPage.value = nextPage;
    return;
  }
  auditEditing.value = false;
  settingsDirty.value = false;
  page.value = nextPage;
}

function discardAndNavigate() {
  const nextPage = pendingPage.value;
  pendingPage.value = "";
  auditEditing.value = false;
  settingsDirty.value = false;
  page.value = nextPage;
}

async function loadContext() {
  if (loading.value) return;
  try { await refreshContext(); } catch { notify(error.value || "系统数据加载失败"); }
}

onMounted(loadContext);
</script>

<template>
  <div class="mobile-shell">
    <main class="mobile-content">
      <button v-if="access.canReview" type="button" class="mobile-expiry-button" @click="openExpiry">到期提醒<span v-if="expiry && expiry.upcomingCount + expiry.expiredCount">{{ Math.min(99, expiry.upcomingCount + expiry.expiredCount) }}</span></button>
      <div v-if="!accessReady" class="mobile-access-state" :role="error ? 'alert' : 'status'">
        <span>{{ error ? `权限加载失败：${error}` : '正在校验访问权限...' }}</span>
        <button v-if="error" type="button" class="btn" :disabled="loading" @click="loadContext">重试</button>
      </div>
      <div v-else-if="page === 'board'" class="mobile-page-frame">
        <MobileBoardPage :access="access" @notify="notify" />
      </div>
      <div v-else-if="page === 'collection'" class="mobile-page-frame">
        <MobileCollectionPage @changed="handleChanged" @notify="notify" />
      </div>
      <div v-else-if="page === 'audit'" class="mobile-page-frame">
        <MobileAuditPage @changed="handleChanged" @notify="notify" @editing-change="auditEditing = $event" />
      </div>
      <div v-else class="mobile-page-frame">
        <MobileSettingsPage @notify="notify" @dirty-change="settingsDirty = $event" />
      </div>
    </main>
    <nav v-if="accessReady" class="mobile-nav" :style="{ gridTemplateColumns: `repeat(${navItems.length}, minmax(0, 1fr))` }">
      <button v-for="item in navItems" :key="item.id" type="button" :class="{ active: page === item.id }" @click="requestPage(item.id)">
        <component :is="item.icon" :size="20" />
        <span>{{ item.label }}</span>
      </button>
    </nav>
    <MobileExpiryDrawer :open="expiryOpen" :summary="expiry" @close="expiryOpen = false" />
    <AppConfirmDialog
      :open="Boolean(pendingPage)"
      title="放弃未保存的修改？"
      :description="page === 'settings' ? '系统设置尚未保存，离开后本次修改将不会保留。' : '当前审核内容尚未保存，离开后本次修改将不会保留。'"
      confirm-label="放弃修改"
      cancel-label="继续编辑"
      danger
      mobile
      @cancel="pendingPage = ''"
      @confirm="discardAndNavigate"
    />
    <AppToast :message="toast" />
  </div>
</template>

<style scoped>
.mobile-shell { display: flex; width: 100vw; height: 100dvh; flex-direction: column; overflow: hidden; background: #f3f6fa; }
.mobile-expiry-button { display: flex; align-items: center; gap: 6px; margin: 8px 12px 0 auto; border: 1px solid #dfe6ee; border-radius: 6px; background: #fff; padding: 7px 10px; color: #334155; }
.mobile-expiry-button span { color: #dc2626; }
.mobile-content { min-height: 0; flex: 1; overflow-y: auto; overscroll-behavior: contain; }
.mobile-access-state { display: flex; min-height: 160px; align-items: center; justify-content: center; flex-direction: column; gap: 12px; padding: 16px; color: #64748b; font-size: 13px; text-align: center; }
.mobile-page-frame { min-height: 100%; }
.mobile-nav { display: grid; flex: 0 0 auto; border-top: 1px solid #dfe6ee; background: #fff; padding: 4px 4px max(5px, env(safe-area-inset-bottom)); }
.mobile-nav button { display: flex; min-width: 0; min-height: 48px; flex-direction: column; align-items: center; justify-content: center; gap: 2px; border: 0; border-radius: 6px; background: transparent; color: #64748b; font-size: 10px; }
.mobile-nav button.active { background: #eff6ff; color: #1d4ed8; font-weight: 700; }
</style>
