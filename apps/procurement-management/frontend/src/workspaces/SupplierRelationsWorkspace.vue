<script setup>
import { computed, nextTick, ref, useId, watch } from 'vue';
import { Download, Handshake, Plus, RefreshCw, X } from '@lucide/vue';
import PlatformDetailDrawer from '../components/common/ValidatedDetailDrawer.vue';
import ProcurementDisabledHint from '../components/procurement/ProcurementDisabledHint.vue';
import SupplierRelationsContent from '../components/suppliers/SupplierRelationsContent.vue';
import SupplierMaterialDirectory from '../components/suppliers/SupplierMaterialDirectory.vue';
import ReturnControlDirectory from '../components/suppliers/ReturnControlDirectory.vue';
import ReturnControlDrawer from '../components/suppliers/ReturnControlDrawer.vue';
import SupplierDirectory from '../components/suppliers/SupplierDirectory.vue';
import SupplierCreateDialog from '../components/suppliers/SupplierCreateDialog.vue';
import SupplierDeleteDialog from '../components/suppliers/SupplierDeleteDialog.vue';
import MaterialSupplierDialog from '../components/suppliers/MaterialSupplierDialog.vue';
import { useProcurementBusiness } from '../composables/procurement-business.js';
import { canUseBusiness } from '../domain/access.js';
import '../styles/material-suppliers.css';
import '../styles/supplier-detail-layout.css';


const props = defineProps({ page: String, search: String, suspended: Boolean, requestLeave: Function });
const emit = defineEmits(['navigate', 'dirty-change', 'busy-change']);
const business = useProcurementBusiness();
const editingCompany = ref(null);
const creating = ref(false), createDirty = ref(false), createBusy = ref(false);
const deleting = ref(false), deleteBusy = ref(false);
const deleteButton = ref(null);
watch(deleting, async (value, previous) => {
  if (previous && !value) { await nextTick(); deleteButton.value?.focus({preventScroll:true}); }
});
const canDelete = computed(() => business.state.value.server?.access?.features?.supplierDeletion === true
  && business.writable?.value !== false && canUseBusiness(business.state.value));
const relation = ref(null), relationDirty = ref(false), relationBusy = ref(false);
const actionsSupported = computed(() => business.state.value.server?.access?.features?.supplierDirectoryActions === true);
const canCreate = computed(() => actionsSupported.value && business.writable?.value !== false && canUseBusiness(business.state.value));
const query = computed(() => new URLSearchParams(props.search || ''));
const returns = ref(null), returnDrawer = ref(null), returnDirty=ref(false), returnBusy=ref(false);
const returnId=computed(()=>query.value.get('returnControl')||'');
const returnSupported=computed(()=>business.state.value.server?.access?.features?.supplierReturnControls===true);
const canReturn=computed(()=>returnSupported.value&&business.writable?.value!==false&&canUseBusiness(business.state.value));
const companyDirectory = computed(() => business.state.value.server?.access?.features?.supplierCompanyDirectory === true);
const canEditCompany = computed(() => companyDirectory.value && business.state.value.server?.access?.capabilities?.canManageSettings === true && business.writable?.value !== false);
const supplierId = computed(() => query.value.get('supplier') || '');
const detail = ref(null), materials = ref(null), suppliers = ref(null), tabs = ref(null);
const supplierIdentity = ref(null);
const view = computed(() => ['suppliers','returns'].includes(query.value.get('view')) ? query.value.get('view') : 'materials');
const activeList = computed(() => view.value === 'returns' ? returns.value : view.value === 'suppliers' ? suppliers.value : materials.value);
const viewTabs = [{id:'materials',label:'物料列表'},{id:'suppliers',label:'供应商列表'},{id:'returns',label:'返还管控'}];
const viewId = useId();
const detailDirty = ref(false), detailBusy = ref(false), detailOverlay = ref(false);
const dirty = computed(() => detailDirty.value || createDirty.value || relationDirty.value || returnDirty.value);
const busy = computed(() => detailBusy.value || createBusy.value || relationBusy.value || deleteBusy.value || returnBusy.value);
watch(dirty, value => emit('dirty-change', value));
watch(busy, value => emit('busy-change', value));
function leave(action) { if (busy.value) return; if (props.requestLeave) props.requestLeave(action); else action(); }
function navigate(changes, afterNavigate) {
  leave(() => {
    const next = new URLSearchParams(props.search || '');
    for (const [key,value] of Object.entries(changes)) value ? next.set(key,value) : next.delete(key);
    emit('navigate', `/procurement-management/supplier-relations/${next.size ? '?' + next : ''}`);
    if (afterNavigate) void nextTick(afterNavigate);
  });
}
function changeView(id) {
  if (id === view.value || busy.value) return;
  navigate({view:id === 'materials' ? '' : id}, () => tabs.value?.querySelector(`[data-supplier-view="${id}"]`)?.focus());
}
function tabKeydown(event) {
  if (!event.target.closest('[role="tab"]') || busy.value) return;
  let next;
  if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') next = viewTabs[(viewTabs.findIndex(row=>row.id===view.value)+(event.key==='ArrowRight'?1:viewTabs.length-1))%viewTabs.length].id;
  else if (event.key === 'Home') next = 'materials';
  else if (event.key === 'End') next = 'returns';
  else return;
  event.preventDefault(); changeView(next);
}
function openSupplier(row) { navigate({supplier:row.supplierId || row.id, tab:'', recordScope:'', supplyPage:''}); }
function closeSupplier() {
  navigate(Object.fromEntries(['supplier','tab','recordScope','supplyPage', ...[...query.value.keys()].filter(key => key.startsWith('supply_'))].map(key => [key,''])));
}
function dataSaved() { void activeList.value?.reload(); }
async function returnSaved(row) {dataSaved();if(returnId.value==='new'&&row?.id){await nextTick();navigate({returnControl:row.id});}}
function closeReturn(){const id=returnId.value;navigate({returnControl:''},()=>returns.value?.focusRecord(id));}
function openReturn(row) { navigate({returnControl:row.id||'new',supplier:'',view:'returns'}); }
function deleteSupplier() { if (canDelete.value) leave(() => { deleting.value = true; }); }
async function supplierDeleted() {
  deleting.value=false; deleteBusy.value=false;
  // Let the shared navigation guard observe that submission has finished.
  await nextTick(); closeSupplier(); await nextTick(); dataSaved();
}
function discard() { returnDrawer.value?.discard();returnDirty.value=false; detail.value?.discard(); detailDirty.value=false; creating.value=false; editingCompany.value=null; createDirty.value=false; relation.value=null; relationDirty.value=false; }
function addSupplier() { if (canCreate.value) leave(() => { creating.value=true; }); }
async function supplierCreated(row) {
  const changingCompany = Boolean(editingCompany.value);
  creating.value = false;
  editingCompany.value = null;
  createDirty.value = false;
  dataSaved();
  await nextTick();
  if (changingCompany) {
    supplierIdentity.value = { ...supplierIdentity.value, ...row };
    void detail.value?.reload();
    return;
  }
  openSupplier(row);
}
function editCompany() {
  if (canEditCompany.value && supplierIdentity.value?.version) {
    leave(() => { editingCompany.value = supplierIdentity.value; creating.value = true; });
  }
}
watch(supplierId, () => { detailDirty.value=false; detailOverlay.value=false; supplierIdentity.value=null; deleting.value=false; });
function manageRelation(value) { leave(() => {relation.value=value;}); }
watch(() => business.state.value.context?.userId, () => {relation.value=null;relationDirty.value=false;deleting.value=false;creating.value=false;editingCompany.value=null;});
defineExpose({discard});
</script>

<template>
  <section class="pm-workspace pm-supplier-material-workspace">
    <section class="pm-supplier-directory-shell" :class="{'pm-card pm-supplier-list-card':true}">
    <header  class="pm-supplier-page-header">
    <div ref="tabs" class="pm-segmented pm-supplier-view-tabs" role="tablist" aria-label="供应商往来视图" @keydown="tabKeydown">
      <ProcurementDisabledHint v-for="entry in viewTabs" :key="entry.id" :disabled="busy" reason="正在提交，请稍候。"><button :id="`${viewId}-${entry.id}-tab`" type="button" role="tab" :data-supplier-view="entry.id" :aria-selected="view===entry.id" :aria-controls="`${viewId}-panel`" :tabindex="view===entry.id?0:-1" :class="{active:view===entry.id}" :disabled="busy" @click="changeView(entry.id)">{{entry.label}}</button></ProcurementDisabledHint>
    </div>
    <div class="pm-toolbar pm-supplier-page-actions" role="group" aria-label="供应商往来操作">
      <ProcurementDisabledHint :disabled="activeList?.loading || busy || creating" reason="正在加载或处理操作，请稍候。"><button type="button" class="pm-button" :disabled="activeList?.loading || busy || creating" @click="leave(() => activeList?.reload())"><RefreshCw :size="16"/>刷新</button></ProcurementDisabledHint>
      <ProcurementDisabledHint v-if="view==='materials'" :disabled="!materials?.exportAllowed || materials?.exporting || busy || creating" :reason="!actionsSupported?'目录导出需要配套后端更新。':'正在加载、导出或处理操作，请稍候。'"><button type="button" class="pm-button" :disabled="!materials?.exportAllowed || materials?.exporting || busy || creating" title="导出当前筛选的全部物料供应商" @click="materials?.exportRows()"><Download :size="16"/>{{materials?.exporting?'正在导出…':'导出'}}</button></ProcurementDisabledHint>
      <ProcurementDisabledHint v-if="view!=='returns'" :disabled="!canCreate || busy || creating" :reason="!actionsSupported?'新增供应商需要配套后端更新。':!canCreate?'当前账号没有采购办理权限。':'请先完成当前操作。'"><button type="button" class="pm-button pm-primary" :disabled="!canCreate || busy || creating" @click="addSupplier"><Plus :size="16"/>新增供应商</button></ProcurementDisabledHint>
      <template v-if="view==='returns'">
        <ProcurementDisabledHint :disabled="!returns?.exportAllowed||returns?.exporting||busy" reason="当前后端尚未支持，或正在导出／提交，请稍候。"><button type="button" class="pm-button" :disabled="!returns?.exportAllowed||returns?.exporting||busy" @click="returns?.exportRows()"><Download :size="16"/>{{returns?.exporting?'正在导出…':'导出'}}</button></ProcurementDisabledHint>
        <ProcurementDisabledHint :disabled="!canReturn||busy" :reason="!returnSupported?'返还管控需要配套后端更新。':!canReturn?'当前账号没有采购办理权限。':'正在提交，请稍候。'"><button class="pm-button pm-primary" type="button" :disabled="!canReturn||busy" @click="openReturn({})"><Plus :size="16"/>新增返还约定</button></ProcurementDisabledHint>
      </template>
    </div>
    </header>
    <div :id="(`${viewId}-panel`)" class="pm-supplier-list-panel" :role="('tabpanel')" :aria-labelledby="(`${viewId}-${view}-tab`)">
      <ReturnControlDirectory v-if="view==='returns'" ref="returns" :search="search" @navigate="leave(()=>emit('navigate',$event))" @open="openReturn"/>
      <SupplierDirectory v-else-if="view==='suppliers'" ref="suppliers" :search="search" @navigate="leave(() => emit('navigate',$event))" @supplier="openSupplier" />
      <SupplierMaterialDirectory v-else ref="materials" :search="search" :embedded="true" :maintenance-blocked="busy || creating || Boolean(relation)" @navigate="leave(() => emit('navigate',$event))" @supplier="openSupplier" @manage="manageRelation" />
    </div>
    </section>
    <ReturnControlDrawer v-if="returnId && returnSupported" :key="returnId" ref="returnDrawer" :record-id="returnId==='new'?'':returnId" :suspended="suspended" :request-leave="leave" @close="closeReturn" @saved="returnSaved" @dirty-change="returnDirty=$event" @busy-change="returnBusy=$event"/>
    <MaterialSupplierDialog v-if="relation" :material="relation.row" :mode="relation.mode" :suspended="suspended" :request-leave="leave" @close="relation=null" @saved="dataSaved" @dirty-change="relationDirty=$event" @busy-change="relationBusy=$event"/>
    <SupplierCreateDialog v-if="creating" :supplier="editingCompany" :suspended="suspended" :request-leave="leave" @close="creating=false;editingCompany=null" @saved="supplierCreated" @dirty-change="createDirty=$event" @busy-change="createBusy=$event"/>
    <SupplierDeleteDialog v-if="deleting && supplierId" :supplier-id="supplierId" :suspended="suspended" @close="deleting=false" @deleted="supplierDeleted" @busy-change="deleteBusy=$event"/>
    <PlatformDetailDrawer :open="Boolean(supplierId)" :suspended="props.suspended || detailOverlay || detailBusy || deleting || Boolean(editingCompany)" labelled-by="pm-supplier-detail-title" @close="closeSupplier">
      <template v-if="supplierId"><header class="pm-drawer-header" :data-supplier-drawer="('detail')"><span class="pm-drawer-icon"><Handshake :size="21"/></span><div class="pm-supplier-identity"><h2 id="pm-supplier-detail-title"><template v-if="(supplierIdentity)">{{supplierIdentity.name}}</template><template v-else>供应商详情</template></h2><p><span v-if="(supplierIdentity?.code) && !supplierIdentity.code.startsWith('prototype-')" class="pm-supplier-identity-code">{{supplierIdentity.code}}</span><span v-if="(supplierIdentity?.cooperationStatus)">{{supplierIdentity.cooperationStatus}}</span><span v-if="companyDirectory">{{supplierIdentity?.companyName || '待确认归属'}}</span><span v-else>全部账套共用</span></p></div><ProcurementDisabledHint :disabled="detailBusy || detailOverlay" reason="请先完成当前操作或关闭内层详情。"><button type="button" class="pm-icon-button" aria-label="关闭供应商详情" :disabled="detailBusy || detailOverlay" @click="closeSupplier"><X :size="18"/></button></ProcurementDisabledHint></header>
      <div class="pm-drawer-body pm-supplier-detail-body"><SupplierRelationsContent ref="detail" v-bind="props" :suspended="props.suspended || deleting" @supplier-change="supplierIdentity=$event" @return-control="openReturn" @navigate="emit('navigate',$event)" @dirty-change="detailDirty=$event" @busy-change="detailBusy=$event" @overlay-change="detailOverlay=$event" @saved="dataSaved" /></div>
      <footer class="pm-drawer-actions"><ProcurementDisabledHint v-if="canEditCompany && supplierIdentity?.version && !supplierIdentity.importedOnly" :disabled="busy || detailOverlay" reason="请先完成当前操作。"><button type="button" class="pm-button" :disabled="busy || detailOverlay" @click="editCompany">维护所属公司</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="!canDelete || busy || detailOverlay || !supplierIdentity" :reason="!canDelete?'删除供应商需要采购办理权限及配套后端支持。':'请先完成当前操作或等待供应商加载。'"><button ref="deleteButton" type="button" class="pm-button pm-danger" :disabled="!canDelete || busy || detailOverlay || !supplierIdentity" @click="deleteSupplier">删除供应商</button></ProcurementDisabledHint></footer></template>
    </PlatformDetailDrawer>
  </section>
</template>
