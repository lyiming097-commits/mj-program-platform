<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { RefreshCw } from '@lucide/vue';
import { apiFetchRaw, apiGet } from '@/api';

const props = defineProps({ actorId: { type: String, required: true } });
const emit = defineEmits(['detail-open-change']);
const path = '/api/crm/workbench-customer-relations';
const ledgers = [
  ['shipment', '发货整体情况', '应发', '已发', '未发'],
  ['invoice', '开票整体情况', '应开', '已开', '未开'],
  ['payment', '收款整体情况', '应收', '已收', '未收'],
];
const sections = [
  ['contracts', '合同', '合同记录', [['no', '合同编号'], ['date', '签订日期'], ['title', '合同名称'], ['amount', '合同金额'], ['status', '状态'], ['files', '合同原件']]],
  ['shipments', '发货', '发货记录', [['sequence', '批次'], ['type', '类型'], ['date', '发货日期'], ['no', '物流单号'], ['title', '内容'], ['amount', '发货金额'], ['status', '状态'], ['files', '发货凭证'], ['signatureFiles', '签收凭证']]],
  ['invoices', '开票', '开票记录', [['sequence', '次数'], ['date', '开票日期'], ['no', '发票号码'], ['title', '内容'], ['amount', '金额'], ['status', '状态'], ['remaining', '未开金额'], ['files', '发票凭证']]],
  ['payments', '收款', '收款记录', [['sequence', '次数'], ['date', '收款日期'], ['no', '凭证号'], ['title', '内容'], ['amount', '金额'], ['status', '状态'], ['remaining', '未收金额'], ['files', '收款凭证']]],
  ['expenses', '费用', '费用记录', [['date', '费用日期'], ['type', '费用类别'], ['person', '业务员'], ['amount', '金额'], ['title', '说明'], ['status', '状态'], ['files', '附件']]],
];
const exportSubjects = [
  ['contracts', '合同附件', [['orderNo', '订单编号'], ['no', '合同编号'], ['date', '签订日期'], ['status', '状态'], ['files', '附件']]],
  ['shipments', '发货记录', [['type', '类型'], ['date', '发货日期'], ['orderNo', '订单编号'], ['no', '物流单号'], ['title', '内容'], ['amount', '发货金额'], ['status', '状态'], ['files', '凭证']]],
  ['invoices', '开票记录', [['type', '类型'], ['date', '开票日期'], ['orderNo', '订单编号'], ['no', '发票号码'], ['title', '内容'], ['amount', '金额'], ['status', '状态'], ['files', '附件']]],
  ['payments', '收款记录', [['type', '类型'], ['date', '收款日期'], ['orderNo', '订单编号'], ['no', '凭证号'], ['title', '内容'], ['amount', '金额'], ['status', '状态'], ['files', '凭证']]],
  ['expenses', '费用和其他往来', [['date', '费用日期'], ['type', '费用类别'], ['orderNo', '订单编号'], ['person', '业务员'], ['amount', '金额'], ['title', '说明'], ['files', '附件']]],
  ['reminders', '催办往来', [['date', '时间'], ['type', '节点'], ['orderNo', '订单编号'], ['person', '发起人'], ['recipient', '接收人'], ['title', '内容'], ['status', '状态']]],
];
const summaryScope = '汇总按签约日期选订单，发货、开票和收款金额采用所选订单的最新台账。';
const products = [['name', '产品'], ['model', '型号'], ['unit', '单位'], ['quantity', '数量'], ['unitPrice', '单价']];
const sizes = [['compact', '紧凑'], ['standard', '标准'], ['large', '宽松']];
const formatter = new Intl.NumberFormat('zh-CN', { style: 'currency', currency: 'CNY' });
const defaultCustomerWidth = 29.3;
const minimumCustomerPane = 158;
const minimumDetailPane = 300;
const layoutPadding = 8;
const dividerWidth = 12;
const customers = ref([]), total = ref(0), page = ref(1), hasNext = ref(false), customerList = ref(null);
const query = ref(''), customerId = ref(''), detail = ref(null), error = ref(''), detailError = ref('');
const loading = ref(false), detailLoading = ref(false), notice = ref('');
const start = ref(''), end = ref(''), orderId = ref(''), selectedNode = ref(0), nodes = ref(null);
const size = ref('compact'), adaptive = ref(true), preview = ref(null), previewDialog = ref(null);
const layout = ref(null), layoutWidth = ref(0), customerWidth = ref(defaultCustomerWidth), dividerDrag = ref(null);
let resizeObserver;
let listToken = 0, detailToken = 0, searchTimer, fileToken = 0, objectUrl = '';
let failedPage = 1;

const customer = computed(() => customers.value.find(item => item.id === customerId.value));
const availableWidth = computed(() => layoutWidth.value - layoutPadding * 2 - dividerWidth);
const maximumCustomerPane = computed(() => Math.max(minimumCustomerPane, availableWidth.value - minimumDetailPane));
const customerPaneWidth = computed(() => Math.max(minimumCustomerPane, Math.min(maximumCustomerPane.value, availableWidth.value * customerWidth.value / 100)));
const stacked = computed(() => availableWidth.value < minimumCustomerPane + minimumDetailPane);
const invalidPeriod = computed(() => Boolean(start.value && end.value && start.value > end.value));
const date = value => typeof value === 'string' ? value.match(/^\d{4}-\d{2}-\d{2}(?=$|[T\s])/)?.[0] || '' : '';
function inPeriod(value) {
  if (!start.value && !end.value) return true;
  const day = date(value);
  return Boolean(day && (!start.value || day >= start.value) && (!end.value || day <= end.value));
}
const orderDate = value => value.signingDate ?? value.date;
const orders = computed(() => (detail.value?.orders || []).filter(order => inPeriod(orderDate(order)))
  .toSorted((a, b) => date(orderDate(b)).localeCompare(date(orderDate(a))) || String(a.id).localeCompare(String(b.id))));
const order = computed(() => orders.value.find(item => item.id === orderId.value));
const section = computed(() => sections[selectedNode.value]);
const nodeAmounts = computed(() => {
  const ledger = { shipments: 'shipment', invoices: 'invoice', payments: 'payment' }[section.value[0]];
  if (!ledger || order.value?.[ledger]?.done == null) return '';
  const [, , , label] = ledgers.find(([key]) => key === ledger);
  return `${label} ${displayMoney(order.value[ledger].done)} / ${displayMoney(order.value[ledger].due)}`;
});
const subject = key => detail.value?.subjects?.[key] || [];
const linked = (key, item) => subject(key).filter(row => row.orderId === item.id || row.contractIds?.includes(item.id));
const records = computed(() => {
  if (!order.value) return [];
  const key = section.value[0];
  const rows = linked(key, order.value);
  if (['shipments', 'invoices', 'payments'].includes(key)) rows.sort((a, b) =>
    String(a.date || '\uffff').localeCompare(String(b.date || '\uffff')) || String(a.time || '').localeCompare(String(b.time || '')) ||
    (a.sequence ?? Infinity) - (b.sequence ?? Infinity) || String(a.id).localeCompare(String(b.id), 'en', { numeric: true }));
  return rows;
});
const cents = value => value !== null && value !== '' && value !== undefined && Number.isSafeInteger(Math.round(Number(value) * 100))
  ? Math.round(Number(value) * 100) : null;
const money = value => value === null ? '' : formatter.format(value / 100);
const displayMoney = value => money(cents(value));
const layoutKey = () => 'crm-workbench-customer-relations-layout:' + props.actorId;
function sum(read) {
  let totalCents = 0;
  for (const item of orders.value) {
    const amount = cents(read(item));
    if (amount === null || !Number.isSafeInteger(totalCents + amount)) return null;
    totalCents += amount;
  }
  return detail.value ? totalCents : null;
}
const orderAmount = computed(() => sum(item => item.amount));
const totals = computed(() => ledgers.map(([key, title, dueLabel, doneLabel, pendingLabel]) => {
  const due = sum(item => item[key]?.due), done = sum(item => item[key]?.done);
  const pending = due === null || done === null ? null : Math.max(0, due - done);
  return { key, title, dueLabel, doneLabel, pendingLabel, due, done, pending };
}));
function restoreLayout() {
  let saved;
  try { saved = JSON.parse(localStorage.getItem(layoutKey())); } catch { /* Browser storage may be disabled. */ }
  size.value = sizes.some(([key]) => key === saved?.size) ? saved.size : 'compact';
  adaptive.value = saved?.adaptive !== false;
  customerWidth.value = Number.isFinite(saved?.customerWidth) ? saved.customerWidth : defaultCustomerWidth;
}
function saveLayout() {
  try { localStorage.setItem(layoutKey(), JSON.stringify({ size: size.value, adaptive: adaptive.value, customerWidth: customerWidth.value })); } catch { /* Apply for this session. */ }
}
function setCustomerWidth(width) {
  if (stacked.value) return;
  customerWidth.value = Math.max(minimumCustomerPane, Math.min(maximumCustomerPane.value, width)) / availableWidth.value * 100;
}
function resetDivider() {
  customerWidth.value = defaultCustomerWidth;
  saveLayout();
}
function startDivider(event) {
  if (event.button !== 0 || !event.isPrimary || stacked.value) return;
  dividerDrag.value = { id: event.pointerId, x: event.clientX, width: customerPaneWidth.value, preference: customerWidth.value };
  event.currentTarget.focus({ preventScroll: true });
  event.currentTarget.setPointerCapture(event.pointerId);
  event.preventDefault();
}
function moveDivider(event) {
  const start = dividerDrag.value;
  if (start?.id === event.pointerId) setCustomerWidth(start.width + event.clientX - start.x);
}
function finishDivider(event) {
  if (dividerDrag.value?.id !== event.pointerId) return;
  if (event.type === 'pointercancel') customerWidth.value = dividerDrag.value.preference;
  else saveLayout();
  dividerDrag.value = null;
}
function dividerKey(event) {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End', 'Enter'].includes(event.key)) return;
  event.preventDefault();
  if (event.key === 'Enter') { resetDivider(); return; }
  if (event.key === 'Home' || event.key === 'End') {
    setCustomerWidth(event.key === 'Home' ? minimumCustomerPane : maximumCustomerPane.value);
  } else {
    const step = event.shiftKey ? 64 : 16;
    setCustomerWidth(customerPaneWidth.value + (event.key === 'ArrowRight' ? step : -step));
  }
  saveLayout();
}
function resetOrder() { orderId.value = ''; selectedNode.value = 0; }
async function loadCustomers(target = 1, refreshLoaded = false) {
  const token = ++listToken;
  const q = query.value.trim(), lastPage = refreshLoaded ? page.value : target;
  error.value = '';
  loading.value = true;
  async function readPage(number) {
    const value = await apiGet(path, { q, page: number, pageSize: 30 });
    if (String(value?.actorId) !== props.actorId) throw new Error('客户往来与当前登录身份不匹配');
    if (!Array.isArray(value.items) || value.page !== number) throw new Error('客户往来列表返回的数据不完整');
    return value;
  }
  try {
    let value = await readPage(target);
    if (token !== listToken) return;
    const items = new Map((target === 1 ? [] : customers.value).map(row => [row.id, row]));
    for (const row of value.items) items.set(row.id, row);
    while (value.page < lastPage && value.hasNext) {
      value = await readPage(value.page + 1);
      if (token !== listToken) return;
      for (const row of value.items) items.set(row.id, row);
    }
    customers.value = [...items.values()];
    if (target === 1) {
      const next = items.get(customerId.value) || customers.value[0];
      if (next && next.id === customerId.value) void loadDetail(next.id);
      else customerId.value = next?.id || '';
    }
    total.value = value.total;
    page.value = value.page;
    hasNext.value = value.hasNext;
  } catch (cause) {
    if (token !== listToken) return;
    if (target === 1 || [401, 403].includes(cause?.status)) {
      failedPage = 1;
      customers.value = [];
      customerId.value = '';
      total.value = 0;
      hasNext.value = false;
    } else failedPage = target;
    error.value = cause?.status === 404 ? '当前服务暂未提供客户往来汇总' : cause?.message || '客户往来读取失败';
  } finally {
    if (token === listToken) loading.value = false;
  }
}
function loadMore(event) {
  if (loading.value || searchTimer || error.value || !hasNext.value) return;
  const list = event.currentTarget;
  if (list.scrollHeight - list.scrollTop - list.clientHeight <= 64) void loadCustomers(page.value + 1);
}
async function loadDetail(id) {
  const token = ++detailToken;
  detailError.value = '';
  detailLoading.value = Boolean(id);
  if (!id) return;
  try {
    const value = await apiGet(path, { customerId: id });
    if (token !== detailToken) return;
    if (String(value?.actorId ?? '') !== props.actorId) throw new Error('客户往来与当前登录身份不匹配');
    if (value.customer?.id !== id) throw new Error('客户往来与当前所选客户不匹配');
    detail.value = value;
    if (!order.value) resetOrder();
  } catch (cause) {
    if (token !== detailToken) return;
    detail.value = null;
    detailError.value = cause?.message || '客户往来详情读取失败';
  } finally {
    if (token === detailToken) detailLoading.value = false;
  }
}
function updateSearch() {
  notice.value = '';
  clearTimeout(searchTimer);
  ++listToken;
  loading.value = true;
  searchTimer = setTimeout(() => {
    searchTimer = undefined;
    if (customerList.value) customerList.value.scrollTop = 0;
    void loadCustomers();
  }, 180);
}
function setPeriod() {
  notice.value = '';
  if (!order.value) resetOrder();
}
async function toggleOrder(id) {
  orderId.value = orderId.value === id ? '' : id;
  selectedNode.value = 0;
  await nextTick();
  if (orderId.value === id) nodes.value?.focus({ preventScroll: true });
}
function nodeStatus(key, item = order.value) {
  if (key === 'expenses') {
    if (!detail.value?.available?.expenses) return '';
    const expenses = linked(key, item);
    return expenses.length && expenses.every(row => ['已报销', '已入账'].includes(row.status)) ? '已完成' : '未完成';
  }
  const label = sections.find(([id]) => id === key)?.[1];
  const status = item.nodes?.find(node => node.key === key || node.id === key || node.label === label)?.status;
  if (!status || status === '未同步') return '';
  return ['已签订', '已完成'].includes(status) ? '已完成' : '未完成';
}
function orderCompletion(item) {
  return sections.every(([key]) => nodeStatus(key, item) === '已完成') ? '已完成' : '执行中';
}
function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function exportLedger() {
  if (!customer.value || !detail.value || invalidPeriod.value) return;
  const asAmount = value => value === null ? '' : value / 100;
  const period = start.value || end.value ? `${start.value || '不限'} 至 ${end.value || '不限'}` : '全部时间';
  const rows = [['客户往来', customer.value.name], ['数据来源', 'CRM 数据'], ['时间段', period], ['汇总口径', summaryScope], [],
    ['往来汇总', '金额'], ['订单数', orders.value.length], ['订单总金额', asAmount(orderAmount.value)]];
  for (const entry of totals.value) rows.push([entry.dueLabel, asAmount(entry.due)], [entry.doneLabel, asAmount(entry.done)], [entry.pendingLabel, asAmount(entry.pending)]);
  rows.push([], ['订单详情'], ['订单编号', '摘要', '签订时间', '完成情况', '订单金额', '产品明细数', '已交付产品数']);
  for (const item of orders.value) rows.push([item.no, item.title, orderDate(item), orderCompletion(item), item.amount, item.productCount, item.deliveredCount]);
  rows.push([], ['科目明细', '按各科目记录日期筛选']);
  for (const [key, title, columns] of exportSubjects) {
    const selected = subject(key).filter(item => inPeriod(item.date));
    rows.push([], [title]);
    if (!detail.value.available?.[key]) {
      rows.push([selected.length ? '原台账未同步，仅包含 CRM 可查记录' : 'CRM 数据未同步']);
      if (!selected.length) continue;
    }
    rows.push([...columns.map(([, label]) => label), '来源']);
    for (const row of selected) {
      rows.push([...columns.map(([field]) => field === 'files'
        ? [...(row.files || []), ...(row.signatureFiles || [])].map(file => file.name).join('、') : row[field]), 'CRM 数据']);
    }
  }
  const cell = value => {
    const text = String(value ?? '');
    const safe = typeof value === 'string' && /^\s*[=+@\-\t\r]/.test(text) ? "'" + text : text;
    return '"' + safe.replaceAll('"', '""') + '"';
  };
  const name = customer.value.name.replace(/[\\/:*?"<>|\x00-\x1f]/g, '-').slice(0, 80);
  saveBlob(new Blob(['\ufeff', rows.map(row => row.map(cell).join(',')).join('\r\n')], { type: 'text/csv;charset=utf-8' }), `客户往来-${name}.csv`);
  notice.value = '当前客户和时间段的往来已导出';
}
function clearPreview() {
  fileToken++;
  if (previewDialog.value?.open) previewDialog.value.close();
  if (objectUrl) URL.revokeObjectURL(objectUrl);
  objectUrl = '';
  preview.value = null;
}
function allowedFile(file) {
  if (typeof file.url !== 'string' || !file.url.startsWith('/api/crm/')) return false;
  try {
    return file.url.slice('/api/crm/'.length).split('/').every(part => {
      const decoded = decodeURIComponent(part);
      return decoded && !/[\/\\?#\x00-\x1f]/.test(decoded) && decoded !== '.' && decoded !== '..';
    });
  } catch { return false; }
}
async function openFile(file, inline = false) {
  if (!allowedFile(file)) return;
  clearPreview();
  const token = fileToken;
  if (inline) {
    preview.value = { file, loading: true };
    await nextTick();
    if (token !== fileToken) return;
    previewDialog.value.showModal();
  }
  try {
    const response = await apiFetchRaw(file.url, {}, null, { timeoutMs: 60000 });
    const blob = await response.blob();
    if (token !== fileToken) return;
    if (!inline) { saveBlob(blob, file.name); return; }
    if (!/^(?:application\/pdf|image\/(?:png|jpeg|webp|gif|bmp))$/i.test(blob.type)) {
      preview.value = { file, error: '此附件格式可下载查看。' };
      return;
    }
    objectUrl = URL.createObjectURL(blob);
    preview.value = { file, url: objectUrl, image: blob.type.startsWith('image/') };
  } catch (cause) {
    if (token !== fileToken) return;
    if (inline) preview.value = { file, error: cause?.message || '附件预览失败' };
    else detailError.value = cause?.message || '附件下载失败';
  }
}
function refreshOnFocus() {
  if (preview.value || loading.value || detailLoading.value) return;
  if (page.value === 1) void loadCustomers();
  else if (customerId.value) void loadDetail(customerId.value);
}
watch(customerId, id => { detail.value = null; notice.value = ''; resetOrder(); void loadDetail(id); }, { flush: 'sync' });
watch([orderId, selectedNode], clearPreview);
watch(() => Boolean(preview.value), open => emit('detail-open-change', open), { flush: 'sync' });
watch(() => props.actorId, () => {
  clearTimeout(searchTimer);
  searchTimer = undefined;
  customers.value = [];
  customerId.value = '';
  page.value = 1;
  total.value = 0;
  hasNext.value = false;
  query.value = start.value = end.value = '';
  restoreLayout();
  void loadCustomers();
}, { immediate: true });
onMounted(() => {
  window.addEventListener('focus', refreshOnFocus);
  layoutWidth.value = layout.value.clientWidth;
  resizeObserver = new ResizeObserver(() => { layoutWidth.value = layout.value.clientWidth; });
  resizeObserver.observe(layout.value);
});
onBeforeUnmount(() => {
  listToken++;
  detailToken++;
  clearTimeout(searchTimer);
  clearPreview();
  resizeObserver?.disconnect();
  window.removeEventListener('focus', refreshOnFocus);
});
</script>

<template>
  <section class="crm-workbench-customer-relations" aria-label="客户往来" :aria-busy="loading || detailLoading"
    :data-relations-size="size" :data-relations-adaptive="adaptive">
    <header class="crm-relations-toolbar">
      <h2>客户往来</h2>
      <span class="crm-relations-source" title="当前读取 CRM 本地数据，迈杰生产订单管理系统尚未直连">CRM 本地 · 未直连</span>
      <select v-model="size" aria-label="客户往来卡片大小" @change="saveLayout">
        <option v-for="[key, title] in sizes" :key="key" :value="key">{{ title }}</option>
      </select>
      <label class="crm-relations-adaptive"><input v-model="adaptive" type="checkbox" @change="saveLayout" />自适应</label>
      <button type="button" :disabled="!detail || invalidPeriod || detailLoading" @click="exportLedger">导出往来</button>
      <button type="button" class="crm-personal-refresh" :disabled="loading || detailLoading" aria-label="刷新客户往来" title="刷新客户往来" @click="loadCustomers(1, true)">
        <RefreshCw :size="15" aria-hidden="true" />
      </button>
    </header>
    <p v-if="error && failedPage === 1" class="crm-relations-error" role="alert">{{ error }} <button type="button" @click="loadCustomers()">重试</button></p>
    <p v-if="notice" class="crm-relations-notice" role="status">{{ notice }}</p>
    <div ref="layout" class="crm-relations-layout" :data-stacked="stacked || undefined" :data-resizing="Boolean(dividerDrag) || undefined"
      :style="{ '--customer-width': `${customerPaneWidth}px`, '--layout-padding': `${layoutPadding}px`, '--divider-width': `${dividerWidth}px` }">
      <aside id="crm-relations-customers" aria-label="客户列表" class="crm-relations-clients">
        <header><h3>客户</h3>
          <input v-model="query" class="crm-relations-search" type="search" aria-label="搜索客户或业务员" placeholder="搜索客户或业务员" @input="updateSearch" />
          <span class="crm-relations-count" aria-live="polite">{{ total }} 家</span>
        </header>
        <ul v-if="customers.length" ref="customerList" class="crm-relations-client-list" tabindex="0" aria-label="客户清单" @scroll.passive="loadMore">
          <li v-for="item in customers" :key="item.id">
            <button type="button" class="crm-relations-client" :aria-pressed="item.id === customerId" @click="customerId = item.id">
              <span class="crm-relations-client-heading"><strong>{{ item.name }}</strong></span>
              <span v-if="item.salespeople?.length">业务员 {{ item.salespeople.join('、') }}</span>
              <span v-if="item.orderCount != null">订单 {{ item.orderCount }}</span>
            </button>
          </li>
          <li v-if="error && failedPage > 1" class="crm-relations-error" role="alert">{{ error }} <button type="button" @click="loadCustomers(failedPage)">重试</button></li>
          <li v-else-if="loading" class="crm-relations-empty" role="status">正在读取客户往来…</li>
        </ul>
        <p v-else-if="!error" class="crm-relations-empty" role="status">{{ loading ? '正在读取客户往来…' : query ? '没有匹配的客户。' : '当前范围内暂无客户往来记录。' }}</p>
      </aside>
      <div v-if="customer && !stacked" class="crm-relations-divider" role="separator" tabindex="0" aria-label="客户列表与往来详情分栏"
        aria-orientation="vertical" aria-controls="crm-relations-customers"
        :aria-valuemin="minimumCustomerPane" :aria-valuemax="Math.round(maximumCustomerPane)" :aria-valuenow="Math.round(customerPaneWidth)"
        :aria-valuetext="`客户列表 ${Math.round(customerPaneWidth)} 像素，往来详情 ${Math.round(availableWidth - customerPaneWidth)} 像素`"
        @pointerdown="startDivider" @pointermove="moveDivider" @pointerup="finishDivider" @pointercancel="finishDivider"
        @lostpointercapture="finishDivider" @keydown="dividerKey" @dblclick="resetDivider" />
      <div v-if="customer" class="crm-relations-detail-pane">
        <header class="crm-relations-detail-header">
          <h3>{{ customer.name }}</h3>
          <div role="group" aria-label="往来日期筛选" class="crm-relations-dates">
            <label>开始日期<input v-model="start" type="date" :max="end || undefined" :aria-invalid="invalidPeriod || undefined" @change="setPeriod" /></label>
            <label>结束日期<input v-model="end" type="date" :min="start || undefined" :aria-invalid="invalidPeriod || undefined" @change="setPeriod" /></label>
            <button type="button" :disabled="!start && !end" @click="start = ''; end = ''; setPeriod()">清空日期</button>
          </div>
        </header>
        <p v-if="invalidPeriod" class="crm-relations-error" role="alert">结束日期应为开始日期当天或之后。</p>
        <p v-else-if="detailLoading && !detail" class="crm-relations-empty" role="status">正在读取客户详情…</p>
        <p v-if="detailError" class="crm-relations-error" role="alert">{{ detailError }} <button type="button" @click="loadDetail(customerId)">重试</button></p>
        <div v-if="detail && !invalidPeriod" class="crm-relations-sections">
          <details class="crm-relations-section" open>
            <summary>
              <span class="crm-relations-chevron" aria-hidden="true"></span>
              <strong>往来汇总</strong><span class="crm-relations-count">{{ orders.length }} 个订单</span>
            </summary>
            <div class="crm-relations-section-body">
              <p class="crm-relations-scope">{{ summaryScope }}</p>
              <div class="crm-relations-stats" role="group" aria-label="往来金额" :tabindex="adaptive ? undefined : 0">
                <div class="crm-relations-stat"><span>订单总金额</span><strong>{{ money(orderAmount) }}</strong></div>
                <div v-for="entry in totals" :key="entry.key" class="crm-relations-stat">
                  <span>{{ entry.title }}</span>
                  <strong>{{ entry.dueLabel }} {{ money(entry.due) }}</strong>
                  <small><span>{{ entry.doneLabel }} {{ money(entry.done) }}</span><span>{{ entry.pendingLabel }} {{ money(entry.pending) }}</span></small>
                </div>
              </div>
            </div>
          </details>
          <details class="crm-relations-section" open>
            <summary>
              <span class="crm-relations-chevron" aria-hidden="true"></span>
              <strong>订单详情</strong><span class="crm-relations-count">{{ orders.length }} 条</span>
            </summary>
            <div class="crm-relations-section-body">
              <div v-if="orders.length" class="crm-relations-table crm-relations-orders-table" tabindex="0" role="region" aria-label="订单详情">
                <table aria-label="订单详情">
                  <thead><tr><th scope="col">订单编号</th><th scope="col">摘要</th><th scope="col">签订时间</th><th scope="col">完成情况</th></tr></thead>
                  <tbody>
                    <tr v-for="item in orders" :key="item.id" :class="{ 'is-selected': orderId === item.id }">
                      <td><button type="button" class="crm-relations-order-link" :aria-expanded="orderId === item.id" :aria-controls="orderId === item.id ? 'crm-customer-relations-order-nodes' : undefined" @click="toggleOrder(item.id)">{{ item.no || '查看订单' }}</button></td>
                      <td data-column="title"><strong>{{ item.title }}</strong><small>{{ [displayMoney(item.amount), item.productCount != null ? `${item.productCount} 项产品` : '', item.deliveredCount != null ? `${item.deliveredCount} 项已交付` : ''].filter(Boolean).join(' · ') }}</small></td>
                      <td data-column="date">{{ date(orderDate(item)) }}</td>
                      <td><span class="crm-relations-status" :class="orderCompletion(item) === '已完成' ? 'is-done' : 'is-pending'">{{ orderCompletion(item) }}</span></td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <p v-else class="crm-relations-empty">该客户在当前时间段内暂无订单。</p>
              <section v-if="order" id="crm-customer-relations-order-nodes" ref="nodes" tabindex="-1" :aria-label="(order.no || order.title || '订单') + ' 节点明细'" class="crm-relations-node-panel">
                <ol class="crm-relations-nodes" aria-label="订单执行节点">
                  <li v-for="([key, label], index) in sections" :key="key">
                    <button type="button" :aria-pressed="index === selectedNode" aria-controls="crm-customer-relations-order-records" @click="selectedNode = index"><strong>{{ label }}</strong><small v-if="nodeStatus(key)" class="crm-relations-status" :class="nodeStatus(key) === '已完成' ? 'is-done' : 'is-pending'">{{ nodeStatus(key) }}</small></button>
                  </li>
                </ol>
                <p v-if="nodeAmounts" class="crm-relations-node-detail" aria-live="polite">{{ nodeAmounts }}</p>
                <div id="crm-customer-relations-order-records" :key="section[0]" class="crm-relations-subject crm-relations-node-records">
                  <h3>{{ section[2] }} <small>{{ detail.available?.[section[0]] ? records.length + ' 条' : records.length ? records.length + ' 条 · 原台账未同步' : '未同步' }}</small></h3>
                  <div v-if="records.length" class="crm-relations-table" tabindex="0" role="region" :aria-label="section[2]">
                    <table :aria-label="section[2]">
                      <thead><tr><th v-for="[key, label] in section[3]" :key="key" scope="col">{{ label }}</th></tr></thead>
                      <tbody>
                        <tr v-for="(row, index) in records" :key="row.id">
                          <td v-for="[key] in section[3]" :key="key" :data-column="key">
                            <template v-if="key === 'files' || key === 'signatureFiles'">
                              <ul v-if="row[key]?.length" class="crm-relations-files">
                                <li v-for="file in row[key]" :key="file.url || file.name">
                                  <button v-if="allowedFile(file) && file.preview" type="button" class="crm-relations-preview-link" :aria-label="`预览 ${file.name}`" @click="openFile(file, true)">{{ file.name }}</button>
                                  <button v-if="allowedFile(file)" type="button" :aria-label="`下载 ${file.name}`" @click="openFile(file)">{{ file.preview ? '下载' : file.name }}</button>
                                  <span v-else>{{ file.name }}</span>
                                </li>
                              </ul>
                            </template>
                            <template v-else-if="key === 'amount' || key === 'remaining'">{{ displayMoney(row[key]) }}</template>
                            <template v-else-if="key === 'date'">{{ date(row.date) }}<small v-if="row.time">{{ row.time }}</small></template>
                            <template v-else-if="key === 'sequence'">{{ row.sequence > 0 ? '第' + row.sequence + '次' : section[0] === 'shipments' ? '第' + (index + 1) + '次' : '' }}</template>
                            <template v-else-if="key === 'status'">{{ row.status }}<small v-if="['invoices', 'payments'].includes(section[0]) && typeof row.applied === 'boolean'">{{ row.applied ? '已计入' : '未计入' }}{{ section[0] === 'invoices' ? '开票' : '核销' }}</small></template>
                            <template v-else>{{ row[key] }}</template>
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                  <p v-else-if="detail.available?.[section[0]]" class="crm-relations-empty">此订单暂无{{ section[2] }}。</p>
                  <p v-else class="crm-relations-empty">{{ section[2] }}尚未同步到 CRM。</p>
                </div>
                <section v-if="selectedNode === 0 && order.products?.length" class="crm-relations-contract-terms" aria-labelledby="crm-relations-product-title">
                  <h3 id="crm-relations-product-title">商品明细</h3>
                  <div class="crm-relations-table crm-relations-product-table" tabindex="0" role="region" aria-label="订单产品明细">
                    <table aria-label="订单产品明细">
                      <thead><tr><th v-for="[key, label] in products" :key="key" scope="col">{{ label }}</th></tr></thead>
                      <tbody><tr v-for="(item, index) in order.products" :key="index">
                        <td v-for="[key] in products" :key="key" :data-column="key">{{ key === 'unitPrice' ? displayMoney(item[key]) : item[key] }}</td>
                      </tr></tbody>
                    </table>
                  </div>
                </section>
              </section>
            </div>
          </details>
        </div>
      </div>
    </div>
    <dialog v-if="preview" ref="previewDialog" class="crm-relations-preview" aria-labelledby="crm-relations-preview-title" @cancel.prevent="clearPreview">
      <header>
        <h3 id="crm-relations-preview-title">附件预览 · {{ preview.file.name }}</h3>
        <button type="button" autofocus @click="clearPreview">关闭预览</button>
      </header>
      <p v-if="preview.loading" role="status">正在读取附件…</p>
      <p v-else-if="preview.error" role="status">{{ preview.error }}</p>
      <img v-else-if="preview.image" :src="preview.url" :alt="preview.file.name" />
      <iframe v-else :src="preview.url" :title="preview.file.name" sandbox="allow-downloads" />
    </dialog>
  </section>
</template>

<style scoped>
.crm-workbench-customer-relations {
  container: crm-relations / inline-size;
  min-width: 0;
  color: #213044;
  font-size: 12px;
  --relations-border: #d5e1eb;
  --relations-muted: #50647a;
  --relations-card-padding: 7px;
  --relations-card-gap: 5px;
  --relations-client-width: 164px;
  --relations-stat-width: 138px;
}
.crm-workbench-customer-relations[data-relations-size=standard] {
  --relations-card-padding: 10px;
  --relations-card-gap: 7px;
  --relations-client-width: 192px;
  --relations-stat-width: 158px;
}
.crm-workbench-customer-relations[data-relations-size=large] {
  --relations-card-padding: 13px;
  --relations-card-gap: 9px;
  --relations-client-width: 220px;
  --relations-stat-width: 178px;
}
.crm-workbench-customer-relations :is(button, select, input:not([type=checkbox])) {
  min-width: 0;
  min-height: 28px;
  padding: 3px 6px;
  border: 1px solid #c5d4e3;
  border-radius: 5px;
  background: #fff;
  color: inherit;
  font: inherit;
}
.crm-workbench-customer-relations :is(button, select, input[type=checkbox], summary) { cursor: pointer; }
.crm-workbench-customer-relations :disabled { opacity: .55; cursor: default; }
.crm-workbench-customer-relations :focus-visible { outline: 2px solid #265db1; outline-offset: -2px; }
.crm-workbench-customer-relations :is(h2, h3, p) { margin: 0; }
.crm-workbench-customer-relations h2 { font-size: 14px; }
.crm-workbench-customer-relations h3 { font-size: 13px; }
.crm-relations-toolbar, .crm-relations-detail-header, .crm-relations-dates, .crm-relations-clients > header,
.crm-relations-section > summary {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.crm-relations-toolbar { flex-wrap: wrap; padding: 7px 8px; border-bottom: 1px solid var(--relations-border); background: #fff; }
.crm-relations-toolbar > :is(h2, select, button), .crm-relations-adaptive { flex: none; white-space: nowrap; }
.crm-relations-source { margin-inline-end: auto; color: var(--relations-muted); font-size: 11px; white-space: nowrap; }
.crm-workbench-customer-relations .crm-relations-adaptive { display: inline-flex; align-items: center; gap: 3px; font-size: inherit; }
.crm-relations-adaptive > input { margin: 0; accent-color: #0e726f; }
.crm-relations-toolbar > .crm-personal-refresh { display: grid; place-items: center; width: 28px; padding: 0; }
.crm-relations-layout {
  display: grid;
  grid-template-columns: var(--customer-width) var(--divider-width) minmax(0, 1fr);
  align-items: start;
  column-gap: 0;
  padding: var(--layout-padding);
  min-width: 0;
  background: #f3f7fb;
}
.crm-relations-layout[data-stacked] { grid-template-columns: minmax(0, 1fr); gap: 8px; }
.crm-relations-divider {
  position: relative;
  display: grid;
  align-self: stretch;
  place-items: center;
  min-height: 36px;
  border-radius: 4px;
  cursor: col-resize;
  touch-action: none;
}
.crm-relations-divider::before {
  content: '';
  width: 6px;
  height: 46px;
  border: 1px solid #94a3b8;
  border-radius: 4px;
  background: #e2e8f0;
}
.crm-relations-divider::after {
  content: '';
  position: absolute;
  width: 2px;
  height: 20px;
  border-radius: 2px;
  background: #64748b;
}
.crm-relations-divider:is(:hover, :focus-visible), [data-resizing] .crm-relations-divider { background: #dbeafe; }
.crm-relations-clients, .crm-relations-detail-pane { min-width: 0; }
.crm-relations-clients { container: crm-relations-clients / inline-size; }
.crm-relations-clients > header { justify-content: space-between; margin-bottom: 5px; }
.crm-relations-clients > header > :is(h3, span) { flex: none; white-space: nowrap; }
.crm-relations-search { flex: 1 1 0; max-width: 174px; margin-inline: auto; }
.crm-relations-client-list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-content: start;
  gap: var(--relations-card-gap);
  max-height: min(64vh, 560px);
  padding: 0 2px 1px 0;
  margin: 0;
  overflow: auto;
  list-style: none;
}
.crm-relations-client-list > li { min-width: 0; }
.crm-workbench-customer-relations button.crm-relations-client {
  display: grid;
  align-content: start;
  gap: 2px;
  width: 100%;
  height: 100%;
  padding: var(--relations-card-padding);
  border: 1px solid var(--relations-border);
  border-radius: 6px;
  text-align: start;
  overflow-wrap: anywhere;
}
.crm-relations-client > span:not(.crm-relations-client-heading) { color: var(--relations-muted); font-size: 11px; }
.crm-relations-client-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 5px; min-width: 0; }
.crm-workbench-customer-relations button.crm-relations-client:is(:hover, [aria-pressed=true]) { border-color: #5e9f9a; }
.crm-workbench-customer-relations button.crm-relations-client[aria-pressed=true] {
  box-shadow: inset 3px 0 #0e726f;
  background: #def3ef;
  color: #174844;
}
.crm-workbench-customer-relations[data-relations-adaptive=false] .crm-relations-client-list {
  grid-template-columns: minmax(var(--relations-client-width), 1fr);
}
.crm-relations-detail-pane { container: crm-relations-detail / inline-size; }
.crm-relations-detail-header { justify-content: space-between; flex-wrap: wrap; margin-bottom: 6px; }
.crm-relations-detail-header > h3 { overflow-wrap: anywhere; }
.crm-relations-dates { justify-content: flex-start; flex-wrap: wrap; gap: 4px; }
.crm-workbench-customer-relations .crm-relations-dates > label {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  color: var(--relations-muted);
  font-size: inherit;
  white-space: nowrap;
}
.crm-relations-dates input { width: 106px; }
.crm-relations-dates > button { white-space: nowrap; }
.crm-relations-sections { display: grid; gap: 7px; min-width: 0; }
.crm-relations-section { min-width: 0; border: 1px solid var(--relations-border); border-radius: 6px; background: #fff; }
.crm-relations-section > summary { padding: 6px 8px; list-style: none; }
.crm-relations-section > summary::-webkit-details-marker { display: none; }
.crm-relations-section > summary > :last-child { margin-inline-start: auto; }
.crm-relations-chevron {
  flex: none;
  width: 6px;
  height: 6px;
  margin: 0 3px 0 1px;
  border-right: 1.5px solid #40647f;
  border-bottom: 1.5px solid #40647f;
  transform: rotate(-45deg);
}
.crm-relations-section[open] .crm-relations-chevron { transform: translateY(-2px) rotate(45deg); }
.crm-relations-section-body { min-width: 0; padding: 0 7px 7px; }
.crm-relations-count, .crm-relations-status {
  padding: 2px 5px;
  border-radius: 4px;
  background: #eaf0f5;
  color: #40566f;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}
.crm-relations-status { display: inline-block; }
.crm-relations-status.is-pending { background: #fff1d6; color: #774802; }
.crm-relations-status.is-done { background: #dff3e7; color: #23593d; }
.crm-relations-node-panel .crm-relations-node-detail { padding: 6px 0; color: var(--relations-muted); }
.crm-relations-scope, .crm-relations-empty { color: var(--relations-muted); }
.crm-relations-scope { margin: 0 0 5px !important; font-size: 11px; }
.crm-relations-empty, .crm-relations-error, .crm-relations-notice { padding: 6px 8px; }
.crm-relations-section .crm-relations-empty { padding: 4px 0; }
.crm-relations-error { background: #fff0eb; color: #913523; }
.crm-relations-notice { background: #e7f4ef; color: #22574c; }
.crm-relations-stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--relations-card-gap); }
.crm-relations-stat {
  display: grid;
  align-content: start;
  gap: 4px;
  min-width: 0;
  padding: var(--relations-card-padding);
  border: 1px solid var(--relations-border);
  border-radius: 6px;
  background: #f4f8fb;
  overflow-wrap: anywhere;
  font-variant-numeric: tabular-nums;
}
.crm-relations-stat > :is(span, small) { color: var(--relations-muted); font-size: 11px; }
.crm-relations-stat > strong { font-size: 14px; }
.crm-relations-stat > small { display: flex; flex-wrap: wrap; gap: 2px 6px; }
.crm-workbench-customer-relations[data-relations-adaptive=false] .crm-relations-stats {
  grid-template-columns: repeat(4, minmax(var(--relations-stat-width), 1fr));
  overflow-x: auto;
}
.crm-relations-table { min-width: 0; max-height: 300px; overflow: auto; border: 1px solid var(--relations-border); border-radius: 5px; }
.crm-relations-table table { width: 100%; min-width: 370px; border-spacing: 0; }
.crm-relations-orders-table table { min-width: 350px; }
.crm-relations-subject-table table { min-width: 500px; }
.crm-relations-product-table table { min-width: 260px; }
.crm-relations-table :is(th, td) { padding: 5px 7px; border-bottom: 1px solid #e3eaf2; text-align: start; vertical-align: top; }
.crm-relations-table th { position: sticky; top: 0; z-index: 1; background: #f0f5f9; color: #425a73; white-space: nowrap; }
.crm-relations-table tr:last-child td { border-bottom: 0; }
.crm-relations-table tr.is-selected { background: #e6f4f1; }
.crm-relations-table td[data-column=title] { min-width: 112px; max-width: 280px; overflow-wrap: anywhere; }
.crm-relations-table td:is([data-column=files], [data-column=signatureFiles]) { min-width: 92px; }
.crm-relations-table td:is([data-column=amount], [data-column=date], [data-column=remaining], [data-column=unitPrice], [data-column=sequence]) {
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.crm-relations-table :is(th, td):is([data-column=amount], [data-column=remaining], [data-column=unitPrice]) { text-align: end; }
.crm-relations-table td > small { display: block; margin-top: 2px; color: var(--relations-muted); font-size: 11px; }
.crm-relations-table td > small:empty { display: none; }
.crm-workbench-customer-relations :is(.crm-relations-order-link, .crm-relations-files button) {
  min-height: 24px;
  padding: 0 2px;
  border: 0;
  background: transparent;
  color: #2258a4;
  font-weight: 650;
  text-align: start;
  text-decoration: underline;
  text-underline-offset: 2px;
  overflow-wrap: anywhere;
}
.crm-relations-order-link { max-width: 140px; }
.crm-relations-node-panel { margin-top: 6px; padding: 6px; border: 1px solid #b6d7d3; border-radius: 5px; background: #f2faf8; }
.crm-relations-nodes { display: flex; gap: 4px; padding: 0 0 2px; margin: 0 0 3px; overflow-x: auto; list-style: none; }
.crm-relations-nodes > li { flex: none; }
.crm-relations-nodes button { display: grid; justify-items: start; gap: 3px; white-space: nowrap; }
.crm-relations-nodes button[aria-pressed=true] { border-color: #579892; background: #dff3ee; }
.crm-relations-node-records { margin-block: 5px; }
.crm-relations-node-records .crm-relations-table { max-height: 230px; background: #fff; }
.crm-relations-node-records .crm-relations-table table { min-width: 420px; }
.crm-relations-subject > h3 { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 6px; margin: 0 0 3px; }
.crm-relations-subject > h3 > small { margin-inline-start: auto; color: var(--relations-muted); font-size: 11px; font-weight: 500; }
.crm-relations-contract-terms { margin-block: 6px; }
.crm-relations-product-table { background: #fff; }
.crm-relations-files { display: grid; gap: 2px; margin: 0; padding: 0; list-style: none; }
.crm-relations-files > li { display: flex; flex-wrap: wrap; align-items: center; gap: 0 4px; max-width: 185px; overflow-wrap: anywhere; }
.crm-relations-files button { max-width: 100%; }
.crm-workbench-customer-relations .crm-relations-preview-link + button { color: var(--relations-muted); font-weight: 500; }
.crm-relations-preview {
  width: min(760px, calc(100% - 24px));
  max-width: none;
  max-height: calc(100% - 24px);
  box-sizing: border-box;
  padding: 0;
  border: 1px solid var(--relations-border);
  border-radius: 6px;
  background: #fff;
  color: inherit;
}
.crm-relations-preview::backdrop { background: rgb(21 32 44 / 48%); }
.crm-relations-preview > header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 8px;
  border-bottom: 1px solid var(--relations-border);
}
.crm-relations-preview > header h3 { overflow-wrap: anywhere; }
.crm-relations-preview > header button { flex: none; }
.crm-relations-preview > :is(iframe, img) { display: block; width: 100%; height: min(70vh, 650px); border: 0; background: #fff; }
.crm-relations-preview > img { object-fit: contain; }
@container crm-relations (max-width: 485px) {
  .crm-relations-client-list { max-height: 155px; }
}
@container crm-relations-clients (max-width: 180px) {
  .crm-relations-search::placeholder { font-size: 10px; }
}
@container crm-relations-clients (min-width: 305px) {
  .crm-workbench-customer-relations[data-relations-adaptive=true] .crm-relations-client-list {
    grid-template-columns: repeat(auto-fit, minmax(min(var(--relations-client-width), 100%), 1fr));
  }
}
@container crm-relations-detail (max-width: 585px) {
  .crm-workbench-customer-relations[data-relations-adaptive=true] .crm-relations-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@container crm-relations-detail (max-width: 236px) {
  .crm-workbench-customer-relations[data-relations-adaptive=true] .crm-relations-stats { grid-template-columns: minmax(0, 1fr); }
  .crm-relations-dates { display: grid; }
  .crm-relations-dates label { justify-content: space-between; }
}
</style>
