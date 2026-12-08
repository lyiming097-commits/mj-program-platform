<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { RefreshCw } from '@lucide/vue';
import { apiGet, apiPut } from '@/api';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';

const props = defineProps({
  actorId: { type: [String, Number], default: '' },
  approvalOnly: Boolean,
  approvalTarget: { type: Object, default: null },
});
const emit = defineEmits(['dirty-change', 'busy-change', 'changed']);

const path = '/api/crm/workbench-borrowing';
const sizes = [['compact', '紧凑'], ['standard', '标准'], ['large', '宽松']];
const types = { extension: '延期申请', writeOff: '个人承担冲销' };
const statuses = { pending: '待审批', approved: '已批准', rejected: '已驳回', withdrawn: '已撤回' };
const orderStatuses = { open: '未归还', returned: '已归还', writtenOff: '已冲销' };
const titles = {
  create: '登记借用', setPayment: '更新客户已付款', return: '确认归还', ...types,
  review: '审批申请', withdraw: '撤回申请',
};
const submitLabels = {
  create: '保存借用', setPayment: '保存付款', return: '确定已归还',
  extension: '提交申请', writeOff: '提交申请', withdraw: '确定撤回',
};
const currency = new Intl.NumberFormat('zh-CN', { style: 'currency', currency: 'CNY' });
const shanghaiDay = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai', dateStyle: 'short' });
const shanghaiTime = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit',
});

const view = ref(null);
const query = ref('');
const selectedId = ref(null);
const includeClosed = ref(false);
const draft = ref(null);
const confirmDiscard = ref(false);
const formHeading = ref(null);
const loading = ref(false);
const saving = ref(false);
const readError = ref('');
const formError = ref('');
const notice = ref('');
const size = ref('compact');
const adaptive = ref(true);
let requestSequence = 0;
let generation = 0;
let focusTimer;
let dayTimer;
let formTrigger, afterDiscard;

const actor = computed(() => String(props.actorId || view.value?.actorId || ''));
const preferenceKey = computed(() => 'crm-workbench-borrowing-layout:' + actor.value);
const orders = computed(() => view.value?.orders || []);
const openCount = computed(() => orders.value.filter(order => order.status === 'open').length);
const closedCount = computed(() => orders.value.length - openCount.value);
const dirty = computed(() => Boolean(draft.value?.dirty));
const draftOrder = computed(() => orders.value.find(order => order.id === draft.value?.id));
const tableLabel = computed(() => {
  if (props.approvalOnly) return '待审批借用申请';
  return includeClosed.value ? '借用订单' : '未归还借用订单';
});

function normalized(value) {
  return String(value ?? '').normalize('NFKC').trim().toLowerCase();
}
const filteredOrders = computed(() => {
  const terms = normalized(query.value).split(/\s+/).filter(Boolean);
  return orders.value.filter(order => {
    if (props.approvalOnly ? !order.pending?.canReview : !includeClosed.value && order.status !== 'open') return false;
    const text = normalized([order.no, order.title, order.customer, order.ownerName].join(' '));
    return terms.every(term => text.includes(term));
  }).sort((first, second) => {
    if (first.status !== second.status && (first.status === 'open' || second.status === 'open')) {
      return first.status === 'open' ? -1 : 1;
    }
    return (first.daysRemaining ?? Infinity) - (second.daysRemaining ?? Infinity) ||
      String(first.no).localeCompare(String(second.no), 'zh-CN', { numeric: true });
  });
});
const selected = computed(() => {
  if (props.approvalTarget) {
    const { orderId, requestId } = props.approvalTarget;
    return orders.value.find(order => order.id === orderId && order.history?.some(item => item.id === requestId));
  }
  if (draftOrder.value) return draftOrder.value;
  const match = filteredOrders.value.find(order => order.id === selectedId.value);
  if (match) return match;
  if (!props.approvalOnly && !query.value) {
    const closed = orders.value.find(order => order.id === selectedId.value && order.status !== 'open');
    if (closed) return closed;
  }
  return filteredOrders.value[0];
});
const showDetail = computed(() => Boolean(selected.value && draft.value?.mode !== 'create'));
const requestHistory = computed(() => {
  const order = selected.value;
  const rows = order?.history || [];
  if (props.approvalTarget) return rows.filter(item => item.id === props.approvalTarget.requestId);
  return order?.pending ? [order.pending, ...rows.filter(item => item.id !== order.pending.id)] : rows;
});
const staleDraft = computed(() => {
  const state = draft.value;
  if (!state || state.mode === 'create') return false;
  const order = draftOrder.value;
  if (!order || order.revision !== state.revision) return true;
  if (state.mode === 'review' || state.mode === 'withdraw') {
    return order.pending?.id !== state.requestId || !order.pending[state.mode === 'review' ? 'canReview' : 'canWithdraw'];
  }
  if (state.mode === 'setPayment') return !order.canSetPayment;
  if (state.mode === 'return') return !order.canReturn;
  return !order.canApply || Boolean(order.pending);
});
const warning = computed(() => ({
  return: '确认客户已归还借用物品？确认后，该订单会移出未归还清单。',
  writeOff: `申请冲销 ${money(draftOrder.value?.balance)}，批准后计入负责人的个人销售费用。`,
  withdraw: '确认撤回这笔申请？撤回后可重新发起申请。',
}[draft.value?.mode]));
const fields = {
  create: [
    { key: 'no', label: '订单编号', max: 120 },
    { key: 'customer', label: '客户名称', max: 240 },
    { key: 'title', label: '项目名称', max: 240 },
    { key: 'dueDate', label: '到期日', type: 'date' },
    { key: 'orderAmount', label: '订单金额（元）', type: 'number' },
    { key: 'a1Amount', label: '实际 A1 合计（元）', type: 'number' },
    { key: 'paidAmount', label: '客户已付款（元）', type: 'number' },
  ],
  setPayment: [{ key: 'paidAmount', label: '客户已付款合计（元）', type: 'number' }],
  extension: [
    { key: 'requestedDate', label: '新到期日', type: 'date' },
    { key: 'reason', label: '申请原因', multiline: true },
  ],
  writeOff: [{ key: 'reason', label: '申请原因', multiline: true }],
  review: [{ key: 'note', label: '审批意见', multiline: true, optional: true }],
};

function money(value) {
  return Number.isFinite(value) ? currency.format(value) : '—';
}
function dateBadge(order) {
  if (order.status !== 'open') return { text: orderStatuses[order.status] || '—', tone: 'closed' };
  const days = order.daysRemaining;
  if (!Number.isFinite(days)) return { text: '日期缺失', tone: 'closed' };
  if (days < 0) return { text: `逾期 ${-days} 天`, tone: 'late' };
  if (days === 0) return { text: '今日到期', tone: 'late' };
  if (days <= 14) return { text: `剩 ${days} 天 · 提醒收回`, tone: 'soon' };
  return null;
}
function timeLabel(value) {
  if (!value || /^\d{4}-\d{2}-\d{2}$/.test(value)) return value || '';
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? shanghaiTime.format(date) : String(value);
}
function requestFacts(item) {
  const main = item.type === 'extension' ? ['申请到期日', item.requestedDate] : ['冲销金额', money(item.amount)];
  const reviewer = typeof item.reviewer === 'string' ? item.reviewer : item.reviewer?.name;
  return [
    main, ['提交时间', timeLabel(item.createdAt)], [item.status === 'pending' ? '待审批人' : '审批人', reviewer],
    ['处理时间', timeLabel(item.decidedAt)], ['申请原因', item.reason], ['审批意见', item.note],
  ].filter(([, value]) => value);
}
function detailFacts(order) {
  return [
    ['订单金额', order.orderAmount], ['实际 A1 合计', order.a1Amount],
    ['客户已付款', order.paidAmount], ['欠款金额', order.balance],
  ];
}

function readPreferences() {
  let saved;
  try {
    if (actor.value) saved = JSON.parse(localStorage.getItem(preferenceKey.value));
  } catch {
    // Browser storage can be disabled.
  }
  size.value = sizes.some(([key]) => key === saved?.size) ? saved.size : 'compact';
  adaptive.value = saved?.adaptive !== false;
}
function savePreferences() {
  try {
    if (actor.value) localStorage.setItem(preferenceKey.value, JSON.stringify({ size: size.value, adaptive: adaptive.value }));
  } catch {
    // The current layout still applies when browser storage is disabled.
  }
}
function accept(result, expectedActor) {
  if (!Array.isArray(result?.orders) || (expectedActor && String(result.actorId) !== expectedActor)) {
    throw new Error('借用数据与当前登录身份不匹配，请刷新后重试。');
  }
  view.value = result;
  if (!expectedActor) readPreferences();
}

async function reload() {
  if (saving.value) return;
  const sequence = ++requestSequence;
  const expectedActor = actor.value;
  const target = props.approvalTarget;
  const params = new URLSearchParams();
  if (target?.orderId && target?.requestId) {
    params.set('orderId', target.orderId);
    params.set('requestId', target.requestId);
  }
  loading.value = true;
  readError.value = '';
  try {
    const result = await apiGet(params.size ? `${path}?${params}` : path);
    if (sequence === requestSequence) accept(result, expectedActor);
  } catch (cause) {
    if (sequence !== requestSequence) return;
    if ([401, 403, 404].includes(cause?.status)) view.value = null;
    readError.value = cause?.message || '借用订单读取失败，请重试。';
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
}
function scheduleReload() {
  clearTimeout(focusTimer);
  focusTimer = setTimeout(reload, 180);
}

function closeForm(restoreFocus = false) {
  const trigger = formTrigger;
  formTrigger = null;
  afterDiscard = null;
  confirmDiscard.value = false;
  draft.value = null;
  formError.value = '';
  if (restoreFocus) nextTick(() => trigger?.isConnected && trigger.focus({ preventScroll: true }));
}
function cancelForm() {
  if (!saving.value) closeForm(true);
}
function leaveForm(action) {
  if (saving.value) return;
  if (dirty.value) {
    afterDiscard = action;
    confirmDiscard.value = true;
    return;
  }
  closeForm(!action);
  action?.();
}
function discardForm() {
  const action = afterDiscard;
  closeForm(!action);
  action?.();
}
function selectOrder(order) {
  if (draft.value?.id === order.id) return;
  leaveForm(() => {
    selectedId.value = order.id;
    notice.value = '';
  });
}
function openForm(mode, event, order, request) {
  const target = event.currentTarget;
  leaveForm(() => prepareForm(mode, target, order, request));
}
async function prepareForm(mode, target, order, request) {
  if (order) selectedId.value = order.id;
  formTrigger = target;
  formError.value = notice.value = '';
  draft.value = {
    mode, id: order?.id, revision: order?.revision, requestId: request?.id, dirty: false,
    token: mode === 'create'
      ? globalThis.crypto?.randomUUID?.() || `borrow-${Date.now()}-${Math.random().toString(36).slice(2)}`
      : undefined,
    no: '', customer: '', title: '', orderAmount: '', a1Amount: '',
    paidAmount: mode === 'setPayment' ? String(order.paidAmount ?? '') : '0',
    dueDate: '', requestedDate: '', reason: '', note: '',
  };
  await nextTick();
  formHeading.value?.focus();
}
function editField(key, event) {
  draft.value[key] = event.target.value;
  draft.value.dirty = true;
  formError.value = '';
}
function makePayload(state, decision) {
  const action = state.mode;
  if (action === 'create') {
    const { token, orderAmount, a1Amount, paidAmount, dueDate } = state;
    const no = state.no.trim(), title = state.title.trim(), customer = state.customer.trim();
    if (!no || !title || !customer) throw new Error('请填写订单编号、项目名称和客户名称。');
    return { action, token, no, title, customer, orderAmount: Number(orderAmount), a1Amount: Number(a1Amount), paidAmount: Number(paidAmount), dueDate };
  }
  if (staleDraft.value) throw new Error('这笔订单已更新，请查看最新订单后重新发起操作。');
  const { id, revision, requestId } = state;
  const base = { id, revision };
  if (action === 'setPayment') return { ...base, action, paidAmount: Number(state.paidAmount) };
  if (action === 'return') return { ...base, action };
  if (action === 'review') {
    const note = state.note.trim();
    if (decision === 'rejected' && !note) throw new Error('驳回申请时请填写审批意见。');
    return { ...base, action, requestId, decision, note };
  }
  if (action === 'withdraw') return { ...base, action, requestId };
  const reason = state.reason.trim();
  if (!reason) throw new Error('请填写申请原因。');
  const requestedDate = state.requestedDate;
  if (action === 'extension' && (!requestedDate || requestedDate <= draftOrder.value.dueDate || requestedDate <= view.value.today)) {
    throw new Error('新到期日必须晚于原到期日和今天。');
  }
  return { ...base, action: 'submit', type: action, reason, ...(action === 'extension' ? { requestedDate } : {}) };
}
async function submit(event) {
  if (!draft.value || saving.value) return;
  const current = generation;
  const expectedActor = actor.value;
  const decision = event.submitter?.value;
  if (draft.value.mode === 'review' && !['approved', 'rejected'].includes(decision)) return;
  let payload;
  try {
    payload = makePayload(draft.value, decision);
  } catch (cause) {
    formError.value = cause.message;
    return;
  }
  saving.value = true;
  loading.value = false;
  formError.value = readError.value = '';
  ++requestSequence;
  let refresh = false;
  try {
    const result = await apiPut(path, payload);
    if (generation !== current) return;
    accept(result, expectedActor);
    if (payload.action === 'create') {
      query.value = '';
      selectedId.value = result.orderId;
    }
    notice.value = {
      create: '借用订单已登记', setPayment: '客户付款已更新，欠款已重新计算', return: '已确认归还',
      submit: (types[payload.type] || '借用') + '已提交', review: statuses[decision], withdraw: '申请已撤回',
    }[payload.action];
    closeForm(true);
    emit('changed', result);
  } catch (cause) {
    if (generation !== current) return;
    formError.value = cause?.message || '操作失败，请重试。';
    refresh = [403, 404, 409].includes(cause?.status);
  } finally {
    if (generation === current) {
      saving.value = false;
      if (refresh) reload();
    }
  }
}

watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
watch(saving, value => emit('busy-change', value), { flush: 'sync' });
watch([() => props.actorId, () => props.approvalTarget?.orderId, () => props.approvalTarget?.requestId], () => {
  ++generation;
  clearTimeout(focusTimer);
  view.value = null;
  query.value = '';
  selectedId.value = null;
  includeClosed.value = false;
  closeForm();
  notice.value = '';
  saving.value = false;
  readPreferences();
  reload();
}, { immediate: true, flush: 'sync' });

onMounted(() => {
  window.addEventListener('focus', scheduleReload);
  dayTimer = setInterval(() => {
    if (view.value?.today && view.value.today !== shanghaiDay.format(new Date())) scheduleReload();
  }, 60_000);
});
onBeforeUnmount(() => {
  ++generation;
  ++requestSequence;
  clearTimeout(focusTimer);
  clearInterval(dayTimer);
  window.removeEventListener('focus', scheduleReload);
  if (dirty.value) emit('dirty-change', false);
  if (saving.value) emit('busy-change', false);
});
</script>

<template>
  <section
    class="crm-workbench-borrowing"
    :class="{ 'crm-approval-borrowing': approvalTarget }"
    :aria-label="approvalTarget ? '借用申请详情' : approvalOnly ? '借用审批' : '借用管理'"
    :data-borrowing-size="size"
    :data-borrowing-adaptive="String(adaptive)"
    :aria-busy="loading || saving"
  >
    <header v-if="!approvalTarget" class="crm-borrowing-toolbar">
      <h2>{{ approvalOnly ? '借用审批' : '借用管理' }}</h2>
      <input
        v-model="query"
        class="crm-borrowing-search"
        type="search"
        aria-label="搜索订单、客户或业务员"
        placeholder="搜索订单、客户或业务员"
        :disabled="Boolean(draft) || saving"
        @input="notice = ''"
      />
      <button v-if="!approvalOnly && view?.canCreate" type="button" class="is-primary"
        :disabled="saving || draft?.mode === 'create'" @click="openForm('create', $event)">登记借用</button>
      <select v-model="size" aria-label="借用卡片大小" @change="savePreferences">
        <option v-for="[value, label] in sizes" :key="value" :value="value">{{ label }}</option>
      </select>
      <label><input v-model="adaptive" type="checkbox" @change="savePreferences" />自适应</label>
      <button type="button" class="crm-personal-refresh" aria-label="刷新借用订单" title="刷新借用订单"
        :disabled="loading || saving" @click="reload"><RefreshCw :size="15" aria-hidden="true" /></button>
    </header>
    <p v-if="readError" class="crm-borrowing-message" role="alert">{{ readError }}</p>
    <p v-if="notice" class="crm-borrowing-message" role="status">{{ notice }}</p>
    <p v-if="!view && loading" class="crm-borrowing-empty" role="status">
      {{ approvalTarget ? '正在读取借用申请…' : '正在读取借用订单…' }}
    </p>
    <p v-else-if="approvalTarget && !selected && !readError" class="crm-borrowing-empty">
      找不到这笔借用申请，或当前账号无权查看。
    </p>
    <div v-if="view || draft" :class="{ 'crm-borrowing-content': !approvalTarget }">
      <section v-if="view && !approvalTarget" class="crm-borrowing-list" :aria-label="tableLabel">
        <div class="crm-borrowing-section-head">
          <h3>{{ tableLabel }}</h3>
          <span class="crm-borrowing-muted">{{ filteredOrders.length }} 笔</span>
          <span v-if="!approvalOnly && view.reminderCount > 0" class="crm-borrowing-badge" data-tone="soon">
            {{ view.reminderCount }} 笔需收回
          </span>
          <label v-if="!approvalOnly && closedCount" class="crm-borrowing-closed">
            <input v-model="includeClosed" type="checkbox" />含已归还和已冲销
          </label>
        </div>
        <div v-if="filteredOrders.length" class="crm-borrowing-scroll" tabindex="0" role="region" :aria-label="tableLabel + '表格'">
          <table :aria-label="tableLabel">
            <thead>
              <tr><th v-for="heading in ['借用订单', '订单金额', '欠款金额', '到期时间']" :key="heading" scope="col">{{ heading }}</th></tr>
            </thead>
            <tbody>
              <tr v-for="order in filteredOrders" :key="order.id" :data-borrowing-status="order.status" :class="{ 'is-selected': selected?.id === order.id }">
                <td>
                  <button type="button" class="crm-borrowing-order-link" :aria-pressed="selected?.id === order.id"
                    :disabled="saving" @click="selectOrder(order)">{{ order.no || order.title || '查看借用订单' }}</button>
                  <small>{{ [order.customer, order.ownerName].filter(Boolean).join(' · ') }}</small>
                  <span v-if="order.pending" class="crm-borrowing-badge" data-tone="pending">{{ types[order.pending.type] || '申请' }}待审批</span>
                </td>
                <td>{{ money(order.orderAmount) }}</td>
                <td :class="{ 'crm-borrowing-owing': order.balance > 0 }">{{ money(order.balance) }}</td>
                <td>
                  <time :datetime="order.dueDate || undefined">{{ order.dueDate || '—' }}</time>
                  <span v-for="badge in [dateBadge(order)].filter(Boolean)" :key="badge.tone" class="crm-borrowing-badge" :data-tone="badge.tone">{{ badge.text }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="crm-borrowing-empty">
          {{ query.trim() ? '没有匹配的借用订单。' : approvalOnly ? '暂无需要你审批的借用申请。' : openCount ? '暂无匹配的订单。' : '暂无未归还的借用订单。' }}
        </p>
      </section>
      <section v-if="showDetail || draft" :class="{ 'crm-borrowing-detail': showDetail }" :aria-label="showDetail ? '借用详情' : undefined">
        <template v-if="showDetail">
          <div class="crm-borrowing-section-head">
            <h3>借用详情</h3>
            <span class="crm-borrowing-badge" :data-tone="selected.status === 'open' ? 'open' : 'closed'">
              {{ orderStatuses[selected.status] || '—' }}
            </span>
            <span class="crm-borrowing-muted">{{ selected.no }}</span>
          </div>
          <p class="crm-borrowing-order-name">
            <strong>{{ selected.title || selected.customer || '借用订单' }}</strong>
            <span class="crm-borrowing-muted">
              {{ [selected.customer, selected.ownerName, selected.dueDate && '到期 ' + selected.dueDate].filter(Boolean).join(' · ') }}
            </span>
          </p>
          <dl class="crm-borrowing-facts">
            <div v-for="[label, value] in detailFacts(selected)" :key="label">
              <dt>{{ label }}</dt>
              <dd :class="{ 'crm-borrowing-owing': label === '欠款金额' && value > 0 }">{{ money(value) }}</dd>
            </div>
          </dl>
          <p class="crm-borrowing-basis">欠款金额按实际 A1 合计扣除客户已付款计算，已付足额时为零。</p>
          <div v-if="!approvalOnly && !approvalTarget && selected.status === 'open'" class="crm-borrowing-actions">
            <button v-if="selected.canApply && !selected.pending" type="button" :disabled="saving"
              @click="openForm('extension', $event, selected)">{{ titles.extension }}</button>
            <button v-if="selected.canApply && !selected.pending && selected.balance > 0" type="button" :disabled="saving"
              @click="openForm('writeOff', $event, selected)">{{ titles.writeOff }}</button>
            <button v-if="selected.canSetPayment" type="button" :disabled="saving"
              @click="openForm('setPayment', $event, selected)">{{ titles.setPayment }}</button>
            <button v-if="selected.canReturn" type="button" :disabled="saving"
              @click="openForm('return', $event, selected)">{{ titles.return }}</button>
          </div>
        </template>
        <form v-if="draft" :key="draft.mode" class="crm-borrowing-form" :aria-label="titles[draft.mode]"
          :aria-busy="saving" @submit.prevent="submit" @keydown.esc.stop.prevent="cancelForm">
          <h4 ref="formHeading" tabindex="-1">{{ titles[draft.mode] }}</h4>
          <p v-if="warning" class="crm-borrowing-confirmation">{{ warning }}</p>
          <fieldset v-if="fields[draft.mode]" class="crm-borrowing-fields" :disabled="saving || staleDraft">
            <label v-for="field in fields[draft.mode]" :key="field.key" :class="{ 'crm-borrowing-field-wide': field.multiline }">
              <span>{{ field.label }}</span>
              <textarea v-if="field.multiline" :value="draft[field.key]" rows="2" maxlength="1500" :required="!field.optional"
                @input="editField(field.key, $event)" />
              <input v-else :type="field.type || 'text'" :value="draft[field.key]" :maxlength="field.max" required
                :inputmode="field.type === 'number' ? 'decimal' : undefined"
                :min="field.type === 'number' ? '0' : undefined"
                :step="field.type === 'number' ? '0.01' : undefined" @input="editField(field.key, $event)" />
            </label>
          </fieldset>
          <p v-if="formError || staleDraft" class="crm-borrowing-message" role="alert">
            {{ formError || '订单已更新，请关闭此表单，查看最新订单后重新操作。' }}
          </p>
          <div class="crm-borrowing-actions">
            <template v-if="draft.mode === 'review'">
              <button type="submit" class="is-primary" value="approved" :disabled="saving || staleDraft">批准</button>
              <button type="submit" class="is-danger" value="rejected" :disabled="saving || staleDraft">驳回</button>
            </template>
            <button v-else type="submit" class="is-primary" :disabled="saving || staleDraft">{{ submitLabels[draft.mode] }}</button>
            <button type="button" :disabled="saving" @click="cancelForm">取消</button>
          </div>
        </form>
        <section v-if="showDetail" class="crm-borrowing-history" aria-label="申请记录">
          <div class="crm-borrowing-section-head">
            <h4>申请记录</h4><span class="crm-borrowing-muted">{{ requestHistory.length }} 条</span>
          </div>
          <ol v-if="requestHistory.length">
            <li v-for="item in requestHistory" :key="item.id" class="crm-borrowing-request">
              <div class="crm-borrowing-section-head">
                <strong>{{ types[item.type] || '借用申请' }}</strong>
                <span class="crm-borrowing-badge" :data-tone="item.status">{{ statuses[item.status] || '—' }}</span>
                <button v-if="item.status === 'pending' && item.canReview" type="button" :disabled="saving"
                  @click="openForm('review', $event, selected, item)">审批申请</button>
                <button v-if="(!approvalOnly || approvalTarget) && item.status === 'pending' && item.canWithdraw" type="button" :disabled="saving"
                  @click="openForm('withdraw', $event, selected, item)">撤回申请</button>
              </div>
              <dl>
                <div v-for="[label, value] in requestFacts(item)" :key="label"><dt>{{ label }}</dt><dd>{{ value }}</dd></div>
              </dl>
            </li>
          </ol>
          <p v-else class="crm-borrowing-empty">暂无申请记录。</p>
        </section>
      </section>
    </div>
  </section>
  <PlatformUnsavedChangesDialog :open="confirmDiscard" @cancel="confirmDiscard = false; afterDiscard = null" @confirm="discardForm" />
</template>

<style scoped>
.crm-workbench-borrowing {
  container: crm-borrowing / inline-size;
  min-width: 0;
  color: #243246;
  font-size: 12px;
  line-height: 1.45;
  --borrowing-border: #d6e0eb;
  --borrowing-muted: #53667c;
  --borrowing-card-width: 102px;
  --borrowing-card-padding: 6px;
  --borrowing-card-gap: 5px;
}
.crm-workbench-borrowing[data-borrowing-size=standard] {
  --borrowing-card-width: 123px;
  --borrowing-card-padding: 9px;
  --borrowing-card-gap: 7px;
}
.crm-workbench-borrowing[data-borrowing-size=large] {
  --borrowing-card-width: 143px;
  --borrowing-card-padding: 12px;
  --borrowing-card-gap: 9px;
}
.crm-workbench-borrowing :is(h2, h3, h4, p, dl, dd, fieldset, ol) { margin: 0; }
.crm-workbench-borrowing h2 { font-size: 14px; }
.crm-workbench-borrowing :is(h3, h4) { font-size: 13px; }
.crm-workbench-borrowing :is(button, select, input:not([type=checkbox]), textarea) {
  min-width: 0;
  min-height: 28px;
  padding: 3px 7px;
  border: 1px solid #c5d3e2;
  border-radius: 5px;
  background: #fff;
  color: inherit;
  font: inherit;
}
.crm-workbench-borrowing :is(button, select, input[type=checkbox]) { cursor: pointer; }
.crm-workbench-borrowing button:enabled:hover { border-color: #82a6dc; }
.crm-workbench-borrowing :disabled { cursor: default; opacity: .58; }
.crm-workbench-borrowing :focus-visible { outline: 2px solid #2454a7; outline-offset: -2px; }
.crm-workbench-borrowing button.is-primary { border-color: #245cba; background: #245cba; color: #fff; font-weight: 650; }
.crm-workbench-borrowing button.is-primary:enabled:hover { border-color: #194b9f; background: #194b9f; }
.crm-workbench-borrowing button.is-primary:focus-visible { outline-color: #fff; }
.crm-workbench-borrowing button.is-danger { border-color: #eabbb8; color: #a33531; }
.crm-borrowing-toolbar, .crm-borrowing-section-head, .crm-borrowing-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px 7px;
  min-width: 0;
}
.crm-borrowing-toolbar {
  padding: 7px 8px;
  border-bottom: 1px solid var(--borrowing-border);
  background: #fff;
}
.crm-borrowing-toolbar > :is(h2, button, label, select) { flex: none; white-space: nowrap; }
.crm-borrowing-search { flex: 1 1 128px; width: 128px; max-width: 290px; margin-inline-start: auto; }
.crm-workbench-borrowing :is(.crm-borrowing-toolbar, .crm-borrowing-section-head) > label {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font: inherit;
}
.crm-workbench-borrowing input[type=checkbox] { margin: 0; accent-color: #245cba; }
.crm-borrowing-toolbar > button.crm-personal-refresh { display: grid; place-items: center; width: 28px; padding: 0; }
.crm-borrowing-content { display: grid; gap: 8px; min-width: 0; padding: 8px; background: #f3f6fa; }
.crm-borrowing-content > *, .crm-borrowing-list, .crm-borrowing-detail { min-width: 0; }
.crm-borrowing-list, .crm-borrowing-detail, .crm-borrowing-form {
  padding: 7px 8px;
  border: 1px solid var(--borrowing-border);
  border-radius: 6px;
  background: #fff;
}
.crm-borrowing-section-head { margin-bottom: 5px; overflow-wrap: anywhere; }
.crm-borrowing-closed { margin-inline-start: auto; }
.crm-borrowing-muted, .crm-borrowing-empty, .crm-borrowing-basis { color: var(--borrowing-muted); }
.crm-borrowing-empty { padding: 5px 0; }
.crm-workbench-borrowing > .crm-borrowing-empty { padding: 8px; }
.crm-borrowing-badge {
  display: inline-block;
  width: fit-content;
  max-width: 100%;
  padding: 1px 5px;
  border-radius: 4px;
  background: #e9f1fd;
  color: #284c88;
  font-size: 11px;
  font-weight: 650;
  overflow-wrap: anywhere;
}
.crm-borrowing-badge[data-tone=closed], .crm-borrowing-badge[data-tone=withdrawn] { background: #e9edf2; color: #4c5a6b; }
.crm-borrowing-badge[data-tone=soon], .crm-borrowing-badge[data-tone=pending] { background: #fff0d5; color: #784400; }
.crm-borrowing-badge[data-tone=late], .crm-borrowing-badge[data-tone=rejected] { background: #fce7e6; color: #9b2c28; }
.crm-borrowing-badge[data-tone=approved] { background: #def3e7; color: #236747; }
.crm-borrowing-scroll {
  max-height: min(34vh, 330px);
  overflow: auto;
  border: 1px solid var(--borrowing-border);
  border-radius: 5px;
}
.crm-borrowing-scroll table { width: 100%; min-width: 342px; border-spacing: 0; }
.crm-borrowing-scroll :is(th, td) { padding: 4px 6px; border-bottom: 1px solid #e5ebf3; text-align: start; }
.crm-borrowing-scroll th { position: sticky; top: 0; z-index: 1; background: #eff4f9; color: #42576d; white-space: nowrap; }
.crm-borrowing-scroll tr:last-child td { border-bottom: 0; }
.crm-borrowing-scroll tr.is-selected td { background: #eef5ff; }
.crm-borrowing-scroll td { vertical-align: top; }
.crm-borrowing-scroll td:first-child { min-width: 82px; overflow-wrap: anywhere; }
.crm-borrowing-scroll :is(th, td):nth-child(2), .crm-borrowing-scroll :is(th, td):nth-child(3) { text-align: end; }
.crm-borrowing-scroll td:not(:first-child) { white-space: nowrap; font-variant-numeric: tabular-nums; }
.crm-borrowing-scroll td :is(small, time) { display: block; }
.crm-borrowing-scroll td .crm-borrowing-badge { margin-top: 2px; }
.crm-borrowing-scroll td small { color: var(--borrowing-muted); font-size: 11px; }
.crm-borrowing-scroll td small:empty { display: none; }
.crm-workbench-borrowing button.crm-borrowing-order-link {
  min-height: 23px;
  max-width: 100%;
  padding: 0 2px;
  border-color: transparent;
  background: transparent;
  color: #224d9e;
  font-weight: 650;
  text-align: start;
  text-decoration: underline;
  text-underline-offset: 2px;
  overflow-wrap: anywhere;
}
.crm-borrowing-owing { color: #a33531; font-weight: 650; }
.crm-borrowing-order-name { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 8px; overflow-wrap: anywhere; }
.crm-workbench-borrowing .crm-borrowing-facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, var(--borrowing-card-width)), 1fr));
  gap: var(--borrowing-card-gap);
  margin-top: 6px;
}
.crm-workbench-borrowing[data-borrowing-adaptive=false] .crm-borrowing-facts {
  grid-template-columns: repeat(4, var(--borrowing-card-width));
  overflow: auto;
}
.crm-borrowing-facts > div {
  min-width: 0;
  padding: var(--borrowing-card-padding);
  border: 1px solid #dae5f0;
  border-radius: 6px;
  background: #f5f8fc;
  overflow-wrap: anywhere;
}
.crm-borrowing-facts dt { color: var(--borrowing-muted); }
.crm-borrowing-facts dd { margin-top: 1px; font-size: 14px; font-variant-numeric: tabular-nums; font-weight: 650; }
.crm-workbench-borrowing .crm-borrowing-basis { margin-top: 4px; font-size: 11px; }
.crm-borrowing-actions { margin-top: 6px; }
.crm-borrowing-actions:empty { display: none; }
.crm-borrowing-detail > .crm-borrowing-form { margin-top: 7px; border-color: #b8cde8; background: #f6f9fd; }
.crm-borrowing-form .crm-borrowing-confirmation { margin-top: 3px; overflow-wrap: anywhere; }
.crm-borrowing-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 134px), 1fr));
  gap: 5px 8px;
  min-inline-size: 0;
  padding: 0;
  border: 0;
}
.crm-borrowing-form h4 { margin-bottom: 4px; }
.crm-borrowing-fields label { display: grid; align-content: start; gap: 2px; min-width: 0; font: inherit; }
.crm-borrowing-fields .crm-borrowing-field-wide { grid-column: 1 / -1; }
.crm-borrowing-fields textarea { resize: vertical; }
.crm-borrowing-history { margin-top: 7px; padding-top: 6px; border-top: 1px solid #e1e9f2; }
.crm-borrowing-history ol {
  display: grid;
  gap: var(--borrowing-card-gap);
  max-height: 270px;
  padding: 0;
  overflow: auto;
  list-style: none;
}
.crm-borrowing-request {
  padding: var(--borrowing-card-padding);
  border: 1px solid #e0e7f0;
  border-radius: 6px;
  background: #f8fafc;
}
.crm-borrowing-request .crm-borrowing-section-head { margin-bottom: 2px; }
.crm-borrowing-request dl { display: grid; gap: 2px; overflow-wrap: anywhere; }
.crm-borrowing-request dl > div { display: grid; grid-template-columns: 66px minmax(0, 1fr); }
.crm-borrowing-request dt { color: var(--borrowing-muted); }
.crm-borrowing-request dd { min-width: 0; white-space: pre-wrap; }
.crm-borrowing-message { padding: 5px 8px; background: #e6f4ed; color: #225840; overflow-wrap: anywhere; }
.crm-borrowing-message[role=alert] { background: #fff0eb; color: #92352a; }
.crm-borrowing-form .crm-borrowing-message { margin-top: 5px; }
@container crm-borrowing (max-width: 440px) {
  .crm-borrowing-toolbar { gap: 4px; }
  .crm-borrowing-toolbar :is(button, select) { padding-inline: 5px; }
  .crm-borrowing-search { flex-basis: 94px; width: 94px; }
  .crm-borrowing-content { gap: 6px; padding: 5px; }
  .crm-borrowing-list, .crm-borrowing-detail { padding: 6px; }
}
.crm-approval-borrowing .crm-borrowing-detail { border: none; padding: 0; }
</style>
