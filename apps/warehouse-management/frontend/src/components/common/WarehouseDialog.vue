<script setup>
import { computed, inject, onBeforeUnmount, ref, useId, watch } from "vue";
import WarehouseDisabledHint from '@/components/common/WarehouseDisabledHint.vue';
import { useDisabledToast } from '@/composables/useDisabledToast.js';
import { X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";

import { useModalFocus } from "@/composables/useModalFocus.js";
import { COMPANY_FORM_SCOPE } from "@/composables/useCompanyWorkspace.js";
import WarehouseCompanyFormScope from "@/components/common/WarehouseCompanyFormScope.vue";
import WarehouseLoadingState from './WarehouseLoadingState.vue';
import WarehouseOperationFeedback from './WarehouseOperationFeedback.vue';
import { useWarehouseStore } from '@/data/warehouseStore.js';
import { useWarehouseConfirm } from '@/composables/useWarehouseConfirm.js';
import { formValidationMessage, useFormValidity } from '@/composables/useFormValidity.js';
import { provideRequiredFields } from '@/composables/useRequiredFields.js';
import WarehouseRequiredHint from './WarehouseRequiredHint.vue';
import { formCostLines, zeroCostLines, zeroCostDescriptor, confirmationSnapshot } from '@/data/inventoryCosts.js';
const companyScope=inject(COMPANY_FORM_SCOPE,null);
const { state } = useWarehouseStore();
const confirmationService = useWarehouseConfirm();
const confirmationOpen = computed(() => confirmationService.open.value);
const confirmationAccepted = ref(false);
const effectiveBusy = computed(() => props.busy || state.workingCount > 0);
const busyLabel = computed(() => state.operation?.phase === 'refreshing' ? '提交已成功，正在刷新数据…' : state.operation?.phase === 'submitting' ? `正在${props.confirmText.replace(/^确认/, '')}…` : '正在加载所需数据…');

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, required: true },
  subtitle: { type: String, default: "" },
  busy: { type: Boolean, default: false },
  confirmText: { type: String, default: "保存" },
  confirmDisabled: { type: Boolean, default: false },
  confirmDisabledReason: { type: String, default: "" },
  suspended: { type: Boolean, default: false },
  wide: { type: Boolean, default: false },
  movement: { type: Boolean, default: false },
  confirmation: { type: [Object, Boolean], default: null },
  requirementsReadonly: Boolean,
  validationMessage: { type: String, default: '' },
  globalForm: Boolean,
});
const requiredFields = provideRequiredFields(() => props.requirementsReadonly || (!props.globalForm && state.meta.companyId === 'all'));
const emit = defineEmits(["close", "confirm"]);
const panel = ref(null);
const form = ref(null);
const nativeError = useFormValidity(form);
const fieldError = computed(() => props.validationMessage || (requiredFields.readonly.value ? '' : nativeError.value || requiredFields.validationMessage.value));
defineExpose({ validationMessage: fieldError });
const titleId = `warehouse-dialog-${useId()}-title`;

const notifyBlocked = useDisabledToast();
const closeReason = computed(() => effectiveBusy.value ? busyLabel.value : companyScope?.loading.value ? '正在加载公司资料，请稍候' : '');
const confirmReason = computed(() => closeReason.value || (state.refreshRequired ? '操作已成功，但数据刷新失败，请重新加载后继续' : '') || (companyScope && !companyScope.ready.value ? '请先选择具体公司并等待资料加载完成' : '') || (props.confirmDisabled ? props.confirmDisabledReason || '请完成必填信息并选择可办理明细' : '') || fieldError.value);
async function confirm(event) {
  if (event && event.target !== form.value) return;
  nativeError.value = formValidationMessage(form.value);
  if (confirmReason.value) return notifyBlocked(confirmReason.value);
  if (confirmationOpen.value) return;
  const lines = formCostLines(form.value);
  const snapshot = confirmationSnapshot(state.meta.companyId, lines, form.value);
  const hasZero = zeroCostLines(lines).length > 0;
  const descriptor = zeroCostDescriptor(props.confirmation || {}, lines, state.companies?.find(row=>row.id===state.meta.companyId)?.name);
  if ((props.confirmation || hasZero) && !(await confirmationService.request(descriptor))) return;
  if (snapshot !== confirmationSnapshot(state.meta.companyId, formCostLines(form.value), form.value)) {
    confirmationService.release();
    return notifyBlocked('公司、明细或表单内容已变化，请核对后重新确认');
  }
  if (props.confirmation || hasZero) confirmationAccepted.value = true;
  emit('confirm', {zeroCostConfirmed:hasZero});
}
function requestClose() {
  if (!effectiveBusy.value && !confirmationOpen.value && !companyScope?.loading.value && !companyScope?.confirmOpen.value) emit("close");
}

useModalFocus(computed(() => props.open), panel, { onEscape: requestClose, suspended: computed(() => props.suspended || confirmationOpen.value || companyScope?.confirmOpen.value) });
watch(effectiveBusy, (value) => {
  if (confirmationAccepted.value && !value) {
    confirmationAccepted.value = false;
    confirmationService.release();
  }
});
onBeforeUnmount(() => {
  if (confirmationAccepted.value) confirmationService.release();
});
</script>

<template>
  <Teleport to="body">
    <div v-if="open" v-show="!suspended" class="wm-dialog-backdrop" v-backdrop-dismiss="requestClose">
      <section ref="panel" class="wm-dialog" :class="{ 'wm-dialog-wide': wide, 'wm-dialog-movement': movement }" role="dialog" aria-modal="true" :aria-busy="effectiveBusy" :aria-labelledby="titleId" :inert="confirmationOpen ? true : undefined" @click.stop>
        <header>
          <div>
            <h2 :id="titleId">{{ title }}</h2>
            <p v-if="subtitle">{{ subtitle }}</p>
          </div>
          <WarehouseDisabledHint  :disabled="effectiveBusy || companyScope?.loading.value" :reason="closeReason" label="关闭"><button type="button" class="wm-icon-button" aria-label="关闭" :disabled="effectiveBusy || companyScope?.loading.value" @click="requestClose"><X class="h-4 w-4" /></button></WarehouseDisabledHint>
        </header>
        <form ref="form" class="wm-dialog-form" @submit.prevent="confirm">
          <WarehouseDisabledHint :disabled="effectiveBusy" :reason="busyLabel" label="表单暂不可编辑" region><div class="wm-dialog-body" :inert="effectiveBusy ? true : undefined"><WarehouseOperationFeedback :busy="effectiveBusy" :label="busyLabel" /><WarehouseRequiredHint :visible="requiredFields.hasRequired.value" /><WarehouseCompanyFormScope /><slot v-if="!companyScope || companyScope.ready.value" /></div></WarehouseDisabledHint>
          <footer>
            <slot name="footer">
            <WarehouseDisabledHint  :disabled="effectiveBusy || companyScope?.loading.value" :reason="closeReason"><button type="button" class="wm-secondary-button" :disabled="effectiveBusy || companyScope?.loading.value" @click="requestClose">取消</button></WarehouseDisabledHint>
            <WarehouseDisabledHint  :disabled="effectiveBusy || confirmDisabled || Boolean(fieldError) || state.refreshRequired || (companyScope && !companyScope.ready.value)" :reason="confirmReason"><button type="submit" class="wm-primary-button" :aria-busy="effectiveBusy" :disabled="effectiveBusy || confirmDisabled || Boolean(fieldError) || state.refreshRequired || (companyScope && !companyScope.ready.value)"><WarehouseLoadingState v-if="effectiveBusy" variant="button" :label="busyLabel" :request-key="state.operation?.id" :submission="Boolean(state.operation)" /><template v-else>{{ confirmText }}</template></button></WarehouseDisabledHint>
            </slot>
          </footer>
        </form>
      </section>
    </div>
  </Teleport>
</template>
