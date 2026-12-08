<script setup>
import { computed, inject, onBeforeUnmount, ref, useId, watch } from "vue";
import WarehouseDisabledHint from '@/components/common/WarehouseDisabledHint.vue';
import { useDisabledToast } from '@/composables/useDisabledToast.js';
import { X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";

import { useModalFocus } from "@/composables/useModalFocus.js";
import { COMPANY_FORM_SCOPE } from "@/composables/useCompanyWorkspace.js";
import WarehouseCompanyFormScope from "@/components/common/WarehouseCompanyFormScope.vue";
import WarehouseLoadingState from '@/components/common/WarehouseLoadingState.vue';
import WarehouseOperationFeedback from '@/components/common/WarehouseOperationFeedback.vue';
import { useWarehouseStore } from '@/data/warehouseStore.js';
import { useWarehouseConfirm } from '@/composables/useWarehouseConfirm.js';
import { formValidationMessage, useFormValidity } from '@/composables/useFormValidity.js';
import { provideRequiredFields } from '@/composables/useRequiredFields.js';
import WarehouseRequiredHint from '@/components/common/WarehouseRequiredHint.vue';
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
  embedded: Boolean,
  footerTarget: { type: Object, default: null },
  title: { type: String, required: true },
  subtitle: { type: String, default: "" },
  busy: { type: Boolean, default: false },
  confirmText: { type: String, default: "确认保存" },
  confirmDisabled: { type: Boolean, default: false },
  confirmDisabledReason: { type: String, default: "" },
  suspended: { type: Boolean, default: false },
  confirmation: { type: [Object, Boolean], default: null },
  requirementsReadonly: Boolean,
  validationMessage: { type: String, default: '' },
});
const requiredFields = provideRequiredFields(() => props.requirementsReadonly || state.meta.companyId === 'all');
const emit = defineEmits(["close", "confirm"]);
const panel = ref(null);
const form = ref(null);
const nativeError = useFormValidity(form);
const fieldError = computed(() => props.validationMessage || (requiredFields.readonly.value ? '' : nativeError.value || requiredFields.validationMessage.value));
defineExpose({ validationMessage: fieldError });
const formId = `movement-form-${useId()}`;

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
function reload() {
  if (!effectiveBusy.value) window.location.reload();
}

useModalFocus(computed(() => props.open && !props.embedded), panel, { onEscape: requestClose, suspended: computed(() => props.suspended || confirmationOpen.value || companyScope?.confirmOpen.value) });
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
  <Teleport to="body" :disabled="embedded">
    <div v-if="open" v-show="embedded || !suspended" :inert="embedded && suspended ? true : undefined" :class="embedded?'wm-embedded-flow':'wm-dialog-backdrop'" v-backdrop-dismiss="embedded?()=>{}:requestClose">
        <section ref="panel" :class="embedded?'wm-embedded-flow-panel':'wm-dialog wm-dialog-movement-flow'" :data-warehouse-drawer-width="embedded ? '1180px' : undefined" :role="embedded?'region':'dialog'" :aria-busy="effectiveBusy" :aria-modal="embedded?undefined:true" :aria-label="embedded?title:undefined" :aria-labelledby="embedded?undefined:'movement-flow-dialog-title'" :inert="confirmationOpen ? true : undefined" @click.stop>
        <header v-if="!embedded">
          <div><h2 id="movement-flow-dialog-title">{{ title }}</h2><p v-if="subtitle">{{ subtitle }}</p></div>
          <WarehouseDisabledHint  :disabled="effectiveBusy || companyScope?.loading.value" :reason="closeReason" label="关闭"><button type="button" class="wm-icon-button" aria-label="关闭" :disabled="effectiveBusy || companyScope?.loading.value" @click="requestClose"><X class="h-4 w-4" /></button></WarehouseDisabledHint>
        </header>
        <form :id="formId" ref="form" class="wm-dialog-form" @submit.prevent="confirm">
          <WarehouseDisabledHint :disabled="effectiveBusy" :reason="busyLabel" label="表单暂不可编辑" region><div class="wm-dialog-body" :inert="effectiveBusy ? true : undefined"><WarehouseOperationFeedback :busy="effectiveBusy" :label="busyLabel" /><WarehouseRequiredHint :visible="requiredFields.hasRequired.value" /><WarehouseCompanyFormScope :hide-selector="embedded" /><slot v-if="!companyScope || companyScope.ready.value" /></div></WarehouseDisabledHint>
          <Teleport :to="footerTarget || 'body'" :disabled="!embedded || !footerTarget">
            <component :is="embedded ? 'div' : 'footer'" v-if="!companyScope || companyScope.ready.value" class="wm-flow-actions" :inert="suspended ? true : undefined">
              <WarehouseDisabledHint v-if="state.refreshRequired" :disabled="effectiveBusy" :reason="busyLabel"><button  type="button" class="wm-secondary-button" :disabled="effectiveBusy" @click="reload">重新加载页面</button></WarehouseDisabledHint>
              <slot name="footer" :request-close="requestClose">
                <WarehouseDisabledHint  :disabled="effectiveBusy" :reason="busyLabel"><button type="button" class="wm-secondary-button" :disabled="effectiveBusy" @click="requestClose">{{ embedded ? '返回详情' : '取消' }}</button></WarehouseDisabledHint>
                <WarehouseDisabledHint  :disabled="effectiveBusy || confirmDisabled || Boolean(fieldError) || state.refreshRequired || (companyScope && !companyScope.ready.value)" :reason="confirmReason"><button type="submit" :form="formId" class="wm-primary-button" :aria-busy="effectiveBusy" :disabled="effectiveBusy || confirmDisabled || Boolean(fieldError) || state.refreshRequired || (companyScope && !companyScope.ready.value)"><WarehouseLoadingState v-if="effectiveBusy" variant="button" :label="busyLabel" :request-key="state.operation?.id" :submission="Boolean(state.operation)" /><template v-else>{{ confirmText }}</template></button></WarehouseDisabledHint>
              </slot>
            </component>
          </Teleport>
        </form>
      </section>
    </div>
  </Teleport>
</template>
