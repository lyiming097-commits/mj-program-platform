<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { Search, RefreshCw, X, History } from '@lucide/vue';
import { PlatformDetailDrawer } from '@platform-ui';
import { useProductArchiveApi } from '@/api';
const { apiGet, apiPost } = useProductArchiveApi();
import { useProductArchiveWorkspaceContext } from './ProductArchiveWorkspaceContext_web';
import ProductsTable from './PriceChangeProductsTable_web.vue';
import { approvalProductsPayload, CONFIG_STAGES, FLOW_STATUSES, flowChanges, flowPayload, PRICE_CHANGE_FIELDS, publicationInputPrices } from './priceChangeFlow.js';
import { loadPriceChangeProductQueue } from './priceChangeProductQueue.js';

const props = defineProps({ config: Object, disabled: Boolean, suspended: Boolean, refreshConfig: Function, draftsOnly: Boolean });
const emit = defineEmits(['dirty', 'busy', 'loading', 'overlay', 'open-flow']);
const context = useProductArchiveWorkspaceContext();
const approvalStages = CONFIG_STAGES.filter(item => item.key !== 'initiation');
const stage = ref(props.draftsOnly ? 'initiation' : approvalStages[0].key), status = ref(''), search = ref(''), searchInput = ref('');
const total = ref(0), rows = ref([]);
const loading = ref(false), writing = ref(false), error = ref(''), invalidInputs = ref(new Set());
const originals = new Map();
const inputResetVersions = ref(new Map());
const tabList = ref(null), searchField = ref(null);
const history = ref(null), historyItem = ref(null), historyLoading = ref(false), historyError = ref('');
const rejection = ref(null), rejectionError = ref('');
const instanceId = useId();
const historyTitleId = `price-stage-history-title-${instanceId}`;
const rejectTitleId = `price-stage-reject-title-${instanceId}`;
const historyProducts = computed(() => (historyItem.value?.products || []).map(item => ({ ...item, sourceChanged: false })));
let sequence = 0, historySequence = 0, timer, disposed = false;
const key = row => row.queueItemId || row.id;
const product = row => row.products[0];
const name = row => product(row).name || '产品';
const endpoint = suffix => context.archiveEndpoint(`/price-change-products/${suffix}`);
const snapshot = row => JSON.stringify(flowPayload(row));
const canEdit = row => row.canEdit || row.canEditApproval;
const remarkStage = row => row.canEdit && ['initiation', 'first'].includes(row.entryStage) ? row.entryStage
  : row.status === 'first' && (row.canApprove || row.canReject) ? 'first' : '';
const rowDirty = row => (originals.has(key(row)) && snapshot(row) !== originals.get(key(row)).snapshot)
  || PRICE_CHANGE_FIELDS.some(field => invalidInputs.value.has(`${product(row).productId}:${field.key}`));
const dirty = computed(() => rows.value.some(rowDirty) || Boolean(rejection.value?.comment.trim()));
const blocked = computed(() => props.disabled || writing.value || loading.value);
const products = computed(() => rows.value.map(row => ({ ...product(row), queue: row, queueItemId: key(row),
  inputResetVersion: inputResetVersions.value.get(key(row)) || 0,
  priceEditable: Boolean(canEdit(row)), recheckable: Boolean(row.canEdit), remarkStage: remarkStage(row) })));
const statuses = computed(() => ({ published: '已发布', ...(stage.value === 'second' ? { ignored: '已忽略' } : {}), superseded: '已被替代', rejected: '已退回', withdrawn: '已撤回' }));
const time = value => value ? new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '—';
watch(dirty, value => emit('dirty', value), { flush: 'sync', immediate: true });
watch(writing, value => emit('busy', value), { flush: 'sync', immediate: true });
watch(loading, value => emit('loading', value), { flush: 'sync', immediate: true });
watch(() => Boolean(history.value || rejection.value), value => emit('overlay', value), { flush: 'sync' });
function remember(row) { originals.set(key(row), { row: structuredClone(JSON.parse(JSON.stringify(row))), snapshot: snapshot(row) }); }
function discard() {
  rows.value = rows.value.map(row => originals.get(key(row))?.row || row).map(row => JSON.parse(JSON.stringify(row)));
  invalidInputs.value = new Set(); rejection.value = null;
}
function leave(action) { if (!blocked.value) context.requestNavigationWithDiscard(action); }
async function refresh() {
  clearTimeout(timer);
  const request = ++sequence; loading.value = true; error.value = '';
  const filters = { stage: stage.value, status: status.value, search: search.value.trim() };
  try {
    const result = await loadPriceChangeProductQueue(
      page => apiGet(endpoint(''), { ...filters, page }),
      () => !disposed && request === sequence,
    );
    if (!result || disposed || request !== sequence) return;
    originals.clear(); invalidInputs.value = new Set(); inputResetVersions.value = new Map();
    for (const row of result.items) remember(row);
    rows.value = result.items; total.value = result.total;
  } catch (cause) { if (!disposed && request === sequence) error.value = context.formatApiError(cause); }
  finally { if (!disposed && request === sequence) loading.value = false; }
}
function switchStage(next) {
  if (next === stage.value) return;
  leave(async () => {
    stage.value = next; status.value = ''; rows.value = []; total.value = 0;
    await refresh(); await nextTick(); tabList.value?.querySelector('[aria-selected="true"]')?.focus({ preventScroll: true });
  });
}
function navigateTabs(event) {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key) || blocked.value) return;
  event.preventDefault();
  const current = approvalStages.findIndex(item => item.key === stage.value);
  const last = approvalStages.length - 1;
  const index = event.key === 'Home' ? 0 : event.key === 'End' ? last
    : (current + (event.key === 'ArrowRight' ? 1 : -1) + approvalStages.length) % approvalStages.length;
  switchStage(approvalStages[index].key);
}
function filterStatus(event) {
  const value = event.target.value; event.target.value = status.value;
  leave(() => { status.value = value; void refresh(); });
}
function filterSearch(event) {
  searchInput.value = event.target.value;
  clearTimeout(timer);
  timer = setTimeout(() => {
    const value = searchInput.value;
    if (blocked.value) { searchInput.value = search.value; return; }
    leave(() => { search.value = value; void refresh(); });
  }, 250);
}
function fieldChange(item, change) {
  const row = item.queue, target = product(row);
  if (blocked.value || !canEdit(row) || !target.editableKeys?.includes(change.key)) return;
  target.after[change.key] = change.value;
  const next = new Set(invalidInputs.value), field = `${target.productId}:${change.key}`;
  change.invalid ? next.add(field) : next.delete(field); invalidInputs.value = next;
}
function noteChange(item, field, value) {
  if (blocked.value || !((remarkStage(item.queue) === 'initiation' && field === 'remark')
    || (remarkStage(item.queue) === 'first' && field === 'a0Remark'))) return;
  product(item.queue)[field] = value;
}
function resetPublication(row) {
  if (blocked.value || row.status !== 'second' || !canEdit(row)) return;
  const item = product(row), saved = originals.get(key(row))?.row;
  if (!saved) return;
  const prices = publicationInputPrices(saved);
  const numericKeys = PRICE_CHANGE_FIELDS.filter(field => field.type === 'number' && item.editableKeys?.includes(field.key)).map(field => field.key);
  for (const field of numericKeys) item.after[field] = prices[field] ?? '';
  const invalidKeys = new Set(numericKeys.map(field => `${item.productId}:${field}`));
  invalidInputs.value = new Set([...invalidInputs.value].filter(field => !invalidKeys.has(field)));
  inputResetVersions.value = new Map(inputResetVersions.value).set(key(row), (inputResetVersions.value.get(key(row)) || 0) + 1);
  error.value = '';
}
function validate(row) {
  const item = product(row);
  if (item.sourceChanged && !item.confirmSourceChange) throw new Error('正式价格或说明已变化，请先核对或退回发起人');
  for (const field of PRICE_CHANGE_FIELDS) {
    if (invalidInputs.value.has(`${item.productId}:${field.key}`)) throw new Error(`${field.label}须为有效数字，最多两位小数`);
    const value = pricePatch(row).priceInfo[field.key];
    if (field.type === 'number' && value !== '' && value != null
      && (!Number.isFinite(Number(value)) || Math.abs(Number(value)) > 999999999999.99 || Number(value) !== Number(Number(value).toFixed(2)))) throw new Error(`${field.label}须为有效数字，最多两位小数`);
  }
  if (String(item.remark || '').length > 2000 || String(item.a0Remark || '').length > 2000) throw new Error('备注最多填写2000个字');
}
function pricePatch(row) {
  const patch = approvalProductsPayload(row, originals.get(key(row)).row.products)[0];
  if (row.canEdit && product(row).confirmSourceChange) patch.confirmSourceChange = true;
  return patch;
}
function remainsInStage(row) {
  return row.queueStage === stage.value && (status.value ? row.status === status.value
    : ['draft', 'rejected', 'withdrawn', stage.value].includes(row.status));
}
async function act(row, action, comment = '') {
  if (blocked.value) return;
  error.value = ''; rejectionError.value = '';
  try {
    if (!['reject', 'withdraw', 'ignore'].includes(action)) validate(row);
    const patch = action === 'ignore' ? null : pricePatch(row);
    if (action === 'reject') patch.priceInfo = {};
    const data = { revision: row.revision, action, comment,
      ...(['save', 'approve', 'submit', 'reject'].includes(action) ? { product: patch } : {}),
      ...(action === 'submit' ? { settingsRevision: props.config.revision } : {}) };
    writing.value = true;
    const response = await apiPost(endpoint(`${key(row)}/actions/`), data);
    if (disposed) return;
    const updated = response.item || response.flow, index = rows.value.findIndex(item => key(item) === key(row));
    if (index < 0) return;
    if (remainsInStage(updated)) { remember(updated); rows.value.splice(index, 1, updated); }
    else { rows.value.splice(index, 1); originals.delete(key(row)); total.value = Math.max(0, total.value - 1); }
    invalidInputs.value = new Set([...invalidInputs.value].filter(field => !field.startsWith(`${product(row).productId}:`)));
    rejection.value = null;
    // Recheck the queue after its last displayed application leaves this stage.
    if (!rows.value.length) await refresh();
  } catch (cause) {
    if (!disposed) {
      if (rejection.value) rejectionError.value = context.formatApiError(cause);
      else error.value = context.formatApiError(cause);
    }
  } finally { if (!disposed) writing.value = false; }
}
async function confirmAction(row, action) {
  if (blocked.value) return;
  if (action === 'reject') { rejection.value = { row, comment: '' }; rejectionError.value = ''; return; }
  try { if (!['withdraw', 'ignore'].includes(action)) validate(row); }
  catch (cause) { error.value = context.formatApiError(cause); return; }
  if (action === 'submit' && props.refreshConfig) {
    writing.value = true;
    try { if (!await props.refreshConfig()) return; }
    catch (cause) { error.value = context.formatApiError(cause); return; }
    finally { writing.value = false; }
    if (disposed) return;
  }
  const label = action === 'submit' ? '确认提交' : action === 'ignore' ? '忽略修改' : action === 'withdraw' ? '撤回申请' : row.status === 'second' ? '价格发布' : '确认A0价格';
  const submitTarget = row.entryStage === 'initiation' ? '价格审核' : '价格发布';
  const submitEffect = row.entryStage === 'first' ? '本次提交即完成价格审核，发布人员确认后生效。'
    : row.entryStage === 'second' ? '进入待价格发布，点击“价格发布”后生效。' : '';
  context.askConfirm({ title: label, message: action === 'submit' ? `确认将${name(row)}提交到${submitTarget}？${submitEffect}`
    : action === 'ignore' ? `确认忽略${name(row)}的本次修改？申请将结束，正式产品价格保持不变。`
      : action === 'withdraw' ? `确认撤回${name(row)}的申请？未提交的修改将被放弃。`
      : row.status === 'second' ? `确认将${name(row)}的修改发布到正式档案？旧版本将退出待办。` : `确认${name(row)}的A0价格并交给价格发布人员？`,
    confirmText: label, cancelText: '取消', tone: 'primary', manageFocus: true, action: () => act(row, action) });
}
function recheck(item) {
  if (blocked.value || !item.queue.canEdit) return;
  context.askConfirm({ title: '确认已核对最新正式内容', message: '确认后采用最新正式内容作为基准，保留本次填写的修改值。', confirmText: '确认核对', cancelText: '继续核对', manageFocus: true,
    action: () => {
      const target = product(item.queue), changes = flowChanges(target);
      const edits = pricePatch(item.queue).priceInfo;
      target.before = { ...target.current }; target.after = { ...target.current, ...changes, ...edits };
      target.sourceChanged = false; target.confirmSourceChange = true;
    } });
}
function closeRejection() {
  if (writing.value || context.confirmDialog.open) return;
  if (!rejection.value?.comment.trim()) { rejection.value = null; return; }
  context.askConfirm({ title: '是否放弃修改', message: '尚未提交的退回原因将被放弃。', confirmText: '确认放弃', cancelText: '继续编辑', tone: 'danger', manageFocus: true, action: () => { rejection.value = null; } });
}
function reject() {
  if (!rejection.value?.comment.trim()) { rejectionError.value = '请填写退回原因'; return; }
  void act(rejection.value.row, 'reject', rejection.value.comment);
}
async function selectHistory(source) {
  if (source.canView === false) return;
  const request = ++historySequence; historyLoading.value = true; historyError.value = '';
  try {
    const result = await apiGet(endpoint(`${source.id}/`));
    if (disposed || request !== historySequence || !history.value) return;
    historyItem.value = result.item || result.flow;
  } catch (cause) { if (!disposed && request === historySequence) historyError.value = context.formatApiError(cause); }
  finally { if (!disposed && request === historySequence) historyLoading.value = false; }
}
function showHistory(row) {
  if (blocked.value) return;
  history.value = JSON.parse(JSON.stringify(row)); historyItem.value = null;
  void selectHistory({ id: key(row) });
}
function closeHistory() { if (!context.confirmDialog.open) { historySequence++; history.value = null; historyItem.value = null; historyLoading.value = false; } }
defineExpose({ refresh, discard, focusSearch: () => searchField.value?.focus({ preventScroll: true }) });
onMounted(refresh);
onBeforeUnmount(() => { disposed = true; sequence++; historySequence++; clearTimeout(timer); emit('dirty', false); emit('busy', false); emit('loading', false); emit('overlay', false); });
</script>

<template>
  <section class="pc-stage-workspace">
    <div class="pc-filters">
      <nav v-if="!draftsOnly" ref="tabList" class="pc-segments" role="tablist" aria-label="价格审批阶段" @keydown="navigateTabs">
        <button v-for="item in approvalStages" :id="`price-stage-tab-${item.key}`" :key="item.key" role="tab" :aria-selected="stage === item.key" aria-controls="price-stage-panel" :tabindex="stage === item.key ? 0 : -1" :class="{ active: stage === item.key }" :disabled="blocked" @click="switchStage(item.key)">{{ item.label }}</button>
      </nav>
      <label class="pc-search"><Search :size="16" /><input ref="searchField" :value="searchInput" type="search" aria-label="搜索阶段产品" placeholder="产品、型号、流程编号" :disabled="blocked" @input="filterSearch" /></label>
      <select :value="status" aria-label="筛选阶段状态" :disabled="blocked" @change="filterStatus"><option value="">待处理</option><option v-for="(label, value) in statuses" :key="value" :value="value">{{ label }}</option></select>
      <button class="pc-icon-button" aria-label="刷新阶段产品" :disabled="blocked" @click="leave(refresh)"><RefreshCw :size="16" /></button>
    </div>
    <p v-if="error" role="alert" class="pc-error">{{ error }}<button class="pc-link" :disabled="blocked" @click="leave(refresh)">重新加载核对</button></p>
    <div :id="draftsOnly ? undefined : 'price-stage-panel'" class="pc-stage-panel" :class="{ 'pc-stage-publication': stage === 'second' }" :role="draftsOnly ? undefined : 'tabpanel'" :aria-labelledby="draftsOnly ? undefined : `price-stage-tab-${stage}`" :aria-busy="loading">
      <ProductsTable :items="products" :stage="stage" label="价格阶段产品" :empty-text="loading ? '正在加载产品…' : '暂无产品'" :editable="true" :removable="false" :hide-unchanged-prices="!draftsOnly" :busy="blocked" :invalid-inputs="invalidInputs" @field-change="fieldChange($event.item, $event.change)" @remark-change="noteChange($event.item, $event.key, $event.value)" @recheck="recheck">
        <template #application-info="{ item }">
          <span class="pc-stage-source" :title="item.queue.number">{{ item.queue.number }}</span>
          <span class="pc-stage-source" :title="item.queue.initiatorName || item.queue.initiatorId">{{ item.queue.initiatorName || item.queue.initiatorId }}</span>
          <span class="pc-stage-source">{{ FLOW_STATUSES[item.queue.status] || item.queue.status }}</span>
          <button class="pc-link pc-source-button" :aria-label="`${item.name}申请记录`" :disabled="blocked" @click="showHistory(item.queue)"><History :size="12" aria-hidden="true" />申请记录 {{ item.queue.versionCount || 1 }}</button>
        </template>
        <template #actions="{ item }">
          <template v-if="stage === 'second' && item.queue.status === 'second'">
            <button v-if="item.queue.canApprove" type="button" class="pc-button primary pc-publication-action" :aria-label="`${item.name}价格发布`" :disabled="blocked || item.sourceChanged" @click="confirmAction(item.queue, 'approve')">价格发布</button>
            <button v-if="item.queue.canIgnore ?? item.queue.canReject" type="button" class="pc-button pc-publication-action" :aria-label="`${item.name}忽略修改`" :disabled="blocked || !item.queue.canIgnore" @click="confirmAction(item.queue, 'ignore')">忽略修改</button>
            <button v-if="canEdit(item.queue)" type="button" class="pc-button pc-publication-action" :aria-label="`${item.name}重置`" :disabled="blocked" @click="resetPublication(item.queue)">重置</button>
            <span v-if="!canEdit(item.queue) && !item.queue.canApprove && !(item.queue.canIgnore ?? item.queue.canReject)" class="pc-muted">—</span>
          </template>
          <template v-else>
          <button v-if="canEdit(item.queue)" class="pc-link" :aria-label="`${item.name}保存`" :disabled="blocked || !rowDirty(item.queue)" @click="act(item.queue, 'save')">保存</button>
          <button v-if="item.queue.canSubmit" class="pc-link" :aria-label="`${item.name}提交审批`" :disabled="blocked" @click="confirmAction(item.queue, 'submit')">提交</button>
          <button v-if="item.queue.canApprove" class="pc-link pc-stage-primary" :aria-label="`${item.name}${item.queue.status === 'second' ? '通过并发布' : '确认A0价格'}`" :disabled="blocked || item.sourceChanged" @click="confirmAction(item.queue, 'approve')">{{ item.queue.status === 'second' ? '发布' : '通过' }}</button>
          <button v-if="item.queue.canReject" class="pc-link danger" :aria-label="`${item.name}退回`" :disabled="blocked" @click="confirmAction(item.queue, 'reject')">退回</button>
          <button v-if="item.queue.canWithdraw" class="pc-link" :aria-label="`${item.name}撤回申请`" :disabled="blocked" @click="confirmAction(item.queue, 'withdraw')">撤回</button>
          <span v-if="!canEdit(item.queue) && !item.queue.canApprove && !item.queue.canReject && !item.queue.canWithdraw" class="pc-muted">—</span>
          </template>
        </template>
      </ProductsTable>
      <p v-if="loading" class="pc-stage-loading" role="status">正在加载产品…</p>
    </div>
    <footer class="pc-pagination"><span>共 {{ total }} 个产品</span><span v-if="dirty" class="pc-muted">未保存</span></footer>
    <PlatformDetailDrawer :open="Boolean(history)" :labelled-by="historyTitleId" :suspended="suspended || context.confirmDialog.open" :restore-focus-prevent-scroll="true" @close="closeHistory">
      <template v-if="history">
        <header class="pc-drawer-header pc-flow-drawer-header"><History :size="20" /><div class="pc-flow-heading"><h2 :id="historyTitleId">{{ name(history) }}申请记录</h2></div><button class="pc-icon-button" aria-label="关闭申请记录" @click="closeHistory"><X :size="20" /></button></header>
        <div class="pc-flow-content pc-stage-history-content">
          <table class="pc-table pc-stage-versions" aria-label="产品申请版本"><thead><tr><th scope="col">来源流程</th><th scope="col">发起人</th><th scope="col">阶段</th><th scope="col">状态</th><th scope="col">提交时间</th></tr></thead><tbody>
            <tr v-for="source in history.sources" :key="source.id" :aria-selected="key(historyItem || {}) === source.id">
              <td><button class="pc-link" :disabled="source.canView === false || historyLoading" @click="selectHistory(source)">{{ source.number }}</button></td><td>{{ source.initiatorName }}</td><td>{{ CONFIG_STAGES.find(item => item.key === source.stage)?.label || '—' }}</td><td>{{ source.status === 'superseded' ? FLOW_STATUSES.superseded : source.mergedIntoId ? '已归并' : FLOW_STATUSES[source.status] || source.status }}</td><td>{{ time(source.submittedAt) }}</td>
            </tr>
          </tbody></table>
          <p v-if="historyLoading" role="status" class="pc-muted">正在加载申请…</p>
          <ProductsTable v-if="historyItem" :items="historyProducts" :stage="historyItem.queueStage || 'second'" :editable="false" :busy="historyLoading" label="申请版本价格" />
          <ol v-if="historyItem?.events?.length" class="pc-history"><li v-for="(event, index) in historyItem.events" :key="index"><span>{{ event.action }}</span><small>{{ event.name || event.userId }} · {{ time(event.at) }}</small><p v-if="event.comment">{{ event.comment }}</p></li></ol>
        </div>
        <p v-if="historyError" role="alert" class="pc-error">{{ historyError }}</p>
        <footer class="pc-flow-footer"><button v-if="historyItem" class="pc-button" :disabled="historyLoading" @click="emit('open-flow', { id: historyItem.flowId, trigger: $event.currentTarget }); closeHistory()">查看来源流程</button><button class="pc-button" @click="closeHistory">关闭</button></footer>
      </template>
    </PlatformDetailDrawer>
    <PlatformDetailDrawer :open="Boolean(rejection)" :labelled-by="rejectTitleId" :suspended="suspended || context.confirmDialog.open" :close-on-backdrop="!writing" :close-on-escape="!writing" :restore-focus-prevent-scroll="true" @close="closeRejection">
      <template v-if="rejection">
        <header class="pc-drawer-header pc-stage-reject-header"><h2 :id="rejectTitleId">退回产品</h2><button class="pc-icon-button" aria-label="关闭退回产品" :disabled="writing" @click="closeRejection"><X :size="20" /></button></header>
        <div class="pc-stage-reject-content"><strong>{{ name(rejection.row) }}</strong><p v-if="Object.keys(pricePatch(rejection.row).priceInfo).length" class="pc-muted">退回后将放弃本次未提交的价格修改。</p><label class="pc-opinion">退回原因<textarea v-model="rejection.comment" rows="4" maxlength="2000" :disabled="writing" /></label></div>
        <p v-if="rejectionError" role="alert" class="pc-error">{{ rejectionError }}</p>
        <footer class="pc-flow-footer"><button class="pc-button" :disabled="writing" @click="closeRejection">取消</button><button class="pc-button danger" :disabled="writing" @click="reject">确认退回</button></footer>
      </template>
    </PlatformDetailDrawer>
  </section>
</template>

<style scoped>
.pc-stage-workspace { display: flex; flex: 1; flex-direction: column; min-width: 0; min-height: 0; overflow: hidden; }
.pc-stage-panel { display: flex; flex: 1; flex-direction: column; min-width: 0; min-height: 0; }
.pc-stage-panel > :deep(.price-change-products-scroll) { flex: 1; max-height: none; border-radius: 0; --price-operation-width: 84px; }
.pc-stage-publication > :deep(.price-change-products-scroll) { --price-operation-width: 192px; }
.pc-stage-source { display: block; color: var(--pc-muted); font-size: 11px; line-height: 1.5; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pc-source-button { display: inline-flex; align-items: center; gap: 4px; align-self: flex-start; font-size: 11px; white-space: nowrap; }
.pc-stage-primary { font-weight: 600; }
.pc-stage-workspace :deep(.price-change-row-actions) { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); justify-items: center; gap: 4px; }
.pc-stage-workspace :deep(.price-change-row-actions .price-change-conflict) { grid-column: 1 / -1; }
.pc-stage-workspace :deep(.price-change-row-actions button) { min-height: 26px; }
.pc-stage-publication :deep(.price-change-row-actions) { grid-template-columns: repeat(3, max-content); justify-content: center; }
.pc-stage-publication :deep(.price-change-row-actions button) { white-space: nowrap; }
.pc-publication-action { padding-inline: 7px; font-size: 12px; }
.pc-stage-loading { padding: 8px 12px; font-size: 12px; color: var(--pc-muted); }
.pc-stage-history-content { display: flex; flex-direction: column; gap: 16px; }
.pc-stage-versions { min-width: 0; }
.pc-stage-versions tr[aria-selected='true'] td { background: var(--pc-primary-soft); }
.pc-stage-reject-header { justify-content: space-between; }
.pc-stage-reject-content { padding: 20px; display: flex; flex-direction: column; gap: 16px; }
.pc-stage-reject-content p { margin: 0; }
</style>
