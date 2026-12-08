<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue';
import { Box, Hash, X, Pencil, Save, FileCheck2, Clock3, Type, Ruler, Layers3, Factory, Wrench, Weight, Coins, Tag } from '@lucide/vue';
import { PlatformDetailDrawer, PlatformDetailEditPicker } from '@platform-ui';
import { apiGet, apiPost, apiPatch, apiDelete } from '@/api';
import { blankMaterial, confirmation, dateText, display, fieldGroups } from '@/materials';
import ActionConfirmDialog from './ActionConfirmDialog.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';

const props = defineProps({ open: Boolean, record: { type: Object, default: null }, canMaintain: Boolean, suspended: Boolean });
const emit = defineEmits(['close', 'dirty-change', 'busy-change', 'saved']);
const detail = ref(null), loading = ref(false), error = ref(''), editing = ref(false), confirmOpen = ref(false);
const draft = reactive(blankMaterial());
const saving=ref(false), saveError=ref(''), pending=ref(null), historyRows=ref([]), historyOpen=ref(false), historyLoading=ref(false), historyError=ref('');
watch(saving,value=>emit('busy-change',value),{flush:'sync'});
const errors = ref({}), initial = ref(''), form = ref(null);
let sequence = 0;
const dirty = computed(() => props.open && editing.value && JSON.stringify(draft) !== initial.value);
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
watch(() => [props.open, props.record], async () => {
  const ticket = ++sequence;
  error.value = ''; saveError.value=''; pending.value=null; historyOpen.value=false; historyRows.value=[]; errors.value = {}; confirmOpen.value = false; loading.value = false;
  if (!props.open) { editing.value = false; return; }
  detail.value = props.record;
  editing.value = !props.record;
  Object.assign(draft, blankMaterial(props.record || {})); initial.value = JSON.stringify(draft);
  if (!props.record) return;
  loading.value = true;
  try {
    const data = await apiGet(`/api/material-management/materials/${props.record.id}/`);
    if (ticket === sequence) detail.value = data.item;
  } catch (reason) { if (ticket === sequence) error.value = reason.message || '物料详情读取失败'; }
  finally { if (ticket === sequence) loading.value = false; }
}, { immediate: true });
function fieldIcon(field) {
  if (field.key.includes('Weight')) return Weight;
  if (field.key.includes('Price')) return Coins;
  if (field.number) return Clock3;
  if (field.key.includes('Name')) return Type;
  if (field.key.startsWith('subject')) return Layers3;
  return ({ materialSpec: Ruler, unit: Ruler, materialCategory: Layers3, supplyType: Factory, workshopProcess: Wrench, materialMaterial: Tag })[field.key] || Hash;
}
function edit() {
  Object.assign(draft, blankMaterial(detail.value || {}));
  initial.value = JSON.stringify(draft); errors.value = {}; editing.value = true;
  nextTick(() => form.value?.querySelector('input')?.focus());
}
function requestClose() { if(saving.value || pending.value) return; if (dirty.value) confirmOpen.value = true; else emit('close'); }
function discard() { if(saving.value)return; confirmOpen.value = false; editing.value = false; emit('close'); }
async function save() {
  if(saving.value || !props.canMaintain)return; saveError.value="";
  const nextErrors = {};
  for (const field of fieldGroups.flatMap(group => group.fields)) {
    const value = draft[field.key];
    if (field.required && !String(value).trim()) nextErrors[field.key] = `请填写${field.label}`;
    if (field.number && value !== '' && (!/^\d+(\.\d{1,6})?$/.test(value) || !Number.isFinite(Number(value)))) nextErrors[field.key] = '请输入非负数字，最多 6 位小数';
  }
  errors.value = nextErrors;
  if (Object.keys(nextErrors).length) { nextTick(() => form.value?.querySelector('[aria-invalid="true"]')?.focus()); return; }
  saving.value=true;
  try {
    const payload={...draft,workshopProcess:[...draft.workshopProcess]};
    const data=detail.value?.id ? await apiPatch(`/api/material-management/materials/${detail.value.id}/`,{...payload,revision:detail.value.revision}) : await apiPost('/api/material-management/materials/',payload);
    detail.value=data.item;Object.assign(draft,blankMaterial(data.item));initial.value=JSON.stringify(draft);editing.value=false;historyOpen.value=false;
    emit('saved',data.item);
  } catch(reason) { saveError.value=reason.message || '保存失败，当前修改已保留'; errors.value=reason.data?.fields || {}; }
  finally {saving.value=false;}
}
function ask(action){saveError.value='';pending.value=action;}
async function confirmAction(){
  if(saving.value || !pending.value)return; saving.value=true;saveError.value='';
  try {
    const action=pending.value;const url=`/api/material-management/materials/${detail.value.id}/`;const payload={revision:detail.value.revision};let data;
    if(action==='delete') data=await apiDelete(url,{body:payload});
    else if(action==='restore') data=await apiPost(url+'restore/',payload);
    else data=await apiPost(url+'confirmation/',{...payload,kind:action,confirmed:!detail.value[action+'Confirmed']});
    detail.value=data.item;pending.value=null;historyOpen.value=false;emit('saved',data.item);
  }catch(reason){saveError.value=reason.message || '操作失败';}finally{saving.value=false;}
}
async function showHistory(){
  historyOpen.value=!historyOpen.value;if(!historyOpen.value)return;historyLoading.value=true;historyError.value='';
  try{const data=await apiGet(`/api/material-management/history/material/${detail.value.id}/`,{pageSize:100});historyRows.value=data.items;}
  catch(reason){historyError.value=reason.message;}finally{historyLoading.value=false;}

}
defineExpose({ discard });
</script>

<template>
  <PlatformDetailDrawer :open="open" labelled-by="material-detail-title" :suspended="suspended || confirmOpen || !!pending" @close="requestClose">
    <header class="mm-drawer-header">
      <span class="mm-business-icon"><Box :size="21" /></span>
      <div class="mm-grow"><h2 id="material-detail-title">{{ detail?.materialName || (!record ? '新增物料' : '物料详情') }}</h2>
        <p>{{ detail?.materialCode || '填写物料基础资料' }} <span v-if="detail?.deleted" class="mm-tag">回收站</span></p>
      </div>
      <button type="button" class="mm-icon-button" aria-label="关闭物料详情" @click="requestClose"><X :size="20" /></button>
    </header>
    <div class="mm-drawer-body">
      <div v-if="loading" class="mm-state" role="status">正在读取物料详情…</div>
      <div v-else-if="error" class="mm-state mm-error" role="alert">{{ error }}<button class="mm-button" @click="emit('close')">返回列表重试</button></div>
      <form v-else ref="form" id="material-form" novalidate @submit.prevent="save" :inert="saving || undefined">
        <section v-for="group in fieldGroups" :key="group.title" class="mm-detail-section">
          <h3>{{ group.title }}</h3>
          <div class="mm-field-grid">
            <div v-for="field in group.fields" :key="field.key" class="mm-field" :class="{ 'mm-field-wide': field.multiple }">
              <label :for="`material-${field.key}`"><component :is="fieldIcon(field)" :size="13" aria-hidden="true" />{{ field.label }}<span v-if="editing && field.required" class="mm-required">*</span></label>
              <PlatformDetailEditPicker v-if="editing && field.options" v-model="draft[field.key]" :options="field.options" :multiple="field.multiple" :aria-label="field.label" :required="field.required" :invalid="!!errors[field.key]" :described-by="errors[field.key] ? `error-${field.key}` : ''" />
              <input v-else-if="editing" :id="`material-${field.key}`" v-model="draft[field.key]" :inputmode="field.number ? 'decimal' : 'text'" :required="field.required" :maxlength="field.max || 30" :aria-invalid="!!errors[field.key]" :aria-describedby="errors[field.key] ? `error-${field.key}` : undefined" autocomplete="off" />
              <div v-else class="mm-field-value">{{ display(detail?.[field.key]) }}</div>
              <span v-if="errors[field.key]" :id="`error-${field.key}`" class="mm-field-error">{{ errors[field.key] }}</span>
            </div>
          </div>
        </section>
        <section v-if="detail && !editing" class="mm-detail-section">
          <h3>生产确认</h3>
          <div class="mm-field-grid"><div v-for="entry in [{key:'drawing', label:'图纸确认'}, {key:'workshopSample', label:'车间打样确认'}]" :key="entry.key" class="mm-field">
            <label><FileCheck2 :size="13" />{{ entry.label }}</label><div><span class="mm-tag" :class="confirmation(detail, entry.key) === '已确认' ? 'is-success' : 'is-warning'">{{ confirmation(detail, entry.key) }}</span></div>
            <span class="mm-caption">{{ display(detail[`${entry.key}ConfirmedByName`] || detail[`${entry.key}ConfirmedBy`]) }} · {{ dateText(detail[`${entry.key}ConfirmedAt`]) }}</span>
            <button v-if="canMaintain && !detail.deleted" type="button" class="mm-text-button" :disabled="saving" @click="ask(entry.key)">{{ detail[entry.key+'Confirmed'] ? '撤销确认' : '确认' }}{{entry.label.replace('确认','')}}</button>
          </div></div>
        </section>
        <section class="mm-detail-section"><h3>备注</h3><label class="sr-only" for="material-remark">备注</label>
          <textarea v-if="editing" id="material-remark" v-model="draft.remark" rows="3" maxlength="5000" placeholder="填写物料说明或生产注意事项" />
          <p v-else class="mm-remark">{{ display(detail?.remark) }}</p>
        </section>
        <p v-if="detail?.updatedAt" class="mm-caption mm-inline"><Clock3 :size="13" />最近更新：{{ dateText(detail.updatedAt) }}</p>
        <section v-if="detail?.id && !editing" class="mm-detail-section"><button type="button" class="mm-text-button" @click="showHistory">{{historyOpen?'收起操作记录':'查看操作记录'}}</button><div v-if="historyOpen"><p v-if="historyLoading" role="status">正在读取操作记录…</p><p v-if="historyError" class="mm-error" role="alert">{{historyError}}</p><p v-if="!historyLoading && !historyRows.length" class="mm-help">暂无操作记录</p><article v-for="item in historyRows" :key="item.id" class="mm-history-row"><strong>{{item.action}}</strong><span>{{item.actor}} · {{dateText(item.createdAt)}}</span><details><summary>变更明细</summary><table class="mm-table"><tbody><tr v-for="field in fieldGroups.flatMap(g=>g.fields).filter(f=>JSON.stringify(item.before?.[f.key])!==JSON.stringify(item.after?.[f.key]))" :key="field.key"><th>{{field.label}}</th><td>{{display(item.before?.[field.key])}}</td><td>{{display(item.after?.[field.key])}}</td></tr></tbody></table></details></article></div></section>
      </form>
    </div>
    <p v-if="saveError && !pending" class="mm-save-error" role="alert">{{saveError}}</p>
    <footer class="mm-drawer-footer">
      <template v-if="editing"><button class="mm-button" type="button" :disabled="saving" @click="requestClose">取消</button><button class="mm-button is-primary" type="submit" form="material-form" :disabled="saving"><Save :size="16" />{{saving?'保存中…':'保存'}}</button></template>
      <template v-else><button class="mm-button" :disabled="saving" @click="requestClose">关闭</button><button v-if="canMaintain && detail?.id" class="mm-button is-danger" :disabled="saving || loading" @click="ask(detail.deleted?'restore':'delete')">{{detail.deleted?'恢复物料':'移入回收站'}}</button><button v-if="canMaintain && !detail?.deleted" class="mm-button is-primary" :disabled="loading || !!error" @click="edit"><Pencil :size="16" />编辑物料</button></template>
    </footer>
  </PlatformDetailDrawer>
  <ActionConfirmDialog :open="!!pending" :busy="saving" :error="saveError" :title="pending==='delete'?'移入回收站':pending==='restore'?'恢复物料':'更新生产确认'" :message="pending==='delete'?'物料将移入本系统回收站；被有效 BOM 引用的物料不能删除。':'确认对当前物料执行此操作？'" @cancel="pending=null" @confirm="confirmAction" />
  <UnsavedChangesDialog :open="confirmOpen" @cancel="confirmOpen = false" @confirm="discard" />
</template>
