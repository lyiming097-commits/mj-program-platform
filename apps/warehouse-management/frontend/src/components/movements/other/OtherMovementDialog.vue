<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import { computed, nextTick, reactive, ref, watch } from "vue";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseDialog from "@/components/common/WarehouseDialog.vue";
import WarehouseDatePicker from "@/components/common/WarehouseDatePicker.vue";
import WarehouseEntitySelect from "@/components/common/WarehouseEntitySelect.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import OtherMovementLines from "./OtherMovementLines.vue";
import { useBatchSubmission } from "@/composables/useBatchSubmission.js";
import { useCompanyWorkspace } from "@/composables/useCompanyWorkspace.js";
import { currentOperatorName } from "@/data/currentOperator.js";
import { validateManualLines } from "@/data/batchEditing.js";
import { availableQuantity } from "@/data/warehouseSelectors.js";

const props = defineProps({
  open: { type: Boolean, default: false },
  action: { type: String, default: "other-inbound" },
  record: { type: Object, default: null },
  preset: { type: Object, default: null },
  suspended: { type: Boolean, default: false },
});

const emit = defineEmits(["close", "dirty-change", "busy-change", "saved", "scan-result"]);
const companyWorkspace = useCompanyWorkspace(props, emit);
const { state, actions } = companyWorkspace;
const draft = reactive({});
const submission = useBatchSubmission();
const { busy, committed, uncertain, error } = submission;
const confirmDiscard = ref(false);
const savedSnapshot = ref("");

const inbound = computed(() => props.action === "other-inbound");
const kind = computed(() => inbound.value ? "inbound" : "outbound");
const title = computed(() => inbound.value ? "其他入库" : "其他出库");
const subtitle = computed(() => inbound.value ? "登记其他来源的入库物料" : "登记其他去向的出库物料");
const dirty = computed(() => props.open && (uncertain.value || (!committed.value && JSON.stringify(draft) !== savedSnapshot.value)));
const confirmReason = computed(() => state.meta.companyId === "all"
  ? "全部公司仅供查看，请先选择具体公司"
  : committed.value
    ? "本次操作已成功，请勿重复提交；数据未刷新时请重新加载"
    : "请完成必填信息并选择可办理明细");

function stockCanShip(row) {
  return availableQuantity(row) > 0 && !["已锁定", "已封存", "待处理"].includes(row.status);
}

function initialMovementLine() {
  if (inbound.value) {
    const material = state.materials.find(row => row.status === "启用");
    return {
      key: globalThis.crypto.randomUUID(),
      materialId: material?.id || "",
      code: material?.code || "",
      name: material?.name || "",
      unit: material?.unit || "",
      batch: `RK${state.meta.businessDate.replaceAll("-", "")}`,
      quantity: 1,
      unitCost: "",
      location: "",
    };
  }
  const stock = state.stock.find(row => stockCanShip(row));
  return {
    key: globalThis.crypto.randomUUID(),
    stockId: stock?.id || "",
    materialId: stock?.materialId || "",
    code: stock?.code || "",
    name: stock?.name || "",
    unit: stock?.unit || "",
    batch: stock?.batch || "",
    quantity: 1,
    location: stock?.locationId || "",
  };
}

function clearDraft() {
  Object.keys(draft).forEach(key => delete draft[key]);
}

function initialize() {
  clearDraft();
  submission.reset();
  confirmDiscard.value = false;
  error.value = "";
  const defaultWarehouse = state.warehouses.find(row => row.status === "在用")?.id || "";
  Object.assign(draft, {
    kind: kind.value,
    type: inbound.value ? "其他入库" : "其他出库",
    party: "",
    source: "",
    warehouse: defaultWarehouse,
    date: state.meta.businessDate,
    owner: currentOperatorName(),
    note: "",
    items: [initialMovementLine()],
  });
  nextTick(() => {
    savedSnapshot.value = JSON.stringify(draft);
    emit("dirty-change", false);
  });
}

function requestClose() {
  if (busy.value) return;
  if (dirty.value) confirmDiscard.value = true;
  else closeNow();
}

function closeNow() {
  confirmDiscard.value = false;
  savedSnapshot.value = JSON.stringify(draft);
  emit("dirty-change", false);
  emit("close");
}

function confirmDiscardAction() {
  closeNow();
}

function resultNotice(result) {
  if (!result?.ok) return;
  savedSnapshot.value = JSON.stringify(draft);
  emit("dirty-change", false);
  emit("saved", result);
  if (result.refreshRequired) return;
  emit("close");
}

async function submit(confirmation = {}) {
  if (busy.value || committed.value) return;
  const result = await submission.submit(() => {
    const message = validateManualLines(state, draft);
    if (message) throw new Error(message);
    return { ...draft, ...confirmation, key: globalThis.crypto.randomUUID() };
  }, payload => actions.createManualMovement({
    ...payload,
    target: payload.party,
    immediate: false,
    submissionToken: payload.key,
  }));
  if (result?.ok) resultNotice(result);
}

watch(() => props.open, open => { if (open) initialize(); }, { immediate: true });
watch(() => state.meta.loaded, loaded => {
  if (loaded && props.open && !busy.value && !dirty.value && !uncertain.value && !committed.value) initialize();
});
watch(dirty, value => emit("dirty-change", value));
watch(busy, value => emit("busy-change", value), { flush: "sync" });

companyWorkspace.bindGuard({
  dirty,
  busy,
  reset: () => {
    submission.reset();
    savedSnapshot.value = JSON.stringify(draft);
    emit("dirty-change", false);
  },
});

defineExpose({ discardPendingChanges: closeNow });
</script>

<template>
  <WarehouseDialog :requirements-readonly="committed" :validation-message="uncertain || committed ? '' : validateManualLines(state,draft)"
    :open="open"
    :title="title"
    :subtitle="subtitle"
    movement
    :busy="busy"
    :suspended="suspended || confirmDiscard"
    :confirm-disabled="committed || state.meta.companyId === 'all'"
    :confirm-disabled-reason="confirmReason"
    confirm-text="确认保存"
    :confirmation="{ title: kind === 'inbound' ? '确认保存其他入库吗？' : '确认保存其他出库吗？', message: '确认后将保存当前单据草稿，后续业务处理按服务端状态推进。', confirmText: '确认保存' }"
    @close="requestClose"
    @confirm="submit"
  >
    <div class="wm-other-movement-form" :data-direction="kind">
      <p v-if="error" class="wm-form-error" role="alert">{{ error }}</p>
      <p v-if="uncertain" role="status">请求结果尚未确认，当前草稿已锁定；再次提交将使用同一令牌核对结果。</p>
      <WarehouseDisabledHint :disabled="uncertain || committed" :reason="uncertain ? '提交结果尚未确认，请保留草稿并原样重试核对' : '本次操作已成功，请勿重复提交；数据未刷新时请重新加载'" region>
        <fieldset class="wm-other-movement-fields" :disabled="uncertain || committed">
          <section class="wm-other-section" aria-label="基本信息">
            <h3>基本信息</h3>
            <div class="wm-form-grid">
              <label><span>业务日期</span><WarehouseDatePicker v-model="draft.date" aria-label="业务日期" /></label>
              <label><WarehouseFieldLabel required>仓库</WarehouseFieldLabel><WarehouseEntitySelect required v-model="draft.warehouse" label="仓库" resource="master-data/warehouses" :filters="{status:'在用'}" :unavailable="warehouse => warehouse.status !== '在用'" /></label>
              <label><WarehouseFieldLabel required>{{ inbound ? '供应商 / 来源车间' : '去向单位 / 车间' }}</WarehouseFieldLabel><input v-model="draft.party" :aria-label="inbound ? '供应商 / 来源车间' : '去向单位 / 车间'" required /></label>
              <label><span>经办人</span><input v-model="draft.owner" aria-label="经办人" /></label>
              <label class="wm-form-full"><span>来源说明（可选）</span><input v-model="draft.source" aria-label="来源说明（可选）" placeholder="没有真实来源单据时可留空" /></label>
            </div>
            <label class="wm-form-field wm-form-full"><span>备注</span><textarea v-model="draft.note" aria-label="备注" /></label>
          </section>

          <OtherMovementLines :state="state" :draft="draft" />
        </fieldset>
      </WarehouseDisabledHint>
    </div>
    <template v-if="committed" #footer>
      <button type="button" class="wm-primary-button" @click="closeNow">返回列表</button>
    </template>
  </WarehouseDialog>

  <UnsavedChangesDialog :open="confirmDiscard" fallback-focus-selector=".wm-dialog" @cancel="confirmDiscard = false" @confirm="confirmDiscardAction" />
</template>
