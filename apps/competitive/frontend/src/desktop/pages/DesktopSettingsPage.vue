<script setup>
import { computed, shallowRef, watch } from "vue";
import { KeyRound, ListTree } from "lucide-vue-next";

import DesktopFieldSettings from "@/desktop/components/DesktopFieldSettings.vue";
import DesktopPermissionSettings from "@/desktop/components/DesktopPermissionSettings.vue";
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
  <section class="settings-page">
    <nav class="settings-tabs" aria-label="系统设置导航">
      <button type="button" :class="{ active: tab === 'permissions' }" @click="requestTab('permissions')"><KeyRound :size="15" />权限设置</button>
      <button type="button" :class="{ active: tab === 'fields' }" @click="requestTab('fields')"><ListTree :size="15" />字段管理</button>
    </nav>
    <div class="settings-body">
      <DesktopPermissionSettings v-if="tab === 'permissions'" @notify="emit('notify', $event)" @dirty-change="permissionDirty = $event" />
      <DesktopFieldSettings v-else @notify="emit('notify', $event)" @dirty-change="fieldDirty = $event" />
    </div>
    <AppConfirmDialog
      :open="Boolean(pendingTab)"
      title="放弃未保存的修改？"
      description="当前设置尚未保存，切换后本次修改将不会保留。"
      confirm-label="放弃修改"
      cancel-label="继续编辑"
      danger
      @cancel="pendingTab = ''"
      @confirm="discardAndSwitch"
    />
  </section>
</template>

<style scoped>
.settings-page { display: flex; height: 100%; min-height: 0; flex-direction: column; overflow: hidden; }.settings-tabs { display: flex; flex: 0 0 auto; gap: 8px; overflow-x: auto; border-bottom: 1px solid #dfe6ee; background: #fff; padding: 8px 12px; }.settings-tabs button { display: inline-flex; height: 32px; flex: 0 0 auto; align-items: center; gap: 6px; border: 0; border-radius: 6px; background: #f1f5f9; padding: 0 12px; color: #475569; font-size: 14px; font-weight: 500; }.settings-tabs button.active { background: #0f172a; color: #fff; }.settings-body { min-height: 0; flex: 1; overflow: hidden; background: #f3f6fa; padding: 12px; }
</style>
