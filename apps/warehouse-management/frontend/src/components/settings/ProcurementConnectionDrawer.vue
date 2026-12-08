<script setup>
import { computed, ref } from 'vue';
import { Link2, X } from '@lucide/vue';
import WarehouseDetailDrawer from '@/components/common/WarehouseDetailDrawer.vue';
import WarehouseDisabledHint from '@/components/common/WarehouseDisabledHint.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import ProcurementConnectionPanel from './ProcurementConnectionPanel.vue';
import { useWarehouseStore } from '@/data/warehouseStore.js';

defineProps({ open: Boolean, canManage: Boolean });
const emit = defineEmits(['close', 'dirty-change', 'busy-change']);
const { state } = useWarehouseStore();
const panel = ref(null), dirty = ref(false), busy = ref(false), pending = ref('');
const scope = computed(() => state.meta.companyId === 'all' ? '全部公司 · 只读'
  : state.companies.find(row => row.id === state.meta.companyId)?.name || '当前公司');

function setDirty(value) { dirty.value = value; emit('dirty-change', value); }
function setBusy(value) { busy.value = value; emit('busy-change', value); }
function closeNow() {
  pending.value = '';
  panel.value?.discardPendingChanges();
  setDirty(false);
  emit('close');
}
function request(action) {
  if (busy.value || pending.value) return;
  if (dirty.value) pending.value = action;
  else if (action === 'reload') void panel.value?.reload();
  else closeNow();
}
function discard() {
  const action = pending.value;
  pending.value = '';
  if (action === 'reload') {
    panel.value?.discardPendingChanges();
    void panel.value?.reload();
  } else closeNow();
}
defineExpose({ discardPendingChanges: closeNow });
</script>

<template>
  <WarehouseDetailDrawer :open="open" labelled-by="warehouse-procurement-title" :suspended="busy || Boolean(pending)" @close="request('close')">
    <header class="wm-drawer-header">
      <span class="wm-drawer-icon"><Link2 class="h-5 w-5" aria-hidden="true" /></span>
      <div><h2 id="warehouse-procurement-title">采购对接</h2><p :title="scope">{{ scope }}</p></div>
      <WarehouseDisabledHint :disabled="busy" reason="正在处理采购对接设置" label="关闭采购对接">
        <button type="button" class="wm-icon-button" aria-label="关闭采购对接" :disabled="busy" @click="request('close')"><X class="h-4 w-4" /></button>
      </WarehouseDisabledHint>
    </header>
    <ProcurementConnectionPanel v-if="open" ref="panel" :can-manage="canManage" :suspended="Boolean(pending)"
      @dirty-change="setDirty" @busy-change="setBusy" @reload-request="request('reload')" />
  </WarehouseDetailDrawer>
  <UnsavedChangesDialog :open="Boolean(pending)" message="采购绑定尚未保存，继续后将丢弃本次修改。"
    fallback-focus-selector=".wm-procurement-panel" @cancel="pending = ''" @confirm="discard" />
</template>
