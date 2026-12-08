<script setup>
import { matchesEmployeeSearch } from './employee-search.js';
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import {
  AlertTriangle,
  CalendarRange,
  CircleAlert,
  CircleCheck,
  FileSearch,
  History,
  KeyRound,
  LoaderCircle,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Settings,
  X,
} from '@lucide/vue';
import CrmSearchableSelect from './CrmSearchableSelect.vue';
import { provincesFromSalespersonInfo } from './procurement-territory-provinces_web.js';
import {
  loadCrmRegions,
  loadCrmSalespersonInfo,
  loadProcurementRuleUsers,
  loadProcurementSettings,
  loadProcurementUserRule,
  replayProcurementRules,
  saveProcurementSettings,
  saveProcurementUserRule,
} from './crm-api_web.js';

const props = defineProps({
  crmPermission: { type: Object, default: () => ({}) },
  personalOnly: { type: Boolean, default: false },
  inDrawer: { type: Boolean, default: false },
});

const emit = defineEmits(['close', 'dirty-change', 'open-rule-settings', 'replayed', 'saved']);
const keywordKeys = ['title', 'content', 'purchaser', 'excludeTitle', 'excludeContent', 'excludePurchaser'];
const keepKeywordFields = [
  { key: 'title', label: '标题', placeholder: '新增标题关键词' },
  { key: 'content', label: '正文', placeholder: '新增正文关键词' },
  { key: 'purchaser', label: '单位', placeholder: '新增单位关键词' },
];
const excludeKeywordFields = [
  { key: 'excludeTitle', label: '标题', placeholder: '新增标题排除关键词' },
  { key: 'excludeContent', label: '正文', placeholder: '新增正文排除关键词' },
  { key: 'excludePurchaser', label: '单位', placeholder: '新增单位排除关键词' },
];

const loading = ref(true);
const saving = ref(false);
const loaded = ref(false);
const serverCanEdit = ref(false);
const canManageUsers = ref(false);
const activeView = ref('personal');
const mode = ref('template');
const revision = ref('0');
const updatedAt = ref('');
const selectedUser = ref(null);
const users = ref([]);
const userSearch = ref('');
const preferredProvinces = ref([]);
const provinceLoading = ref(true);
const provinceError = ref('');
let personalLoadSequence = 0;
const errorMessage = ref('');
const saveSucceeded = ref(false);
const snapshot = ref('');
const apiKeyInput = ref('');
const apiKeyConfigured = ref(false);
const apiKeyMasked = ref('');
const apiKeyDialogOpen = ref(false);
const apiKeyDialogRef = ref(null);
const apiKeyFieldRef = ref(null);
const apiKeyError = ref('');
let apiKeyDialogTrigger = null;
const lastSync = ref({});
const discardOpen = ref(false);
const pendingNavigation = ref(null);
const drawerCloseButtonRef = ref(null);
const replayOpen = ref(false);
const replayConfirming = ref(false);
const replaying = ref(false);
const replayUserId = ref('');
const replayStartDate = ref('');
const replayEndDate = ref('');
const replayError = ref('');
const replayFeedback = ref('');
const replayDialogRef = ref(null);
let replayDialogTrigger = null;
const templateKeywords = reactive(Object.fromEntries(keywordKeys.map(key => [key, ''])));
const templateEnabled = reactive(Object.fromEntries(keywordKeys.map(key => [key, true])));
const keywordValues = reactive(Object.fromEntries(keywordKeys.map(key => [key, ''])));
const keywordEnabled = reactive(Object.fromEntries(keywordKeys.map(key => [key, true])));
let syncPollTimer = null;

const permissionSuggestsAdmin = computed(() => Boolean(
  props.crmPermission?.canManageCrm
  || props.crmPermission?.isSystemAdmin
  || props.crmPermission?.canUseSystemAdmin
  || props.crmPermission?.permission === 'admin'
));
const isTemplateView = computed(() => activeView.value === 'template');
const fieldsEditable = computed(() => Boolean(
  loaded.value
  && serverCanEdit.value
  && !loading.value
  && !saving.value
));
const selectedUserId = computed(() => String(selectedUser.value?.userId || ''));
const filteredUsers = computed(() => {
  const query = userSearch.value.trim().toLocaleLowerCase('zh-CN');
  if (!query) return users.value;
  return users.value.filter(user => matchesEmployeeSearch(query, user) || [
    user.name,
    user.rawName,
    user.userId,
    ...(Array.isArray(user.departments) ? user.departments.map(item => item.name) : []),
  ].some(value => String(value || '').toLocaleLowerCase('zh-CN').includes(query)));
});
const replayUserOptions = computed(() => users.value.map(user => ({
  value: String(user.userId || ''),
  label: String(user.name || user.userId || ''),
  searchText: [
    user.rawName,
    user.userId,
    ...(Array.isArray(user.departments) ? user.departments.map(item => item.name) : []),
  ].filter(Boolean).join(' '),
})).filter(option => option.value));
const replayUser = computed(() => (
  users.value.find(user => String(user.userId || '') === replayUserId.value)
  || (String(selectedUser.value?.userId || '') === replayUserId.value ? selectedUser.value : null)
));
const replayUserName = computed(() => String(replayUser.value?.name || replayUser.value?.userId || replayUserId.value));

function beijingDateText(date = new Date()) {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(date);
  const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return `${values.year}-${values.month}-${values.day}`;
}

function shiftDateText(value, days) {
  const [year, month, day] = String(value || '').split('-').map(Number);
  const shifted = new Date(Date.UTC(year, month - 1, day + days));
  return `${shifted.getUTCFullYear()}-${String(shifted.getUTCMonth() + 1).padStart(2, '0')}-${String(shifted.getUTCDate()).padStart(2, '0')}`;
}

const todayDate = ref(beijingDateText());

function keywordList(value) {
  return String(value || '').split(/[\n\r,，、;；]/).map(item => item.trim()).filter(Boolean);
}

function keywordItems(key) {
  return keywordList(keywordValues[key]);
}

function rulePayload() {
  return {
    keywords: Object.fromEntries(keywordKeys.map(key => [key, String(keywordValues[key] || '')])),
    enabled: Object.fromEntries(keywordKeys.map(key => [key, Boolean(keywordEnabled[key])])),
  };
}

function serializedState() {
  return JSON.stringify({
    view: activeView.value,
    mode: mode.value,
    userId: selectedUserId.value,
    ...rulePayload(),
  });
}

const hasUnsavedChanges = computed(() => Boolean(
  loaded.value
  && serverCanEdit.value
  && (serializedState() !== snapshot.value || (isTemplateView.value && apiKeyInput.value.trim()))
));

function formatDateTime(value) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString('zh-CN', { hour12: false });
}

function syncIsRunning() {
  return ['running', 'syncing'].includes(String(lastSync.value?.status || '').trim().toLowerCase());
}

const syncStatusLabel = computed(() => ({
  idle: '尚未同步', never: '尚未同步', pending: '等待同步', queued: '等待同步',
  running: '同步中', syncing: '同步中', success: '同步成功', succeeded: '同步成功',
  failed: '同步失败', error: '同步失败',
}[String(lastSync.value?.status || '').trim().toLowerCase()] || '尚未同步'));
const syncStatusClass = computed(() => {
  const status = String(lastSync.value?.status || '').trim().toLowerCase();
  if (['success', 'succeeded'].includes(status)) return 'text-emerald-700';
  if (['failed', 'error'].includes(status)) return 'text-red-600';
  if (['pending', 'queued', 'running', 'syncing'].includes(status)) return 'text-blue-600';
  return 'text-slate-500';
});
const syncStatsItems = computed(() => {
  const labels = {
    received: '拉取', responseDuplicate: '本次重复', alreadyProcessed: '历史已处理',
    emptyContent: '无正文', unmatched: '无人命中', excluded: '全部排除', noAssignee: '无负责销售',
    archived: '新增归档', archivedExisting: '归档已有', archiveUpdated: '归档更新', evaluationSkipped: '跳过筛选', sourceConflicts: '来源冲突',
    existingPool: '池内已有', saved: '入池', recipientCandidates: '候选人员',
    recipientMatched: '人员命中', recipientUnmatched: '人员未命中', recipientExcluded: '人员排除',
  };
  const stats = lastSync.value?.stats;
  if (!stats || typeof stats !== 'object' || Array.isArray(stats)) return [];
  return Object.entries(stats)
    .filter(([key, value]) => key !== 'date' && value !== '' && value !== null && value !== undefined)
    .map(([key, value]) => ({ key, label: labels[key] || key, value }));
});

function copyRuleValues(keywords, enabled) {
  keywordKeys.forEach(key => {
    keywordValues[key] = String(keywords?.[key] ?? '');
    keywordEnabled[key] = enabled?.[key] === undefined ? true : Boolean(enabled[key]);
  });
}

function copyTemplateCache(keywords, enabled) {
  keywordKeys.forEach(key => {
    templateKeywords[key] = String(keywords?.[key] ?? '');
    templateEnabled[key] = enabled?.[key] === undefined ? true : Boolean(enabled[key]);
  });
}

function applyTemplateSettings(data) {
  activeView.value = 'template';
  mode.value = 'template';
  selectedUser.value = null;
  preferredProvinces.value = [];
  copyRuleValues(data?.keywords, data?.enabled);
  copyTemplateCache(data?.keywords, data?.enabled);
  revision.value = String(data?.revision || '');
  updatedAt.value = String(data?.updatedAt || '');
  apiKeyConfigured.value = Boolean(data?.apiKeyConfigured);
  apiKeyMasked.value = String(data?.apiKeyMasked || '');
  apiKeyInput.value = '';
  lastSync.value = data?.lastSync && typeof data.lastSync === 'object' ? data.lastSync : {};
  serverCanEdit.value = Boolean(data?.canEdit);
  loaded.value = true;
  snapshot.value = serializedState();
  scheduleSyncPoll();
}

function applyPersonalRule(data) {
  activeView.value = 'personal';
  selectedUser.value = data?.user || null;
  // The company template is the editable starting value. A personal rule is
  // only created when the user actually changes and saves that value.
  mode.value = 'custom';
  copyTemplateCache(data?.templateKeywords, data?.templateEnabled);
  copyRuleValues(data?.keywords, data?.enabled);
  preferredProvinces.value = data?.preferredProvinceSource === 'sales-territories' && Array.isArray(data?.preferredProvinces)
    ? [...new Set(data.preferredProvinces.map(value => String(value || '').trim()).filter(Boolean))]
    : [];
  revision.value = String(data?.revision ?? '0');
  updatedAt.value = String(data?.updatedAt || '');
  serverCanEdit.value = Boolean(data?.canEdit);
  canManageUsers.value = !props.personalOnly && Boolean(data?.canManageUsers || canManageUsers.value);
  if (props.personalOnly && data?.user && !users.value.length) users.value = [data.user];
  apiKeyInput.value = '';
  loaded.value = true;
  snapshot.value = serializedState();
}

async function loadUsers() {
  try {
    users.value = await loadProcurementRuleUsers();
    return true;
  } catch (error) {
    users.value = [];
    errorMessage.value = error instanceof Error ? error.message : '人员规则列表加载失败';
    return false;
  }
}

async function loadTemplate() {
  personalLoadSequence += 1;
  loading.value = true;
  errorMessage.value = '';
  saveSucceeded.value = false;
  try {
    applyTemplateSettings(await loadProcurementSettings());
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '公司模板加载失败';
  } finally {
    loading.value = false;
  }
}

async function loadPersonal(userId = '') {
  const sequence = ++personalLoadSequence;
  loading.value = true;
  loaded.value = false;
  preferredProvinces.value = [];
  provinceError.value = '';
  provinceLoading.value = true;
  errorMessage.value = '';
  saveSucceeded.value = false;
  try {
    const data = await loadProcurementUserRule(props.personalOnly ? '' : userId);
    if (sequence !== personalLoadSequence) return;
    applyPersonalRule(data);
    await loadAssignedProvinces(data, sequence);
  } catch (error) {
    if (sequence !== personalLoadSequence) return;
    errorMessage.value = error instanceof Error ? error.message : '个人规则加载失败';
  } finally {
    if (sequence === personalLoadSequence) {
      loading.value = false;
      provinceLoading.value = false;
    }
  }
}

function requestNavigation(action) {
  if (!hasUnsavedChanges.value) {
    action();
    return;
  }
  pendingNavigation.value = action;
  discardOpen.value = true;
}

function confirmDiscard() {
  const action = pendingNavigation.value;
  pendingNavigation.value = null;
  discardOpen.value = false;
  if (typeof action === 'function') action();
}

function requestLeave(action) {
  requestNavigation(action);
}

function requestDrawerClose() {
  requestLeave(() => emit('close'));
}

function focusInitialControl() {
  drawerCloseButtonRef.value?.focus?.();
}

async function openApiKeyDialog(event) {
  if (!isTemplateView.value || !fieldsEditable.value) return;
  apiKeyDialogTrigger = event.currentTarget;
  apiKeyError.value = '';
  apiKeyDialogOpen.value = true;
  await nextTick();
  apiKeyDialogRef.value?.showModal();
  apiKeyFieldRef.value?.focus();
}

async function closeApiKeyDialog() {
  if (saving.value) return;
  apiKeyInput.value = '';
  apiKeyDialogRef.value?.close();
  apiKeyDialogOpen.value = false;
  await nextTick();
  apiKeyDialogTrigger?.focus();
  scheduleSyncPoll();
}

async function saveApiKey() {
  if (!isTemplateView.value || !fieldsEditable.value || !apiKeyInput.value.trim()) return;
  const keywordDraft = rulePayload();
  saving.value = true;
  apiKeyError.value = '';
  try {
    const data = await saveProcurementSettings({
      keywords: { ...templateKeywords },
      enabled: { ...templateEnabled },
      revision: revision.value,
      apiKey: apiKeyInput.value.trim(),
    });
    applyTemplateSettings(data);
    // Saving the credential must not submit or discard keyword edits behind it.
    copyRuleValues(keywordDraft.keywords, keywordDraft.enabled);
    emit('saved');
    saving.value = false;
    await closeApiKeyDialog();
  } catch (error) {
    apiKeyError.value = error instanceof Error ? error.message : '接口密钥保存失败';
  } finally {
    saving.value = false;
    scheduleSyncPoll();
  }
}

function selectAdminView(view) {
  if (saving.value) return;
  if (view === activeView.value) return;
  requestNavigation(async () => {
    if (view === 'template') await loadTemplate();
    else {
      if (!users.value.length && !await loadUsers()) return;
      await loadPersonal(users.value[0]?.userId || '');
    }
  });
}

function selectUser(user) {
  if (props.personalOnly || saving.value || !user?.userId) return;
  if (user.userId === selectedUserId.value && !loading.value) return;
  requestNavigation(() => loadPersonal(user.userId));
}

async function loadAssignedProvinces(data, sequence = personalLoadSequence) {
  provinceLoading.value = true;
  provinceError.value = '';
  try {
    data ||= await loadProcurementUserRule(props.personalOnly ? '' : selectedUserId.value);
    if (sequence !== personalLoadSequence) return;
    if (data?.preferredProvinceSource === 'sales-territories') {
      preferredProvinces.value = Array.isArray(data.preferredProvinces) ? data.preferredProvinces : [];
      return;
    }
    if (!import.meta.env.DEV) throw new Error('负责区域接口尚未更新，请联系管理员');
    const userId = selectedUserId.value;
    const [people, regions] = await Promise.all([loadCrmSalespersonInfo(), loadCrmRegions()]);
    if (sequence !== personalLoadSequence || userId !== selectedUserId.value) return;
    preferredProvinces.value = provincesFromSalespersonInfo(people, userId, regions.items);
  } catch (error) {
    if (sequence !== personalLoadSequence) return;
    preferredProvinces.value = [];
    provinceError.value = error instanceof Error ? error.message : '负责区域加载失败';
  } finally {
    if (sequence === personalLoadSequence) provinceLoading.value = false;
  }
}

function fieldMatchesTemplate(key) {
  return String(keywordValues[key] || '') === String(templateKeywords[key] || '')
    && Boolean(keywordEnabled[key]) === Boolean(templateEnabled[key]);
}

function resetFieldToTemplate(key) {
  if (!fieldsEditable.value || isTemplateView.value || !keywordKeys.includes(key)) return;
  keywordValues[key] = String(templateKeywords[key] || '');
  keywordEnabled[key] = Boolean(templateEnabled[key]);
}

function formatKeywordInput(value) {
  return String(value || '')
    .replace(/[\p{P}\p{S}\s]+/gu, '、')
    .replace(/、+/g, '、')
    .replace(/^、+/, '');
}

function handleKeywordInput(event, key) {
  if (!fieldsEditable.value || !keywordEnabled[key] || event.isComposing) return;
  const input = event.target;
  const original = input.value;
  const caret = input.selectionStart ?? original.length;
  const formatted = formatKeywordInput(original);
  const nextCaret = formatKeywordInput(original.slice(0, caret)).length;
  keywordValues[key] = formatted;
  if (formatted === original) return;
  input.value = formatted;
  requestAnimationFrame(() => {
    if (document.activeElement === input) input.setSelectionRange(nextCaret, nextCaret);
  });
}

function normalizeKeywordText(key) {
  if (!fieldsEditable.value || !keywordEnabled[key]) return;
  keywordValues[key] = [...new Set(keywordItems(key))].join('、');
}

function replayAddedCount(data) {
  const value = data?.addedCount;
  if (value === undefined || value === null || value === '') return null;
  const count = Number(value);
  return Number.isInteger(count) && count >= 0 ? count : null;
}

function resetReplayForm() {
  todayDate.value = beijingDateText();
  replayUserId.value = isTemplateView.value ? '' : selectedUserId.value;
  replayStartDate.value = shiftDateText(todayDate.value, -13);
  replayEndDate.value = todayDate.value;
  replayConfirming.value = false;
  replayError.value = '';
}

async function focusReplayDialog() {
  await nextTick();
  replayDialogRef.value?.querySelector('input:not([disabled]), button:not([disabled])')?.focus?.();
}

async function openReplayDialog(event) {
  if (!serverCanEdit.value || loading.value || saving.value || replaying.value) return;
  if (hasUnsavedChanges.value) {
    errorMessage.value = '请先保存当前规则，再重新筛选历史数据。';
    return;
  }
  if (canManageUsers.value && !users.value.length && !await loadUsers()) return;
  replayDialogTrigger = event?.currentTarget instanceof HTMLElement ? event.currentTarget : document.activeElement;
  replayFeedback.value = '';
  resetReplayForm();
  replayOpen.value = true;
  await focusReplayDialog();
}

function closeReplayDialog({ restoreFocus = true } = {}) {
  if (!replayOpen.value || replaying.value) return;
  const trigger = replayDialogTrigger;
  replayOpen.value = false;
  replayConfirming.value = false;
  replayError.value = '';
  replayDialogTrigger = null;
  if (restoreFocus) nextTick(() => trigger?.focus?.());
}

async function reviewReplay() {
  replayError.value = '';
  if (!replayUserId.value) {
    replayError.value = '请选择需要重新筛选的人员。';
    return;
  }
  if (!replayStartDate.value || !replayEndDate.value) {
    replayError.value = '请选择完整的日期范围。';
    return;
  }
  if (replayStartDate.value > replayEndDate.value) {
    replayError.value = '开始日期不能晚于结束日期。';
    return;
  }
  if (replayEndDate.value > todayDate.value) {
    replayError.value = '结束日期不能晚于今天。';
    return;
  }
  replayConfirming.value = true;
  await nextTick();
  replayDialogRef.value?.querySelector('[data-ai-action="procurement.rule-replay.confirm"]')?.focus?.();
}

async function runReplay() {
  if (replaying.value || !replayConfirming.value) return;
  replaying.value = true;
  replayError.value = '';
  try {
    const data = await replayProcurementRules({
      userId: replayUserId.value,
      startDate: replayStartDate.value,
      endDate: replayEndDate.value,
    });
    const addedCount = replayAddedCount(data);
    if (addedCount === null) throw new Error('历史回放返回结果缺少有效的新增数量');
    const matchedCount = Number(data?.matchedCount || 0);
    const removedPendingCount = Number(data?.removedPendingCount || 0);
    const preservedProcessedCount = Number(data?.preservedProcessedCount || 0);
    const remainingPendingCount = Number(data?.remainingPendingCount || 0);
    const result = {
      userId: replayUserId.value,
      userName: replayUserName.value,
      startDate: replayStartDate.value,
      endDate: replayEndDate.value,
      matchedCount,
      addedCount,
      removedPendingCount,
      preservedProcessedCount,
      remainingPendingCount,
    };
    replayFeedback.value = `${result.userName}的情报池已按当前规则重建：命中 ${matchedCount} 条，新增待处理 ${addedCount} 条，移除失配待处理 ${removedPendingCount} 条，保留已处理 ${preservedProcessedCount} 条，剩余待处理 ${remainingPendingCount} 条。`;
    emit('replayed', result);
    replaying.value = false;
    closeReplayDialog();
  } catch (error) {
    replayError.value = error instanceof Error ? error.message : '历史数据重新筛选失败';
  } finally {
    replaying.value = false;
  }
}

function handleReplayDialogKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    closeReplayDialog();
    return;
  }
  if (event.key !== 'Tab') return;
  const focusable = [...(replayDialogRef.value?.querySelectorAll(
    'button:not([disabled]), input:not([disabled]), [href], [tabindex]:not([tabindex="-1"])',
  ) || [])].filter(element => element.getClientRects().length);
  if (!focusable.length) {
    event.preventDefault();
    return;
  }
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

async function saveCurrent() {
  if (!serverCanEdit.value || saving.value || !hasUnsavedChanges.value) return;
  if (!isTemplateView.value && (provinceLoading.value || provinceError.value)) {
    errorMessage.value = provinceError.value || '负责区域尚未加载完成';
    return;
  }
  keywordKeys.forEach(key => { keywordValues[key] = [...new Set(keywordItems(key))].join('、'); });
  saving.value = true;
  errorMessage.value = '';
  saveSucceeded.value = false;
  try {
    if (isTemplateView.value) {
      const payload = { ...rulePayload(), revision: revision.value };
      if (apiKeyInput.value.trim()) payload.apiKey = apiKeyInput.value.trim();
      applyTemplateSettings(await saveProcurementSettings(payload));
    } else {
      const payload = {
        userId: canManageUsers.value ? selectedUserId.value : undefined,
        mode: mode.value,
        revision: revision.value,
        preferredProvinces: preferredProvinces.value,
        ...rulePayload(),
      };
      const data = await saveProcurementUserRule(payload);
      applyPersonalRule(data);
      await loadAssignedProvinces(data);
      if (canManageUsers.value) {
        users.value = users.value.map(user => user.userId === selectedUserId.value ? {
          ...user,
          mode: mode.value,
          ruleRevision: revision.value,
          ruleUpdatedAt: updatedAt.value,
        } : user);
      }
    }
    saveSucceeded.value = true;
    emit('saved');
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '规则保存失败';
  } finally {
    saving.value = false;
  }
}

function clearSyncPoll() {
  if (syncPollTimer !== null) window.clearTimeout(syncPollTimer);
  syncPollTimer = null;
}

function scheduleSyncPoll() {
  clearSyncPoll();
  if (!isTemplateView.value || !syncIsRunning() || hasUnsavedChanges.value || saving.value) return;
  syncPollTimer = window.setTimeout(async () => {
    syncPollTimer = null;
    if (!hasUnsavedChanges.value && !saving.value && !apiKeyDialogOpen.value && isTemplateView.value) await loadTemplate();
  }, 5000);
}

watch(hasUnsavedChanges, dirty => {
  if (dirty) saveSucceeded.value = false;
  emit('dirty-change', dirty);
  scheduleSyncPoll();
}, { immediate: true });

onMounted(async () => {
  if (permissionSuggestsAdmin.value && !props.personalOnly) {
    canManageUsers.value = true;
    await Promise.all([loadTemplate(), loadUsers()]);
  } else {
    await loadPersonal();
  }
});

onBeforeUnmount(() => {
  clearSyncPoll();
  emit('dirty-change', false);
});

defineExpose({
  focusInitialControl,
  hasPendingChanges: () => hasUnsavedChanges.value,
  requestLeave,
});
</script>

<template>
  <div
    class="flex h-full min-h-0 flex-col overflow-hidden bg-white text-slate-900"
    :class="props.inDrawer ? 'border-0' : 'rounded-lg border border-slate-200 shadow-sm'"
  >
    <header class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
      <div class="flex min-w-0 items-center gap-3">
        <div class="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-blue-50 text-blue-600"><FileSearch class="h-4 w-4" /></div>
        <div class="min-w-0"><div :id="props.inDrawer ? 'procurement-rule-settings-drawer-title' : undefined" class="text-sm font-bold">{{ props.personalOnly ? '我的规则' : props.inDrawer ? '规则设置' : '情报规则' }}</div><div class="mt-0.5 truncate text-xs text-slate-400">{{ props.personalOnly ? '我的招采关键词设置' : '公司模板与个人招采关键词' }}</div></div>
      </div>
      <div class="flex shrink-0 items-center gap-2">
        <button
          v-if="props.personalOnly && permissionSuggestsAdmin"
          type="button"
          class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
          aria-haspopup="dialog"
          data-ai-action="procurement.rule-settings.open"
          @click="emit('open-rule-settings', $event.currentTarget)"
        >
          <Settings class="h-3.5 w-3.5" />规则设置
        </button>
        <button
          v-if="isTemplateView && serverCanEdit"
          type="button"
          :disabled="!fieldsEditable"
          class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
          aria-haspopup="dialog"
          @click="openApiKeyDialog"
        >
          <KeyRound class="h-3.5 w-3.5" />接口密钥设置
        </button>
        <button
          v-if="loaded && serverCanEdit"
          type="button"
          class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-slate-400"
          :disabled="loading || saving || replaying"
          :title="hasUnsavedChanges ? '请先保存当前规则' : '按已保存规则重新筛选历史数据'"
          aria-haspopup="dialog"
          data-ai-action="procurement.rule-replay.open"
          @click="openReplayDialog"
        >
          <History class="h-3.5 w-3.5" />历史回放
        </button>
        <button type="button" :disabled="!serverCanEdit || loading || saving || !hasUnsavedChanges" class="inline-flex h-8 items-center gap-1.5 rounded-md border px-3 text-xs font-semibold" :class="serverCanEdit && !loading && !saving && hasUnsavedChanges ? 'border-blue-600 bg-blue-600 text-white hover:bg-blue-700' : 'cursor-not-allowed border-slate-200 bg-slate-50 text-slate-400'" @click="saveCurrent">
          <LoaderCircle v-if="saving" class="h-3.5 w-3.5 animate-spin" /><Save v-else class="h-3.5 w-3.5" />{{ saving ? '保存中' : '保存设置' }}
        </button>
        <button
          v-if="props.inDrawer"
          ref="drawerCloseButtonRef"
          type="button"
          class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          aria-label="关闭规则设置"
          title="关闭"
          @click="requestDrawerClose"
        >
          <X class="h-4 w-4" />
        </button>
      </div>
    </header>

    <div v-if="canManageUsers && !props.personalOnly" class="flex h-11 shrink-0 items-stretch gap-6 border-b border-slate-200 bg-white px-5" role="tablist" aria-label="情报规则类型">
      <button type="button" role="tab" class="relative px-1 text-sm font-semibold" :class="isTemplateView ? 'text-blue-600' : 'text-slate-500 hover:text-slate-800'" @click="selectAdminView('template')">公司模板<span v-if="isTemplateView" class="absolute inset-x-0 bottom-0 h-0.5 bg-blue-600" /></button>
      <button type="button" role="tab" class="relative px-1 text-sm font-semibold" :class="!isTemplateView ? 'text-blue-600' : 'text-slate-500 hover:text-slate-800'" @click="selectAdminView('personal')">人员规则<span v-if="!isTemplateView" class="absolute inset-x-0 bottom-0 h-0.5 bg-blue-600" /></button>
    </div>

    <main class="min-h-0 flex-1 overflow-hidden bg-slate-50/50">
      <div v-if="loading && !loaded" class="flex h-full items-center justify-center gap-2 text-sm text-slate-500"><LoaderCircle class="h-4 w-4 animate-spin" />正在加载情报规则...</div>
      <div v-else class="flex h-full min-h-0">
        <aside v-if="canManageUsers && !props.personalOnly && !isTemplateView" class="flex w-72 shrink-0 flex-col border-r border-slate-200 bg-white">
          <div class="border-b border-slate-200 p-3">
            <div class="relative"><Search class="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" /><input v-model="userSearch" class="h-9 w-full rounded-md border border-slate-200 pl-8 pr-3 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="搜索人员或部门" /></div>
          </div>
          <div class="min-h-0 flex-1 overflow-y-auto py-1">
            <button v-for="user in filteredUsers" :key="user.userId" type="button" class="flex w-full items-center gap-3 border-l-2 px-3 py-2.5 text-left" :class="selectedUserId === user.userId ? 'border-blue-600 bg-blue-50' : 'border-transparent hover:bg-slate-50'" @click="selectUser(user)">
              <div class="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-slate-100 text-xs font-bold text-slate-600">{{ String(user.name || user.userId).slice(0, 1) }}</div>
              <div class="min-w-0 flex-1"><div class="truncate text-sm font-semibold text-slate-800">{{ user.name || user.userId }}</div><div class="mt-0.5 truncate text-[11px] text-slate-400">{{ (user.departments || []).map(item => item.name).join(' / ') || user.userId }}</div></div>
              <span class="shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold" :class="user.mode === 'custom' ? 'bg-blue-50 text-blue-700' : 'bg-slate-100 text-slate-500'">{{ user.mode === 'custom' ? '个人' : '模板' }}</span>
            </button>
            <div v-if="!filteredUsers.length" class="px-4 py-10 text-center text-xs text-slate-400">没有匹配人员</div>
          </div>
        </aside>

        <div class="min-w-0 flex-1 overflow-y-auto p-4 sm:p-5">
          <div class="w-full space-y-3">
            <div v-if="errorMessage || saveSucceeded" class="flex items-start gap-2 rounded-md border px-3 py-2 text-sm" :class="errorMessage ? 'border-red-200 bg-red-50 text-red-700' : 'border-emerald-200 bg-emerald-50 text-emerald-700'">
              <CircleAlert v-if="errorMessage" class="mt-0.5 h-4 w-4 shrink-0" /><CircleCheck v-else class="mt-0.5 h-4 w-4 shrink-0" /><span>{{ errorMessage || '设置已保存，仅对以后同步的数据生效。' }}</span>
              <button v-if="errorMessage && !loaded" type="button" class="ml-auto inline-flex h-7 items-center gap-1 rounded border border-red-200 bg-white px-2 text-xs font-semibold" @click="isTemplateView ? loadTemplate() : loadPersonal(selectedUserId)"><RefreshCw class="h-3.5 w-3.5" />重试</button>
            </div>
            <div v-if="replayFeedback" role="status" class="flex items-start gap-2 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
              <CircleCheck class="mt-0.5 h-4 w-4 shrink-0" />
              <span class="min-w-0 flex-1">{{ replayFeedback }}</span>
              <button type="button" class="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded text-emerald-600 hover:bg-emerald-100" aria-label="关闭历史回放结果" @click="replayFeedback = ''"><X class="h-3.5 w-3.5" /></button>
            </div>

            <section v-if="!isTemplateView" class="border border-slate-200 bg-white px-4 py-3">
              <div class="flex items-center gap-4">
                <label id="preferred-provinces-label" class="w-28 shrink-0 text-sm font-semibold text-slate-700">我需求的省份</label>
                <div class="min-w-0 flex-1">
                  <div role="group" aria-labelledby="preferred-provinces-label" :aria-busy="provinceLoading" class="flex min-h-9 flex-wrap items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm">
                    <span v-if="provinceLoading" role="status" class="text-slate-500">正在读取负责区域…</span>
                    <template v-else-if="!provinceError">
                      <span v-for="province in preferredProvinces" :key="province" class="rounded bg-blue-50 px-2 py-0.5 text-blue-700">{{ province }}</span>
                      <span v-if="!preferredProvinces.length" class="text-slate-500">暂未分配负责区域</span>
                    </template>
                  </div>
                  <div v-if="provinceError" role="alert" class="mt-1.5 flex items-center justify-between gap-3 text-xs text-red-600">
                    <span>{{ provinceError }}</span>
                    <button type="button" class="shrink-0 font-semibold text-blue-600 hover:text-blue-700" @click="loadAssignedProvinces()">重新加载</button>
                  </div>
                  <p class="mt-1.5 text-xs text-slate-500">按设置中的负责区域自动确定，不能在此修改。</p>
                </div>
              </div>
            </section>

            <section v-for="group in [{ title: '保留关键词', number: 1, fields: keepKeywordFields, tone: 'keep' }, { title: '排除关键词', number: 2, fields: excludeKeywordFields, tone: 'exclude' }]" :key="group.title" class="border border-slate-200 bg-white">
              <div class="flex items-center gap-3 border-b border-slate-200 px-4 py-3"><div class="flex h-7 w-7 items-center justify-center rounded-md text-xs font-bold" :class="group.tone === 'keep' ? 'bg-emerald-50 text-emerald-700' : 'bg-red-50 text-red-700'">{{ group.number }}</div><div class="text-base font-bold">{{ group.title }}</div></div>
              <div class="grid divide-y divide-slate-200 lg:grid-cols-3 lg:divide-x lg:divide-y-0">
                <div v-for="field in group.fields" :key="field.key" class="min-w-0 px-4 py-3.5">
                  <div class="mb-2.5 flex h-6 items-center justify-between gap-3 text-xs font-semibold text-slate-700">
                    <div class="flex items-center gap-2"><span>{{ field.label }}</span><span class="font-normal text-slate-400">{{ keywordItems(field.key).length }} 个</span></div>
                    <div class="flex items-center gap-3">
                      <label class="inline-flex items-center gap-2" :class="fieldsEditable ? 'cursor-pointer' : 'cursor-default'"><span class="font-medium text-slate-500">启用</span><input v-model="keywordEnabled[field.key]" type="checkbox" role="switch" class="peer sr-only" :disabled="!fieldsEditable" /><span class="relative h-5 w-9 rounded-full transition-colors" :class="keywordEnabled[field.key] ? (group.tone === 'keep' ? 'bg-emerald-500' : 'bg-red-500') : 'bg-slate-300'"><span class="absolute top-0.5 h-4 w-4 rounded-full bg-white shadow-sm transition-transform" :class="keywordEnabled[field.key] ? 'translate-x-[18px]' : 'translate-x-0.5'" /></span></label>
                      <button
                        v-if="!isTemplateView"
                        type="button"
                        class="inline-flex h-6 items-center gap-1 rounded px-1.5 text-[11px] font-semibold"
                        :class="fieldsEditable && !fieldMatchesTemplate(field.key) ? 'text-blue-600 hover:bg-blue-50' : 'cursor-not-allowed text-slate-300'"
                        :disabled="!fieldsEditable || fieldMatchesTemplate(field.key)"
                        :aria-label="`重置${group.title}${field.label}`"
                        :title="`恢复公司模板中的${field.label}设置`"
                        @click="resetFieldToTemplate(field.key)"
                      >
                        <RotateCcw class="h-3.5 w-3.5" />重置
                      </button>
                    </div>
                  </div>
                  <textarea :value="keywordValues[field.key]" :readonly="!fieldsEditable || !keywordEnabled[field.key]" :placeholder="fieldsEditable && keywordEnabled[field.key] ? field.placeholder : '暂无关键词'" spellcheck="false" class="block min-h-[150px] w-full resize-none rounded-md border px-3 py-2.5 text-sm leading-7 outline-none" :class="fieldsEditable && keywordEnabled[field.key] ? (group.tone === 'keep' ? 'border-slate-200 bg-white focus:border-blue-400 focus:ring-2 focus:ring-blue-100' : 'border-red-200 bg-red-50/30 focus:border-red-400 focus:ring-2 focus:ring-red-100') : 'cursor-default border-slate-200 bg-slate-50 text-slate-500'" @input="handleKeywordInput($event, field.key)" @compositionend="handleKeywordInput($event, field.key)" @blur="normalizeKeywordText(field.key)" />
                </div>
              </div>
            </section>
          </div>
        </div>
      </div>
    </main>

    <Teleport to="body">
      <dialog
        v-if="apiKeyDialogOpen"
        ref="apiKeyDialogRef"
        class="procurement-api-key-dialog"
        aria-labelledby="procurement-api-key-title"
        :aria-busy="saving"
        v-backdrop-dismiss="closeApiKeyDialog"
        @cancel.prevent.stop="closeApiKeyDialog"
        @keydown.esc.stop
      >
        <form class="w-full max-w-xl overflow-hidden rounded-xl border border-slate-200 bg-white text-slate-900 shadow-xl" @submit.prevent="saveApiKey" @click.stop>
          <header class="flex items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
            <h2 id="procurement-api-key-title" class="flex items-center gap-2 text-base font-semibold"><KeyRound class="h-4 w-4 text-blue-600" />接口密钥设置</h2>
            <button type="button" :disabled="saving" class="flex h-8 w-8 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100 disabled:opacity-50" aria-label="关闭接口密钥设置" @click="closeApiKeyDialog"><X class="h-4 w-4" /></button>
          </header>
          <div class="max-h-[65vh] space-y-4 overflow-y-auto px-5 py-4">
            <div>
              <div class="mb-2 flex items-center justify-between gap-3 text-sm"><label for="procurement-api-key" class="font-semibold">{{ apiKeyConfigured ? '替换接口密钥' : '填写接口密钥' }}</label><span v-if="apiKeyConfigured" class="text-xs text-emerald-600">已配置{{ apiKeyMasked ? `（${apiKeyMasked}）` : '' }}</span></div>
              <input id="procurement-api-key" ref="apiKeyFieldRef" v-model="apiKeyInput" type="password" autocomplete="new-password" :disabled="saving" :placeholder="apiKeyConfigured ? '不填写则保留原密钥' : '请输入接口密钥'" class="h-9 w-full rounded-md border border-slate-200 px-3 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-50" />
            </div>
            <div class="rounded-md bg-slate-50 px-3 py-2.5 text-xs leading-6 text-slate-500">
              <div class="flex justify-between gap-3"><span>同步状态</span><span class="font-semibold" :class="syncStatusClass">{{ syncStatusLabel }}</span></div>
              <div v-if="lastSync.stats?.date" class="flex justify-between gap-3"><span>同步日期</span><span class="text-slate-700">{{ lastSync.stats.date }}</span></div>
              <div v-if="updatedAt" class="flex justify-between gap-3"><span>模板更新</span><span class="text-slate-700">{{ formatDateTime(updatedAt) }}</span></div>
              <div v-if="syncStatsItems.length" class="mt-1 flex flex-wrap gap-x-3 text-slate-600"><span v-for="item in syncStatsItems" :key="item.key">{{ item.label }} {{ item.value }}</span></div>
              <div v-if="lastSync.lastError" class="mt-1 break-words text-red-600">{{ lastSync.lastError }}</div>
            </div>
            <p v-if="apiKeyError" role="alert" class="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{{ apiKeyError }}</p>
          </div>
          <footer class="flex justify-center gap-3 border-t border-slate-200 bg-slate-50 px-5 py-3">
            <button type="button" :disabled="saving" class="h-9 rounded-md border border-slate-200 bg-white px-4 text-sm font-semibold text-slate-600 hover:bg-slate-100 disabled:opacity-50" @click="closeApiKeyDialog">取消</button>
            <button type="submit" :disabled="saving || !apiKeyInput.trim()" class="h-9 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50">{{ saving ? '保存中' : '保存' }}</button>
          </footer>
        </form>
      </dialog>
      <div
        v-if="replayOpen"
        data-crm-overlay-root
        class="fixed inset-0 z-[2147483647] flex items-center justify-center p-4"
        @keydown="handleReplayDialogKeydown"
      >
        <div data-crm-overlay-backdrop class="absolute inset-0 bg-slate-950/55" v-backdrop-dismiss="closeReplayDialog" />
        <section
          ref="replayDialogRef"
          data-crm-overlay-content
          role="dialog"
          aria-modal="true"
          aria-labelledby="procurement-rule-replay-title"
          aria-describedby="procurement-rule-replay-description"
          class="w-[min(520px,calc(100vw-32px))] overflow-hidden rounded-lg border border-slate-200 bg-white shadow-2xl"
          @click.stop
        >
          <header class="flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-4">
            <div class="flex min-w-0 items-start gap-3">
              <div class="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-blue-50 text-blue-600"><CalendarRange class="h-4 w-4" /></div>
              <div class="min-w-0">
                <h3 id="procurement-rule-replay-title" class="text-base font-bold text-slate-900">历史情报回访</h3>
                <p id="procurement-rule-replay-description" class="mt-1 text-xs leading-5 text-slate-500">按人员当前已保存的规则重建指定日期内的待处理关系。</p>
              </div>
            </div>
            <button type="button" :disabled="replaying" class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:cursor-not-allowed disabled:opacity-40" aria-label="关闭历史规则回放" @click="closeReplayDialog"><X class="h-4 w-4" /></button>
          </header>

          <form v-if="!replayConfirming" @submit.prevent="reviewReplay">
            <div class="space-y-4 px-5 py-4">
              <div>
                <label id="procurement-rule-replay-user-label" class="mb-1.5 block text-sm font-semibold text-slate-700">重新筛选人员</label>
                <CrmSearchableSelect
                  v-if="canManageUsers"
                  v-model="replayUserId"
                  :options="replayUserOptions"
                  :employee-directory="users"
                  :clearable="false"
                  placeholder="请选择人员"
                  search-placeholder="搜索人员或部门"
                  empty-text="没有匹配人员"
                  aria-label="重新筛选人员"
                />
                <div v-else class="flex h-9 items-center rounded-md border border-slate-200 bg-slate-50 px-3 text-sm font-semibold text-slate-700" aria-labelledby="procurement-rule-replay-user-label">{{ replayUserName || '当前人员' }}</div>
              </div>
              <fieldset>
                <legend class="mb-1.5 text-sm font-semibold text-slate-700">公告日期范围</legend>
                <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div>
                    <label for="procurement-rule-replay-start-date" class="mb-1 block text-xs font-medium text-slate-500">开始日期</label>
                    <input id="procurement-rule-replay-start-date" v-model="replayStartDate" type="date" :max="todayDate" required class="h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
                  </div>
                  <div>
                    <label for="procurement-rule-replay-end-date" class="mb-1 block text-xs font-medium text-slate-500">结束日期</label>
                    <input id="procurement-rule-replay-end-date" v-model="replayEndDate" type="date" :min="replayStartDate || undefined" :max="todayDate" required class="h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
                  </div>
                </div>
              </fieldset>
              <div class="rounded-md border border-blue-100 bg-blue-50 px-3 py-2 text-xs leading-5 text-blue-700">新增当前规则命中的待处理情报，并移除不再命中的待处理关系；已忽略、已转商机及范围外记录保留。</div>
              <div v-if="replayError" role="alert" class="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"><CircleAlert class="mt-0.5 h-4 w-4 shrink-0" /><span>{{ replayError }}</span></div>
            </div>
            <footer class="flex justify-end gap-2 border-t border-slate-200 bg-slate-50 px-5 py-3">
              <button type="button" class="h-9 rounded-md border border-slate-200 bg-white px-4 text-sm font-semibold text-slate-600 hover:bg-slate-100" @click="closeReplayDialog">取消</button>
              <button type="submit" data-ai-action="procurement.rule-replay.review" class="h-9 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700">下一步</button>
            </footer>
          </form>

          <div v-else>
            <div class="space-y-4 px-5 py-5">
              <div class="flex items-start gap-3 rounded-md border border-amber-200 bg-amber-50 px-3.5 py-3 text-amber-800">
                <AlertTriangle class="mt-0.5 h-5 w-5 shrink-0" />
                <div><div class="text-sm font-bold">确认重建情报池</div><p class="mt-1 text-xs leading-5">将使用 {{ replayUserName }} 当前已保存的规则，重建 {{ replayStartDate }} 至 {{ replayEndDate }} 的待处理关系；移除不再命中的待处理项，已忽略和已转商机记录保持原状态。</p></div>
              </div>
              <p class="text-xs leading-5 text-slate-500">仅重建所选日期范围内的待处理关系；已忽略、已转商机和范围外记录保持原样。</p>
              <div v-if="replayError" role="alert" class="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"><CircleAlert class="mt-0.5 h-4 w-4 shrink-0" /><span>{{ replayError }}</span></div>
            </div>
            <footer class="flex justify-end gap-2 border-t border-slate-200 bg-slate-50 px-5 py-3">
              <button type="button" :disabled="replaying" class="h-9 rounded-md border border-slate-200 bg-white px-4 text-sm font-semibold text-slate-600 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50" @click="replayConfirming = false; replayError = ''">返回修改</button>
              <button type="button" :disabled="replaying" data-ai-action="procurement.rule-replay.confirm" class="inline-flex h-9 items-center gap-1.5 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300" @click="runReplay"><LoaderCircle v-if="replaying" class="h-4 w-4 animate-spin" /><History v-else class="h-4 w-4" />{{ replaying ? '重建中...' : '确认重建' }}</button>
            </footer>
          </div>
        </section>
      </div>

      <div v-if="discardOpen" data-crm-overlay-root class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/55 p-4" role="dialog" aria-modal="true" aria-labelledby="discard-procurement-rule-title">
        <section data-crm-overlay-content class="w-[min(420px,calc(100vw-32px))] rounded-lg border border-slate-200 bg-white p-5 shadow-2xl">
          <div class="flex items-start gap-3"><div class="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-amber-50 text-amber-600"><AlertTriangle class="h-5 w-5" /></div><div><h3 id="discard-procurement-rule-title" class="text-sm font-bold text-slate-900">是否放弃修改</h3><p class="mt-1.5 text-xs leading-5 text-slate-500">当前规则还有未保存内容。</p></div></div>
          <div class="mt-5 flex justify-end gap-2"><button type="button" class="h-9 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white" @click="discardOpen = false; pendingNavigation = null">继续编辑</button><button type="button" class="h-9 rounded-md bg-red-600 px-4 text-sm font-semibold text-white" @click="confirmDiscard">确认放弃</button></div>
        </section>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.procurement-api-key-dialog { position: fixed; inset: 0; width: 100vw; height: 100dvh; max-width: none; max-height: none; margin: 0; padding: 16px; border: 0; background: transparent; }
.procurement-api-key-dialog[open] { display: flex; align-items: center; justify-content: center; }
.procurement-api-key-dialog::backdrop { background: rgb(15 23 42 / 45%); }
</style>
