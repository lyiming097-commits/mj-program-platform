<script setup>
import { computed } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import FormField from './FormField.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import StatusBadge from './StatusBadge.vue';
import { productionFormat as format, productionQuantity, productionRemaining, productionStatus, productionProcess } from '../../domain/production-preparation.js';
import { formatStockQuantity } from '../../domain/stock-quantity.js';
const props = defineProps({ part: Object, selection: Object, plan: Object, execution: Object, ui: Object, editing: Boolean, custom: Boolean, grouped: Boolean });
const emit = defineEmits(['progress']);
const locked = computed(() => props.editing || props.part.locked);
const unselectable = computed(() => props.editing || !props.ui.canSelectPart(props.part));
const outsource = computed(() => props.part.sourceType === 'outsource');
const stockPlan = computed(() => props.plan || props.ui.outsourcePlan?.get(props.part.id));
const processingQuantity = computed(() => productionQuantity(props.part, stockPlan.value));
const needsContract = computed(() => outsource.value && Number(processingQuantity.value) > 0);
const registrationReason = computed(() => props.ui.preOutsourceBlockedReason || (unselectable.value ? reason.value : ''));
const reason = computed(() => props.editing ? '历史执行登记仅可更正负责人、备注与附件，执行数量在关联单据维护。'
  : props.part.locked ? '生产任务已执行，请在关联单据中维护。'
  : props.ui.stockPlanSaved?.(props.part) ? '库存使用计划已保存，无需重复办理。'
  : Number(props.part.quantity) === 0 ? '上级库存已覆盖此项需求。'
  : props.ui.productionPlanSaved(props.part) ? '需求已安排且内容未变化，无需重复登记。新增备库数量后可继续办理。'
  : '已下发生产或提交委外合同，请在关联单据中维护。');
const records = computed(() => props.execution?.records || []);
const status = computed(() => productionStatus(props.part, props.execution));
const schedulingOwned = computed(() => props.execution?.executionAuthority === 'scheduling');
const handlingMissing = computed(() => !props.execution?.productionLineIds?.length && !props.execution?.workshops?.length);
const date = value => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '未记录时间';
</script>

<template>
  <article class="pm-production-part" :data-part-id="part.id" :aria-label="part.name + '生产明细'">
    <header class="pm-production-part-heading">
      <label class="pm-production-choice">
        <ProcurementDisabledHint :disabled="unselectable" :reason="reason"><input v-validation-field="{ key: ['parts',ui.draft.parts.indexOf(part),'selected'].join('.'), value: part.selected, identity: part }" v-bind="selection" :checked="part.selected" :aria-label="`选择生产物料${part.code}`" type="checkbox" :disabled="unselectable" /></ProcurementDisabledHint>
        <strong>{{ part.name }} · {{ part.code }}</strong>
        <span class="pm-production-type">{{ custom ? '定制产品' : '标准产品' }}</span>
        <StatusBadge :value="status" />
      </label>
      <div class="pm-production-part-actions">
        <button class="pm-button" type="button" @click="emit('progress', part, true)">查看图纸</button>
        <template v-if="outsource"><template v-if="!grouped">
          <template v-for="purchaseId in part.purchaseIds?.length ? part.purchaseIds : part.purchaseId ? [part.purchaseId] : []" :key="purchaseId"><button class="pm-button" type="button" @click="ui.contract({ purchaseId },false,'order')">委外单办理</button><button class="pm-button" type="button" @click="ui.contract({ purchaseId },false,'contract')">委外合同办理</button></template>
          <ProcurementDisabledHint v-if="!part.purchaseId || !unselectable" :disabled="Boolean(registrationReason)" :reason="registrationReason"><button class="pm-button" type="button" :disabled="Boolean(registrationReason)" @click="ui.contract(part, true)">{{ needsContract ? '登记委外' : '保存库存使用计划' }}</button></ProcurementDisabledHint>
        </template></template>
        <ProcurementDisabledHint v-else :disabled="handlingMissing" reason="请先保存生产执行登记，再办理关联生产任务。"><button class="pm-button" type="button" :disabled="handlingMissing" @click="emit('progress', part, false)">生产办理</button></ProcurementDisabledHint>
      </div>
    </header>
    <p class="pm-production-meta">BOM 用量 {{ format(part.usage) }} {{ part.unit }}/产品；{{ outsource ? '加工方式：我方供料，供应商加工' : `工艺：${productionProcess(part, execution)}` }}；可用库存 {{ formatStockQuantity(part.available) }} {{ part.unit }}<template v-if="!outsource">（仅供查看）</template></p>
    <p v-if="unselectable" class="pm-production-registration-reason pm-muted">{{ reason }}</p>
    <p v-if="outsource && part.outsourcingInputsMissing" class="pm-muted" role="status">缺少供料 BOM 明细，可登记委外；供料完成情况需待明细补齐或加工件实际到位后确认。</p>
    <p v-if="schedulingOwned" class="pm-muted" role="status">此历史任务由生产排程执行，采购仅查看进度。</p>
    <div class="pm-production-metrics">
      <FormField label="BOM数量"><output :aria-label="part.name + 'BOM数量'">{{ format(part.quantity) }} {{ part.unit }}</output></FormField>
      <FormField label="备库数量"><ProcurementDisabledHint :disabled="locked" :reason="reason"><input v-validation-field="{ key: ['parts',ui.draft.parts.indexOf(part),'reserveQuantity'].join('.'), value: part.reserveQuantity, identity: part }" v-model="part.reserveQuantity" :aria-label="part.name + '备库数量'" type="number" min="0" step="0.000001" :readonly="locked" :tabindex="locked ? -1 : undefined" /></ProcurementDisabledHint></FormField>
      <FormField v-if="outsource" label="本次库存覆盖"><output :aria-label="part.name + '本次库存覆盖'">{{ formatStockQuantity(stockPlan?.stock) }} {{ part.unit }}</output></FormField>
      <FormField v-if="outsource" label="已安排委外"><output :aria-label="part.name + '已安排委外'">{{ format(part.committedQuantity) }} {{ part.unit }}</output></FormField>
      <FormField :label="outsource ? '本次加工数量' : '建议生产数量'"><output class="pm-production-suggestion" :aria-label="part.name + (outsource ? '本次加工数量' : '建议生产数量')">{{ format(processingQuantity) }} {{ part.unit }}</output></FormField>
      <FormField :label="outsource ? '加工完成数量' : '已经完成数'"><output :aria-label="part.name + '完成数量'">{{ format(execution?.completedQuantity) }} {{ part.unit }}</output></FormField>
      <FormField label="剩余数量"><output :aria-label="part.name + '剩余数量'">{{ format(productionRemaining(part, execution)) }} {{ part.unit }}</output></FormField>
    </div>
    <div v-if="outsource" class="pm-production-commercial">
      <FormField v-if="part.allowedPurchaserUserIds?.length" label="采购负责人" required><ProcurementDisabledHint :disabled="locked || Boolean(part.prePurchase)" reason="已登记负责人仅可在单据制作移交余额。"><PlatformSearchSelect v-model="part.purchaserUserId" :options="ui.people.filter(person=>part.allowedPurchaserUserIds.includes(person.value))" :disabled="locked || Boolean(part.prePurchase)" :clearable="false" :aria-label="part.name+'采购负责人'" /></ProcurementDisabledHint></FormField>
      <FormField label="需求日期" :required="needsContract && part.selected && !locked"><ProcurementDisabledHint :disabled="locked" :reason="reason"><input v-validation-field="{ key: ['parts',ui.draft.parts.indexOf(part),'requiredDate'].join('.'), value: part.requiredDate, identity: part }" v-model="part.requiredDate" :aria-label="part.name + '需求日期'" type="date" :required="needsContract && part.selected && !locked" :readonly="locked" :tabindex="locked ? -1 : undefined" /></ProcurementDisabledHint></FormField>
    </div>
    <div class="pm-production-process-records">
      <strong>完成过程数据记录</strong><span v-if="!records.length" class="pm-muted">暂无完成过程记录。</span>
      <ol v-else><li v-for="record in records" :key="record.id"><span>{{ date(record.date) }} · {{ record.workshopName }} {{ record.operationName }} · {{ format(record.quantity) }} {{ part.unit }}<template v-if="record.workerName"> · {{ record.workerName }}</template><template v-if="record.cycle"> · 第 {{ record.cycle }} 轮</template></span><p v-if="record.note">{{ record.note }}</p></li></ol>
    </div>
  </article>
</template>
