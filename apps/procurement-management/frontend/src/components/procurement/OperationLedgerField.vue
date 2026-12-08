<script setup>
import { computed, ref } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import BusinessDialog from './BusinessDialog.vue';
const props=defineProps({modelValue:String,state:Object,readonly:Boolean,readonlyText:Boolean,disabled:Boolean,linked:Boolean});
const emit=defineEmits(['update:modelValue','clear-links']);
const pending=ref(null);
const options=computed(()=>(props.state?.server?.ledgers||[]).filter(row=>row.enabled!==false).map(row=>({value:row.id,label:row.name})));
const name=computed(()=>(props.state?.server?.ledgers||[]).find(row=>row.id===props.modelValue)?.name||props.modelValue||'归属未确认');
function change(value){if(props.readonly||props.disabled||value===props.modelValue)return;if(props.linked){pending.value=value;return;}emit('update:modelValue',value);}
function confirm(){emit('clear-links');emit('update:modelValue',pending.value);pending.value=null;}
</script>
<template>
 <dl v-if="readonly && readonlyText" class="pm-field-wide pm-operation-ledger-summary">
  <dt>公司账套</dt><dd :title="name">{{ name }}</dd>
 </dl>
 <label v-else class="pm-field pm-field-wide pm-operation-ledger"><span>公司账套</span>
  <input v-if="readonly" :value="name" readonly aria-label="公司账套" :title="name"/>
  <ProcurementDisabledHint v-else :disabled="disabled" reason="正在办理或读取公司账套，请稍候。" region><PlatformSearchSelect v-validation-field="{key:'ledgerId',value:modelValue,required:true,label:'公司账套'}" :model-value="modelValue" :options="options" :disabled="disabled" label="公司账套" aria-label="公司账套" placeholder="请选择公司账套" @update:model-value="change"/></ProcurementDisabledHint>
  <small v-if="!options.length" role="status">尚无启用的公司账套，请先维护账套。</small>
 </label>
 <BusinessDialog :open="pending!==null" title="更换公司账套" @close="pending=null"><div class="pm-dialog-body">更换账套将清空已关联的明细，并重新读取该账套的候选。是否继续？</div><footer class="pm-dialog-footer"><button type="button" class="pm-button" @click="pending=null">取消</button><button type="button" class="pm-button pm-primary" @click="confirm">清空并更换</button></footer></BusinessDialog>
</template>
<style scoped>
.pm-operation-ledger-summary { display: flex; align-items: baseline; flex-wrap: wrap; flex-shrink: 0; gap: 4px 12px; min-width: 0; margin: 0; padding: 8px 14px; font-size: 12px; line-height: 1.5; }
.pm-operation-ledger-summary dt { flex-shrink: 0; color: var(--mj-muted); }
.pm-operation-ledger-summary dd { min-width: 0; margin: 0; color: var(--mj-body); overflow-wrap: anywhere; }
</style>
