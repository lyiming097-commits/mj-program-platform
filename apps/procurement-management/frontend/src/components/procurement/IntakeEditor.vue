<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { computed } from 'vue';
import CommerceReturnIssues from './CommerceReturnIssues.vue';
import FormField from './FormField.vue';
import IntakeAssignments from './IntakeAssignments.vue';
import IntakeHistory from './IntakeHistory.vue';
import TaskReceiptProducts from './TaskReceiptProducts.vue';
import { intakeStatusLabel } from '../../domain/intake.js';
const props = defineProps({ state: Object, form: Object, task: Object, draft: Object, errors: Object, readonly: Boolean, compactLayout: Boolean });
defineEmits(['source']);
const reviewing = computed(() => props.form.kind === 'review');
const summary = computed(() => reviewing.value ? [['任务来源', props.task.sourceType], ['项目', props.task.source?.project || props.task.name], ['要求交期', props.task.due], ['制单人', props.task.source?.maker || props.task.requester]] : [['客户', props.task.customer], ['业务员 / 需求人', props.task.source?.sales || props.task.requester], ['产品项数', `${props.task.products.length} 项`], ['要求交期', props.task.due]]);
</script>
<template>
  <template v-if="form.kind === 'requestSourceChange'"><p>退回后暂停接收；来源单修改后需重新提交接单审批。</p><FormField label="问题说明 / 修改要求" :error="errors.note" required v-slot="a"><textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="5" :aria-invalid="a.invalid" :aria-describedby="a.describedby" /></FormField><CommerceReturnIssues v-if="form.kind!=='receive'" :task="task" :draft="draft" :disabled="readonly" />
</template>
  <template v-else>
    <div v-if="!compactLayout" class="pm-intake-status"><strong>{{ intakeStatusLabel(task) }}</strong><span>{{ reviewing ? '核对订单信息、交期并确认产品采购分工' : '确认待办理的产品与交期，分别接收任务' }}</span></div>
    <section class="pm-intake-card pm-intake-overview-card" aria-labelledby="pm-intake-overview-title">
      <div v-if="compactLayout" class="pm-intake-card-heading"><h3 id="pm-intake-overview-title">订单信息</h3><span>{{ reviewing ? '来源任务单基础信息' : '沿用已审批来源，按产品确认采购分工' }}</span></div>
      <div class="pm-intake-overview">
        <dl class="pm-intake-meta"><div v-for="[label, value] in summary" :key="label"><dt>{{ label }}</dt><dd>{{ value || '未注明' }}</dd></div></dl>
        <button type="button" class="pm-button pm-intake-source" @click="$emit('source')">查看{{ task.sourceType || '来源单' }}</button>
      </div>
    </section>
    <TaskReceiptProducts v-if="!reviewing" :task="task" :state="state" :draft="draft" :editable="!readonly" only-pending :compact="compactLayout" />
    <section v-else class="pm-intake-card pm-intake-products-card" aria-labelledby="pm-intake-products-title">
      <div v-if="compactLayout" class="pm-intake-card-heading"><h3 id="pm-intake-products-title">产品明细</h3><span>{{ task.products.length }} 项产品</span></div>
      <div class="pm-intake-table-scroll" tabindex="0" role="region" aria-label="审批产品明细">
        <table><thead><tr><th>产品 / 编码</th><th>规格型号</th><th>数量</th><th>交期</th><th>产品要求</th></tr></thead><tbody><tr v-for="product in task.products" :key="product.id"><td><strong>{{ product.name }}</strong><small>{{ product.code || '未注明' }}</small></td><td>{{ product.model || '未注明' }}</td><td>{{ formatDecimal(product.quantity) }} {{ product.unit }}</td><td>{{ product.due || task.due || '未注明' }}</td><td>{{ product.requirement || '标准要求' }}</td></tr><tr v-if="!task.products.length"><td colspan="5">暂无结构化产品明细</td></tr></tbody></table>
      </div>
    </section>
    <IntakeAssignments v-if="reviewing" :state="state" :task="task" :draft="draft" :errors="errors" :readonly="readonly" :compact-review="compactLayout" />
    <section v-if="!readonly" class="pm-intake-card pm-intake-note-card" aria-labelledby="pm-intake-note-title">
      <div v-if="compactLayout" class="pm-intake-card-heading"><h3 id="pm-intake-note-title">{{ reviewing ? '审批意见' : '办理说明' }}</h3><span>{{ reviewing ? '审批通过可选填，退回时请填写原因' : '选填，仅用于本次勾选产品' }}</span></div>
      <FormField :label="reviewing ? '审批备注 / 退回原因' : '办理备注'" :error="errors.note" :required="draft.decision === 'return'" v-slot="a"><textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="3" :placeholder="reviewing ? '审批通过可选填；退回时请填写具体原因' : '填写接收或改派说明（可选）'" :aria-invalid="a.invalid" :aria-describedby="a.describedby" /></FormField>
    </section>
    <section v-else class="pm-intake-card pm-intake-summary" aria-labelledby="pm-intake-note-title"><div v-if="compactLayout" class="pm-intake-card-heading"><h3 id="pm-intake-note-title">{{ task.server.status === 'returned' ? '退回原因' : '审批意见' }}</h3><span>只读审批记录</span></div><strong v-else>{{ task.server.status === 'returned' ? '退回原因' : '审批备注' }}</strong><p>{{ task.review?.note || '暂无备注' }}</p></section>
    <IntakeHistory :history="task.reviewHistory" />
  <CommerceReturnIssues v-if="form.kind!=='receive'" :task="task" :draft="draft" :disabled="readonly" />
</template>
<CommerceReturnIssues v-if="form.kind!=='receive'" :task="task" :draft="draft" :disabled="readonly" />
</template>
