<script setup>
import { computed, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import PlatformDetailDrawer from '@platform-ui/PlatformDetailDrawer.vue';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';
import { apiGet, apiPost } from '@/api';
import { LOGIN_SESSION_CHANGE_EVENT, loadLoginSession } from '@/session';
import { homeTaskCreatedTime } from './crm-home_web.js';

const props = defineProps({ opportunityId: { type: String, required: true }, requestId: String, embedded: Boolean, readOnly: Boolean });
const emit = defineEmits(['close', 'changed', 'busy-change', 'dirty-change']);
const endpoint = computed(() => `/api/crm/special-prices/opportunity/${encodeURIComponent(props.opportunityId)}`);
const actorId = String(loadLoginSession()?.userId || '');
const titleId = useId();
const names = { pending: '待审批', approved: '已生效', rejected: '已驳回', withdrawn: '已撤回' };
const formatter = new Intl.NumberFormat('zh-CN', { style: 'currency', currency: 'CNY' });
const money = cents => cents == null ? '—' : formatter.format(cents / 100);
const decimal = cents => cents == null ? '' : (cents / 100).toFixed(2);
const data = ref(null), busy = ref(false), error = ref(''), confirmAction = ref(null);
const selectedRequest = ref(props.requestId || ''), mode = ref('products');
const prices = ref({}), total = ref({ budget: '', price: '' }), note = ref('');
const approvedPrices = ref([]), reviewNote = ref('');
let sequence = 0;

const plan = computed(() => data.value?.plan);
const request = computed(() => data.value?.requests.find(item => item.id === selectedRequest.value));
const latestPrices = computed(() => request.value?.decisions.findLast(entry => entry.prices)?.prices || []);
const availableProducts = computed(() => (plan.value?.products || []).filter(item => item.quantity > 0 && item.price !== null));
const canApply = computed(() => !props.readOnly && !selectedRequest.value && data.value?.canRequest
  && !data.value.requests.some(item => item.status === 'pending'));
const formReady = computed(() => canApply.value && plan.value?.hasSolution && plan.value.total !== null
  && data.value.workflow.length > 0 && data.value.workflow.every(item => item.active));
const defaultMode = computed(() => availableProducts.value.length ? 'products' : 'total');
const defaultApproved = computed(() => (latestPrices.value.length ? latestPrices.value : request.value?.items.map(item => item.requested) || []).map(decimal));
const dirty = computed(() => request.value?.canReview
  ? Boolean(reviewNote.value || approvedPrices.value.some((value, index) => value !== defaultApproved.value[index]))
  : formReady.value && Boolean(note.value || Object.keys(prices.value).length || mode.value !== defaultMode.value
    || total.value.price || total.value.budget !== decimal(plan.value.total)));

function resetInputs() {
  prices.value = {};
  total.value = { budget: decimal(plan.value?.total), price: '' };
  note.value = '';
  mode.value = defaultMode.value;
  approvedPrices.value = [...defaultApproved.value];
  reviewNote.value = '';
}
async function load(preferred = selectedRequest.value, autoSelect = false) {
  const token = ++sequence;
  const result = await apiGet(endpoint.value);
  if (token !== sequence) return;
  if (result.actorId !== actorId) throw new Error('特价申请与当前登录身份不匹配');
  data.value = result;
  selectedRequest.value = preferred || (!props.readOnly && autoSelect ? result.requests.find(item => item.status === 'pending')?.id || '' : '');
  resetInputs();
}
async function run(operation) {
  if (busy.value) return;
  const current = sequence;
  busy.value = true;
  error.value = '';
  try { await operation(); }
  catch (failure) {
    if (sequence <= current + 1) error.value = failure?.status === 404 && !data.value
      ? '特价申请接口暂未上线' : failure?.message || '特价申请操作失败';
  } finally { busy.value = false; }
}
function setProduct(item, checked) {
  if (checked) prices.value[item.id] = { budget: decimal(item.price), price: '' };
  else delete prices.value[item.id];
}
function changeView(id) {
  const change = () => { selectedRequest.value = id; error.value = ''; resetInputs(); };
  if (dirty.value) confirmAction.value = change;
  else change();
}
function retry() {
  const reload = () => run(() => load(selectedRequest.value, !data.value));
  if (dirty.value) confirmAction.value = reload;
  else void reload();
}
function close() {
  if (busy.value) return;
  if (dirty.value) confirmAction.value = () => emit('close');
  else emit('close');
}
function confirm() {
  const operation = confirmAction.value;
  confirmAction.value = null;
  operation?.();
}
function submit() {
  if (!formReady.value) return;
  const items = mode.value === 'total' ? [total.value] : availableProducts.value
    .filter(item => Object.hasOwn(prices.value, item.id)).map(item => ({ id: item.id, ...prices.value[item.id] }));
  if (!items.length || items.some(item => !item.price.trim() || !item.budget.trim())) {
    error.value = '请选择申请项，并填写预算报价和拟申请特价';
    return;
  }
  void run(async () => {
    const current = sequence;
    const result = await apiPost(`${endpoint.value}/submit`, {
      mode: mode.value, items, note: note.value, revision: plan.value.revision, flowRevision: data.value.flowRevision,
    });
    if (current !== sequence) return;
    applyResult(result);
    await load(result.request.id);
  });
}
function applyResult(result) {
  if (result.actorId !== actorId) throw new Error('特价申请与当前登录身份不匹配');
  const history = data.value.requests.filter(item => item.id !== result.request.id);
  data.value = { ...data.value, requests: [result.request, ...history] };
  selectedRequest.value = result.request.id;
  resetInputs();
  emit('changed', result.item);
}
function review(action) {
  void run(async () => {
    const current = sequence;
    const result = await apiPost(`${endpoint.value}/${action === 'withdraw' ? 'withdraw' : 'review'}`, {
      requestId: request.value.id, step: request.value.decisions.length, decision: action,
      prices: approvedPrices.value, note: reviewNote.value,
    });
    if (current !== sequence) return;
    applyResult(result);
    await load(result.request.id);
  });
}

watch(busy, value => emit('busy-change', value), { flush: 'sync' });
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
function sessionChanged(event) {
  if (String(event.detail?.session?.userId || '') === actorId) return;
  sequence += 2;
  data.value = null;
  emit('close');
}
onMounted(() => window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, sessionChanged));
void run(() => load(selectedRequest.value, true));
onBeforeUnmount(() => {
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, sessionChanged);
  sequence += 2;
  emit('busy-change', false);
  emit('dirty-change', false);
});
</script>

<template>
  <component :is="embedded ? 'div' : PlatformDetailDrawer" :open="embedded ? undefined : true"
    :labelled-by="embedded ? undefined : titleId" :suspended="!!confirmAction"
    :close-on-backdrop="!busy" :close-on-escape="!busy" @close="close">
    <div class="price-panel" :class="{ 'crm-special-price-drawer-content': !embedded }" :aria-busy="busy">
      <header v-if="!embedded" class="price-header">
        <h2 :id="titleId">{{ readOnly ? '当前方案' : '特价申请' }}</h2>
        <button type="button" :disabled="busy" aria-label="关闭特价申请" @click="close">关闭</button>
      </header>
      <div class="price-content">
        <p v-if="error" role="alert" class="price-error">{{ error }}</p>
        <p v-if="busy && !data" role="status">正在读取特价申请…</p>
        <button v-if="error && !data" type="button" :disabled="busy" @click="retry">重试</button>
        <template v-if="data">
          <p class="price-context">{{ [data.opportunity.name, plan?.name, data.opportunity.stage].filter(Boolean).join(' · ') }}</p>
          <p v-if="data.planError" role="alert" class="price-error">{{ data.planError }} <button type="button" :disabled="busy" @click="retry">重试</button></p>
          <dl v-if="plan?.hasSolution" class="price-summary">
            <div><dt>当前方案总价</dt><dd>{{ money(plan.total) }}</dd></div>
            <div><dt>成本合计</dt><dd>{{ money(plan.totalCost) }}</dd></div>
            <template v-if="plan.specialPricing && !plan.specialPricing.sourceChanged">
              <div v-if="plan.specialPricing.totalRequestId"><dt>整单特价调整</dt><dd>{{ money(plan.specialPricing.totalAdjustment) }}</dd></div>
              <div><dt>方案毛利润</dt><dd>{{ money(plan.totalCost === null ? null : plan.total - plan.totalCost) }}</dd></div>
              <div><dt>特价提成</dt><dd>待确认规则</dd></div>
            </template>
          </dl>
          <p v-if="plan?.specialPricing?.sourceChanged">商城方案已有新版本。CRM 前次核准总价为 {{ money(plan.specialPricing.total) }}。</p>
          <label v-if="data.requests.length && !embedded" class="price-select">申请记录
            <select :value="selectedRequest" :disabled="busy" @change="changeView($event.target.value); $event.target.value = selectedRequest">
              <option value="">{{ data.canRequest && !readOnly ? '当前方案 / 新申请' : '当前方案' }}</option>
              <option v-for="item in data.requests" :key="item.id" :value="item.id">{{ homeTaskCreatedTime(item.createdAt) }} · {{ names[item.status] }}</option>
            </select>
          </label>
          <template v-if="request">
            <h3>{{ request.mode === 'total' ? '方案总价申请' : '产品特价申请' }} · {{ names[request.status] }}</h3>
            <p>{{ request.applicantName }} · {{ homeTaskCreatedTime(request.createdAt) }}</p>
            <p v-if="request.note" class="price-note-text">{{ request.note }}</p>
            <div class="price-table" tabindex="0" aria-label="特价申请项">
              <table><thead><tr><th>申请项</th><th>方案原价</th><th>预算报价</th><th>拟申请特价</th><th>{{ request.canReview ? '本级核准价（元）' : '最近核准价' }}</th></tr></thead>
                <tbody><tr v-for="(item, index) in request.items" :key="item.id ?? index"><td>{{ [item.name, item.model].filter(Boolean).join(' / ') }}</td>
                  <td>{{ money(item.previous) }}</td><td>{{ money(item.budget) }}</td><td>{{ money(item.requested) }}</td>
                  <td><input v-if="request.canReview" v-model="approvedPrices[index]" inputmode="decimal" :aria-label="`${item.name}核准价`" :disabled="busy" />
                    <template v-else>{{ money(latestPrices[index]) }}</template></td></tr></tbody>
              </table>
            </div>
            <ol aria-label="审批记录" class="price-flow">
              <li v-for="(reviewer, index) in request.reviewers" :key="reviewer.id">
                {{ reviewer.name }} · {{ request.decisions[index] ? request.decisions[index].decision === 'approve' ? '同意' : '驳回' : request.status === 'pending' ? index === request.decisions.length ? '待处理' : '未到达' : '未执行' }}
                <template v-if="request.decisions[index]"> · {{ homeTaskCreatedTime(request.decisions[index].time) }}
                  <span v-if="request.decisions[index].prices"> · {{ request.decisions[index].prices.map(money).join(' / ') }}</span>
                  <p v-if="request.decisions[index].note" class="price-note-text">{{ request.decisions[index].note }}</p>
                </template>
              </li>
            </ol>
            <label v-if="request.canReview" class="price-field">审批意见<textarea v-model="reviewNote" maxlength="2000" rows="2" placeholder="驳回时请填写原因" :disabled="busy" /></label>
          </template>
          <p v-else-if="selectedRequest" role="status">当前账号无法查看这条申请。</p>
          <template v-else-if="formReady">
            <div class="price-controls">
              <label><input v-model="mode" type="radio" :name="`${titleId}-mode`" value="products" :disabled="busy || !availableProducts.length" />按产品小计</label>
              <label><input v-model="mode" type="radio" :name="`${titleId}-mode`" value="total" :disabled="busy" />按方案总价</label>
              <span>审批顺序 {{ data.workflow.map(item => item.name).join(' → ') }}</span>
            </div>
            <div class="price-table" tabindex="0" aria-label="方案价格表">
              <table v-if="mode === 'products'"><thead><tr><th>选择</th><th>产品 / 型号</th><th>数量</th><th>预算报价（元）</th><th>拟申请特价（元）</th></tr></thead>
                <tbody><tr v-for="item in plan.products" :key="item.id">
                  <td><input type="checkbox" :checked="!!prices[item.id]" :disabled="busy || item.quantity <= 0 || item.price === null" :aria-label="`选择 ${item.name}`" @change="setProduct(item, $event.target.checked)" /></td>
                  <td>{{ [item.name, item.model].filter(Boolean).join(' / ') }}</td><td>{{ item.quantity }}</td>
                  <td><input v-if="prices[item.id]" v-model="prices[item.id].budget" inputmode="decimal" :aria-label="`${item.name}预算报价`" :disabled="busy" /><template v-else>{{ money(item.price) }}</template></td>
                  <td><input v-if="prices[item.id]" v-model="prices[item.id].price" inputmode="decimal" :aria-label="`${item.name}拟申请特价`" :disabled="busy" /><template v-else>—</template></td></tr></tbody>
              </table>
              <table v-else><thead><tr><th>申请范围</th><th>预算报价（元）</th><th>拟申请特价（元）</th></tr></thead>
                <tbody><tr><td>方案总价</td><td><input v-model="total.budget" inputmode="decimal" aria-label="方案总价预算报价" :disabled="busy" /></td>
                  <td><input v-model="total.price" inputmode="decimal" aria-label="方案总价拟申请特价" :disabled="busy" /></td></tr></tbody>
              </table>
            </div>
            <label class="price-field">申请说明<textarea v-model="note" maxlength="2000" rows="2" :disabled="busy" /></label>
          </template>
          <template v-else>
            <p v-if="plan && !plan.hasSolution">当前商机暂无方案，请先完成方案登记。</p>
            <p v-else-if="canApply && plan?.total === null">当前方案缺少总报价，请补齐后申请。</p>
            <p v-else-if="canApply && plan && (!data.workflow.length || data.workflow.some(item => !item.active))">请在「设置 → 特价设置」配置有效的审批人。</p>
            <p v-else-if="data.requests.some(item => item.status === 'pending')">当前已有待审批的申请。</p>
            <div v-if="plan?.products.length" class="price-table" tabindex="0" aria-label="方案价格表">
              <table><thead><tr><th>产品 / 型号</th><th>数量</th><th>当前小计</th><th>备注</th></tr></thead>
                <tbody><tr v-for="item in plan.products" :key="item.id"><td>{{ [item.name, item.model].filter(Boolean).join(' / ') }}</td>
                  <td>{{ item.quantity }}</td><td>{{ money(item.price) }}</td><td>{{ item.remark || '—' }}</td></tr></tbody>
              </table>
            </div>
          </template>
        </template>
      </div>
      <footer v-if="!embedded || request?.canWithdraw || request?.canReview || formReady" class="price-actions">
        <button v-if="!embedded" type="button" :disabled="busy" @click="close">关闭</button>
        <button v-if="request?.canWithdraw" type="button" :disabled="busy" @click="review('withdraw')">撤回申请</button>
        <button v-if="request?.canReview" type="button" :disabled="busy" @click="review('reject')">驳回</button>
        <button v-if="request?.canReview" type="button" :disabled="busy" class="price-primary" @click="review('approve')">同意核准价</button>
        <button v-if="formReady" type="button" :disabled="busy" class="price-primary" @click="submit">提交申请</button>
      </footer>
    </div>
  </component>
  <PlatformUnsavedChangesDialog :open="!!confirmAction" @cancel="confirmAction = null" @confirm="confirm" />
</template>

<style scoped>
:global(.platform-detail-drawer-root:has(.crm-special-price-drawer-content)) { z-index:160; }
.price-panel { display:flex; flex:1; min-height:0; flex-direction:column; color:#0f172a; font-size:13px; }
.price-header,.price-actions { flex:none; display:flex; align-items:center; justify-content:space-between; gap:8px; padding:12px 16px; border-bottom:1px solid #e2e8f0; }
.price-actions { justify-content:flex-end; border-block:1px solid #e2e8f0 transparent; }
.price-header h2,.price-content h3 { font-size:15px; font-weight:650; }
.price-content { min-height:0; overflow:auto; padding:16px; display:flex; flex-direction:column; gap:12px; }
.price-context,.price-controls span { color:#475569; }
.price-error { color:#b91c1c; }
.price-summary,.price-controls,.price-select { display:flex; gap:12px; align-items:center; flex-wrap:wrap; }
.price-summary div { padding:6px 10px; background:#f8fafc; border:1px solid #e2e8f0; border-radius:6px; }
.price-summary dd { font-weight:650; }
.price-field { display:grid; gap:4px; }
.price-note-text { white-space:pre-wrap; overflow-wrap:anywhere; }
.price-flow { padding-left:1.5em; list-style:decimal; }
.price-flow li { margin-block:4px; }
.price-table { max-width:100%; overflow:auto; border:1px solid #e2e8f0; border-radius:6px; }
.price-table table { width:100%; text-align:left; border-collapse:collapse; }
.price-table th,.price-table td { padding:7px 9px; border-bottom:1px solid #e2e8f0; }
.price-table th { background:#f8fafc; white-space:nowrap; }
.price-table tr:last-child td { border-bottom:0; }
.price-content input:not([type]),.price-content select,.price-content textarea,.price-panel button { border:1px solid #cbd5e1; border-radius:6px; padding:5px 8px; }
.price-content input:not([type]) { width:106px; }
.price-controls label { display:flex; align-items:center; gap:5px; }
.price-panel button { background:white; }
.price-panel button.price-primary { color:white; background:#2563eb; border-color:#2563eb; }
.price-panel button:disabled { opacity:.55; }
</style>
