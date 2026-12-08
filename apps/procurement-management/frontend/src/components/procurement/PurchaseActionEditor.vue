<script setup>
import { returnAvailable } from "../../domain/contracts.js";
import FormField from "./FormField.vue";
import ReturnLogisticsEditor from "./ReturnLogisticsEditor.vue";
import { RETURN_METHODS } from "../../domain/return-logistics.js";
import { canApprove } from '../../domain/access.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
defineProps({
  form: Object, task: Object, purchase: Object, state: Object, draft: Object, errors: Object,
});
</script>
<template>
  <template v-if="form.kind === 'purchaseReview'"
    ><FormField label="审批备注 / 退回原因" :error="errors.note" :required="(draft.decision === 'return')" v-slot="a">
      <ProcurementDisabledHint :disabled="!canApprove(state)" reason="当前账号没有审批权限，请由应用管理员或采购主管处理。" label="审批备注 / 退回原因"><textarea v-validation-field="{ key: 'note', value: draft.note }"
        v-model="draft.note"
        :readonly="!canApprove(state)"
        aria-label="审批备注 / 退回原因"
        rows="3"
        :aria-invalid="a.invalid"
        :aria-describedby="a.describedby"
      ></textarea></ProcurementDisabledHint></FormField
  ></template>
  <template v-else-if="form.kind === 'follow'"
    ><FormField
      label="预计到货日期"
      :error="errors.expectedDate"
      v-slot="a"
      ><input v-validation-field="{ key: 'expectedDate', value: draft.expectedDate }"
        v-model="draft.expectedDate"
        type="date"
        :aria-invalid="a.invalid"
        :aria-describedby="a.describedby" /></FormField
    ><FormField label="下次跟进日期" :error="errors.nextFollowDate" v-slot="a"><input v-validation-field="{ key: 'nextFollowDate', value: draft.nextFollowDate }" v-model="draft.nextFollowDate" type="date" :aria-invalid="a.invalid" :aria-describedby="a.describedby"/></FormField
    ><FormField label="延期原因" :error="errors.delayReason" v-slot="a"><textarea v-validation-field="{ key: 'delayReason', value: draft.delayReason }" v-model="draft.delayReason" rows="2" maxlength="1000" :aria-invalid="a.invalid" :aria-describedby="a.describedby"/></FormField
    ><FormField label="跟进备注">
      <textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="4"></textarea>
    </FormField>
    <FormField label="下一步行动"><textarea v-validation-field="{ key: 'nextAction', value: draft.nextAction }" v-model="draft.nextAction" rows="2" maxlength="1000"/></FormField>
    <p class="pm-muted">到货数量与仓库验货结果由仓库回执提供。</p></template
  >
  <template v-else-if="form.kind === 'return'"
    ><p>
      可申请退货 {{ purchase ? returnAvailable(purchase) : 0 }}
      {{ purchase?.unit }}；退货后继续在采购计划中跟进。
    </p>
    <FormField label="退货数量" :error="errors.quantity" required v-slot="a"
      ><input v-validation-field="{ key: 'quantity', value: draft.quantity }"
        v-model="draft.quantity"
        type="number"
        min="0.0001"
        step="0.0001"
        :aria-invalid="a.invalid"
        :aria-describedby="a.describedby" /></FormField
    ><FormField label="退货原因" :error="errors.note" required v-slot="a">
      <textarea v-validation-field="{ key: 'note', value: draft.note }"
        v-model="draft.note"
        rows="4"
        :aria-invalid="a.invalid"
        :aria-describedby="a.describedby"
      ></textarea></FormField
  ></template>
  <template v-else-if="form.kind === 'returnUpdate'"
    ><p>
      {{
        draft.action === "cancel"
          ? "货物未寄出时可撤销申请；仓库验货结果保留。"
          : draft.action === "ship"
            ? "登记退回供应商的物流或交接凭证。"
            : "确认供应商已处理该退货，记录处理结果。"
      }}
    </p>
    <ReturnLogisticsEditor v-if="draft.action==='ship'" :draft="draft" :errors="errors"/>
    <template v-else>
      <FormField v-if="draft.action==='complete'" label="处理方式" :error="errors.method" required v-slot="a"><select v-validation-field="{ key: 'method', value: draft.method }" v-model="draft.method" :aria-invalid="a.invalid" :aria-describedby="a.describedby"><option v-for="method in RETURN_METHODS" :key="method">{{method}}</option></select></FormField>
      <FormField :label="draft.action==='cancel'?'撤销原因':'处理说明'" :error="errors.note" required v-slot="a"><textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="4" :maxlength="draft.action==='cancel'?1000:2000" :aria-invalid="a.invalid" :aria-describedby="a.describedby"/></FormField>
      <label v-if="draft.action==='complete'" class="pm-checkbox-label"><input v-validation-field="{ key: 'close', value: draft.close }" v-model="draft.close" type="checkbox"/>已核实处理完成，关闭本次退货跟进</label>
    </template>
  </template>
  <template v-else-if="form.kind==='linkPurchase'">
    <FormField label="采购用途"><select v-validation-field="{ key: 'purpose', value: draft.purpose }" v-model="draft.purpose"><option>任务采购</option><option>滚动备库</option><option>独立采购</option></select></FormField>
    <p v-if="errors.allocations" role="alert">{{errors.allocations}}</p>
    <div v-for="(allocation,index) in draft.allocations" :key="index" class="pm-toolbar"><label>关联任务<select v-validation-field="{ key: ['allocations',index,'taskId'].join('.'), value: allocation.taskId, identity: allocation }" v-model="allocation.taskId"><option value="">请选择</option><option v-for="t in state.tasks.filter(t=>!t.cancelled&&t.accountId===state.context.account)" :key="t.id" :value="t.id">{{t.id}} · {{t.name}}</option></select></label><label>分配数量<input v-validation-field="{ key: ['allocations',index,'quantity'].join('.'), value: allocation.quantity, identity: allocation }" v-model="allocation.quantity" type="number" min="0.0001" step="0.0001"/></label><button type="button" class="pm-button" @click="draft.allocations.splice(index,1)">移除</button></div>
    <button type="button" class="pm-button" @click="draft.allocations.push({taskId:'',quantity:1})">增加关联任务</button>
  </template>
</template>
