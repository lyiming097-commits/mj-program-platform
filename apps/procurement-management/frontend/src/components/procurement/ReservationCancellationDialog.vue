<script setup>
import BusinessDialog from './BusinessDialog.vue';
import FormField from './FormField.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
defineProps({ui:Object,suspended:Boolean});
</script>
<template>
  <BusinessDialog v-if="ui.target" open title="取消剩余备料需求" :subtitle="ui.target.taskNumber" :busy="ui.busy||ui.uncertain" :suspended="suspended" @close="ui.close">
    <form v-form-validation="{ gate: ui.validation, errors: ui.fieldErrors }" class="pm-dialog-form" @submit.prevent="ui.submit">
      <div class="pm-dialog-body">
        <p>只释放尚未领用的占用，不改写已出库数量。已发出的调拨仍须正常接收，接收后不再续建该需求的预留或领用单。</p>
        <FormField label="取消原因" required><ProcurementDisabledHint  :disabled="ui.busy||ui.uncertain" reason="正在办理或读取数据，请稍候再操作。"><textarea v-validation-field="{ key: ['ui','reason'].join('.'), value: ui.reason }" v-model="ui.reason" aria-label="取消原因" :disabled="ui.busy||ui.uncertain" rows="3" maxlength="2000" required/></ProcurementDisabledHint></FormField>
        <p v-if="ui.error" class="pm-inline-warning" role="alert">{{ui.error}}</p>
        <p v-if="ui.uncertain" class="pm-muted" role="status">结果未知期间不能修改或放弃，请核对原取消请求。</p>
      </div>
      <footer class="pm-dialog-footer">
        <ProcurementDisabledHint :disabled="ui.busy||ui.uncertain" reason="取消正在处理或结果尚未确认，请先核对原请求。"><button type="button" class="pm-button" :disabled="ui.busy||ui.uncertain" @click="ui.close">返回</button></ProcurementDisabledHint>
        <ProcurementDisabledHint :disabled="ui.busy" reason="请填写取消原因，并等待当前操作完成。"><button type="submit" class="pm-button pm-primary" :disabled="ui.busy">{{ui.busy?'正在处理…':ui.uncertain?'核对原取消请求':'确认取消并释放'}}</button></ProcurementDisabledHint>
      </footer>
    </form>
  </BusinessDialog>
</template>
