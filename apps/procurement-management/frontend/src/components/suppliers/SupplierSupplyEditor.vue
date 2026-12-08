<script setup>
import { computed, onScopeDispose, ref, watch } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';

import { createValidationGate } from '../../validation/validation-gate.js';
import { serverFieldErrors } from '../../domain/form-validation.js';
import { today } from '../../domain/constants.js';
import { formatMoney, moneyInputText, moneyUnits } from '../../domain/money.js';

import BusinessDialog from '../procurement/BusinessDialog.vue';
import DataTable from '../procurement/DataTable.vue';
import FormField from '../procurement/FormField.vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import ProcurementFilterControl from '../procurement/ProcurementFilterControl.vue';
import SupplierSupplyPagination from './SupplierSupplyPagination.vue';
import UnsavedChangesDialog from '../UnsavedChangesDialog.vue';
import { supplierSupplyGateway as gateway } from '../../data/supplier-supply-gateway.js';
import { useProcurementToast } from '../../composables/useProcurementToast.js';


const validation = createValidationGate();
const validPrice = value => { try { moneyUnits(value); return true; } catch { return false; } };
const props = defineProps({ open: Boolean, supplier: Object, editing: Object, advanced: Boolean, readonly: Boolean, suspended: Boolean, requestLeave: Function });
const emit = defineEmits(['close', 'saved', 'dirty-change', 'busy-change']);
const feedback = useProcurementToast();

const draft = ref({}), baseline = ref(''), busy = ref(false), error = ref(''), fields = ref({});
const items = ref([]), term = ref(''), page = ref(1), totalPages = ref(1), loading = ref(false), itemError = ref('');
const source = ref(null), sourceLoading = ref(false), sourceError = ref('');
const selected = ref([]), stopConfirm = ref(false);
const pending = computed(() => props.editing?.association === 'pending');
const title = computed(() => props.readonly ? '查看供货关系' : props.editing ? '编辑供货关系' : '新增供货关系');
const surfaceProps = computed(() => ({title:title.value, subtitle:`${props.supplier?.name || ''} · 全部账套共用`, panelClass:'pm-supply-editor-dialog', busy:busy.value}));
let submittedSignature = '', operationId = '', generation = 0, sourceGeneration = 0, timer;
const signature = () => JSON.stringify({ draft: draft.value, selected: selected.value });
const dirty = computed(() => props.open && !props.readonly && signature() !== baseline.value);
const referenceDirty = computed(() => String(draft.value.referencePrice) !== moneyInputText(props.editing?.referencePrice) || draft.value.referencePriceDate !== (props.editing?.referencePriceDate || ''));
const kinds = [{ value: 'purchase', label: '普通供货' }, { value: 'outsource', label: '委外加工' }];
const itemColumns = [{key:'code',label:'编码',width:130},{key:'name',label:'物料名称',width:160},{key:'model',label:'型号',width:130},{key:'unit',label:'单位',width:80}];
const sourceRows = computed(() => (source.value?.sourceEvidence?.sourceRows || []).map(row => ({...row,id:String(row.sourceLine)})));
const priceEvidence = computed(() => (source.value?.sourceEvidence?.priceEvidence || []).map(row => ({id:String(row.sourceLine),date:row.date,number:row['单据编号'],price:row['实际含税单价'],unit:row['单位'],sourceLine:row.sourceLine})));
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
watch(busy, value => emit('busy-change', value), { flush: 'sync' });
watch(selected, () => { delete fields.value.itemIds; delete fields.value.itemId; });
watch(() => props.open, open => {
  if (!open) { generation++; sourceGeneration++; return; }
  draft.value = { kind: props.editing?.kind || 'purchase', enabled: props.editing?.enabled ?? true, isPreferred: props.editing?.isPreferred ?? false, note: props.editing?.note || '', referencePrice: moneyInputText(props.editing?.referencePrice), referencePriceDate: props.editing?.referencePriceDate || '' };
  selected.value = []; submittedSignature=''; operationId=''; stopConfirm.value=false; error.value=''; fields.value={}; term.value=''; page.value=1; source.value=null; sourceError.value=''; sourceLoading.value=false;
  baseline.value = signature();
  if (!props.editing || pending.value) void loadItems();
  if (props.editing && props.advanced) void loadSource();
});
async function loadItems() {
  const ticket = ++generation;
  loading.value=true; itemError.value='';
  try {
    const result = await gateway.items({q:term.value,page:page.value,pageSize:20,...(pending.value ? {unit:props.editing.unit} : {})});
    if (ticket !== generation || !props.open) return;
    items.value=result.items; totalPages.value=result.totalPages;
  } catch (cause) { if (ticket === generation) itemError.value=cause.message; }
  finally { if (ticket === generation) loading.value=false; }
}
async function loadSource() {
  const ticket = ++sourceGeneration, id = props.editing?.id;
  sourceLoading.value=true; sourceError.value='';
  try {
    const result = await gateway.detail(id);
    if (ticket === sourceGeneration && props.open && props.editing?.id === id) source.value=result;
  } catch (cause) { if (ticket === sourceGeneration) sourceError.value=cause.message; }
  finally { if (ticket === sourceGeneration) sourceLoading.value=false; }
}
watch(term, () => { clearTimeout(timer); generation++; page.value=1; timer=setTimeout(loadItems,250); });
function changePage(value) { if (!loading.value) {page.value=value;void loadItems();} }
function close() {
  if (busy.value) return;
  if (dirty.value && props.requestLeave) props.requestLeave(() => emit('close'));
  else emit('close');
}
function priceChanged() { if (draft.value.referencePrice !== '' && !draft.value.referencePriceDate) draft.value.referencePriceDate=today(); }
async function save(confirmed = false) {
  if (busy.value || props.readonly || !validation.validate()) return;
  if (!props.advanced && (referenceDirty.value || pending.value && selected.value.length)) {
    error.value='当前后端暂不支持参考价或物料关联维护，修改已保留，请在配套版本发布后保存。';
    return;
  }
  fields.value={};
  if (!props.editing && !selected.value.length) fields.value.itemIds='请至少选择一个物料';
  if (selected.value.length > (pending.value ? 1 : 100)) fields.value.itemIds=pending.value ? '一次只能关联一个物料' : '一次最多添加 100 个物料';
  if (draft.value.isPreferred && (!draft.value.enabled || pending.value && !selected.value.length)) fields.value.isPreferred='请先关联物料并启用关系，再设为首选';
  if (props.advanced && draft.value.referencePrice !== '' && !validPrice(draft.value.referencePrice)) fields.value.referencePrice='请填写非负单价，最多六位小数';
  if (Object.keys(fields.value).length) return;
  if (props.editing?.enabled && !draft.value.enabled && !confirmed) {stopConfirm.value=true;return;}
  busy.value=true; error.value='';
  try {
    const currentSignature=signature();
    if (currentSignature !== submittedSignature) {submittedSignature=currentSignature;operationId=crypto.randomUUID();}
    const body={kind:draft.value.kind,enabled:draft.value.enabled,isPreferred:draft.value.isPreferred,note:draft.value.note,operationId};
    if (props.advanced && referenceDirty.value) {
      body.referencePrice=draft.value.referencePrice === '' ? null : String(draft.value.referencePrice);
      body.referencePriceDate=body.referencePrice === null ? null : draft.value.referencePriceDate || today();
    }
    if (props.editing) {
      delete body.kind;
      if (pending.value && selected.value.length && props.advanced) body.itemId=selected.value[0];
      await gateway.patch(props.editing.id,{...body,expectedVersion:Number(props.editing.version)});
    } else await gateway.create({...body,supplierId:props.supplier.supplierId || props.supplier.id,itemIds:selected.value});
    baseline.value=signature(); feedback.success('供货关系已保存'); emit('saved'); emit('close');
  } catch (cause) {fields.value=serverFieldErrors(cause);error.value=cause.message || '保存失败，已保留修改';}
  finally {busy.value=false;}
}
onScopeDispose(() => {generation++;sourceGeneration++;clearTimeout(timer);});
defineExpose({discard() {baseline.value=signature();}});
</script>

<template>
  <component :is="(BusinessDialog)" v-bind="surfaceProps" :validation="{gate:validation,errors:fields,identity:open}" :open="open" :suspended="suspended || stopConfirm" @close="close">
    <template v-if="open">
      
      <div :class="('pm-dialog-form')">
      <div :class="[('pm-dialog-body'), 'pm-supply-editor-body']" :data-supplier-drawer="(undefined)">
        <ProcurementDisabledHint as="div" region :disabled="busy || readonly" :reason="readonly ? '当前身份只能查看供货关系。' : '正在保存供货关系，请稍候再编辑。'"><fieldset :disabled="busy || readonly" class="pm-supply-fieldset">
          <section class="pm-info-section"><h3>供货范围</h3><div class="pm-form-grid">
            <FormField label="关系类型" required><ProcurementDisabledHint :disabled="Boolean(editing) || busy" reason="已有关系的类型不可修改，请新增另一类型的关系。"><PlatformSearchSelect v-validation-field="{key:'kind',value:draft.kind}" v-model="draft.kind" :options="kinds" :disabled="Boolean(editing) || busy || readonly" :searchable="false" aria-label="供货关系类型" :menu-z-index="180"/></ProcurementDisabledHint></FormField>
            <p v-if="editing" class="pm-form-full">{{editing.itemCode}} · {{editing.itemName}} · {{editing.model || '无型号'}} · {{editing.unit}} <strong v-if="pending">（待关联）</strong></p>
          </div>
          <section v-if="!editing || pending" class="pm-field">
            <span>{{pending ? '关联正式物料（可稍后办理）' : '采购物料'}} <span v-if="!editing" class="pm-required">*</span></span>
            <p v-if="pending" class="pm-muted">仅提供单位为“{{editing.unit}}”的启用物料；不会自动换算单位。待关联记录可跨账套查看，暂不参与制单推荐。</p>
            <p v-if="fields.itemIds || fields.itemId" class="pm-field-error" role="alert">{{fields.itemIds || fields.itemId}}</p>
            <ProcurementFilterControl inline type="search" v-model="term" aria-label="搜索供货物料" placeholder="搜索编码、名称或型号"/>
            <p>已选 {{selected.length}} 项 <button v-if="selected.length" type="button" class="pm-link-button" @click="selected=[]">清空选择</button></p>
            <p v-if="itemError" class="pm-error" role="alert">{{itemError}} <button type="button" class="pm-link-button" @click="loadItems">重试</button></p>
            <p v-else-if="loading" role="status">正在加载物料…</p>
            <DataTable v-else :rows="items" :columns="itemColumns" label="供货物料选择" :selectable="!pending" v-model:selected="selected" :action-label="pending ? '关联选择' : ''"><template #action="{row}"><label><input type="radio" name="supplier-material-item" :aria-label="'关联 '+row.code+' '+row.name" :checked="selected[0] === row.id" @change="selected=[row.id]"/>选择</label></template></DataTable>
            <SupplierSupplyPagination :page="page" :total-pages="totalPages" :loading="loading" @change="changePage"/>
            <p v-if="pending && selected.length" class="pm-muted">保存后将关联所选正式物料；来源名称、编码及价格依据继续保留。</p>
          </section></section>
          <section class="pm-info-section"><h3>共享参考价</h3>
            <p class="pm-muted">人民币含税单价，全部账套共用。新制采购单优先引用，仍可人工修改；实际下单不会覆盖此参考价。</p>
            <p v-if="editing?.referencePriceSource" class="pm-muted">当前参考价来源：{{editing.referencePriceSource === 'manual' ? '人工维护' : '历史采购导入'}}。</p>
            <p v-if="editing?.referencePriceStatus === 'conflict'" class="pm-muted">最新采购日期存在不同价格，请核对来源后确认参考价。</p>
            <ProcurementDisabledHint as="div" region :disabled="!advanced" reason="共享参考价需配套版本发布后才能维护。"><fieldset :disabled="!advanced" class="pm-supply-fieldset"><div class="pm-form-grid">
              <FormField label="共享含税参考价" :error="fields.referencePrice"><input data-money="true" v-validation-field="{key:'referencePrice',value:draft.referencePrice}" v-model="draft.referencePrice" @input="priceChanged" inputmode="decimal" aria-label="共享含税参考价" placeholder="留空表示未设置"/></FormField>
              <FormField label="价格日期" :error="fields.referencePriceDate"><input v-validation-field="{key:'referencePriceDate',value:draft.referencePriceDate}" v-model="draft.referencePriceDate" type="date" aria-label="价格日期" :disabled="draft.referencePrice === ''"/></FormField>
            </div></fieldset></ProcurementDisabledHint>
            <p v-if="!advanced" class="pm-muted">配套版本发布后开放维护。</p>
          </section>
          <section class="pm-info-section"><h3>使用规则</h3><div class="pm-form-grid">
            <label class="pm-checkbox-label"><input v-validation-field="{key:'enabled',value:draft.enabled}" v-model="draft.enabled" type="checkbox" @change="!draft.enabled && (draft.isPreferred=false)"/>启用关系</label>
            <FormField label="首选供应商" :error="fields.isPreferred"><ProcurementDisabledHint :as="('span')" class="pm-checkbox-label" :disabled="!draft.enabled || pending && !selected.length" reason="请先关联物料并启用关系，再设为首选。"><input v-validation-field="{key:'isPreferred',value:draft.isPreferred}" v-model="draft.isPreferred" type="checkbox" aria-label="设为该物料、该类型的首选" :disabled="!draft.enabled || pending && !selected.length"/><span>设为该物料、该类型的首选</span></ProcurementDisabledHint></FormField>
            <FormField label="备注" wide><textarea v-validation-field="{key:'note',value:draft.note}" v-model="draft.note" rows="3" maxlength="4000" aria-label="供货关系备注"/></FormField>
          </div><p class="pm-muted">设置首选会替换该物料同类型的原首选。制单时继续检查共享合作规则。</p></section>
        </fieldset></ProcurementDisabledHint>
        <section v-if="editing && advanced" class="pm-info-section"><h3>来源资料</h3>
          <p v-if="sourceLoading" role="status">正在加载来源资料…</p>
          <p v-else-if="sourceError" class="pm-error" role="alert">{{sourceError}} <button type="button" class="pm-link-button" @click="loadSource">重试</button></p>
          <template v-else-if="source">
            <p v-if="!source.sourceEvidence?.fileName" class="pm-muted">此关系由人工维护或实际下单建立，暂无导入来源文件。</p>
            <template v-else><p>{{source.sourceEvidence.fileName}} · {{source.sourceEvidence.sheet}} · {{source.sourceEvidence.batchNote}}</p><p>原物料：{{source.sourceIdentity.code}} · {{source.sourceIdentity.name}} · {{source.sourceIdentity.model || '无型号'}} · {{source.sourceIdentity.unit}}</p>
              <details><summary>供应商物料原表记录（{{sourceRows.length}} 条）</summary><DataTable :rows="sourceRows" :columns="[{key:'sourceLine',label:'原表行号',width:100},{key:'name',label:'原物料名称',width:180},{key:'model',label:'原规格',width:160},{key:'price',label:'原含税单价',width:120}]" label="供应商物料来源记录"><template #cell="{row,column}">{{column.key==='price'?formatMoney(row.price):row[column.key]??'—'}}</template></DataTable></details>
              <details><summary>采购价格依据（{{priceEvidence.length}} 条）</summary><DataTable :rows="priceEvidence" :columns="[{key:'date',label:'采购日期',width:120},{key:'number',label:'单号',width:150},{key:'price',label:'含税单价',width:120},{key:'unit',label:'单位',width:80},{key:'sourceLine',label:'采购原表行号',width:120}]" label="共享参考价采购依据"><template #cell="{row,column}">{{column.key==='price'?formatMoney(row.price):row[column.key]??'—'}}</template></DataTable></details>
            </template>
          </template>
        </section>
      </div>
      <p v-if="error" class="pm-form-error" role="alert">{{error}}</p>
      <ProcurementDisabledHint as="footer" region :disabled="busy" reason="正在保存供货关系，请勿重复提交或离开。" :class="('pm-dialog-footer')"><button class="pm-button" type="button" :disabled="busy" @click="close">{{readonly ? '关闭' : '取消'}}</button><button v-if="!readonly" data-validation-submit class="pm-button pm-primary" type="button" :disabled="busy" @click="save(false)">{{busy ? '正在保存…' : '保存供货关系'}}</button></ProcurementDisabledHint>
      </div>
    </template>
  </component>
  <UnsavedChangesDialog :open="stopConfirm" title="停用供货关系" message="停用后，该关系在全部账套均不再参与供应商推荐，并取消首选。已有采购单不受影响。" confirm-text="确认停用" @cancel="stopConfirm=false" @confirm="stopConfirm=false;save(true)"/>
</template>
