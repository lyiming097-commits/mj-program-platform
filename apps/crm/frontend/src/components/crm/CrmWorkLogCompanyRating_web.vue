<script setup>
import { computed, nextTick, ref, watch } from 'vue';
import { ClipboardList, FileText, Plus, Star, Trash2 } from '@lucide/vue';
import CrmCollapsibleSection from './CrmCollapsibleSection_web.vue';
import CrmInfoCompleteness from './CrmInfoCompleteness_web.vue';
import { customerStrengthCompleteness, combineCompleteness, customerSummaryCompleteness, customerRatingCompleteness } from './customer-completeness_web.js';
import CrmWorkLogDetailSection from './CrmWorkLogDetailSection_web.vue';
import { loadCustomerCompanyRating, loadCustomerPortrait, loadWorkLogCompanyRating, saveCustomerCompanyRating, saveCustomerPortrait, saveWorkLogCompanyRating } from './crm-api_web.js';

const props = defineProps({
  employeeUserId: String,
  workDate: String,
  item: Object,
  customerId: String,
  customerMode: Boolean,
  customerEditMode: { type: Boolean, default: false },
  showCompleteness: Boolean,
  products: Array,
  externalBusy: Boolean,
});
const emit = defineEmits(['saved']);
const root = ref(null);
const detailSectionRef = ref(null);
const summarySectionRef = ref(null);
const strengthSectionRef = ref(null);
const customerRatingSectionRef = ref(null);
const loading = ref(false);
const busy = ref(false);
const error = ref('');
const editable = ref(false);
const canEdit = ref(false);
const available = ref(true);
const revision = ref('0');
const updatedAt = ref('');
const draft = ref(null);
const snapshot = ref('');
const portraitRating = ref(null);
const savedPortraitRatingSnapshot = ref('');
const portraitRatingRevision = ref('0');
const customerRatingCanEdit = ref(false);
const customerRatingAvailable = ref(false);
const customerRatingError = ref('');
const errorTarget = ref(null);
let loadSerial = 0;

const questions = [
  ['businessCapability', '业务能力情况'],
  ['leadingSalesperson', '谁的业务做得最好？'],
  ['productDecisionMaker', '项目选用哪家公司的产品，谁说了算？'],
  ['purchaseDecisionMaker', '采购谁说了算？'],
  ['bossInfluence', '老板是否强势？'],
];
const ratingDimensions = [
  ['localStatus', '当地地位'], ['businessFit', '业务关联'], ['officeScale', '办公与人数'],
  ['annualRevenue', '年度规模'], ['techCapability', '技术力量'], ['deliveryCapability', '实施力量'],
  ['userRelations', '用户关系'], ['cooperationProductRating', '合作产品'],
];
const ratingOptions = ['高', '中', '低'];
const ratingSelectOptions = ratingOptions.map(value => ({ value, label: value }));
const strengthFields = [
  ['headcount', '人员数量（人）', null],
  ['orgCompleteness', '组织架构完整性', ['完整', '较完整', '不完整']],
  ['officeEnvironment', '办公室环境', ['优', '良', '一般', '较差']],
  ['buildingQuality', '写字楼档次', ['高档写字楼', '普通写字楼', '园区 / 独立办公', '其他']],
  ['registeredCapital', '注册资金（万元）', null],
  ['atmosphere', '团队气氛', ['融洽', '一般', '不融洽']],
];
const rowFields = {
  projects: [['year', '年份'], ['projectName', '中标项目'], ['endUser', '用户单位'], ['equipment', '采购设备 / 产品'], ['amount', '含税金额（万元）'], ['relevance', '与我司关联度']],
};
function defaultCustomerPortraitRating() {
  return {
    salesRating: '',
    ratingReason: '',
    ratingScores: {
      ...Object.fromEntries(ratingDimensions.map(([key]) => [key, ''])),
      reasons: Object.fromEntries(ratingDimensions.map(([key]) => [key, ''])),
      ratedAt: '',
    },
    customDimensions: [],
  };
}
portraitRating.value = defaultCustomerPortraitRating();

function normalizeCustomerPortraitRating(portrait) {
  const source = portrait && typeof portrait === 'object' ? portrait : {};
  const result = defaultCustomerPortraitRating();
  result.salesRating = String(source.salesRating || '');
  result.ratingReason = String(source.ratingReason || '');
  const scores = source.ratingScores && typeof source.ratingScores === 'object' ? source.ratingScores : {};
  result.ratingScores.ratedAt = String(scores.ratedAt || '');
  for (const [key] of ratingDimensions) {
    result.ratingScores[key] = String(scores[key] || '');
    result.ratingScores.reasons[key] = String(scores.reasons?.[key] || '');
  }
  result.customDimensions = (Array.isArray(source.customDimensions) ? source.customDimensions : []).map((row, index) => ({
    id: String(row.id || `custom-${index}`),
    name: String(row.name || ''),
    rating: ratingOptions.includes(row.rating) ? row.rating : '',
    value: String(row.value || ''),
  }));
  return result;
}

function portraitRatingSignature(value) {
  return JSON.stringify(normalizeCustomerPortraitRating(value));
}

function ratingValues(value) {
  const portrait = normalizeCustomerPortraitRating(value);
  return JSON.stringify({
    customer: portrait.salesRating,
    dimensions: ratingDimensions.map(([key]) => portrait.ratingScores[key] || ''),
    custom: portrait.customDimensions.map((row, index) => [row.id || `custom-${index}`, row.rating || ''])
      .filter(([, rating]) => rating).sort(([a], [b]) => a.localeCompare(b)),
  });
}

const profileDirty = computed(() => Boolean(draft.value && JSON.stringify(draft.value) !== snapshot.value));
const customerRatingDirty = computed(() => props.customerMode && customerRatingAvailable.value && portraitRatingSignature(portraitRating.value) !== savedPortraitRatingSnapshot.value);
const dirty = computed(() => Boolean(editable.value && (profileDirty.value || customerRatingDirty.value)));
const fieldsDisabled = computed(() => !editable.value || busy.value || props.externalBusy);
const customerId = computed(() => String(props.customerId || props.item?.customerId || '').trim());
const customerRatingOptions = ['核心客户', '重点客户', '普通客户', '低关联度客户'];
const companyStarOptions = [
  { value: 1, label: '一星 · 初步合作', classification: '初步合作' },
  { value: 2, label: '二星 · 稳定合作', classification: '稳定合作' },
  { value: 3, label: '三星 · 重点客户', classification: '重点客户' },
  { value: 4, label: '四星 · 核心客户', classification: '核心客户' },
  { value: 5, label: '五星 · 战略客户', classification: '战略客户' },
];
const customerRating = computed({
  get: () => portraitRating.value.salesRating,
  set: value => { portraitRating.value.salesRating = String(value || ''); },
});
const customerRatingTime = computed(() => {
  const value = portraitRating.value.ratingScores.ratedAt;
  if (!value || Number.isNaN(Date.parse(value))) return '未记录';
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hour12: false,
  }).format(new Date(value));
});
const customerStrengthItemCount = computed(() => strengthFields.length + questions.length + 2);
const customerRatingDimensionItemCount = computed(() => ratingDimensions.length
  + (portraitRating.value?.customDimensions?.length || 0)
  + (portraitRating.value?.ratingReason ? 1 : 0));
const summaryCompleteness = computed(() => customerSummaryCompleteness(draft.value || {}, portraitRating.value));
const strengthCompleteness = computed(() => customerStrengthCompleteness(draft.value || {}));
const ratingCompleteness = computed(() => customerRatingCompleteness(portraitRating.value, ratingDimensions.map(([key]) => key)));
const dealerCompleteness = computed(() => combineCompleteness([summaryCompleteness.value, strengthCompleteness.value, ratingCompleteness.value]));
const completeness = computed(() => props.customerMode && !loading.value && available.value && draft.value && customerRatingAvailable.value
  ? dealerCompleteness.value : null);
const companyLevel = computed({
  get: () => Number(draft.value?.level || 0),
  set: value => {
    if (!draft.value) return;
    draft.value.level = Number(value);
    draft.value.classification = companyStarOptions.find(option => option.value === draft.value.level)?.classification || '';
  },
});

function defaultProfile() {
  return {
    level: 0,
    classification: '',
    strength: {},
    association: {},
    scope: {},
    summary: '',
    projects: [],
    customers: [],
    products: (props.products || []).map(name => ({ name, status: 'unknown', reason: '', localCompetitor: '', competitorDetails: '' })),
  };
}

async function load() {
  const serial = ++loadSerial;
  if (!customerId.value) {
    loading.value = false;
    editable.value = false;
    error.value = '';
    draft.value = null;
    snapshot.value = '';
    updatedAt.value = '';
    revision.value = '0';
    portraitRating.value = defaultCustomerPortraitRating();
    savedPortraitRatingSnapshot.value = portraitRatingSignature(portraitRating.value);
    portraitRatingRevision.value = '0';
    customerRatingCanEdit.value = false;
    customerRatingAvailable.value = false;
    customerRatingError.value = '';
    return;
  }
  loading.value = true;
  error.value = '';
  if (props.customerMode) {
    canEdit.value = false;
    editable.value = false;
    draft.value = null;
    snapshot.value = '';
    portraitRating.value = defaultCustomerPortraitRating();
    savedPortraitRatingSnapshot.value = portraitRatingSignature(portraitRating.value);
    portraitRatingRevision.value = '0';
    customerRatingAvailable.value = false;
    customerRatingCanEdit.value = false;
    customerRatingError.value = '';
  }
  try {
    const data = props.customerMode
      ? await loadCustomerCompanyRating(customerId.value)
      : await loadWorkLogCompanyRating(props.employeeUserId, props.workDate, customerId.value);
    if (serial !== loadSerial) return;
    const fallback = defaultProfile();
    const saved = data.profile || {};
    draft.value = {
      ...fallback,
      ...saved,
      strength: { ...fallback.strength, ...(saved.strength || {}) },
      association: { ...fallback.association, ...(saved.association || {}) },
      scope: { ...fallback.scope, ...(saved.scope || {}) },
      projects: Array.isArray(saved.projects) ? saved.projects : fallback.projects,
      customers: Array.isArray(saved.customers) ? saved.customers : fallback.customers,
      products: Array.isArray(saved.products) ? saved.products : fallback.products,
    };
    revision.value = data.revision;
    updatedAt.value = data.updatedAt;
    canEdit.value = data.canEdit === true;
    editable.value = props.customerMode ? false : canEdit.value;
    available.value = true;
    snapshot.value = JSON.stringify(draft.value);
    if (props.customerMode) {
      try {
        const portraitData = await loadCustomerPortrait(customerId.value);
        if (serial !== loadSerial) return;
        portraitRating.value = normalizeCustomerPortraitRating(portraitData.portrait);
        savedPortraitRatingSnapshot.value = portraitRatingSignature(portraitRating.value);
        portraitRatingRevision.value = String(portraitData.revision || '0');
        customerRatingCanEdit.value = portraitData.canEdit === true;
        customerRatingAvailable.value = true;
      } catch (cause) {
        if (serial !== loadSerial) return;
        customerRatingError.value = cause?.message || '客户评级读取失败';
      }
    }
  } catch (caught) {
    if (serial === loadSerial) {
      available.value = false;
      canEdit.value = false;
      editable.value = false;
      if (props.customerMode && caught?.status === 404) {
        draft.value = defaultProfile();
        snapshot.value = JSON.stringify(draft.value);
        error.value = '经销商大客户信息暂不可用：接口未发布或客户无权查看。当前仅可预览空表，暂不能保存。';
      } else {
        draft.value = null;
        error.value = caught.message || (props.customerMode ? '经销商大客户信息读取失败' : '公司评级读取失败');
      }
    }
  } finally {
    if (serial === loadSerial) {
      loading.value = false;
      if (props.customerMode && props.customerEditMode) await nextTick(expandSections);
    }
  }
}

watch(() => [props.employeeUserId, props.workDate, customerId.value], load, { immediate: true });
watch(() => [props.customerEditMode, canEdit.value, available.value], ([active]) => {
  if (!props.customerMode) return;
  editable.value = Boolean(active && canEdit.value && available.value);
});
function expandSections() {
  detailSectionRef.value?.expand();
  summarySectionRef.value?.expand();
  strengthSectionRef.value?.expand();
  customerRatingSectionRef.value?.expand();
}
watch(() => props.customerEditMode, active => {
  if (active && props.customerMode) nextTick(expandSections);
}, { immediate: true });
watch(() => draft.value?.level, level => {
  if (!draft.value || props.customerMode || loading.value) return;
  draft.value.classification = level === 3
    ? (['核心客户', '重要客户'].includes(draft.value.classification) ? draft.value.classification : '重要客户')
    : ({ 0: '', 1: '偶尔合作', 2: '行业活跃' }[level]
      ?? companyStarOptions.find(option => option.value === level)?.classification ?? '');
}, { flush: 'sync' });

async function validate() {
  if (!draft.value) return false;
  if (!props.customerMode) {
    for (const [key, label] of questions) {
      if (!String(draft.value.strength[key] || '').trim()) {
        error.value = `请填写${label}`;
        errorTarget.value = { type: 'strength', key };
        await revealError();
        return false;
      }
    }
  }
  if (!props.customerMode) {
    for (const product of draft.value.products) {
      if (product.status === 'cannot' && (!product.reason?.trim() || !product.localCompetitor?.trim() || !product.competitorDetails?.trim())) {
        error.value = `${product.name}不能合作时，请填写原因、竞品品牌及竞品信息数据`;
        errorTarget.value = { type: 'product', name: product.name };
        await revealError();
        return false;
      }
    }
  }
  error.value = '';
  errorTarget.value = null;
  return true;
}

async function revealError() {
  detailSectionRef.value?.expand();
  if (props.customerMode && errorTarget.value?.type === 'strength') strengthSectionRef.value?.expand();
  await nextTick();
  const target = errorTarget.value;
  const field = target?.type === 'strength'
    ? root.value?.querySelector(`[data-rating-field="${CSS.escape(target.key)}"]`)
    : target?.type === 'product'
      ? [...(root.value?.querySelectorAll('[aria-label]') || [])].find(node => node.getAttribute('aria-label') === `${target.name}合作分析`)
      : null;
  const destination = field || root.value;
  destination?.scrollIntoView({ block: 'center' });
  field?.focus({ preventScroll: true });
}

async function save() {
  if (!dirty.value) {
    if (props.customerMode) editable.value = Boolean(props.customerEditMode && canEdit.value && available.value);
    return true;
  }
  if (busy.value || props.externalBusy || !editable.value || (profileDirty.value && !await validate())) return false;
  busy.value = true;
  error.value = '';
  errorTarget.value = null;
  let savedAny = false;
  let savedProfileData = null;
  try {
    if (profileDirty.value) {
      const profile = JSON.parse(JSON.stringify(draft.value));
      const data = props.customerMode
        ? await saveCustomerCompanyRating(customerId.value, profile, revision.value)
        : await saveWorkLogCompanyRating(props.employeeUserId, props.workDate, {
          customerId: customerId.value, profile, revision: revision.value,
        });
      revision.value = data.revision;
      updatedAt.value = data.updatedAt;
      canEdit.value = data.canEdit === true;
      snapshot.value = JSON.stringify(draft.value);
      savedProfileData = data;
      savedAny = true;
    }
    if (customerRatingDirty.value) {
      const latest = await loadCustomerPortrait(customerId.value);
      if (portraitRatingSignature(latest.portrait) !== savedPortraitRatingSnapshot.value) {
        throw new Error('客户评级已变化，请取消编辑并刷新后重试');
      }
      const latestRating = normalizeCustomerPortraitRating(latest.portrait);
      const payload = {
        ...(latest.portrait || {}),
        salesRating: portraitRating.value.salesRating,
        ratingReason: portraitRating.value.ratingReason,
        ratingScores: {
          ...(latest.portrait?.ratingScores || {}),
          ...portraitRating.value.ratingScores,
          reasons: { ...(latest.portrait?.ratingScores?.reasons || {}), ...portraitRating.value.ratingScores.reasons },
        },
        customDimensions: JSON.parse(JSON.stringify(portraitRating.value.customDimensions)),
      };
      if (ratingValues(latestRating) !== ratingValues(portraitRating.value)) {
        payload.ratingScores.ratedAt = new Date().toISOString();
      }
      const data = await saveCustomerPortrait(customerId.value, {
        ...payload,
      }, latest.revision);
      portraitRating.value = normalizeCustomerPortraitRating(data.portrait);
      savedPortraitRatingSnapshot.value = portraitRatingSignature(portraitRating.value);
      portraitRatingRevision.value = String(data.revision || latest.revision || '0');
      savedAny = true;
    }
    editable.value = props.customerMode
      ? Boolean(props.customerEditMode && canEdit.value && available.value)
      : canEdit.value;
    if (savedAny) emit('saved', savedProfileData);
    return true;
  } catch (caught) {
    if (savedAny) emit('saved', savedProfileData);
    error.value = caught.message || `${props.customerMode ? '经销商大客户信息' : '公司评级'}保存失败，填写内容已保留`;
    errorTarget.value = null;
    return false;
  } finally {
    busy.value = false;
  }
}

function startEdit() {
  if (props.customerMode && canEdit.value && available.value && !busy.value) {
    editable.value = true;
    error.value = '';
    nextTick(expandSections);
  }
}

function cancel() {
  if (!props.customerMode || busy.value) return;
  draft.value = snapshot.value ? JSON.parse(snapshot.value) : defaultProfile();
  portraitRating.value = savedPortraitRatingSnapshot.value
    ? normalizeCustomerPortraitRating(JSON.parse(savedPortraitRatingSnapshot.value))
    : defaultCustomerPortraitRating();
  editable.value = false;
  error.value = '';
}

async function addRatingDimension() {
  if (!editable.value || !customerRatingCanEdit.value || busy.value || props.externalBusy) return;
  const id = `new-${crypto.randomUUID()}`;
  portraitRating.value.customDimensions.push({ id, name: '', rating: '', value: '' });
  await nextTick();
  root.value?.querySelector(`[data-custom-dimension-id="${id}"] input`)?.focus();
}

defineExpose({ dirty, busy, loading, error, editable, canEdit, available, completeness, startEdit, cancel, validate, save, reload: load, revealError, expandSections });
</script>

<template>
  <div ref="root" class="rating-inline" :class="{ 'is-customer-mode': customerMode }" data-worklog-section="company-rating">
    <CrmWorkLogDetailSection ref="detailSectionRef" :title="customerMode ? '经销商大客户信息' : '公司评级'" :collapsible="customerMode" :item-count="customerMode ? 3 : null" item-unit="个子表单">
      <template v-if="updatedAt || (customerMode && showCompleteness)" #actions>
        <span v-if="updatedAt" class="rating-updated">最近评价：{{ new Date(updatedAt).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) }}</span>
        <CrmInfoCompleteness v-if="customerMode && showCompleteness && !loading && draft" label="经销商大客户信息" :value="dealerCompleteness" />
      </template>

    <p v-if="!customerId" class="rating-message">保存客户登记信息后，可在此填写{{ customerMode ? '经销商大客户信息' : '公司评级' }}。</p>
    <p v-else-if="loading" class="rating-message" role="status">正在读取{{ customerMode ? '经销商大客户信息' : '公司评级' }}…</p>
    <div v-else-if="draft" class="rating-content">
      <p v-if="error" class="rating-message is-error" role="alert">{{ error }}</p>
      <CrmCollapsibleSection v-if="customerMode" ref="summarySectionRef" title="客户摘要" :icon="FileText" :item-count="6" :default-expanded="false" inline-count framed class="rating-group">
        <template v-if="showCompleteness" #actions><CrmInfoCompleteness label="客户摘要" :value="summaryCompleteness" /></template>
        <fieldset class="rating-group-fields" :disabled="fieldsDisabled">
          <div class="rating-table-wrap">
            <table class="rating-field-table" aria-label="客户摘要">
              <thead><tr><th scope="col">项目</th><th scope="col">内容</th></tr></thead>
              <tbody>
                <tr><th scope="row">公司星级</th><td><select v-model="companyLevel" aria-label="公司星级"><option v-for="option in companyStarOptions" :key="option.value" :value="option.value">{{ option.label }}</option><option :value="0">无评级</option></select></td></tr>
                <tr><th scope="row">客户等级</th><td><select v-model="customerRating" aria-label="客户等级" :disabled="!customerRatingAvailable || !customerRatingCanEdit"><option value="">未评级</option><option v-for="option in customerRatingOptions" :key="option" :value="option">{{ option }}</option><option v-if="customerRating && !customerRatingOptions.includes(customerRating)" :value="customerRating">{{ customerRating }}</option></select><span v-if="customerRatingError" class="rating-field-error" role="alert">{{ customerRatingError }}</span></td></tr>
                <tr><th scope="row">业务范围</th><td><select v-model="draft.scope.coverage" aria-label="业务范围"><option value="">未了解</option><option v-for="option in ['本市', '省内多市', '全省', '跨省', '全国', '其他']" :key="option">{{ option }}</option></select></td></tr>
                <tr><th scope="row">具体省市</th><td><input v-model="draft.scope.areas" aria-label="具体省市" /></td></tr>
                <tr><th scope="row">业务影响力</th><td><textarea v-model="draft.scope.focus" aria-label="业务影响力" rows="1" /></td></tr>
                <tr><th scope="row">评级依据</th><td><textarea v-model="draft.summary" aria-label="评级依据" rows="1" /></td></tr>
              </tbody>
            </table>
          </div>
        </fieldset>
      </CrmCollapsibleSection>

      <CrmCollapsibleSection ref="strengthSectionRef" :title="customerMode ? '客户更多信息' : '公司实力'" :icon="customerMode ? ClipboardList : null" :item-count="customerMode ? customerStrengthItemCount : null" :collapsible="customerMode" :default-expanded="!customerMode" :inline-count="customerMode" :framed="customerMode" class="rating-group">
        <template v-if="customerMode && showCompleteness" #actions><CrmInfoCompleteness label="客户更多信息" :value="strengthCompleteness" /></template>
        <fieldset class="rating-group-fields" :disabled="fieldsDisabled">
          <div class="rating-table-wrap">
            <table class="rating-field-table" :aria-label="customerMode ? '客户更多信息子表单' : '公司实力子表单'">
              <thead><tr><th scope="col">项目</th><th scope="col">内容</th></tr></thead>
              <tbody>
                <tr v-for="[key, label, options] in strengthFields" :key="key">
                  <th scope="row">{{ label }}</th>
                  <td><select v-if="options" v-model="draft.strength[key]" :aria-label="label"><option value="">未了解</option><option v-for="option in options" :key="option">{{ option }}</option></select><input v-else v-model="draft.strength[key]" :aria-label="label" type="number" min="0" :step="key === 'headcount' ? 1 : 'any'" /></td>
                </tr>
                <tr v-for="[key, label] in questions" :key="key"><th scope="row">{{ label }} <span v-if="!customerMode" class="rating-required" aria-hidden="true">*</span></th><td><textarea v-model="draft.strength[key]" :data-rating-field="key" :aria-label="label" :aria-required="!customerMode" rows="1" maxlength="10000" /></td></tr>
                <tr><th scope="row">其他补充</th><td><textarea v-model="draft.strength.orgNotes" aria-label="其他补充" rows="1" /></td></tr>
                <tr><th scope="row">{{ customerMode ? '客户更多信息评价' : '公司实力评价' }}</th><td><textarea v-model="draft.strength.strengthNotes" :aria-label="customerMode ? '客户更多信息评价' : '公司实力评价'" rows="1" /></td></tr>
              </tbody>
            </table>
          </div>
        </fieldset>
      </CrmCollapsibleSection>

      <fieldset v-if="!customerMode" class="rating-group-fields" :disabled="fieldsDisabled">
        <section v-if="!customerMode" class="rating-group">
          <h5>公司关联度</h5>
          <div class="rating-table-wrap">
            <table class="rating-field-table" aria-label="公司关联度子表单">
              <thead><tr><th scope="col">项目</th><th scope="col">内容</th></tr></thead>
              <tbody>
                <tr><th scope="row">和我司的关联度</th><td><select v-model="draft.association.level" aria-label="和我司的关联度"><option value="">未了解</option><option v-for="option in ['高', '中', '低', '无关联']" :key="option">{{ option }}</option></select></td></tr>
                <tr><th scope="row">关联分析</th><td><textarea v-model="draft.association.notes" aria-label="关联分析" rows="1" /></td></tr>
              </tbody>
            </table>
          </div>
          <template v-if="!customerMode">
            <h6>过往中标案例与采购设备</h6>
            <div class="rating-table-wrap">
              <table aria-label="公司评级过往项目">
                <thead><tr><th v-for="[key, label] in rowFields.projects" :key="key">{{ label }}</th><th>操作</th></tr></thead>
                <tbody>
                  <tr v-for="(row, index) in draft.projects" :key="index">
                    <td v-for="[key, label] in rowFields.projects" :key="key">
                      <select v-if="key === 'relevance'" v-model="row[key]" :aria-label="label"><option value="">未了解</option><option>高</option><option>中</option><option>低</option></select>
                      <input v-else v-model="row[key]" :aria-label="label" />
                    </td>
                    <td class="rating-actions"><button type="button" class="rating-delete" aria-label="删除案例" @click="draft.projects.splice(index, 1)"><Trash2 :size="14" aria-hidden="true" /></button></td>
                  </tr>
                  <tr v-if="!draft.projects.length"><td colspan="7" class="rating-empty">暂无过往项目</td></tr>
                </tbody>
              </table>
            </div>
            <button v-if="editable" type="button" class="rating-add" @click="draft.projects.push({})"><Plus :size="14" aria-hidden="true" />新增案例 / 采购设备</button>
          </template>
        </section>

        <section v-if="!customerMode" class="rating-group">
          <h5>合作意愿度</h5>
          <h6>产品线合作分析</h6>
          <div class="rating-table-wrap">
            <table aria-label="公司评级产品线合作分析">
              <thead><tr><th>产品系列</th><th>合作意愿</th><th>合作分析 / 不合作原因</th><th>竞品品牌 / 厂家</th><th>竞品信息数据</th></tr></thead>
              <tbody>
                <tr v-for="row in draft.products" :key="row.name">
                  <th scope="row">{{ row.name }}</th>
                  <td><select v-model="row.status" :aria-label="`${row.name}合作意愿`"><option value="unknown">待了解</option><option value="can">可能合作</option><option value="cannot">不能合作</option></select></td>
                  <td><textarea v-model="row.reason" :aria-label="`${row.name}合作分析`" /></td>
                  <td><input v-model="row.localCompetitor" :aria-label="`${row.name}竞品品牌`" /></td>
                  <td><textarea v-model="row.competitorDetails" :aria-label="`${row.name}竞品信息数据`" placeholder="型号、报价、采购量、绑定关系等" /></td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <section v-if="!customerMode" class="rating-group">
          <h5>业务与客户关系</h5>
          <div class="rating-table-wrap">
            <table class="rating-field-table" aria-label="业务范围子表单">
              <thead><tr><th scope="col">项目</th><th scope="col">内容</th></tr></thead>
              <tbody>
                <tr><th scope="row">业务覆盖范围</th><td><select v-model="draft.scope.coverage" aria-label="业务覆盖范围"><option value="">未了解</option><option v-for="option in ['本市', '省内多市', '全省', '跨省', '全国', '其他']" :key="option">{{ option }}</option></select></td></tr>
                <tr><th scope="row">具体省市 / 区域</th><td><input v-model="draft.scope.areas" aria-label="具体省市 / 区域" /></td></tr>
                <tr><th scope="row">主营业务与业务专注度</th><td><textarea v-model="draft.scope.focus" aria-label="主营业务与业务专注度" rows="1" /></td></tr>
              </tbody>
            </table>
          </div>
        </section>

        <section v-if="!customerMode" class="rating-group">
          <h5>综合评价</h5>
          <div class="rating-table-wrap">
            <table class="rating-field-table" aria-label="综合评价子表单">
              <thead><tr><th scope="col">项目</th><th scope="col">内容</th></tr></thead>
              <tbody>
                <tr><th scope="row">星级</th><td><div class="rating-levels"><label v-for="level in [3, 2, 1, 0]" :key="level" :class="{ 'is-selected': draft.level === level }"><input v-model="draft.level" type="radio" :value="level" name="worklog-company-stars" :aria-label="level ? `${level}颗星` : '无评级'" /><span :class="{ 'rating-stars': level > 0 }">{{ level ? '☆'.repeat(level) : '无评级' }}</span></label></div></td></tr>
                <tr><th scope="row">客户定位</th><td><select v-model="draft.classification" aria-label="客户定位" :disabled="draft.level !== 3"><template v-if="draft.level === 3"><option>核心客户</option><option>重要客户</option></template><option v-else :value="draft.classification">{{ draft.classification || '无评级' }}</option></select></td></tr>
                <tr><th scope="row">综合评价与评级依据</th><td><textarea v-model="draft.summary" aria-label="综合评价与评级依据" rows="1" /></td></tr>
              </tbody>
            </table>
          </div>
        </section>
      </fieldset>
      <CrmCollapsibleSection v-if="customerMode" ref="customerRatingSectionRef" title="客户评级" :icon="Star" :item-count="customerRatingDimensionItemCount" :default-expanded="false" inline-count framed class="rating-group customer-rating-dimensions">
        <template #actions><span class="rating-updated" aria-label="评级时间">评级时间：{{ customerRatingTime }}</span><CrmInfoCompleteness v-if="showCompleteness" label="客户评级" :value="ratingCompleteness" /></template>
        <p v-if="customerRatingError" class="rating-message is-error" role="alert">{{ customerRatingError }}</p>
        <div v-else-if="customerRatingAvailable" class="rating-table-wrap">
          <fieldset :disabled="!editable || busy || externalBusy || !customerRatingCanEdit">
            <table class="rating-field-table" aria-label="客户评级维度">
              <colgroup><col style="width:28%" /><col style="width:22%" /><col /></colgroup>
              <thead><tr><th scope="col">评级维度</th><th scope="col">评级</th><th scope="col">评级依据</th></tr></thead>
              <tbody>
                <tr v-for="[key, label] in ratingDimensions" :key="key">
                  <th scope="row">{{ label }}</th>
                  <td><select v-model="portraitRating.ratingScores[key]" :aria-label="`${label}评级`"><option value="">未评级</option><option v-for="option in ratingOptions" :key="option">{{ option }}</option></select></td>
                  <td><textarea v-model="portraitRating.ratingScores.reasons[key]" :aria-label="`${label}评级依据`" rows="1" /></td>
                </tr>
                <tr v-for="(dimension, index) in portraitRating.customDimensions" :key="dimension.id" class="rating-custom-row" :data-custom-dimension-id="dimension.id">
                  <td><div class="rating-custom-name"><input v-model="dimension.name" :aria-label="`第${index + 1}个调查维度名称`" placeholder="调查维度" /><button v-if="editable && customerRatingCanEdit" type="button" class="rating-delete" :aria-label="`删除第${index + 1}个调查维度`" @click="portraitRating.customDimensions.splice(index, 1)"><Trash2 :size="14" /></button></div></td>
                  <td><select v-model="dimension.rating" :aria-label="`第${index + 1}个调查维度评级`"><option value="">未评级</option><option v-for="option in ratingOptions" :key="option">{{ option }}</option></select></td>
                  <td><textarea v-model="dimension.value" :aria-label="`第${index + 1}个调查维度依据`" rows="1" /></td>
                </tr>
                <tr v-if="portraitRating.ratingReason"><th scope="row">历史总评级依据</th><td>—</td><td><textarea v-model="portraitRating.ratingReason" aria-label="历史总评级依据" rows="1" /></td></tr>
                <tr v-if="editable && customerRatingCanEdit" class="rating-add-row"><td colspan="3"><button type="button" aria-label="新增调查维度" @click="addRatingDimension"><Plus :size="14" aria-hidden="true" />新增</button></td></tr>
              </tbody>
            </table>
          </fieldset>
        </div>
      </CrmCollapsibleSection>
    </div>
    <p v-else class="rating-message is-error" role="alert">{{ error }} <button type="button" @click="load">重试读取</button></p>
    </CrmWorkLogDetailSection>
  </div>
</template>

<style scoped>
.rating-inline { width:100%; min-width:0; max-width:100%; color:var(--mj-text, #0f172a); font-size:13px; }
.rating-updated { color:var(--mj-muted, #64748b); font-size:12px; line-height:20px; }
.rating-content { display:grid; gap:14px; }
.rating-inline fieldset { min-width:0; }
.rating-group-fields { min-width:0; margin:0; padding:0; border:0; }
.rating-group { min-width:0; }
.rating-inline:not(.is-customer-mode) .rating-group + .rating-group { margin-top:var(--worklog-section-heading-gap, 20px); border-top:1px solid var(--mj-border, #e2e8f0); padding-top:var(--worklog-section-heading-gap, 20px); }
.rating-inline.is-customer-mode .rating-content { gap:var(--customer-card-gap, 12px); }
.rating-group h5 { margin:0 0 12px; color:var(--mj-text, #0f172a); font-size:13px; font-weight:600; line-height:20px; }
.rating-group h6 { margin:16px 0 8px; color:var(--mj-text, #0f172a); font-size:12px; font-weight:600; line-height:20px; }
.rating-inline label { display:flex; min-width:0; flex-direction:column; gap:6px; margin-bottom:12px; color:var(--mj-text, #0f172a); font-size:12px; font-weight:500; line-height:20px; }
.rating-inline button:focus-visible { outline:2px solid var(--mj-primary, #2563eb); outline-offset:2px; }
.rating-table-wrap { width:100%; min-width:0; overflow:auto; border:1px solid var(--mj-border, #e2e8f0); border-radius:var(--mj-control-radius, 8px); scrollbar-width:thin; }
.rating-inline table { width:100%; min-width:760px; table-layout:fixed; border-collapse:collapse; }
.rating-inline .rating-field-table { min-width:0; }
.rating-field-table thead th:first-child { width:38%; }
.rating-inline th, .rating-inline td { padding:6px 8px; border-right:1px solid var(--mj-border, #e2e8f0); border-bottom:1px solid var(--mj-border, #e2e8f0); text-align:left; vertical-align:middle; }
.rating-field-table tbody th { width:32%; line-height:20px; }
.rating-field-table tbody td { width:68%; }
.rating-field-table input:not([type="radio"]), .rating-field-table select, .rating-field-table textarea { box-sizing:border-box; display:block; width:100%; min-width:0; min-height:36px; border:1px solid var(--mj-border, #e2e8f0); border-radius:var(--mj-control-radius, 8px); background:#fff; padding:7px 10px; color:var(--mj-text, #0f172a); font:inherit; font-size:13px; }
.rating-field-table textarea { max-height:120px; field-sizing:content; resize:vertical; }
.rating-field-table input:disabled, .rating-field-table select:disabled, .rating-field-table textarea:disabled { background:var(--mj-surface-soft, #f8fafc); color:var(--mj-body, #475569); }
.rating-required { color:var(--mj-danger, #dc2626); }
.rating-inline th:last-child, .rating-inline td:last-child { border-right:0; }
.rating-inline tbody tr:last-child th, .rating-inline tbody tr:last-child td { border-bottom:0; }
.rating-inline th { background:var(--mj-surface-soft, #f8fafc); color:var(--mj-text, #0f172a); font-size:12px; font-weight:600; }
.rating-inline thead th { text-align:center; }
.rating-inline .rating-empty { padding:16px; color:var(--mj-muted, #64748b); text-align:center; }
.rating-add { display:inline-flex; align-items:center; gap:6px; min-height:32px; margin-top:12px; border:1px solid var(--mj-border, #e2e8f0); border-radius:var(--mj-control-radius, 8px); padding:0 10px; background:var(--mj-surface, #fff); color:var(--mj-primary, #2563eb); font-size:12px; font-weight:600; }
.rating-add:hover:not(:disabled) { background:var(--mj-primary-soft, #eff6ff); }
.rating-add-row td { padding:0; background:var(--mj-surface-soft, #f8fafc); }
.rating-add-row button { display:flex; width:100%; min-height:40px; align-items:center; justify-content:center; gap:5px; border:0; background:transparent; color:var(--mj-primary, #2563eb); font-size:12px; cursor:pointer; transition:background-color 120ms ease; }
.rating-add-row button:hover { background:var(--mj-primary-soft, #eff6ff); }
.rating-add-row button:active { background:#dbeafe; }
.rating-add-row button:focus-visible { outline:2px solid var(--mj-primary, #2563eb); outline-offset:-2px; }
.rating-inline td.rating-actions { text-align:center; }
.rating-delete { display:inline-flex; width:28px; height:28px; align-items:center; justify-content:center; border-radius:6px; color:var(--mj-danger, #dc2626); }
.rating-delete:hover:not(:disabled) { background:#fef2f2; }
.rating-inline button:disabled { cursor:not-allowed; opacity:.5; }
.rating-levels { display:flex; flex-wrap:wrap; gap:var(--mj-choice-gap, 6px); }
.rating-levels label { min-height:var(--mj-choice-height, 26px); flex-direction:row; align-items:center; gap:6px; border:1px solid var(--mj-border, #e2e8f0); border-radius:var(--mj-choice-radius, 6px); padding:2px var(--mj-choice-padding, 10px); margin:0; cursor:pointer; font-weight:500; }
.rating-levels label.is-selected { border-color:#93c5fd; background:var(--mj-primary-soft, #eff6ff); color:var(--mj-primary, #2563eb); }
.rating-levels input { width:14px; height:14px; accent-color:var(--mj-primary, #2563eb); }
.rating-levels .rating-stars { color:var(--mj-warning, #b45309); font-size:16px; }
.rating-field-error { display:block; margin-top:4px; color:var(--mj-danger, #dc2626); font-size:12px; }
.rating-message { padding:10px 12px; color:#64748b; }
.rating-message.is-error { color:#b91c1c; background:#fff1f2; }
.rating-message button { margin-left:8px; color:var(--mj-primary, #2563eb); }
@media (max-width: 767px) { .rating-inline { display:none; } }
</style>
