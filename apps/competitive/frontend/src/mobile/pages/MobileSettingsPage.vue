<script setup>
import { computed, shallowRef, watch } from "vue";
import { KeyRound, ListTree } from "lucide-vue-next";

import MobileFieldSettings from "@/mobile/components/MobileFieldSettings.vue";
import MobilePermissionSettings from "@/mobile/components/MobilePermissionSettings.vue";
import AppConfirmDialog from "@/shared/AppConfirmDialog.vue";

const emit = defineEmits(["notify", "dirty-change"]);
const tab = shallowRef("permissions");
const pendingTab = shallowRef("");
const permissionDirty = shallowRef(false);
const fieldDirty = shallowRef(false);
const dirty = computed(() => permissionDirty.value || fieldDirty.value);
const activeDirty = computed(() => tab.value === "permissions" ? permissionDirty.value : fieldDirty.value);

function requestTab(nextTab) {
  if (nextTab === tab.value) return;
  if (activeDirty.value) pendingTab.value = nextTab;
  else tab.value = nextTab;
}
function discardAndSwitch() {
  permissionDirty.value = false;
  fieldDirty.value = false;
  tab.value = pendingTab.value;
  pendingTab.value = "";
}
watch(dirty, (value) => emit("dirty-change", value), { immediate: true });
</script>

<template>
  <section class="mobile-settings">
    <header><h1>系统设置</h1><nav><button type="button" :class="{ active: tab === 'permissions' }" @click="requestTab('permissions')"><KeyRound :size="15" />权限设置</button><button type="button" :class="{ active: tab === 'fields' }" @click="requestTab('fields')"><ListTree :size="15" />字段管理</button></nav></header>
    <MobilePermissionSettings v-if="tab === 'permissions'" @notify="emit('notify', $event)" @dirty-change="permissionDirty = $event" />
    <MobileFieldSettings v-else @notify="emit('notify', $event)" @dirty-change="fieldDirty = $event" />
    <AppConfirmDialog :open="Boolean(pendingTab)" title="放弃未保存的修改？" description="当前设置尚未保存，切换后本次修改将不会保留。" confirm-label="放弃修改" cancel-label="继续编辑" danger mobile @cancel="pendingTab = ''" @confirm="discardAndSwitch" />
  </section>
</template>

<style scoped>
.mobile-settings { min-height: 100%; background: #f3f6fa; }.mobile-settings > header { position: sticky; z-index: 10; top: 0; border-bottom: 1px solid #dfe6ee; background: #fff; padding: 12px 12px 9px; }.mobile-settings h1 { margin: 0 0 10px; color: #172d4e; font-size: 20px; }.mobile-settings nav { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }.mobile-settings nav button { display: flex; height: 36px; align-items: center; justify-content: center; gap: 5px; border: 0; border-radius: 6px; background: #f1f5f9; color: #64748b; font-size: 11px; font-weight: 700; }.mobile-settings nav button.active { background: #0f172a; color: #fff; }
</style>
