<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import { computed, onMounted, ref, watch } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import { materialPurchasersGateway as gateway } from '../../data/material-purchasers-gateway.js';
import DataTable from '../procurement/DataTable.vue';
import ProcurementFilterControl from '../procurement/ProcurementFilterControl.vue';
import UnsavedChangesDialog from '../UnsavedChangesDialog.vue';

const props = defineProps({ rules: Array, employees: Array, policy: String, canEdit: Boolean, saving: Boolean });
const emit = defineEmits(['update']);
const items = ref(new Map()), choice = ref(''), error = ref(''), removing = ref(null);
const supported = computed(() => props.policy === 'fixed_material_v1');
const editable = computed(() => props.canEdit && supported.value && !props.saving);
const people = computed(() => (props.employees || []).map(row => ({ value: row.userId, label: row.name, description: row.userId, searchText: `${row.pinyin || ''} ${row.pinyinInitials || ''}` })));
const columns = [['material', '固定物料', 330], ['unit', '单位', 80], ['users', '允许采购人员', 330], ['action', '操作', 90]].map(([key,label,width]) => ({key,label,width}));
const rows = computed(() => (props.rules || []).map(rule => ({ ...rule, id: rule.itemId, item: items.value.get(rule.itemId) })));
const invalidUsers = rule => rule.userIds.filter(id => !people.value.some(row => row.value === id));
const userNames = rule => rule.userIds.map(id => people.value.find(row => row.value === id)?.label || id).join('、');
const cache = rows => { const next = new Map(items.value); rows.forEach(row => next.set(row.id, row)); items.value = next; };
async function loadSelected() {
  if (!supported.value) return;
  const ids = (props.rules || []).map(row => row.itemId).filter(id => !items.value.has(id));
  error.value = '';
  try { for (let index = 0; index < ids.length; index += 100) cache((await gateway.items({ids:ids.slice(index,index+100).join(','),pageSize:100})).items || []); }
  catch (cause) { error.value = cause.message || '物料资料读取失败，请重试。'; }
}
async function search({ q = '', page = 1, pageSize = 20 }) {
  const result = await gateway.items({ q, page, pageSize, enabled:true });
  cache(result.items || []);
  return { ...result, items:(result.items || []).map(row => ({value:row.id,label:`${row.code || '无编码'} · ${row.name}`,description:[row.model,row.unit].filter(Boolean).join(' · '),disabled:(props.rules || []).some(rule => rule.itemId === row.id),disabledReason:'此物料已配置规则'})) };
}
function add() {
  if (!editable.value || !choice.value || props.rules.some(row => row.itemId === choice.value)) return;
  emit('update', [...props.rules, {itemId:choice.value,userIds:[]}]); choice.value = '';
}
function users(rule, userIds) { emit('update', props.rules.map(row => row.itemId === rule.itemId ? {...row,userIds} : row)); }
function remove() { emit('update', props.rules.filter(row => row.itemId !== removing.value.itemId)); removing.value = null; }
onMounted(loadSelected);
watch(() => props.rules?.map(row => row.itemId).join(','), loadSelected);
</script>
<template>
  <section aria-label="固定物料采购分工" class="material-purchasers">
    <p v-if="!supported" class="pm-inline-warning" role="status">后端待发布：固定物料采购分工尚未接通，此区域暂不可编辑。</p>
    <template v-else>
      <p class="pm-muted">规则对所有账套及所属产品生效。单人自动分派，多人须在登记时明确选择；已有采购单保留冻结分工。</p>
      <div class="pm-toolbar">
        <div class="material-purchasers-search"><ProcurementDisabledHint :disabled="!editable" reason="请先完成选择及必填信息；保存或结果待确认期间请稍候。"><PlatformSearchSelect v-model="choice" :fetch-options="search" :disabled="!editable" aria-label="搜索固定采购物料" placeholder="搜索编码、名称或规格"/></ProcurementDisabledHint></div>
        <div class="material-purchasers-add"><ProcurementDisabledHint :disabled="!editable || !choice" reason="请先完成选择及必填信息；保存或结果待确认期间请稍候。"><button class="procurement-button procurement-button-secondary" type="button" :disabled="!editable || !choice" @click="add">添加物料规则</button></ProcurementDisabledHint></div>
      </div>
      <p v-if="error" role="alert" class="pm-form-error">{{error}} <button type="button" class="pm-link" @click="loadSelected">重试</button></p>
      <DataTable :columns="columns" :rows="rows" label="固定物料采购分工表" simple-empty empty-text="尚未配置固定物料规则">
        <template #cell="{row,column}">
          <div v-if="column.key === 'material'"><strong>{{row.item?.name || '物料资料待读取'}}</strong><p>{{row.item?.code || row.itemId}} · {{row.item?.model || '未填写规格'}}</p></div>
          <span v-else-if="column.key === 'unit'">{{row.item?.unit || '—'}}</span>
          <div v-else-if="column.key === 'users'" class="pm-field">
            <ProcurementDisabledHint :disabled="!editable" reason="请先完成选择及必填信息；保存或结果待确认期间请稍候。"><ProcurementFilterControl type="multi" :model-value="row.userIds" :options="people" :disabled="!editable" searchable clearable size="filter" :aria-label="`${row.item?.name || row.itemId}允许采购人员`" placeholder="选择允许采购人员" @update:model-value="users(row,$event)"/></ProcurementDisabledHint>
            <span v-if="row.userIds.length" class="pm-muted">{{userNames(row)}}</span>
            <span v-if="!row.userIds.length" class="pm-field-error" role="status">至少选择一名允许采购人员</span>
            <span v-if="invalidUsers(row).length" class="pm-field-error">失效人员：{{invalidUsers(row).join('、')}}，请重新选择</span>
          </div>
          <ProcurementDisabledHint v-else :disabled="!editable" reason="请先完成选择及必填信息；保存或结果待确认期间请稍候。"><button type="button" class="pm-link" :disabled="!editable" :aria-label="`删除${row.item?.name || row.itemId}固定采购规则`" @click="removing=row">删除规则</button></ProcurementDisabledHint>
        </template>
      </DataTable>
    </template>
    <UnsavedChangesDialog :open="Boolean(removing)" title="删除固定物料规则" message="删除后未制单余额恢复登记人负责；登记人失效时，保存前须指定接收人。已有采购单保留。" confirm-text="从草稿删除" @cancel="removing=null" @confirm="remove"/>
  </section>
</template>
<style scoped>
.material-purchasers { display:flex; flex-direction:column; gap:var(--mj-space-3,12px); min-width:0; }
.material-purchasers .pm-toolbar { display:flex; gap:var(--mj-space-2,8px); flex-wrap:wrap; }
.material-purchasers-search, .material-purchasers-add { display:contents; }
.material-purchasers .pm-toolbar > :first-child { width:min(440px,100%); }
.material-purchasers :deep(.pm-table-region) { max-height:58vh; }
.material-purchasers p { margin:var(--mj-space-1,4px) 0; }
.material-purchasers .pm-toolbar { flex-wrap:nowrap; }
.material-purchasers .material-purchasers-search { display:block; flex:1 1 0; min-width:0; width:auto; }
.material-purchasers-add { display:block; flex:0 0 auto; white-space:nowrap; }
</style>
