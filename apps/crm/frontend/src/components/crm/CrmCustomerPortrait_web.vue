<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, toRaw, watch } from 'vue';
import { Download, Network, Package, Plus, Trash2, Upload, Users, X } from '@lucide/vue';
import { PlatformConfirmDialog } from '@platform-ui';
import CrmCollapsibleSection from './CrmCollapsibleSection_web.vue';
import CrmInfoCompleteness from './CrmInfoCompleteness_web.vue';
import { cooperationProductsCompleteness, customerRelationshipsCompleteness } from './customer-completeness_web.js';
import { currentCustomerProducts, normalizeCustomerProducts } from './customer-cooperation-products_web.js';
import CrmSearchableSelect from './CrmSearchableSelect.vue';
import {
  deleteCustomerPortraitAttachment, downloadCustomerPortraitAttachment, loadCustomerPortrait,
  loadCustomerContacts, loadCustomerNameOptions, saveCustomerPortrait, uploadCustomerPortraitAttachment,
} from './crm-api_web.js';

const props = defineProps({
  customerId: { type: String, required: true },
  active: { type: Boolean, default: false },
  contacts: { type: Array, default: () => [] },
  editMode: { type: Boolean, default: null },
  allowCreateCustomer: { type: Boolean, default: true },
  showCompleteness: Boolean,
});
const emit = defineEmits(['create-customer']);
const ratingDimensions = [
  ['localStatus', '当地地位'], ['businessFit', '业务关联'], ['officeScale', '办公与人数'],
  ['annualRevenue', '年度规模'], ['techCapability', '技术力量'], ['deliveryCapability', '实施力量'],
  ['userRelations', '用户关系'], ['cooperationProductRating', '合作产品'],
];
const ratingOptions = ['高', '中', '低'];
const ratingSelectOptions = ratingOptions.map(value => ({ value, label: value }));
const cooperationStatusOptions = [{ value: 'can', label: '可合作' }, { value: 'cannot', label: '不可合作' }];
const loading = ref(false);
const loaded = ref(false);
const loadSucceeded = ref(false);
const available = ref(true);
const canEdit = ref(false);
const localEditing = ref(false);
const editing = computed(() => props.editMode === null
  ? localEditing.value
  : Boolean(props.editMode && canEdit.value && available.value));
const busy = ref(false);
const error = ref('');
const revision = ref('0');
const attachments = ref([]);
const persistedProductKeys = ref(new Set());
const draft = ref(emptyPortrait());
const savedSnapshot = ref('');
const pendingDeleteId = ref('');
const deleteError = ref('');
const uploadingProductKey = ref('');
const relationSearches = reactive({});
const relatedContactDirectories = reactive({});
const relationSearchTimers = new Map();
let requestKey = 0;
let relationSearchSequence = 0;
const relationSectionRef = ref(null);
const productSectionRef = ref(null);
const errorSection = ref('');
const portraitRootRef = ref(null);

function clearRelationSearches() {
  relationSearchTimers.forEach(timer => window.clearTimeout(timer));
  relationSearchTimers.clear();
  Object.keys(relationSearches).forEach(key => { delete relationSearches[key]; });
}

function searchRelationCustomers(index, keyword) {
  window.clearTimeout(relationSearchTimers.get(index));
  const sequence = ++relationSearchSequence;
  relationSearches[index] = { sequence, keyword, loading: true, error: '', items: [] };
  relationSearchTimers.set(index, window.setTimeout(async () => {
    try {
      const items = await loadCustomerNameOptions({ scope: 'all', optionSearch: keyword, includeMeta: 0 });
      if (relationSearches[index]?.sequence === sequence) {
        relationSearches[index] = { sequence, keyword, loading: false, error: '', items };
      }
    } catch (cause) {
      if (relationSearches[index]?.sequence === sequence) {
        relationSearches[index] = { sequence, keyword, loading: false, error: cause?.message || '客户搜索失败', items: [] };
      }
    }
  }, 200));
}

function relationCustomerOptions(relation, index) {
  const items = (relationSearches[index]?.items || []).map(item => ({
    value: String(item.id || ''), label: String(item.name || item.label || ''),
    searchText: [item.owner, item.department, item.creditNo].filter(Boolean).join(' '),
  })).filter(item => item.value && item.label && item.value !== String(props.customerId));
  if (relation.userCustomerId && !items.some(item => item.value === relation.userCustomerId)) {
    items.unshift({ value: relation.userCustomerId, label: relation.userName || relation.userCustomerId });
  }
  return items;
}

function selectRelationCustomer(relation, index, customerId) {
  if (String(relation.userCustomerId || '') !== String(customerId || '')) {
    relation.relatedCustomerContactId = '';
    relation.relatedCustomerContact = '';
  }
  relation.userCustomerId = customerId;
  relation.userName = relationCustomerOptions(relation, index).find(item => item.value === customerId)?.label || '';
  if (customerId) void loadRelatedContactDirectory(customerId);
}

function relationHasContent(row) {
  return ['userCustomerId', 'userName', 'relationshipStrength', 'relationshipType',
    'currentCustomerContactId', 'currentCustomerContact', 'relatedCustomerContactId',
    'relatedCustomerContact', 'relationshipNote'].some(key => String(row[key] || '').trim());
}

function filledRelations(rows) {
  return rows.filter(relationHasContent);
}

function contactSelectOptions(contacts, contactId, contactName) {
  const items = contacts.filter(item => item?.id && item?.name).map(item => ({ value: String(item.id), label: String(item.name), searchText: [item.phone, item.wechat, item.position].filter(Boolean).join(' ') }));
  if (contactName && !items.some(item => item.value === String(contactId || '') || item.label === contactName)) {
    items.unshift({ value: String(contactId || contactName), label: contactName });
  }
  return items;
}

function currentContactOptions(relation) {
  return contactSelectOptions(props.contacts, relation.currentCustomerContactId, relation.currentCustomerContact);
}

function currentContactValue(relation) {
  return relation.currentCustomerContactId || props.contacts.find(item => item.name === relation.currentCustomerContact)?.id || relation.currentCustomerContact || '';
}

function selectCurrentContact(relation, value) {
  const contact = props.contacts.find(item => String(item.id) === String(value));
  relation.currentCustomerContactId = contact ? String(contact.id) : '';
  relation.currentCustomerContact = contact?.name || (value ? currentContactOptions(relation).find(item => item.value === value)?.label || '' : '');
}

function relatedContactOptions(relation) {
  const directory = relatedContactDirectories[relation.userCustomerId] || {};
  return contactSelectOptions(directory.items || [], relation.relatedCustomerContactId, relation.relatedCustomerContact);
}

function relatedContactValue(relation) {
  const items = relatedContactDirectories[relation.userCustomerId]?.items || [];
  return relation.relatedCustomerContactId || items.find(item => item.name === relation.relatedCustomerContact)?.id || relation.relatedCustomerContact || '';
}

function selectRelatedContact(relation, value) {
  const items = relatedContactDirectories[relation.userCustomerId]?.items || [];
  const contact = items.find(item => String(item.id) === String(value));
  relation.relatedCustomerContactId = contact ? String(contact.id) : '';
  relation.relatedCustomerContact = contact?.name || (value ? relatedContactOptions(relation).find(item => item.value === value)?.label || '' : '');
}

async function loadRelatedContactDirectory(customerId) {
  const id = String(customerId || '').trim();
  if (!id || relatedContactDirectories[id]?.loading || relatedContactDirectories[id]?.loaded) return;
  relatedContactDirectories[id] = { items: [], loading: true, loaded: false, error: '' };
  try {
    const items = await loadCustomerContacts(id);
    relatedContactDirectories[id] = { items, loading: false, loaded: true, error: '' };
  } catch (cause) {
    relatedContactDirectories[id] = { items: [], loading: false, loaded: false, error: cause?.message || '对方联系人读取失败' };
  }
}

function retryRelatedContacts(relation) {
  const id = String(relation.userCustomerId || '').trim();
  if (!id) return;
  delete relatedContactDirectories[id];
  void loadRelatedContactDirectory(id);
}

function startEdit() {
  if (!canEdit.value || busy.value) return;
  localEditing.value = true;
  error.value = '';
}

function requestRelationCustomer(relation, keyword) {
  emit('create-customer', { rowId: relation.id, name: String(keyword || '').trim() });
}

function assignCreatedCustomer(rowId, customer) {
  const relation = draft.value.dealerUserRelations.find(item => item.id === rowId);
  if (!relation || !customer?.id) return;
  relation.userCustomerId = String(customer.id);
  relation.userName = String(customer.name || '');
  relation.relatedCustomerContactId = '';
  relation.relatedCustomerContact = '';
  void loadRelatedContactDirectory(relation.userCustomerId);
}

function removeRelation(index) {
  draft.value.dealerUserRelations.splice(index, 1);
  clearRelationSearches();
}

onBeforeUnmount(clearRelationSearches);

function emptyPortrait() {
  return {
    currentYearProjects: [], historicalRelatedProjects: [], dealerUserRelations: [],
    cooperationProducts: normalizeCustomerProducts(),
    salesRating: '', nextReviewDate: '', ratingReason: '',
    ratingScores: { ...Object.fromEntries(ratingDimensions.map(([key]) => [key, ''])),
      reasons: Object.fromEntries(ratingDimensions.map(([key]) => [key, ''])), ratedAt: '' },
    customDimensions: [],
  };
}

function normalizePortrait(value) {
  const source = value && typeof value === 'object' ? value : {};
  const result = emptyPortrait();
  for (const key of ['currentYearProjects', 'historicalRelatedProjects', 'customDimensions']) {
    result[key] = Array.isArray(source[key]) ? structuredClone(toRaw(source[key])) : [];
  }
  result.dealerUserRelations = Array.isArray(source.dealerUserRelations) ? source.dealerUserRelations.map((row, index) => ({
    id: String(row.id || `legacy-relation-${index + 1}`),
    userCustomerId: String(row.userCustomerId || ''),
    userName: String(row.userName || ''),
    relationshipStrength: String(row.relationshipStrength || ''),
    relationshipType: String(row.relationshipType || ''),
    currentCustomerContactId: String(row.currentCustomerContactId || row.maintainerContactId || ''),
    currentCustomerContact: String(row.currentCustomerContact || row.maintainer || ''),
    relatedCustomerContactId: String(row.relatedCustomerContactId || ''),
    relatedCustomerContact: String(row.relatedCustomerContact || ''),
    relationshipNote: String(row.relationshipNote || row.note || ''),
  })) : [];
  result.cooperationProducts = normalizeCustomerProducts(source.cooperationProducts);
  result.salesRating = String(source.salesRating || '');
  result.nextReviewDate = String(source.nextReviewDate || '');
  result.ratingReason = String(source.ratingReason || '');
  const scores = source.ratingScores && typeof source.ratingScores === 'object' ? source.ratingScores : {};
  result.ratingScores.ratedAt = String(scores.ratedAt || '');
  for (const [key] of ratingDimensions) {
    result.ratingScores[key] = String(scores[key] || '');
    result.ratingScores.reasons[key] = String(scores.reasons?.[key] || '');
  }
  result.customDimensions = result.customDimensions.map((row, index) => ({
    id: String(row.id || `custom-${index}`), name: String(row.name || ''),
    rating: ratingOptions.includes(row.rating) ? row.rating : '', value: String(row.value || ''),
  }));
  return result;
}

function customerRelationshipData(portrait) {
  const normalized = normalizePortrait(portrait);
  return JSON.stringify({
    dealerUserRelations: filledRelations(normalized.dealerUserRelations),
    cooperationProducts: normalized.cooperationProducts,
  });
}

const dirty = computed(() => editing.value && customerRelationshipData(draft.value) !== customerRelationshipData(JSON.parse(savedSnapshot.value || '{}')));
const canUpload = computed(() => editing.value && available.value && canEdit.value && !busy.value && Boolean(props.customerId));
const visibleProducts = computed(() => currentCustomerProducts(draft.value.cooperationProducts));
const productCompleteness = computed(() => cooperationProductsCompleteness(visibleProducts.value));
const relationCompleteness = computed(() => customerRelationshipsCompleteness(draft.value.dealerUserRelations));
const completeness = computed(() => loaded.value && loadSucceeded.value && !loading.value
  ? { products: productCompleteness.value, relations: relationCompleteness.value } : null);
const pendingDeleteAttachment = computed(() => attachments.value.find(item => item.id === pendingDeleteId.value));
function attachmentNameParts(name) {
  const text = String(name || '附件');
  const separator = text.lastIndexOf('.');
  return separator > 0 && separator < text.length - 1
    ? { stem: text.slice(0, separator), suffix: text.slice(separator) }
    : { stem: text, suffix: '' };
}
const ratingTime = computed(() => {
  const value = draft.value.ratingScores.ratedAt;
  if (!value || Number.isNaN(Date.parse(value))) return '未记录';
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hour12: false,
  }).format(new Date(value));
});

async function load() {
  if (!props.customerId) return;
  const key = ++requestKey;
  loading.value = true;
  loadSucceeded.value = false;
  error.value = '';
  try {
    const data = await loadCustomerPortrait(props.customerId);
    if (key !== requestKey) return;
    draft.value = normalizePortrait(data.portrait);
    persistedProductKeys.value = new Set((data.portrait?.cooperationProducts || []).map(row => row.slotKey));
    savedSnapshot.value = JSON.stringify(draft.value);
    attachments.value = Array.isArray(data.attachments) ? data.attachments : [];
    revision.value = String(data.revision || '0');
    canEdit.value = Boolean(data.canEdit);
    available.value = true;
    loadSucceeded.value = true;
  } catch (cause) {
    if (key !== requestKey) return;
    if (cause?.status === 404) {
      available.value = false;
      error.value = '客户关系与合作产品暂不可用，请确认接口已发布且有权查看此客户';
    } else error.value = cause?.message || '客户关系与合作产品加载失败';
    draft.value = emptyPortrait();
    savedSnapshot.value = JSON.stringify(draft.value);
    attachments.value = [];
    canEdit.value = false;
  } finally {
    if (key === requestKey) { loading.value = false; loaded.value = true; }
  }
}

watch(() => props.customerId, () => {
  requestKey += 1;
  pendingDeleteId.value = '';
  deleteError.value = '';
  clearRelationSearches();
  Object.keys(relatedContactDirectories).forEach(key => { delete relatedContactDirectories[key]; });
  loaded.value = false;
  localEditing.value = false;
  draft.value = emptyPortrait();
  persistedProductKeys.value = new Set();
  savedSnapshot.value = JSON.stringify(draft.value);
  nextTick(() => {
    relationSectionRef.value?.collapse();
    productSectionRef.value?.collapse();
  });
  if (props.active) void load();
}, { immediate: true });
watch(() => props.active, active => { if (active && !loaded.value) void load(); });

function cancel() { if (!busy.value) { draft.value = JSON.parse(savedSnapshot.value); localEditing.value = false; error.value = ''; } }
async function save() {
  if (!editing.value || !available.value || !canEdit.value || busy.value) return false;
  const relations = filledRelations(draft.value.dealerUserRelations);
  if (relations.some(row => String(row.id || '').startsWith('new-') && !row.userCustomerId)) {
    error.value = '新增用户关系请先从客户列表选择用户名称';
    errorSection.value = 'relations';
    return false;
  }
  busy.value = true;
  error.value = '';
  errorSection.value = '';
  try {
    const latest = await loadCustomerPortrait(props.customerId);
    const saved = JSON.parse(savedSnapshot.value || '{}');
    if (customerRelationshipData(latest.portrait || {}) !== customerRelationshipData(saved)) {
      throw new Error('客户关系或合作产品已变化，请取消编辑并刷新后重试');
    }
    const payload = {
      ...(latest.portrait || {}),
      dealerUserRelations: JSON.parse(JSON.stringify(relations)),
      cooperationProducts: JSON.parse(JSON.stringify(draft.value.cooperationProducts)),
    };
    const data = await saveCustomerPortrait(props.customerId, payload, latest.revision);
    draft.value = normalizePortrait(data.portrait);
    persistedProductKeys.value = new Set((data.portrait?.cooperationProducts || []).map(row => row.slotKey));
    savedSnapshot.value = JSON.stringify(draft.value);
    revision.value = String(data.revision);
    attachments.value = Array.isArray(data.attachments) ? data.attachments : attachments.value;
    localEditing.value = false;
    return true;
  } catch (cause) {
    error.value = cause?.status === 409 ? '客户关系或合作产品已变化，请取消编辑并刷新后重试' : cause?.message || '客户关系保存失败';
    return false;
  } finally { busy.value = false; }
}

function addRow(key) {
  if (!editing.value) return;
  const row = key === 'customDimensions' ? { name: '', rating: '', value: '' } : {};
  draft.value[key].push({ id: `new-${crypto.randomUUID()}`, ...row });
}

async function upload(product, event) {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file || !canUpload.value) return;
  uploadingProductKey.value = product.slotKey;
  error.value = '';
  try {
    if ((dirty.value || revision.value === '0' || !persistedProductKeys.value.has(product.slotKey)) && !await save()) return;
    busy.value = true;
    const data = await uploadCustomerPortraitAttachment(props.customerId, product.slotKey, file, revision.value);
    attachments.value.push(data.item);
    revision.value = String(data.revision);
  } catch (cause) { error.value = cause?.status === 409 ? '客户关系或合作产品已变化，请取消编辑并刷新后重试' : cause?.message || '附件上传失败'; }
  finally { busy.value = false; uploadingProductKey.value = ''; }
}

function requestRemoveAttachment(id) {
  if (!editing.value || !canEdit.value || busy.value) return;
  deleteError.value = '';
  pendingDeleteId.value = id;
}
function cancelRemoveAttachment() {
  if (busy.value) return;
  pendingDeleteId.value = '';
  deleteError.value = '';
}
async function removeAttachment(id) {
  if (!editing.value || !canEdit.value || busy.value || pendingDeleteId.value !== id) return;
  busy.value = true;
  deleteError.value = '';
  try {
    const data = await deleteCustomerPortraitAttachment(props.customerId, id, revision.value);
    attachments.value = attachments.value.filter(item => item.id !== id);
    revision.value = String(data.revision);
    pendingDeleteId.value = '';
  } catch (cause) { deleteError.value = cause?.status === 409 ? '客户画像已变化，请刷新后重试' : cause?.message || '附件删除失败'; }
  finally { busy.value = false; }
}

async function download(id) {
  try {
    const { blob, filename } = await downloadCustomerPortraitAttachment(props.customerId, id);
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url; link.download = filename; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (cause) { error.value = cause?.message || '附件下载失败'; }
}

async function revealError() {
  if (errorSection.value === 'relations') relationSectionRef.value?.expand();
  await nextTick();
  const field = errorSection.value === 'relations'
    ? portraitRootRef.value?.querySelector('[aria-label^="第"][aria-label$="条关系用户名称"]')
    : null;
  (field || portraitRootRef.value)?.scrollIntoView({ block: 'center' });
  field?.focus({ preventScroll: true });
}

function collapseSections() {
  relationSectionRef.value?.collapse();
  productSectionRef.value?.collapse();
}

function expandSections() {
  relationSectionRef.value?.expand();
  productSectionRef.value?.expand();
}

watch(editing, (isEditing, wasEditing) => {
  if (isEditing && !draft.value.dealerUserRelations.length) addRow('dealerUserRelations');
  if (isEditing) nextTick(expandSections);
  if (!isEditing && wasEditing) draft.value.dealerUserRelations = filledRelations(draft.value.dealerUserRelations);
});

defineExpose({ editing, dirty, busy, canEdit, available, error, completeness, startEdit, cancel, save, reload: load, revealError, assignCreatedCustomer, collapseSections, expandSections });
</script>

<template>
  <section ref="portraitRootRef" class="customer-portrait" aria-label="客户关系与合作产品">
    <div v-if="loading" class="portrait-state" role="status">正在读取客户关系与合作产品…</div>
    <p v-if="error" class="portrait-error" role="alert">{{ error }} <button v-if="!loading && !editing" type="button" @click="load">重试</button></p>
      <CrmCollapsibleSection ref="relationSectionRef" title="客户关系" :icon="Network" :item-count="draft.dealerUserRelations.length" item-unit="条" :default-expanded="false" inline-count framed class="portrait-subsection">
        <template v-if="showCompleteness && completeness" #actions><CrmInfoCompleteness label="客户关系" :value="relationCompleteness" description="2条×6项：用户名称、关系强度、关系类型、双方联系人、关系备注；逐项计数，最多100%" /></template>
        <div class="portrait-scroll"><table aria-label="客户关系" class="portrait-table portrait-relations-table" :class="{ 'is-editing': editing }">
          <thead><tr><th>用户名称</th><th>关系强度</th><th>关系类型</th><th>本客户联系人</th><th>对方客户联系人</th><th>关系备注</th><th v-if="editing" class="portrait-sticky-action">操作</th></tr></thead>
          <tbody>
          <tr v-if="!draft.dealerUserRelations.length"><td :colspan="editing ? 7 : 6" class="portrait-empty-cell">暂无客户关系</td></tr>
          <tr v-for="(relation, index) in draft.dealerUserRelations" :key="relation.id || index">
            <td>
              <template v-if="editing">
                <CrmSearchableSelect :model-value="relation.userCustomerId || ''" :options="relationCustomerOptions(relation, index)" remote :loading="relationSearches[index]?.loading" :aria-label="`第${index + 1}条关系用户名称`" placeholder="搜索选择客户" search-placeholder="客户名称、编号或信用代码" @search="searchRelationCustomers(index, $event)" @change="selectRelationCustomer(relation, index, $event)">
                  <template v-if="allowCreateCustomer" #menu-footer="{ query, close }">
                    <button type="button" class="portrait-inline-create" :aria-label="`第${index + 1}条关系新增客户`" @mousedown.prevent @click="requestRelationCustomer(relation, query); close()"><Plus :size="13" aria-hidden="true" />新增客户</button>
                  </template>
                </CrmSearchableSelect>
                <span v-if="relation.userName && !relation.userCustomerId" class="portrait-legacy-value">原记录：{{ relation.userName }}</span>
                <span v-if="relationSearches[index]?.error" class="portrait-field-error" role="alert">{{ relationSearches[index].error }} <button type="button" @click="searchRelationCustomers(index, relationSearches[index]?.keyword || '')">重试</button></span>
              </template>
              <span v-else>{{ relation.userName || '-' }}</span>
            </td>
            <td><CrmSearchableSelect v-if="editing" :model-value="relation.relationshipStrength || ''" :options="ratingSelectOptions" :aria-label="`第${index + 1}条关系强度`" placeholder=" " @change="relation.relationshipStrength = $event" /><span v-else-if="relation.relationshipStrength" class="portrait-choice-badge" :class="`is-${relation.relationshipStrength}`">{{ relation.relationshipStrength }}</span></td>
            <td><input v-model="relation.relationshipType" :disabled="!editing" :aria-label="`第${index + 1}条关系类型`" /></td>
            <td><CrmSearchableSelect v-if="editing" :model-value="currentContactValue(relation)" :options="currentContactOptions(relation)" :aria-label="`第${index + 1}条本客户联系人`" :empty-text="props.contacts.length ? '无匹配联系人' : '请先在本客户基础信息添加联系人'" placeholder=" " @change="selectCurrentContact(relation, $event)" /><span v-else>{{ relation.currentCustomerContact || '-' }}</span></td>
            <td @focusin="editing && loadRelatedContactDirectory(relation.userCustomerId)"><CrmSearchableSelect v-if="editing" :model-value="relatedContactValue(relation)" :options="relatedContactOptions(relation)" :aria-label="`第${index + 1}条对方客户联系人`" :empty-text="relatedContactDirectories[relation.userCustomerId]?.loading ? '正在读取对方联系人' : relatedContactDirectories[relation.userCustomerId]?.error || '无可选联系人'" placeholder=" " :disabled="!relation.userCustomerId" @change="selectRelatedContact(relation, $event)" /><span v-else>{{ relation.relatedCustomerContact || '-' }}</span><button v-if="editing && relatedContactDirectories[relation.userCustomerId]?.error" type="button" class="portrait-retry-contact" @click="retryRelatedContacts(relation)">重试</button></td>
            <td><input v-model="relation.relationshipNote" :disabled="!editing" :aria-label="`第${index + 1}条关系备注`" /></td>
            <td v-if="editing" class="portrait-sticky-action"><button type="button" class="portrait-delete" :aria-label="`删除第${index + 1}条用户关系`" @click="removeRelation(index)"><Trash2 :size="16" /></button></td>
          </tr>
          <tr v-if="editing" class="portrait-add-row"><td :colspan="7"><button type="button" aria-label="新增关系" @click="addRow('dealerUserRelations')"><Plus :size="14" aria-hidden="true" />新增</button></td></tr>
          </tbody>
        </table></div>
      </CrmCollapsibleSection>

      <CrmCollapsibleSection ref="productSectionRef" title="合作产品" :icon="Package" :item-count="visibleProducts.length" :default-expanded="false" inline-count framed class="portrait-subsection">
        <template v-if="showCompleteness" #actions><CrmInfoCompleteness label="合作产品" :value="productCompleteness" /></template>
        <div class="portrait-scroll"><table aria-label="合作产品" class="portrait-table portrait-products-table">
          <thead><tr><th>产品</th><th>合作状态</th><th>本地竞品</th><th>原因</th><th>附件</th></tr></thead>
          <tbody><tr v-for="product in visibleProducts" :key="product.slotKey">
            <th scope="row" class="portrait-sticky-name">{{ product.name }}</th>
            <td><CrmSearchableSelect v-if="editing" :model-value="product.status === 'unknown' ? '' : product.status" :options="cooperationStatusOptions" :aria-label="`${product.name}合作状态`" placeholder=" " @change="product.status = $event || 'unknown'" /><span v-else-if="product.status === 'can'" class="portrait-choice-badge is-can">可合作</span><span v-else-if="product.status === 'cannot'" class="portrait-choice-badge is-cannot">不可合作</span></td>
            <td><input v-model="product.localCompetitor" :disabled="!editing" :aria-label="`${product.name}本地竞品`" /></td>
            <td><textarea v-model="product.reason" :disabled="!editing" :aria-label="`${product.name}原因`" rows="1" /></td>
            <td class="portrait-attachments">
              <div class="portrait-attachment-list">
                <div v-for="attachment in attachments.filter(item => item.productKey === product.slotKey)" :key="attachment.id" class="portrait-file" :title="attachment.name">
                  <span class="portrait-file-name"><span class="portrait-file-stem">{{ attachmentNameParts(attachment.name).stem }}</span><span class="portrait-file-suffix">{{ attachmentNameParts(attachment.name).suffix }}</span></span>
                  <button type="button" :aria-label="`下载${attachment.name}`" :title="`下载${attachment.name}`" @click="download(attachment.id)"><Download :size="14" /></button>
                  <button v-if="editing" type="button" class="portrait-delete" :disabled="busy" :aria-label="`删除${attachment.name}`" :title="`删除${attachment.name}`" aria-haspopup="dialog" @click="requestRemoveAttachment(attachment.id)"><X :size="14" /></button>
                </div>
              </div>
              <span v-if="!attachments.some(item => item.productKey === product.slotKey)" class="portrait-attachment-empty">暂无附件</span>
              <label v-if="editing" class="portrait-upload" :class="{ 'is-disabled': !canUpload }"><Upload :size="14" />{{ uploadingProductKey === product.slotKey ? '上传中…' : '上传' }}<input type="file" :disabled="!canUpload" :aria-label="`上传${product.name}附件`" @change="upload(product, $event)" /></label>
            </td>
          </tr></tbody>
        </table></div>
      </CrmCollapsibleSection>
  </section>
  <PlatformConfirmDialog :open="Boolean(pendingDeleteAttachment)" title="确认删除附件？" :message="`删除「${pendingDeleteAttachment?.name || ''}」后无法恢复。`" :busy="busy" :error="deleteError" @cancel="cancelRemoveAttachment" @confirm="removeAttachment(pendingDeleteId)" />
</template>

<style scoped>
.customer-portrait { min-width: 0; margin-top: var(--customer-card-gap, 16px); border-top: 1px solid var(--mj-border, #e2e8f0); padding-top: 16px; color: var(--mj-text, #0f172a); }
.portrait-subsection h5 { margin: 0; color: var(--mj-text, #0f172a); font-size: 13px; font-weight: 600; line-height: 20px; }
.portrait-subsection + .portrait-subsection { margin-top: var(--customer-card-gap, 12px); }
.portrait-subsection header { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px; }
.portrait-scroll { max-width: 100%; overflow-x: auto; border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-control-radius, 8px); background: var(--mj-surface, #fff); scrollbar-width: thin; }
.portrait-table { width: 100%; table-layout: fixed; border-collapse: separate; border-spacing: 0; color: var(--mj-body, #475569); font-size: 13px; }
.portrait-relations-table { min-width: 1080px; }
.portrait-relations-table.is-editing { min-width: 1210px; }
.portrait-products-table { min-width: 1068px; }
.portrait-table th, .portrait-table td { height: 42px; border-right: 1px solid var(--mj-border, #e2e8f0); border-bottom: 1px solid var(--mj-border, #e2e8f0); padding: 4px 6px; vertical-align: middle; }
.portrait-table tr > :last-child { border-right: 0; }
.portrait-table tbody tr:last-child > * { border-bottom: 0; }
.portrait-table thead th { background: var(--mj-surface-soft, #f8fafc); color: var(--mj-text, #0f172a); text-align: center; font-weight: 600; }
.portrait-table tbody th { background: #fbfdff; color: var(--mj-muted, #64748b); text-align: center; font-weight: 600; }
.portrait-table tbody tr:nth-child(even) > td { background: var(--mj-surface-soft, #f8fafc); }
.portrait-table tbody tr:not(.portrait-add-row):hover > td { background: var(--mj-primary-soft, #eff6ff); }
.portrait-table .portrait-empty-cell { height: 48px; color: var(--mj-muted, #64748b); text-align: center; }
.portrait-table input, .portrait-table select, .portrait-table textarea { box-sizing: border-box; width: 100%; min-width: 0; min-height: 36px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: 8px; padding: 7px 10px; background: #fff; color: var(--mj-text, #0f172a); font: inherit; font-size: 13px; }
.portrait-table textarea { display: block; max-height: 116px; field-sizing: content; resize: vertical; overflow: auto; }
.portrait-table input:disabled, .portrait-table select:disabled, .portrait-table textarea:disabled { background: var(--mj-surface-soft, #f8fafc); color: var(--mj-body, #475569); }
.portrait-choice-badge { display: inline-flex; min-height: 26px; align-items: center; border: 1px solid #dbe3ee; border-radius: 6px; background: #f8fafc; padding: 0 8px; color: #475569; font-size: 12px; font-weight: 600; white-space: nowrap; }
.portrait-choice-badge.is-can, .portrait-choice-badge.is-高 { border-color: #a7f3d0; background: #ecfdf5; color: #047857; }
.portrait-choice-badge.is-cannot, .portrait-choice-badge.is-低 { border-color: #fecaca; background: #fef2f2; color: #b91c1c; }
.portrait-choice-badge.is-中 { border-color: #fde68a; background: #fffbeb; color: #92400e; }
.portrait-inline-create { display: flex; width: 100%; min-height: 32px; align-items: center; gap: 6px; border: 0; border-radius: 5px; background: transparent; padding: 6px 8px; color: var(--mj-primary, #2563eb); font-size: 12px; font-weight: 600; text-align: left; cursor: pointer; }
.portrait-inline-create:hover, .portrait-inline-create:focus-visible { background: var(--mj-primary-soft, #eff6ff); }
.portrait-legacy-value { display: block; color: var(--mj-muted, #64748b); font-size: 11px; overflow-wrap: anywhere; }
.portrait-field-error { display: block; color: var(--mj-danger, #dc2626); font-size: 11px; overflow-wrap: anywhere; }
.portrait-field-error button { color: var(--mj-primary, #2563eb); }
.portrait-retry-contact { display: block; margin-top: 3px; color: var(--mj-primary, #2563eb); font-size: 11px; }
.portrait-sticky-action { position: sticky; right: 0; width: 64px; border-left: 2px solid #cbd5e1; background: #fff; text-align: center; }
tbody .portrait-sticky-action { z-index: 1; }
thead .portrait-sticky-action { z-index: 2; background: var(--mj-surface-soft, #f8fafc); }
.portrait-products-table th:first-child { position: sticky; left: 0; z-index: 1; width: 148px; border-right: 2px solid #cbd5e1; }
.portrait-products-table thead th:first-child { z-index: 2; }
.portrait-products-table th:nth-child(2), .portrait-products-table td:nth-child(2) { width: 210px; }
.portrait-products-table th:nth-child(3), .portrait-products-table td:nth-child(3) { width: 210px; }
.portrait-products-table th:nth-child(4), .portrait-products-table td:nth-child(4) { width: 260px; }
.portrait-products-table th:nth-child(5), .portrait-products-table td:nth-child(5) { width: 240px; }
.portrait-custom-row td:first-child > div { display: flex; align-items: center; gap: 4px; }
.portrait-custom-row td:first-child input { flex: 1; }
.portrait-delete { display: inline-flex; flex: 0 0 30px; width: 30px; height: 30px; align-items: center; justify-content: center; border: 0; border-radius: 6px; background: transparent; color: var(--mj-danger, #dc2626); }
.portrait-delete:hover { background: #fef2f2; }
.portrait-add-row td { padding: 0; background: var(--mj-surface-soft, #f8fafc); }
.portrait-add-row button { display: flex; width: 100%; min-height: 40px; align-items: center; justify-content: center; gap: 5px; border: 0; background: transparent; color: var(--mj-primary, #2563eb); font-size: 12px; cursor: pointer; transition: background-color 120ms ease; }
.portrait-add-row button:hover { background: var(--mj-primary-soft, #eff6ff); }
.portrait-add-row button:active { background: #dbeafe; }
.portrait-add-row button:focus-visible { outline: 2px solid var(--mj-primary, #2563eb); outline-offset: -2px; }
.portrait-attachments { vertical-align: top; text-align: right; }
.portrait-attachment-list { display: grid; gap: 4px; min-width: 0; text-align: left; }
.portrait-attachment-empty { display: block; color: var(--mj-muted, #64748b); text-align: left; }
.portrait-upload { display: inline-flex; position: relative; align-items: center; gap: 5px; min-height: 28px; margin-top: 6px; border-radius: 6px; background: var(--mj-primary, #2563eb); padding: 0 9px; color: #fff; font-size: 12px; cursor: pointer; }
.portrait-upload.is-disabled { opacity: .5; cursor: not-allowed; }
.portrait-upload input[type="file"] { position: absolute; inset: 0; width: 100%; height: 100%; min-height: 0; border: 0; padding: 0; opacity: 0; cursor: pointer; }
.portrait-file { display: flex; min-width: 0; align-items: center; gap: 4px; }
.portrait-file-name { display: flex; min-width: 0; flex: 1; white-space: nowrap; }
.portrait-file-stem { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.portrait-file-suffix { flex: 0 0 auto; white-space: nowrap; }
.portrait-file button { display: inline-flex; flex: 0 0 24px; width: 24px; height: 24px; align-items: center; justify-content: center; border: 0; border-radius: 4px; background: transparent; color: var(--mj-primary, #2563eb); }
.portrait-file button:hover { background: var(--mj-primary-soft, #eff6ff); }
.portrait-file button.portrait-delete { flex-basis: 24px; width: 24px; height: 24px; color: var(--mj-danger, #dc2626); }
.portrait-file button.portrait-delete:hover { background: #fef2f2; }
.portrait-state, .portrait-error { margin: 0 0 12px; border-radius: 6px; padding: 10px 12px; font-size: 12px; }
.portrait-state { background: var(--mj-primary-soft, #eff6ff); color: var(--mj-primary, #2563eb); }
.portrait-error { background: #fff7ed; color: #9a3412; }
.portrait-error button { margin-left: 8px; color: var(--mj-primary, #2563eb); }
</style>
