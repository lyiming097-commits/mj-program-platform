<script setup>
import WarehouseFieldLabel from '@/components/common/WarehouseFieldLabel.vue';
import WarehouseSearchSelect from '@/components/common/WarehouseSearchSelect.vue';
import WarehouseDisabledHint from '@/components/common/WarehouseDisabledHint.vue';
import WarehouseRequiredHint from '@/components/common/WarehouseRequiredHint.vue';
import WarehouseLoadingState from '@/components/common/WarehouseLoadingState.vue';
import { provideRequiredFields } from '@/composables/useRequiredFields.js';
import { useProcurementConnection } from '@/composables/useProcurementConnection.js';
import ProcurementWarehouseScope from './ProcurementWarehouseScope.vue';
import ProcurementConnectionStatus from './ProcurementConnectionStatus.vue';

const props = defineProps({ canManage: Boolean, suspended: Boolean });
const emit = defineEmits(['dirty-change', 'busy-change', 'reload-request']);
const { loading, busy, error, rows, ledgers, warehouses, draft, concrete, current, dirty, saveRequired,
  inputError, disabledReason, loaded, reset, reload, perform } = useProcurementConnection(props, emit);
const requiredFields = provideRequiredFields(() => !concrete.value || !props.canManage);
defineExpose({ discardPendingChanges: reset, reload });
</script>

<template>
  <div class="wm-procurement-panel" role="region" aria-label="采购与仓储对接" :aria-busy="loading || busy">
    <div class="wm-drawer-body wm-procurement-body">
      <WarehouseLoadingState :active="loading" variant="inline" label="正在加载采购对接状态…" />
      <p v-if="!concrete" class="wm-scope-readonly">全部公司仅供查看，请选择具体公司维护绑定或重试。</p>
      <p v-else-if="!canManage" class="wm-scope-readonly">采购绑定仅应用管理员可维护，当前仅供查看。</p>
      <section v-if="concrete && canManage" class="wm-drawer-section" aria-label="绑定配置">
        <h3>绑定配置</h3>
        <p class="wm-procurement-description">公司与采购账套一对一绑定。选择采购账套和至少一个有效收货仓库，保存绑定即启用对接；仓储负责收货、质检及库存记账。</p>
        <WarehouseRequiredHint :visible="requiredFields.hasRequired.value" />
        <div class="wm-form-grid wm-procurement-connection-form">
          <label class="wm-form-field"><WarehouseFieldLabel required>采购账套</WarehouseFieldLabel>
            <WarehouseSearchSelect required v-model="draft.ledgerId" :options="ledgers.filter(row => row.enabled).map(row => ({ value: row.id, label: row.name }))"
              aria-label="采购账套" :disabled="Boolean(disabledReason)" :disabled-reason="disabledReason" />
          </label>
          <ProcurementWarehouseScope required v-model="draft.warehouseIds" :warehouses="warehouses"
            :disabled="Boolean(disabledReason)" :disabled-reason="disabledReason" />
        </div>
      </section>
      <ProcurementConnectionStatus v-if="loaded" :rows="rows" :loading="loading" :failed="Boolean(error)" :can-retry="concrete"
        :retry-disabled="Boolean(disabledReason) || !current?.enabled || dirty"
        :retry-reason="disabledReason || (dirty ? '请先保存当前绑定' : '请先保存采购绑定以启用对接')" @retry="perform(true)" />
    </div>
    <div v-if="error" class="wm-form-error wm-procurement-error" role="alert">
      {{ error }}
      <WarehouseDisabledHint :disabled="busy || loading" reason="正在处理采购对接设置">
        <button type="button" class="wm-link-button" :disabled="busy || loading" @click="emit('reload-request')">重新加载</button>
      </WarehouseDisabledHint>
    </div>
    <footer v-if="concrete && canManage" class="wm-drawer-footer">
      <span v-if="dirty" class="wm-procurement-unsaved" role="status">有未保存修改</span>
      <WarehouseDisabledHint :disabled="Boolean(disabledReason) || !saveRequired || Boolean(inputError)" :reason="disabledReason || inputError || '配置未修改'">
        <button type="button" class="wm-primary-button" :disabled="Boolean(disabledReason) || !saveRequired || Boolean(inputError)" @click="perform()">保存采购绑定</button>
      </WarehouseDisabledHint>
    </footer>
  </div>
</template>

<style scoped>
.wm-procurement-panel {display:flex;flex:1;flex-direction:column;min-width:0;min-height:0;overflow:hidden;}
.wm-procurement-body {padding:7px;}
.wm-procurement-body>.wm-drawer-section {margin:0 0 7px;padding:14px;}
.wm-procurement-description {margin:0 0 7px;color:var(--mj-muted);font-size:12px;line-height:1.6;}
.wm-procurement-connection-form {grid-template-columns:minmax(0,1fr);gap:7px;}
.wm-procurement-error {flex-shrink:0;margin:0;border-radius:0;overflow-wrap:anywhere;}
.wm-procurement-unsaved {color:var(--mj-muted);font-size:12px;}
</style>
