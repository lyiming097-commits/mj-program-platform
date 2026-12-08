<script setup>
import { Handshake, Settings2, X } from '@lucide/vue';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import FormField from '../procurement/FormField.vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
defineProps({
  settlementOpen:Boolean, agreementOpen:Boolean, suspended:Boolean, busy:Boolean, canWrite:Boolean,
  supplier:Object, settlementForm:Object, agreementForm:Object, editing:Object,
  settlementValidation:Object, agreementValidation:Object, settlementErrors:Object, agreementErrors:Object,
  sources:Array, paymentTerms:Array, paymentMethods:Array, error:String, disabledReason:String,
});
const emit=defineEmits(['close-settlement','close-agreement','save-settlement','save-agreement']);
</script>
<template>
  <PlatformDetailDrawer :open="settlementOpen" :suspended="suspended" labelled-by="pm-settlement-default-title" @close="!busy && emit('close-settlement')">
    <template v-if="settlementOpen">
      <ProcurementDisabledHint as="header" region :disabled="busy" reason="正在保存，请稍候再关闭。" class="pm-drawer-header"><span class="pm-drawer-icon"><Settings2 :size="21"/></span><div><h2 id="pm-settlement-default-title">结算规则</h2><p>{{supplier?.name}} · 后续单据默认值</p></div><button class="pm-icon-button" type="button" aria-label="关闭结算规则" :disabled="busy" @click="emit('close-settlement')"><X :size="18"/></button></ProcurementDisabledHint>
      <form data-supplier-drawer="settlement" class="pm-supplier-edit-form" v-form-validation="{gate:settlementValidation,errors:settlementErrors}" @submit.prevent="emit('save-settlement')">
        <div class="pm-drawer-body"><ProcurementDisabledHint as="div" region :disabled="busy || !canWrite" :reason="busy?'正在保存，请稍候再编辑。':disabledReason"><fieldset class="pm-supplier-edit-fieldset" :disabled="busy || !canWrite">
          <section class="pm-info-section"><h3>结算与付款</h3><div class="pm-form-grid">
            <FormField label="结算方式" :error="settlementErrors.settlementMethod"><input v-validation-field="{key:'settlementMethod',value:settlementForm.settlementMethod}" v-model="settlementForm.settlementMethod" placeholder="如：月结"/></FormField>
            <FormField label="账期/结算节点" :error="settlementErrors.settlementTerms"><input v-validation-field="{key:'settlementTerms',value:settlementForm.settlementTerms}" v-model="settlementForm.settlementTerms" list="pm-desktop-payment-term-templates" placeholder="选择付款条款模板或输入约定"/><datalist id="pm-desktop-payment-term-templates"><option v-for="value in paymentTerms" :key="value" :value="value"/></datalist></FormField>
            <FormField label="支付方式" :error="settlementErrors.paymentMethod"><select v-validation-field="{key:'paymentMethod',value:settlementForm.paymentMethod}" v-model="settlementForm.paymentMethod"><option value="">未设置</option><option v-for="value in [...new Set([...paymentMethods,...(settlementForm.paymentMethod?[settlementForm.paymentMethod]:[])])]" :key="value" :value="value">{{value}}</option></select></FormField>
            <FormField label="补充条款" wide :error="settlementErrors.note"><textarea v-validation-field="{key:'note',value:settlementForm.note}" v-model="settlementForm.note" rows="4"/></FormField>
          </div></section>
          <p class="pm-inline-info">来源：{{sources.map(row=>row.sourceLabel).join('、') || '暂无来源'}}。人工默认值不覆盖既有合同、付款申请或目录快照。</p>
        </fieldset></ProcurementDisabledHint></div>
        <p v-if="error" class="pm-error" role="alert">{{error}}</p>
        <footer class="pm-drawer-actions"><ProcurementDisabledHint :disabled="busy" reason="正在保存，请稍候再取消。"><button class="pm-button pm-button-secondary" type="button" :disabled="busy" @click="emit('close-settlement')">取消</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="!canWrite || busy" :reason="busy?'正在保存，请稍候。':disabledReason"><button class="pm-button pm-primary" type="submit" :disabled="!canWrite || busy">保存结算规则</button></ProcurementDisabledHint></footer>
      </form>
    </template>
  </PlatformDetailDrawer>
  <PlatformDetailDrawer :open="agreementOpen" :suspended="suspended" labelled-by="pm-agreement-title" @close="!busy && emit('close-agreement')">
    <template v-if="agreementOpen">
      <ProcurementDisabledHint as="header" region :disabled="busy" reason="正在保存，请稍候再关闭。" class="pm-drawer-header"><span class="pm-drawer-icon"><Handshake :size="21"/></span><div><h2 id="pm-agreement-title">{{editing?'编辑商务约定':'新建商务约定'}}</h2><p>{{supplier?.name}} · 服务端计算累计进度</p></div><button class="pm-icon-button" type="button" aria-label="关闭商务约定" :disabled="busy" @click="emit('close-agreement')"><X :size="18"/></button></ProcurementDisabledHint>
      <form data-supplier-drawer="agreement" class="pm-supplier-edit-form" v-form-validation="{gate:agreementValidation,errors:agreementErrors}" @submit.prevent="emit('save-agreement')">
        <div class="pm-drawer-body"><ProcurementDisabledHint as="div" region :disabled="busy || !canWrite" :reason="busy?'正在保存，请稍候再编辑。':disabledReason"><fieldset class="pm-supplier-edit-fieldset" :disabled="busy || !canWrite">
          <section class="pm-info-section"><h3>约定内容</h3><div class="pm-form-grid">
            <FormField label="约定类型" :error="agreementErrors.agreementType"><select v-validation-field="{key:'agreementType',value:agreementForm.agreementType}" v-model="agreementForm.agreementType"><option value="rebate">返利</option><option value="discount">折扣</option><option value="gift">赠品</option><option value="other">其他</option></select></FormField>
            <FormField label="累计指标" :error="agreementErrors.metric"><select v-validation-field="{key:'metric',value:agreementForm.metric}" v-model="agreementForm.metric"><option value="amount">金额</option><option value="quantity">数量</option></select></FormField>
            <FormField v-if="agreementForm.metric==='amount'" label="金额门槛" required :error="agreementErrors.thresholdAmount"><input data-money="true" v-validation-field="{key:'thresholdAmount',value:agreementForm.thresholdAmount}" v-model="agreementForm.thresholdAmount" inputmode="decimal" required/></FormField>
            <FormField v-else label="数量门槛" required :error="agreementErrors.thresholdQuantity"><input v-validation-field="{key:'thresholdQuantity',value:agreementForm.thresholdQuantity}" v-model="agreementForm.thresholdQuantity" inputmode="decimal" required/></FormField>
            <FormField v-if="agreementForm.metric==='quantity'" label="单位" required :error="agreementErrors.unit"><input v-validation-field="{key:'unit',value:agreementForm.unit}" v-model="agreementForm.unit" required/></FormField>
            <FormField label="返还金额" :error="agreementErrors.returnAmount"><input data-money="true" v-validation-field="{key:'returnAmount',value:agreementForm.returnAmount}" v-model="agreementForm.returnAmount" inputmode="decimal"/></FormField>
            <FormField label="兑现方式" :error="agreementErrors.fulfillmentMethod"><input v-validation-field="{key:'fulfillmentMethod',value:agreementForm.fulfillmentMethod}" v-model="agreementForm.fulfillmentMethod"/></FormField>
          </div></section>
          <section class="pm-info-section"><h3>适用物料</h3><div class="pm-form-grid">
            <FormField label="物料名称" :error="agreementErrors.itemName"><input v-validation-field="{key:'itemName',value:agreementForm.itemName}" v-model="agreementForm.itemName"/></FormField>
            <FormField label="物料编码" :error="agreementErrors.itemCode"><input v-validation-field="{key:'itemCode',value:agreementForm.itemCode}" v-model="agreementForm.itemCode"/></FormField>
            <FormField label="规格型号" :error="agreementErrors.model"><input v-validation-field="{key:'model',value:agreementForm.model}" v-model="agreementForm.model"/></FormField>
          </div></section>
          <section class="pm-info-section"><h3>有效期与负责人</h3><div class="pm-form-grid">
            <FormField label="有效期开始" required :error="agreementErrors.effectiveFrom"><input v-validation-field="{key:'effectiveFrom',value:agreementForm.effectiveFrom}" v-model="agreementForm.effectiveFrom" type="date" required/></FormField>
            <FormField label="有效期结束" required :error="agreementErrors.effectiveTo"><input v-validation-field="{key:'effectiveTo',value:agreementForm.effectiveTo}" v-model="agreementForm.effectiveTo" type="date" required/></FormField>
            <FormField label="负责人ID" :error="agreementErrors.ownerUserId"><input v-validation-field="{key:'ownerUserId',value:agreementForm.ownerUserId}" v-model="agreementForm.ownerUserId"/></FormField>
            <FormField label="约定依据" wide :error="agreementErrors.basis"><textarea v-validation-field="{key:'basis',value:agreementForm.basis}" v-model="agreementForm.basis" rows="4"/></FormField>
          </div></section>
        </fieldset></ProcurementDisabledHint></div>
        <p v-if="error" class="pm-error" role="alert">{{error}}</p>
        <footer class="pm-drawer-actions"><ProcurementDisabledHint :disabled="busy" reason="正在保存，请稍候再取消。"><button class="pm-button pm-button-secondary" type="button" :disabled="busy" @click="emit('close-agreement')">取消</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="!canWrite || busy" :reason="busy?'正在保存，请稍候。':disabledReason"><button class="pm-button pm-primary" type="submit" :disabled="!canWrite || busy">保存商务约定</button></ProcurementDisabledHint></footer>
      </form>
    </template>
  </PlatformDetailDrawer>
</template>
