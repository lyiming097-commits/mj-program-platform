<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { PlatformSearchSelect, PlatformDateField } from '@platform-ui';
import { apiGet, apiPost, apiPut } from '@/api';
import ModalDialog from '@/components/ui/ModalDialog.vue';
import { useUnsavedChangesGuard } from '@/composables/useUnsavedChangesGuard';
const props = defineProps({ order: Object, suspended: Boolean, focusDateLine: String });
const emit = defineEmits(['blocked', 'changed', 'date-focused']);
const dateTable = ref(null);
const item = ref(null), draft = ref(null), baseline = ref(''), error = ref(''), loading = ref(false), busy = ref(false);
const action = ref(''), reason = ref(''), operation = ref(null), picker = ref(null), query = ref(''), products = ref([]), productLoading = ref(false);
const selectedProducts = ref({});
const history = ref([]), historyPage = ref(1), historyPages = ref(0), companies = ref([]);
const automatic = computed(() => item.value?.features?.automaticProcurementRelease === true);
const automaticLabels = { pending:'等待发布', running:'等待发布', retry:'发布失败，等待重试', waiting_data:'待补资料', waiting_return:'待处理采购退回', waiting_split_confirmation:'待重新确认拆单', published:'已发布待接入', pending_review:'待采购审批', intake_failed:'接入失败', integrated:'已接入', not_required:'无需采购', not_confirmed:'待确认拆单', not_enqueued:'等待历史补发', cancelled:'已停止', superseded:'已被新版本替代' };
const automaticLabel = computed(() => automaticLabels[item.value?.automaticRelease?.state] || '待核对');
const retryOperation = ref(null);
const dirty = computed(() => !!draft.value && JSON.stringify(draft.value) !== baseline.value);
const blocked = computed(() => dirty.value || busy.value || !!action.value || !!picker.value);
watch(blocked, value => emit('blocked', value), { immediate: true });
useUnsavedChangesGuard(blocked);
onBeforeUnmount(() => { ++loadSequence; ++productSequence; emit('blocked', false); });
const prefix = computed(() => `/api/production-order-new/sales-orders/${props.order.id}`);
const editable = computed(() => item.value?.canPublish && !props.suspended && !busy.value);
const canSave = computed(() => editable.value && dirty.value);
watch([() => props.focusDateLine, draft, editable], ([lineId, current, canEdit]) => {
  if (!lineId || !current || !canEdit) return;
  const index = current.lines.findIndex(row => row.sourceLineId === lineId);
  dateTable.value?.querySelector(`input[aria-label="第${index + 1}行要求交期"]`)?.focus();
  emit('date-focused');
}, { flush: 'post' });
const labels = { applied: '已接入', replayed: '已接入', blocked: '接入失败', change_required: '需要正式变更', withdrawn: '已撤回', cancelled: '已取消', pending_review: '待审批', returned: '采购退回', pending_receive: '待接收', partially_received: '部分接收', received: '已接收', open: '待修改', resubmitted: '已重提', resolved: '已解决', superseded: '被新退回替代', closed: '已关闭', upsert: '发布', withdraw: '撤回', cancel: '取消' };
const label = value => labels[value] || value || '暂无';
const time = value => value ? new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '暂无';
const source = id => item.value?.sourceLines.find(row => row.sourceLineId === id) || {};
const fields = [['customizationContent','定制说明'],['materialAttribute','物料属性'],['salesType','销售类型'],['shippingMethod','发货方式'],['labelContent','标签内容'],['note','采购备注']];
function productLabel(row) {
  const product = selectedProducts.value[row.productArchiveId] || item.value?.preparation?.lines.find(line=>line.productArchiveId===row.productArchiveId);
  return product?.itemName ? `${product.itemName} · ${product.itemCode || '无编码'}` : `档案 ${row.productArchiveId}`;
}
function inputDraft(value) {
  const old = value.preparation;
  return { documentDate: old?.documentDate || value.defaults.documentDate, companySubjectId: old?.companySubjectId || value.defaults.companySubjectId,
    requesterUserId: old?.requesterUserId || value.defaults.requesterUserId, packagingMethod: old?.packagingMethod || '', warrantyPeriod: old?.warrantyPeriod || '', note: old?.note || '',
    attachments: old?.attachments || [], lines: value.sourceLines.map(row => {
      const previous = old?.lines.find(line => line.sourceLineId === row.sourceLineId);
      return { sourceLineId: row.sourceLineId, requiresProcurement: previous?.requiresProcurement ?? true,
        productArchiveId: previous?.productArchiveId || '', productArchiveRevision: previous?.productArchiveRevision || '',
        requestedDueDate: previous?.requestedDueDate || row.requestedDueDate || '', isCustom: previous?.isCustom ?? row.isCustom ?? null,
        ...Object.fromEntries(fields.map(([key]) => [key, previous?.[key] || ''])),
        productMatch: Object.fromEntries(['explicitSelection','differencesConfirmed','quantityConfirmed','obsoleteConfirmed'].map(key => [key, previous?.productMatch?.[key] === true])) };
    }) };
}
let loadSequence = 0, productSequence = 0;
async function load() {
  const sequence = ++loadSequence;
  loading.value = true; error.value = '';
  try {
    const response = await apiGet(`${prefix.value}/procurement-preparation`);
    if (sequence !== loadSequence) return;
    item.value = response.item;
    if (!dirty.value) { draft.value = inputDraft(response.item); baseline.value = JSON.stringify(draft.value); }
    await loadHistory();
  } catch (failure) { if (sequence === loadSequence) error.value = failure.status === 404 ? '采购对接接口尚未发布。阶段保存和完成确认仍可正常使用。' : failure.message || '采购对接资料读取失败'; }
  finally { if (sequence === loadSequence) loading.value = false; }
}
async function loadHistory() {
  const id = props.order.id, sequence = loadSequence;
  const response = await apiGet(`${prefix.value}/procurement-returns?page=${historyPage.value}&pageSize=20`);
  if (id !== props.order.id || sequence !== loadSequence) return;
  history.value = response.items; historyPages.value = response.totalPages;
}
async function pageHistory(step) { historyPage.value += step; try { await loadHistory(); } catch (e) { error.value = e.message; } }
async function save() {
  if (!canSave.value) return true;
  const id = props.order.id, sequence = loadSequence;
  busy.value = true; error.value = '';
  try {
    const response = await apiPut(`${prefix.value}/procurement-preparation`, { expectedUpdatedAt: item.value.updatedAt, preparation: draft.value, ...(automatic.value ? { allowIncomplete: true } : {}) });
    if (id !== props.order.id || sequence !== loadSequence) return false;
    item.value = response.item; draft.value = inputDraft(response.item); baseline.value = JSON.stringify(draft.value);
    return true;
  } catch (e) { if (id === props.order.id) error.value = e.message; return false; }
  finally { if (id === props.order.id) busy.value = false; }
}
function discard() { draft.value = JSON.parse(baseline.value); }
async function findProducts() {
  const sequence=++productSequence, id=props.order.id, line=picker.value?.sourceLineId;
  productLoading.value = true;
  try {
    const response=await apiGet(`${prefix.value}/procurement-products?q=${encodeURIComponent(query.value)}&pageSize=100`);
    if (sequence===productSequence && id===props.order.id && line===picker.value?.sourceLineId) products.value=response.items;
  } catch (e) { if(sequence===productSequence && id===props.order.id) error.value = e.message; }
  finally { if(sequence===productSequence && id===props.order.id) productLoading.value = false; }
}
function chooseProduct(product) {
  const row = picker.value;
  selectedProducts.value[product.productArchiveId] = product;
  row.productArchiveId = product.productArchiveId; row.productArchiveRevision = product.productArchiveRevision;
  row.productMatch = { explicitSelection: true, differencesConfirmed: false, quantityConfirmed: false, obsoleteConfirmed: false };
  picker.value = null;
}
function openAction(value) { action.value = value; reason.value = ''; operation.value = null; }
async function retryPublication() {
  if (!editable.value || dirty.value || busy.value) return;
  const id = props.order.id, sequence = loadSequence;
  retryOperation.value ||= crypto.randomUUID();
  busy.value = true; error.value = '';
  try {
    const response = await apiPost(`${prefix.value}/procurement-auto-release-retry`, { expectedUpdatedAt:item.value.updatedAt, operationId:retryOperation.value });
    if (sequence !== loadSequence || id !== props.order.id) return;
    item.value = response.item; retryOperation.value = null;
  } catch (e) { if (id === props.order.id) error.value = e.message; }
  finally { if (id === props.order.id) busy.value = false; }
}
async function publish() {
  if (busy.value || props.suspended) return;
  const currentReturn = item.value.currentReturn;
  if ((action.value === 'withdraw' || currentReturn) && !reason.value.trim()) { error.value = '请填写撤回原因或退回处理说明'; return; }
  const body = { expectedUpdatedAt: item.value.updatedAt, action: action.value, reason: reason.value.trim(),
    ...(action.value === 'upsert' && currentReturn ? { returnResolution: { returnId: currentReturn.returnId, expectedReturnVersion: currentReturn.returnVersion, resolutionNote: reason.value.trim() } } : {}) };
  const key = JSON.stringify(body);
  if (operation.value?.key !== key) operation.value = { key, id: crypto.randomUUID() };
  busy.value = true; error.value = '';
  try { await apiPost(`${prefix.value}/procurement-releases`, { ...body, operationId: operation.value.id }); action.value = ''; await load(); emit('changed'); }
  catch (e) { error.value = e.message; }
  finally { busy.value = false; }
}
function toggleAttachment(file, checked) {
  draft.value.attachments = draft.value.attachments.filter(row => row.attachmentId !== file.attachmentId);
  if (checked) draft.value.attachments.push({ attachmentId: file.attachmentId, purpose: 'supplement', sourceLineIds: [] });
}
watch(() => props.order.id, async (id) => {
  ++productSequence; productLoading.value=false;
  item.value = null; draft.value = null; baseline.value = ''; historyPage.value = 1; busy.value = false; retryOperation.value = null; picker.value = null; action.value = ''; await load();
  try { const response=await apiGet('/api/production-order-new/crm-company-entities'); if(id===props.order.id) companies.value=response.items || []; } catch { /* Current company remains visible. */ }
}, { immediate: true });
watch(() => props.order.updatedAt, (current, previous) => {
  if (current && current !== previous && current !== item.value?.updatedAt && !dirty.value && !busy.value) load();
});
defineExpose({ save, canSave, dirty, busy });
</script>
<template>
  <section class="procurement-bridge" aria-label="采购对接" :aria-busy="loading || busy">
    <header><h3>采购对接</h3><div><button type="button" class="secondary-button" :disabled="busy || dirty || loading" @click="load">刷新状态</button><button v-if="dirty" type="button" class="secondary-button" :disabled="busy" @click="discard">放弃本次修改</button></div></header>
    <p v-if="error" role="alert" class="bridge-error">{{ error }}</p><p v-if="loading && !item" role="status">正在读取采购资料…</p>
    <template v-if="item && draft">
      <dl class="bridge-status"><div><dt>最新发布</dt><dd>{{ item.latestRelease ? `第 ${item.latestRelease.sourceRevision} 版 · ${label(item.latestRelease.action)}` : '未发布' }}</dd></div><div><dt>采购接入</dt><dd>{{ automatic ? automaticLabel : item.receipt ? label(item.receipt.status) : '未接入' }}<small v-if="item.progress">实际接入第 {{ item.progress.appliedSourceRevision }} 版</small></dd></div><div><dt>接单 / 接收</dt><dd>{{ label(item.intake?.intakeStatus || item.progress?.intakeStatus) }}</dd></div><div><dt>采购实际齐套</dt><dd>{{ item.progress?.actualKitted === true ? '已齐套' : item.progress?.actualKitted === false ? '未齐套' : '待核对' }}</dd></div></dl>
      <section v-if="automatic" aria-label="自动下发状态">
        <p role="status">自动下发：{{ automaticLabel }}<small v-if="item.automaticRelease.updatedAt">更新于 {{ time(item.automaticRelease.updatedAt) }}</small></p>
        <ul v-if="item.automaticRelease.issues?.length"><li v-for="(issue,index) in item.automaticRelease.issues" :key="index">{{ issue.sourceLineId ? source(issue.sourceLineId).itemName + '：' : '' }}{{ issue.message }}</li></ul>
        <p v-if="item.automaticRelease.lastError && !item.automaticRelease.issues?.length" role="alert" class="bridge-error">{{ item.automaticRelease.lastError }}</p>
        <p class="bridge-muted">确认拆单后自动下发。资料待补时可先保存，补齐后自动继续；采购回执到达后才显示已接入。</p>
      </section>
      <p v-else class="bridge-muted">自动下发能力尚未上线，请配套更新商务后端。拆单确认及资料保存仍可办理。</p>
      <p class="bridge-muted">采购状态只读展示，本订单的采购备料阶段由您独立完成确认。最近核对：{{ time(item.lastReconciledAt) }}</p>
      <p v-if="item.syncError" role="status" class="bridge-error">{{ item.syncError }}</p>
      <p v-for="(issue,index) in item.receipt?.issues || []" :key="index" class="bridge-error">{{ issue.message }}</p>
      <fieldset :disabled="!editable"><legend>发布资料</legend>
        <div class="bridge-fields"><label>我方公司<PlatformSearchSelect v-model="draft.companySubjectId" :options="companies.length ? companies.map(row => ({ value: String(row.id), label: row.companyName, searchText: `${row.pinyin || ''} ${row.pinyinInitials || ''}` })) : [{value:draft.companySubjectId,label:item.defaults.companyName || draft.companySubjectId}]" :disabled="!editable || !!item.latestRelease" aria-label="采购公司主体" /></label><label>需求日期<PlatformDateField id="procurement-document-date" v-model="draft.documentDate" name="documentDate" type="date" :disabled="!editable" aria-label="采购需求日期" /></label><label>包装方式<input v-model="draft.packagingMethod" maxlength="255" /></label><label>质保期限<input v-model="draft.warrantyPeriod" maxlength="100" /></label></div>
        <div ref="dateTable" class="bridge-scroll" tabindex="0" role="region" aria-label="采购执行明细"><table><thead><tr><th>采购</th><th>执行产品 / 数量</th><th>产品档案</th><th>要求交期</th><th>定制</th><th>确认依据</th></tr></thead><tbody><template v-for="(row,index) in draft.lines" :key="row.sourceLineId"><tr><td><input v-model="row.requiresProcurement" type="checkbox" :aria-label="`采购第${index+1}行`" /></td><td>{{ source(row.sourceLineId).itemName }}<small>{{ source(row.sourceLineId).itemCode || '无编码' }} · {{ source(row.sourceLineId).quantity }} {{ source(row.sourceLineId).unit }}</small></td><td><button type="button" class="secondary-button" :disabled="!editable || !row.requiresProcurement" @click="picker=row;query=source(row.sourceLineId).itemCode;findProducts()">{{ row.productArchiveId ? productLabel(row) : '选择产品档案' }}</button></td><td><PlatformDateField v-model="row.requestedDueDate" :id="`procurement-due-${index+1}`" name="requestedDueDate" type="date" :required="row.requiresProcurement" :invalid="row.requiresProcurement && !row.requestedDueDate" :disabled="!editable || !row.requiresProcurement" :aria-label="`第${index+1}行要求交期`" /></td><td><PlatformSearchSelect :model-value="row.isCustom === null ? '' : row.isCustom ? 'custom' : 'standard'" :options="[{value:'standard',label:'标准'},{value:'custom',label:'定制'}]" :disabled="!editable || !row.requiresProcurement" :aria-label="`第${index+1}行定制类型`" @update:model-value="row.isCustom=$event==='custom'?true:$event==='standard'?false:null" /></td><td><label><input v-model="row.productMatch.differencesConfirmed" type="checkbox" :disabled="!row.requiresProcurement" />确认名称、编码及单位差异</label><label><input v-model="row.productMatch.quantityConfirmed" type="checkbox" :disabled="!row.requiresProcurement" />确认数量口径</label><label><input v-model="row.productMatch.obsoleteConfirmed" type="checkbox" :disabled="!row.requiresProcurement" />确认使用淘汰产品</label></td></tr><tr v-if="row.requiresProcurement"><td></td><td colspan="5"><details><summary>补充采购要求</summary><div class="bridge-fields"><label v-for="[key,title] in fields" :key="key">{{ title }}<input v-model="row[key]" :maxlength="key==='note'||key==='customizationContent'?2000:255" /></label></div></details></td></tr></template></tbody></table></div>
        <label class="bridge-note">采购说明<textarea v-model="draft.note" rows="2" maxlength="10000" /></label>
        <details v-if="item.availableAttachments?.length"><summary>共享原件（{{ draft.attachments.length }}）</summary><div v-for="file in item.availableAttachments" :key="file.attachmentId" class="bridge-file"><label><input type="checkbox" :checked="draft.attachments.some(row=>row.attachmentId===file.attachmentId)" @change="toggleAttachment(file,$event.target.checked)" />{{ file.filename }}</label><template v-for="attachment in draft.attachments.filter(row=>row.attachmentId===file.attachmentId)" :key="attachment.attachmentId"><PlatformSearchSelect v-model="attachment.purpose" :options="[{value:'sales_task',label:'销售任务单'},{value:'sales_contract',label:'销售合同'},{value:'drawing',label:'图纸'},{value:'supplement',label:'补充资料'}]" :disabled="!editable" :aria-label="`${file.filename}用途`"/><details><summary>关联执行行（不选则为整单）</summary><label v-for="line in draft.lines.filter(row=>row.requiresProcurement)" :key="line.sourceLineId"><input v-model="attachment.sourceLineIds" type="checkbox" :value="line.sourceLineId"/>{{source(line.sourceLineId).itemName}}</label></details></template></div></details>
      </fieldset>
      <div v-if="item.canPublish" class="bridge-actions"><button v-if="item.currentReturn && !item.currentReturn.splitReset" type="button" class="primary-button" :disabled="!editable || dirty || !item.preparation" @click="openAction('upsert')">处理后重新提交</button><span v-if="item.automaticRelease?.state === 'waiting_split_confirmation'" class="bridge-muted">请在拆单节点填写处理说明并完成确认。</span><button v-if="item.latestRelease?.action==='upsert'" type="button" class="secondary-button" :disabled="!editable || dirty" @click="openAction('withdraw')">撤回采购需求</button><button v-if="automatic && item.automaticRelease.canRetry" type="button" class="secondary-button" :disabled="!editable || dirty" @click="retryPublication">重试自动下发</button><span v-if="dirty" class="bridge-muted">请先点击底部保存</span></div>
      <details v-if="item.progress?.lines?.length"><summary>采购执行进度</summary><div class="bridge-scroll"><table><thead><tr><th>产品</th><th>需求数量</th><th>预采购待制单</th><th>已制单</th><th>已下单</th><th>合格到货</th><th>齐套</th><th>关联采购单</th></tr></thead><tbody><tr v-for="line in item.progress.lines" :key="line.sourceLineId"><td>{{ line.itemName }}</td><td>{{ line.demandQuantity }}</td><td>{{ line.prePurchasePendingQuantity ?? '待核对' }}</td><td>{{ line.madeOrderQuantity ?? '待核对' }}</td><td>{{ line.confirmedOrderQuantity ?? '待核对' }}</td><td>{{ line.qualifiedArrivalQuantity ?? '待核对' }}</td><td :title="line.kitReason">{{ line.actualKitted === null ? '待核对' : line.actualKitted ? '已齐套' : '未齐套' }}</td><td><a v-for="doc in line.purchases" :key="`${doc.purchaseId}-${doc.detailRef.lineId}`" :href="`/procurement-management/?purchase=${encodeURIComponent(doc.detailRef.lineId || doc.purchaseId)}&purchaseView=execution`" target="_blank" rel="noopener">{{ doc.number }} · {{ doc.contractStatus || doc.status }}</a></td></tr></tbody></table></div></details>
      <section v-if="history.length"><h4>采购退回与处理记录</h4><article v-for="row in history" :key="row.returnId" class="bridge-return"><strong>{{ label(row.status) }} · 第 {{ row.original.sourceRevision }} 版</strong><p>{{ row.original.return.reason }}</p><small>{{ row.original.operator?.name || row.original.operator?.userId }} · {{ time(row.original.occurredAt) }}</small><ul><li v-for="(issue,index) in row.original.return.issues" :key="index">{{ issue.sourceLineId ? source(issue.sourceLineId).itemName || issue.sourceLineId : '整单' }}：{{ issue.message }}</li></ul><p v-for="(event,index) in row.history" :key="index">{{ time(event.at) }} · {{ event.resolutionNote || label(event.action) }}</p><details><summary>原发布资料</summary><p>{{ row.originalRelease?.payload?.companyName }} · {{ row.originalRelease?.payload?.projectName }} · 合同 {{ row.originalRelease?.payload?.contractNumber || '未填写' }}</p><div class="bridge-scroll"><table><thead><tr><th>产品</th><th>数量</th><th>交期</th><th>定制要求</th></tr></thead><tbody><tr v-for="line in row.originalRelease?.payload?.lines || []" :key="line.sourceLineId"><td>{{line.itemName}}</td><td>{{line.quantity}} {{line.unit}}</td><td>{{line.requestedDueDate}}</td><td>{{line.customizationContent || (line.isCustom?'定制':'标准')}}</td></tr></tbody></table></div></details></article><div class="bridge-actions"><button class="secondary-button" :disabled="historyPage<=1" @click="pageHistory(-1)">上一页</button><span>{{ historyPage }} / {{ historyPages }}</span><button class="secondary-button" :disabled="historyPage>=historyPages" @click="pageHistory(1)">下一页</button></div></section>
    </template>
    <ModalDialog v-if="picker" title="选择采购产品档案" wide :busy="productLoading" :suspended="suspended" @close="picker=null"><form class="bridge-actions" @submit.prevent="findProducts"><input v-model="query" aria-label="产品名称或编码" placeholder="输入产品名称或编码" /><button class="primary-button" :disabled="productLoading">搜索</button></form><p class="bridge-muted">当前执行行：{{ source(picker.sourceLineId).itemName }} · {{ source(picker.sourceLineId).quantity }} {{ source(picker.sourceLineId).unit }}</p><div class="bridge-scroll"><table><thead><tr><th>编码</th><th>产品</th><th>单位</th><th>档案版本</th><th>操作</th></tr></thead><tbody><tr v-for="product in products" :key="product.productArchiveId"><td>{{ product.itemCode }}</td><td>{{ product.itemName }} {{ product.obsolete ? '（已淘汰）' : '' }}</td><td>{{ product.unit }}</td><td>{{ product.productArchiveRevision }}</td><td><button type="button" class="secondary-button" @click="chooseProduct(product)">选择</button></td></tr></tbody></table></div><p v-if="!products.length && !productLoading">没有可用产品档案</p></ModalDialog>
    <ModalDialog v-if="action" :title="action==='withdraw'?'撤回采购需求':item.currentReturn?'重新提交采购审批':'发布采购需求'" :busy="busy" :suspended="suspended" @close="action=''">
      <p>{{ action==='withdraw'?'采购已有接收或执行事实时，撤回将被拒绝并保留原任务。':'仅发布已保存的采购资料，采购端仍需独立审批及接收。' }}</p><label class="bridge-note">{{ action==='withdraw'?'撤回原因':'处理说明' }}<textarea v-model="reason" rows="3" maxlength="2000" :required="action==='withdraw'||!!item.currentReturn" /></label><p v-if="error" role="alert" class="bridge-error">{{ error }}</p><template #footer><button type="button" class="secondary-button" :disabled="busy" @click="action=''">取消</button><button type="button" class="primary-button" :disabled="busy" @click="publish">{{ busy?'处理中…':'确认提交' }}</button></template>
    </ModalDialog>
  </section>
</template>
<style scoped>
.procurement-bridge{margin-top:16px;color:#334155;font-size:13px}.procurement-bridge header,.bridge-actions{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}.procurement-bridge h3,.procurement-bridge h4{font-size:14px;font-weight:600}.procurement-bridge header>div{display:flex;gap:8px}.bridge-status,.bridge-fields{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:12px 0}.bridge-status{background:#f8fafc;padding:12px;border-radius:6px}.bridge-status dt,.bridge-muted,small{color:#64748b;font-size:12px}.bridge-status dd{margin-top:4px}.procurement-bridge fieldset{border-top:1px solid #e2e8f0;padding-top:8px;margin-top:12px;min-width:0}.procurement-bridge legend{font-weight:600}.bridge-fields label,.bridge-note{display:flex;flex-direction:column;gap:6px}.procurement-bridge input:not([type=checkbox]),.procurement-bridge textarea{border:1px solid #cbd5e1;border-radius:5px;padding:7px;min-width:0;width:100%;background:white}.procurement-bridge input[type=checkbox]{accent-color:#2563eb;width:15px;height:15px;vertical-align:middle;margin-right:5px}.bridge-scroll{overflow:auto;margin:10px 0}.procurement-bridge table{width:100%;border-collapse:collapse;white-space:nowrap;text-align:left}.procurement-bridge th{background:#f8fafc;font-weight:500}.procurement-bridge td,.procurement-bridge th{padding:8px;border-bottom:1px solid #e2e8f0}.procurement-bridge td label,.procurement-bridge small,.procurement-bridge td span{display:block}.procurement-bridge td label{font-size:12px;line-height:24px}.procurement-bridge summary{cursor:pointer;padding:8px 0}.bridge-note,.bridge-actions{margin:12px 0}.bridge-actions input{flex:1}.bridge-file{display:block;padding:6px}.bridge-error{color:#b91c1c;padding:8px 0}.bridge-return{border-top:1px solid #e2e8f0;padding:12px 0}.bridge-return pre{white-space:pre-wrap;max-height:300px;overflow:auto}.bridge-return p{margin:5px 0}.procurement-bridge :disabled{opacity:.6}
</style>
