<script setup>
import { Check } from "@lucide/vue";
import ProductFilterSelect from "./ProductFilterSelect.vue";

defineProps({
  selectedCount: { type: Number, default: 0 },
  selectableCount: { type: Number, default: 0 },
  allSelected: Boolean,
  listScope: Boolean,
  priorityValue: { type: String, default: "" },
  stageValue: { type: String, default: "" },
  priorityOptions: { type: Array, default: () => [] },
  stageOptions: { type: Array, default: () => [] },
  canSetStage: Boolean,
  busy: Boolean,
  locked: Boolean,
  applyDisabled: Boolean,
  stageMessage: { type: String, default: "" },
  skippedCount: { type: Number, default: 0 },
  errorMessage: { type: String, default: "" },
  successMessage: { type: String, default: "" },
});
const emit = defineEmits(["update:priorityValue", "update:stageValue", "toggle-all", "apply", "change"]);
</script>

<template>
  <section class="product-requirement-batch-toolbar" aria-label="软件需求批量操作" :aria-busy="busy">
    <div class="product-requirement-batch-actions" :class="{ 'has-stage-control': canSetStage }" role="group" aria-label="批量设置软件需求">
      <div class="product-requirement-batch-controls">
        <strong>{{ selectedCount }} 条已选择</strong>
        <button type="button" class="batch-button" :disabled="busy || locked || !selectableCount" @click="emit('toggle-all')">
          {{ allSelected ? "取消全选" : `${listScope ? '全选当前列表' : '全选当前结果'}（${selectableCount}）` }}
        </button>
      </div>
      <ProductFilterSelect
        :model-value="priorityValue" class="product-requirement-batch-field" :options="priorityOptions"
        label="软件需求优先级" :searchable="false" :clearable="false" :disabled="busy || locked"
        clear-value="" placeholder="请选择软件需求优先级" aria-label="批量设置软件需求优先级"
        control-height="34px" menu-width="220px" teleport-menu
        @update:model-value="emit('update:priorityValue', $event)" @change="emit('change')"
      />
      <ProductFilterSelect
        v-if="canSetStage" :model-value="stageValue" class="product-requirement-batch-field" :options="stageOptions"
        label="软件需求阶段" :searchable="false" :clearable="false" :disabled="busy || locked"
        clear-value="" placeholder="请选择软件需求阶段" aria-label="批量设置软件需求阶段"
        control-height="34px" menu-width="220px" teleport-menu
        @update:model-value="emit('update:stageValue', $event)" @change="emit('change')"
      />
      <button type="button" class="batch-button batch-button--primary product-requirement-batch-apply"
        data-ai-action="software-defect.bulk-update.apply" aria-haspopup="dialog" :disabled="applyDisabled" @click="emit('apply')">
        <Check :size="15" aria-hidden="true" />{{ busy ? "设置中" : "确认设置" }}
      </button>
    </div>
    <p v-if="listScope" class="product-requirement-batch-operation-hint">已选数量为全部已选软件需求，可能包含其他产品；确认设置将处理全部选择。</p>
    <p v-if="canSetStage && stageMessage" class="product-requirement-batch-operation-hint" :class="{ 'is-warning': skippedCount > 0 }">{{ stageMessage }}</p>
    <p v-if="errorMessage" class="product-requirement-batch-feedback is-error" role="alert">{{ errorMessage }}</p>
    <p v-else-if="successMessage" class="product-requirement-batch-feedback" role="status">{{ successMessage }}</p>
  </section>
</template>

<style scoped>
.product-requirement-batch-toolbar { display: grid; min-width: 0; flex: 0 0 auto; gap: 8px; overflow-x: auto; border-bottom: 1px solid #bfdbfe; background: #eff6ff; padding: 10px 14px; }
.product-requirement-batch-controls { display: flex; min-width: max-content; flex-wrap: nowrap; align-items: center; gap: 8px; }
.product-requirement-batch-controls > strong { min-width: 82px; color: #1e3a8a; font-size: 12px; font-variant-numeric: tabular-nums; line-height: 18px; }
.product-requirement-batch-actions { display: grid; min-width: 0; grid-template-columns: max-content minmax(180px, 280px) minmax(0, 1fr) max-content; align-items: center; gap: 8px; }
.product-requirement-batch-actions.has-stage-control { grid-template-columns: max-content repeat(2, minmax(180px, 1fr)) minmax(0, 2fr) max-content; }
.product-requirement-batch-field { width: 100%; min-width: 0; }
.product-requirement-batch-apply { grid-column: -2 / -1; width: auto; justify-self: end; white-space: nowrap; }
.product-requirement-batch-operation-hint { margin: 0; color: #64748b; font-size: 12px; line-height: 18px; }
.product-requirement-batch-operation-hint.is-warning { color: #b45309; }
.product-requirement-batch-feedback { margin: 0; color: #1d4ed8; font-size: 12px; line-height: 18px; }
.product-requirement-batch-feedback.is-error { color: #b91c1c; }
.batch-button { display: inline-flex; min-height: 34px; align-items: center; justify-content: center; gap: 6px; border: 1px solid #dbe5ef; border-radius: 6px; padding: 0 12px; color: #475569; background: #f8fafc; cursor: pointer; font-size: 12px; font-weight: 750; white-space: nowrap; }
.batch-button:hover:not(:disabled) { border-color: #93c5fd; background: #f8fbff; color: #1d4ed8; }
.batch-button--primary { border-color: #2563eb; background: #2563eb; color: #fff; box-shadow: 0 3px 8px rgb(37 99 235 / 18%); }
.batch-button--primary:hover:not(:disabled) { border-color: #1d4ed8; background: #1d4ed8; color: #fff; }
.batch-button:disabled { cursor: not-allowed; opacity: .55; }
.batch-button:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
</style>
