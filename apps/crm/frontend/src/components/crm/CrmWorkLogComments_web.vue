<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { LoaderCircle, X } from '@lucide/vue';
import CrmSearchableMultiSelect from './CrmSearchableMultiSelect.vue';
import { createWorkLogComment, loadWorkLogComments } from './crm-api_web.js';

const props = defineProps({
  employeeUserId: { type: String, required: true },
  workDate: { type: String, required: true },
  revision: { type: String, default: '' },
  employeeName: { type: String, default: '' },
  previewPeople: { type: Array, default: () => [] },
  reportTargets: { type: Array, default: () => [] },
  heading: { type: String, default: '评论意见' },
  composerLabel: { type: String, default: '评论内容' },
  submitLabel: { type: String, default: '发布' },
  sidePanel: Boolean,
  active: { type: Boolean, default: true },
  busy: Boolean,
  activityKey: { type: String, default: '' },
  focusCommentId: { type: String, default: '' },
  allowPreview: { type: Boolean, default: true },
  inDialog: Boolean,
  viewOnly: Boolean,
});
const emit = defineEmits(['published', 'loaded']);
const headingId = useId();
const contentId = useId();
const errorId = useId();
const scopeId = useId();
const scopePopover = ref(null);
const scopeItem = ref(null);
const scopePosition = ref({});
let scopeTrigger = null;
const SCOPE_POPOVER = { width: 320, maxHeight: 320, margin: 12, gap: 8 };
const contentInput = ref(null);
const context = ref(null);
const items = ref([]);
const commentList = ref(null);
const failedAvatars = ref(new Set());
const avatarDirectory = ref([]);
const readError = ref('');
let readObserver = null;
let readTimer = null;
let readGeneration = 0;
const visibleUnreadIds = new Set();
const readingIds = new Set();

function stopReadObserver() {
  readObserver?.disconnect(); readObserver = null;
  clearTimeout(readTimer); readTimer = null;
  visibleUnreadIds.clear();
}
function queueVisibleRead() {
  if (!props.active || readTimer || document.visibilityState !== 'visible') return;
  readTimer = setTimeout(async () => {
    readTimer = null;
    if (!props.active || document.visibilityState !== 'visible') return;
    const ids = [...visibleUnreadIds].filter(id => !readingIds.has(id)).slice(0, 100);
    if (!ids.length) return;
    const generation = readGeneration;
    const employee = props.employeeUserId, date = props.workDate;
    ids.forEach(id => readingIds.add(id));
    try {
      const { markWorkLogCommentsRead } = await import('./crm-api_web.js');
      await markWorkLogCommentsRead(employee, date, ids);
      if (generation !== readGeneration) return;
      items.value = items.value.map(item => ids.includes(item.id) ? { ...item, isUnread: false } : item);
      readError.value = '';
      window.dispatchEvent(new CustomEvent('crm-work-log-comments-read', { detail: { employeeUserId: employee, workDate: date } }));
    } catch (failure) {
      if (generation === readGeneration) readError.value = failure?.message || '评论已读状态更新失败，请重试';
    } finally {
      if (generation === readGeneration) ids.forEach(id => readingIds.delete(id));
    }
  }, 250);
}
async function observeUnreadComments() {
  stopReadObserver();
  const generation = readGeneration;
  await nextTick();
  if (!props.active || generation !== readGeneration || !context.value?.commentUnreadAvailable || previewMode.value || document.visibilityState !== 'visible') return;
  if (typeof IntersectionObserver === 'undefined') return;
  readObserver = new IntersectionObserver(entries => {
    for (const entry of entries) {
      const id = entry.target.dataset.commentId;
      if (entry.isIntersecting && entry.intersectionRect.height > 0) visibleUnreadIds.add(id);
      else visibleUnreadIds.delete(id);
    }
    queueVisibleRead();
  });
  commentList.value?.querySelectorAll('[data-comment-id][data-unread="true"]').forEach(element => readObserver.observe(element));
}
const page = ref(1);
const hasMore = ref(false);
const loading = ref(false);
const saving = ref(false);
const loadError = ref('');
const error = ref('');
const success = ref('');
const unavailable = ref(false);
const accessDenied = ref(false);
const endpointMissing = ref(false);
const previewItems = ref([]);
const previewDirectory = ref(null);
const previewDirectoryError = ref('');
const previewMode = computed(() => props.allowPreview && import.meta.env.DEV && endpointMissing.value);
const reportReplyItems = computed(() => (accessDenied.value || props.activityKey ? [] : props.reportTargets).filter(target => String(target.reply || '').trim()).map(target => ({
  id: `report-reply:${target.userId}`, content: target.reply, authorUserId: target.userId, authorName: target.userName || target.userId,
  createdAt: target.repliedAt, audienceLabels: ['日志可见人员'],
})));
const visibleItems = computed(() => [...reportReplyItems.value, ...(previewMode.value ? previewItems.value : items.value)]
  .sort((left, right) => (Date.parse(right.createdAt) || 0) - (Date.parse(left.createdAt) || 0)));
const content = ref('');
const audiences = ref([]);
const userIds = ref([]);
const targetKey = computed(() => `${props.employeeUserId}:${props.workDate}`);
const dirty = computed(() => Boolean(content.value.trim() || audiences.value.length || userIds.value.length));
const disabled = computed(() => props.busy || saving.value || loading.value || (!previewMode.value && (!context.value?.canComment || unavailable.value)));
const audienceLabels = { owner: '业务员', leader: '部门组长', supervisor: '大区经理' };
const previewRoles = computed(() => {
  const directory = previewDirectory.value;
  const employees = directory?.employees || [];
  const owner = employees.find(person => String(person.userId) === props.employeeUserId);
  const ownerDepartments = new Set((owner?.departments || []).map(department => String(department.deptId || department.id)));
  const leaders = employees.filter(person => person.departments?.some(department =>
    ownerDepartments.has(String(department.deptId || department.id)) && department.memberLevel === '组长'));
  // Both arrays follow the server's sales-organization order, as on the salesperson page.
  const departments = [...(directory?.departments || [])].sort((left, right) => Number(left.sortOrder || 0) - Number(right.sortOrder || 0));
  let departmentIndex = 0;
  const supervisors = [];
  for (const region of directory?.salesOrgSettings || []) {
    for (const department of region.departments || []) {
      const row = departments[departmentIndex++];
      if (row && ownerDepartments.has(String(row.deptId || row.id))) supervisors.push(String(region.supervisorUserId || ''));
    }
  }
  const peopleById = new Map([...(directory?.salesOrgPeople || []), ...employees, ...props.previewPeople]
    .map(person => [String(person.userId || person.value || person.id || ''), person]));
  return {
    owner: [{ userId: props.employeeUserId, name: props.employeeName || props.employeeUserId }],
    leader: leaders,
    supervisor: [...new Set(supervisors)].map(id => peopleById.get(id)).filter(Boolean),
  };
});
const options = computed(() => Object.entries(audienceLabels).map(([value, label]) => {
  const source = previewMode.value
    ? { members: previewRoles.value[value] }
    : context.value?.visibilityOptions?.find(option => option.value === value);
  const members = source?.members || [];
  return { value, label, members, disabled: source?.disabled || !members.length,
    reason: members.length ? '' : `当前没有可查看该日志的${label}` };
}));
function normalizePerson(person) {
  const userId = String(person.userId || person.value || person.id || '').trim();
  return { ...person, userId, name: person.name || person.userName || person.label || userId };
}
const people = computed(() => {
  const candidates = previewMode.value ? [
    ...(previewDirectory.value?.employees || []), ...(previewDirectory.value?.salesOrgPeople || []), ...props.previewPeople,
    { userId: props.employeeUserId, name: props.employeeName || props.employeeUserId },
  ] : context.value?.people || [];
  return [...new Map([...options.value.flatMap(option => option.members), ...candidates].map(normalizePerson)
    .filter(person => person.userId).map(person => [person.userId, person])).values()];
});
const peopleOptions = computed(() => people.value.map(person => ({ ...person, value: person.userId, label: person.name })));
const avatarPeople = computed(() => {
  const directory = new Map();
  for (const person of [...props.previewPeople, ...people.value, ...avatarDirectory.value]) {
    const id = String(person.userId || person.value || person.id || '');
    if (id) directory.set(id, { ...directory.get(id), ...person });
  }
  return directory;
});
function commentAvatar(item) {
  const person = avatarPeople.value.get(String(item.authorUserId || ''));
  const source = String(item.authorAvatarUrl || person?.avatarUrl || person?.avatar || person?.avatar_url || '').trim();
  return failedAvatars.value.has(source) ? '' : source;
}
function commentInitial(item) { return Array.from(String(item.authorName || '').trim())[0] || '人'; }
async function loadCommentAvatars() {
  if (!props.sidePanel) return;
  try {
    // The existing, permission-scoped directory exposes Employee.avatar_url and
    // shares the page's request cache. Avatar rows never become audience options.
    const { loadCrmEmployeeDirectory } = await import('./crm-api_web.js');
    const directory = await loadCrmEmployeeDirectory();
    avatarDirectory.value = [directory.items, directory.visitParticipantEmployees,
      directory.crmTransferEmployees, directory.opportunityFilterEmployees, directory.solutionEmployees]
      .flatMap(rows => Array.isArray(rows) ? rows : []).filter(person => person.avatarUrl || person.avatar || person.avatar_url);
  } catch { /* Missing or unavailable portraits keep the standard name fallback. */ }
}
const roleUserIds = computed(() => [...new Set(options.value.filter(option => audiences.value.includes(option.value))
  .flatMap(option => option.members.map(person => normalizePerson(person).userId)).filter(Boolean))]);
const selectedUserIds = computed({
  get: () => [...new Set([...roleUserIds.value, ...userIds.value])],
  set: values => { userIds.value = values.filter(id => userIds.value.includes(id) || !roleUserIds.value.includes(id)); },
});
function scopeLabels(item) {
  if (item.audiences) return item.audiences.map(key => audienceLabels[key]).filter(Boolean);
  const aliases = { 本人: '业务员', 组长: '部门组长', 大区主管: '大区经理', 其他自选: '' };
  return (item.audienceLabels || []).map(label => aliases[label] ?? label).filter(Boolean);
}
let sequence = 0;
let requestId = '';
let requestPayload = '';

function positionScope() {
  if (!scopeItem.value || !scopeTrigger?.isConnected || !scopePopover.value) return;
  const anchor = scopeTrigger.getBoundingClientRect();
  const { width: preferredWidth, maxHeight, margin, gap } = SCOPE_POPOVER;
  const width = Math.min(preferredWidth, window.innerWidth - margin * 2);
  scopePopover.value.style.width = `${width}px`;
  const height = Math.min(scopePopover.value.scrollHeight, maxHeight, window.innerHeight - margin * 2);
  const below = window.innerHeight - anchor.bottom - gap - margin;
  const top = below >= height ? anchor.bottom + gap : Math.max(margin, anchor.top - gap - height);
  scopePosition.value = { width: `${width}px`, left: `${Math.max(margin, Math.min(anchor.right - width, window.innerWidth - width - margin))}px`,
    top: `${Math.min(top, window.innerHeight - height - margin)}px`, maxHeight: `${Math.min(maxHeight, window.innerHeight - margin * 2)}px` };
}
function closeScope(restoreFocus = false) {
  const trigger = scopeTrigger;
  scopePopover.value?.hidePopover?.();
  scopeItem.value = null;
  scopeTrigger = null;
  if (restoreFocus && trigger?.isConnected) nextTick(() => trigger.focus({ preventScroll: true }));
}
async function toggleScope(item, event) {
  if (scopeItem.value?.id === item.id) { closeScope(true); return; }
  scopeItem.value = item;
  scopeTrigger = event.currentTarget;
  await nextTick();
  scopePopover.value?.showPopover?.();
  positionScope();
  scopePopover.value?.focus({ preventScroll: true });
}
function scopeToggled(event) {
  if (event.newState === 'closed') { scopeItem.value = null; scopeTrigger = null; }
}
function scopeKeydown(event) {
  if (event.key !== 'Escape' || !scopeItem.value) return;
  event.preventDefault();
  event.stopPropagation();
  closeScope(true);
}
function dateTime(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hour12: false,
  }).format(date);
}
function discardDraft() {
  if (saving.value) return;
  content.value = '';
  audiences.value = [];
  userIds.value = [];
  error.value = '';
  requestId = '';
  requestPayload = '';
}
async function reload(more = false) {
  if (saving.value || (more && loading.value)) return;
  closeScope();
  const id = ++sequence;
  const employee = props.employeeUserId;
  const date = props.workDate;
  const nextPage = more ? page.value + 1 : 1;
  loading.value = true;
  loadError.value = '';
  try {
    const data = await loadWorkLogComments(employee, date, { page: nextPage, pageSize: 20,
      ...(props.activityKey ? { activityKey: props.activityKey } : {}),
      ...(!more && props.focusCommentId ? { focusId: props.focusCommentId } : {}),
    });
    if (id !== sequence) return;
    context.value = data;
    accessDenied.value = false;
    endpointMissing.value = false;
    unavailable.value = data.available === false;
    previewItems.value = [];
    const nextItems = Array.isArray(data.items) ? data.items : [];
    items.value = more ? [...new Map([...items.value, ...nextItems].map(item => [item.id, item])).values()] : nextItems;
    page.value = Number(data.page || nextPage);
    hasMore.value = Boolean(data.hasMore);
    emit('loaded', data);
    if (!more && props.focusCommentId) {
      await nextTick();
      if (id !== sequence) return;
      const target = [...(commentList.value?.querySelectorAll('[data-comment-id]') || [])]
        .find(element => element.dataset.commentId === props.focusCommentId);
      target?.scrollIntoView({ block: 'nearest' });
      target?.focus({ preventScroll: true });
    }
  } catch (failure) {
    if (id !== sequence) return;
    unavailable.value = failure?.status === 404;
    endpointMissing.value = failure?.status === 404;
    if (previewMode.value && !previewDirectory.value) {
      previewDirectoryError.value = '';
      try {
        const { loadCrmSalespersonInfo } = await import('./crm-api_web.js');
        const directory = await loadCrmSalespersonInfo();
        if (id !== sequence) return;
        previewDirectory.value = directory;
      } catch {
        if (id !== sequence) return;
        previewDirectoryError.value = '组织人员读取失败，请刷新后重试';
      }
    }
    if ([401, 403].includes(failure?.status)) { accessDenied.value = true; context.value = null; items.value = []; }
    loadError.value = unavailable.value ? (previewMode.value ? '' : '评论功能待统一发布后启用') : failure?.message || '评论加载失败，请重试';
  } finally {
    if (id === sequence) loading.value = false;
  }
}
async function submit() {
  if (disabled.value) return;
  error.value = '';
  success.value = '';
  if (!content.value.trim()) { error.value = '请填写评论内容'; contentInput.value?.focus(); return; }
  if (!selectedUserIds.value.length) { error.value = '请选择可见范围或可见人员'; return; }
  // Keep custom as an API detail; the UI has one shared people selector.
  const payload = { content: content.value.trim(), audiences: [...audiences.value, ...(userIds.value.length ? ['custom'] : [])], userIds: [...userIds.value] };
  if (props.activityKey) payload.activityKey = props.activityKey;
  if (previewMode.value) {
    previewItems.value.unshift({ id: crypto.randomUUID(), authorName: '当前查看人', content: payload.content,
      createdAt: new Date().toISOString(), preview: true,
      audiences: [...payload.audiences],
      recipients: people.value.filter(person => selectedUserIds.value.includes(person.userId)).map(person => ({ userId: person.userId, name: person.name })),
    });
    discardDraft();
    success.value = '已生成预览，未保存或发送';
    return;
  }
  const serialized = JSON.stringify(payload);
  if (!requestId || serialized !== requestPayload) {
    requestId = crypto.randomUUID();
    requestPayload = serialized;
  }
  const id = ++sequence;
  const employee = props.employeeUserId;
  const date = props.workDate;
  saving.value = true;
  try {
    await createWorkLogComment(employee, date, { ...payload, requestId });
    if (id !== sequence) return;
    saving.value = false;
    discardDraft();
    await reload();
    emit('published', { employeeUserId: employee, workDate: date });
  } catch (failure) {
    if (id !== sequence) return;
    error.value = failure?.status === 404 ? '评论功能待统一发布后启用' : failure?.message || '评论未发表，请重试';
  } finally {
    if (id === sequence || targetKey.value === `${employee}:${date}`) saving.value = false;
  }
}
watch([content, audiences, userIds], () => { success.value = ''; }, { flush: 'sync' });
watch(targetKey, () => {
  readGeneration += 1; stopReadObserver(); readingIds.clear(); readError.value = '';
  closeScope();
  sequence += 1;
  saving.value = false;
  discardDraft();
  context.value = null;
  items.value = [];
  previewItems.value = [];
  previewDirectory.value = null;
  previewDirectoryError.value = '';
  success.value = '';
  unavailable.value = false;
  endpointMissing.value = false;
  accessDenied.value = false;
}, { flush: 'sync' });
watch(() => [targetKey.value, props.revision, props.focusCommentId], () => { void reload(); }, { immediate: true });
watch([items, () => context.value?.commentUnreadAvailable], observeUnreadComments, { flush: 'post' });
watch(() => props.active, active => {
  stopReadObserver();
  // Requests started while visible still belong to this log; allow them to finish
  // and release their IDs, even if the sidebar is collapsed in the meantime.
  if (!active) closeScope();
  else void observeUnreadComments();
}, { flush: 'post' });
onMounted(() => {
  void loadCommentAvatars();
  document.addEventListener('visibilitychange', observeUnreadComments);
  window.addEventListener('resize', positionScope);
  window.addEventListener('scroll', positionScope, true);
});
onBeforeUnmount(() => {
  readGeneration += 1; stopReadObserver();
  document.removeEventListener('visibilitychange', observeUnreadComments);
  sequence += 1;
  closeScope();
  window.removeEventListener('resize', positionScope);
  window.removeEventListener('scroll', positionScope, true);
});
defineExpose({ dirty, busy: saving, discardDraft, reload });
</script>

<template>
  <section :aria-labelledby="headingId" class="worklog-module worklog-comments-module" :class="{ 'is-side-panel': sidePanel }" :aria-busy="loading || saving" @keydown="scopeKeydown">
    <header class="flex items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
      <h3 :id="headingId" class="text-sm font-semibold text-slate-950">{{ heading }}</h3>
      <div class="flex items-center gap-2"><button type="button" class="worklog-secondary-button" :disabled="busy || saving || loading" @click="reload()">刷新</button><slot name="header-actions" /></div>
    </header>
    <div class="worklog-comments-body">
      <div v-if="!viewOnly && context?.readOnly !== true" class="worklog-comment-composer space-y-3">
        <p v-if="previewMode" role="status" class="text-xs text-blue-700">交互预览：可以试填和选择，评论仅本次展示，不会保存或发送。</p>
        <p v-if="!previewMode && context && !context.canComment" class="text-xs text-slate-500">{{ context.exists === false ? '日志保存后可以发表评论' : '当前无法发表评论' }}</p>
        <label :for="contentId" class="block text-xs font-medium text-slate-950">{{ composerLabel }}</label>
        <textarea :id="contentId" ref="contentInput" v-model="content" rows="3" maxlength="5000" :aria-label="composerLabel" :aria-invalid="Boolean(error)" :aria-describedby="error ? errorId : undefined" class="worklog-textarea w-full" :disabled="disabled" />
        <fieldset :disabled="disabled" class="min-w-0">
          <legend class="sr-only">可见范围</legend>
          <div class="worklog-comment-audiences flex items-center justify-between gap-3">
            <div class="flex min-w-0 flex-wrap items-center gap-x-4 gap-y-2">
              <span aria-hidden="true" class="text-xs font-medium text-slate-950">可见范围</span>
              <label v-for="option in options" :key="option.value" class="inline-flex items-center gap-1.5 text-xs text-slate-700" :title="option.reason || undefined">
                <input v-model="audiences" type="checkbox" :value="option.value" :disabled="disabled || option.disabled" class="h-4 w-4 accent-blue-600" />{{ option.label }}
              </label>
            </div>
            <button type="button" class="worklog-primary-button shrink-0" :disabled="disabled" data-ai-action="work-log.comment.create" @click="submit"><LoaderCircle v-if="saving" class="h-4 w-4 animate-spin" aria-hidden="true" />{{ saving ? '发布中…' : submitLabel }}</button>
          </div>
        </fieldset>
        <div class="space-y-2">
          <CrmSearchableMultiSelect v-model="selectedUserIds" :fixed-values="roleUserIds" :options="peopleOptions" :employee-directory="people" :keep-menu-in-dialog="inDialog" aria-label="评论可见人员" placeholder="选择可见人员" search-placeholder="搜索姓名、拼音或ID" :disabled="disabled" />
          <p v-if="previewMode && previewDirectoryError" role="alert" class="text-xs text-red-600">{{ previewDirectoryError }}</p>
        </div>
        <p v-if="error" :id="errorId" role="alert" class="text-sm text-red-600">{{ error }}</p>
        <p v-if="success" role="status" class="text-xs text-emerald-700">{{ success }}</p>
      </div>
      <div class="worklog-comments-history space-y-3">
        <p v-if="loadError" :role="unavailable ? 'status' : 'alert'" class="text-sm" :class="unavailable ? 'text-slate-500' : 'text-red-600'">{{ loadError }}</p>
        <p v-if="loading" role="status" class="text-xs text-slate-500">正在加载评论…</p>
        <template v-if="sidePanel">
          <ol v-if="visibleItems.length || (!loading && !loadError)" ref="commentList" aria-label="可见评论" class="worklog-comment-feed">
            <li v-for="item in visibleItems" :key="item.id" class="worklog-comment-item" :class="{ 'is-comment-target': item.id === focusCommentId }" :tabindex="item.id === focusCommentId ? -1 : undefined" :data-comment-id="item.id" :data-unread="item.isUnread === true">
              <header class="worklog-comment-item-header">
                <span class="worklog-comment-avatar" aria-hidden="true">
                  <img v-if="commentAvatar(item)" :src="commentAvatar(item)" alt="" referrerpolicy="no-referrer" @error="failedAvatars.add(commentAvatar(item))" />
                  <span v-else>{{ commentInitial(item) }}</span>
                </span>
                <div class="worklog-comment-identity"><span class="worklog-comment-author-name">{{ item.authorName || '-' }}</span><time :datetime="item.createdAt">{{ dateTime(item.createdAt) }}</time><span v-if="item.preview" class="rounded bg-blue-50 px-1.5 text-xs text-blue-700">预览</span></div>
                <button type="button" class="worklog-comment-scope-button rounded text-blue-600 hover:bg-blue-50 focus-visible:outline-2 focus-visible:outline-blue-600" aria-haspopup="dialog" :aria-expanded="scopeItem?.id === item.id" :aria-controls="scopeId" @click="toggleScope(item, $event)">查看范围</button>
              </header>
              <p v-if="item.activityLabel && !activityKey" class="worklog-comment-source">{{ item.activityLabel }}</p>
              <p class="worklog-comment-content">{{ item.content }}</p>
            </li>
          </ol>
          <p v-if="!visibleItems.length && !loading && !loadError" class="worklog-comment-empty">暂无评论意见</p>
        </template>
        <div v-else-if="visibleItems.length || (!loading && !loadError)" class="worklog-comment-table-frame">
        <table ref="commentList" aria-label="可见评论" class="worklog-comment-table">
          <colgroup>
            <col class="worklog-comment-number" />
            <col />
            <col class="worklog-comment-author" />
            <col class="worklog-comment-time" />
            <col class="worklog-comment-scope" />
          </colgroup>
          <thead>
            <tr><th scope="col">序号</th><th scope="col">内容</th><th scope="col">发布人</th><th scope="col">时间</th><th scope="col">范围</th></tr>
          </thead>
          <tbody>
            <tr v-for="(item, index) in visibleItems" :key="item.id" :data-comment-id="item.id" :data-unread="item.isUnread === true">
              <td>{{ index + 1 }}</td>
              <td class="worklog-comment-content">{{ item.content }}</td>
              <td>
                <span>{{ item.authorName || '-' }}</span>
                <span v-if="item.preview" class="ml-1 rounded bg-blue-50 px-1.5 py-0.5 text-xs text-blue-700">预览</span>
              </td>
              <td><time :datetime="item.createdAt">{{ dateTime(item.createdAt) }}</time></td>
              <td>
                <button type="button" class="worklog-comment-scope-button rounded px-2 py-1.5 text-blue-600 hover:bg-blue-50 focus-visible:outline-2 focus-visible:outline-blue-600" aria-haspopup="dialog" :aria-expanded="scopeItem?.id === item.id" :aria-controls="scopeId" @click="toggleScope(item, $event)">查看范围</button>
              </td>
            </tr>
            <tr v-if="!visibleItems.length"><td colspan="5" class="worklog-comment-empty">暂无评论意见</td></tr>
          </tbody>
        </table>
      </div>
      <button v-if="!previewMode && hasMore" type="button" class="worklog-secondary-button" :disabled="saving || loading || busy" @click="reload(true)">加载更多</button>
      <p v-if="readError" role="alert" class="text-xs text-red-600">{{ readError }}<button type="button" class="ml-2 text-blue-600" @click="observeUnreadComments">重试</button></p>
      </div>
    </div>
    <div :id="scopeId" ref="scopePopover" popover="auto" role="dialog" aria-label="评论可见范围" tabindex="-1" class="worklog-comment-scope-popover" :style="scopePosition" @toggle="scopeToggled">
      <header class="flex items-center justify-between gap-3 border-b border-slate-200 px-3 py-2">
        <h4 class="text-sm font-semibold text-slate-950">可见范围</h4>
        <button type="button" class="rounded p-1 text-slate-500 hover:bg-slate-100" aria-label="关闭可见范围" @click="closeScope(true)"><X class="h-4 w-4" aria-hidden="true" /></button>
      </header>
      <div v-if="scopeItem" class="space-y-3 p-3 text-xs leading-5">
        <div v-if="scopeLabels(scopeItem).length" class="flex flex-wrap gap-1.5"><span v-for="label in scopeLabels(scopeItem)" :key="label" class="rounded border border-blue-100 bg-blue-50 px-2 py-0.5 text-blue-700">{{ label }}</span></div>
        <div v-if="scopeItem.recipients?.length"><p class="mb-1 text-slate-500">可见人员</p><p class="break-words text-slate-700">{{ scopeItem.recipients.map(person => person.name).join('、') }}</p></div>
        <p v-if="scopeItem.preview" class="text-slate-500">仅预览范围，未保存或发送。</p>
      </div>
    </div>
  </section>
</template>

<style scoped>
.worklog-comment-item.is-comment-target { border-color: var(--mj-primary,#2563eb); background: var(--mj-primary-soft,#eff6ff); box-shadow: inset 3px 0 var(--mj-primary,#2563eb); }
.worklog-comment-source { margin: 2px 0 0; color: var(--mj-muted,#64748b); font-size: 12px; }
.worklog-comments-module {
  min-width: 0;
  border: 1px solid var(--mj-border, #e2e8f0);
  border-radius: 8px;
  background: var(--mj-surface, #fff);
}
.worklog-comments-body { display:flex; flex-direction:column; gap:12px; padding:16px; }
.worklog-comment-table-frame {
  overflow: hidden;
  border: 1px solid var(--mj-border, #e2e8f0);
  border-radius: 8px;
}
.worklog-comment-table { width: 100%; table-layout: fixed; border-collapse: collapse; color: var(--mj-text, #0f172a); font-size: 13px; line-height: 1.6; }
.worklog-comment-number { width: 48px; }
.worklog-comment-author { width: 88px; }
.worklog-comment-time { width: 148px; }
.worklog-comment-scope { width: 88px; }
.worklog-comment-table th { padding: 8px; background: var(--mj-surface-muted, #f8fafc); font-size: 12px; font-weight: 600; }
.worklog-comment-table th,
.worklog-comment-table td { border-right: 1px solid var(--mj-border, #e2e8f0); text-align: center; }
.worklog-comment-table th:last-child,
.worklog-comment-table td:last-child { border-right: 0; }
.worklog-comment-table td { padding: 8px; border-top: 1px solid var(--mj-border, #e2e8f0); overflow-wrap: anywhere; }
.worklog-comment-table td.worklog-comment-content { white-space: pre-wrap; text-align: left; }
.worklog-comment-table time { white-space: nowrap; font-size: 12px; color: var(--mj-muted, #64748b); }
.worklog-comment-scope-button { white-space: nowrap; font-size: 12px; }
.worklog-comment-table tbody tr:hover { background: var(--mj-surface-muted, #f8fafc); }
.worklog-comment-table td.worklog-comment-empty { padding: 20px 8px; color: var(--mj-muted, #64748b); }
.worklog-comment-scope-popover {
  position: fixed;
  inset: auto;
  margin: 0;
  overflow: auto;
  border: 1px solid var(--mj-border, #e2e8f0);
  border-radius: 8px;
  padding: 0;
  background: var(--mj-surface, #fff);
  color: var(--mj-text, #0f172a);
  box-shadow: 0 10px 24px rgb(15 23 42 / .14);
}
.worklog-comment-scope-popover:focus { outline: none; }
.is-side-panel { --comment-panel-inset:12px; --comment-avatar-size:32px; --comment-item-gap:8px; display:flex; flex-direction:column; height:100%; min-height:0; overflow:hidden; border:0; border-radius:0; }
.is-side-panel > header { flex:none; padding:var(--comment-panel-inset); background:var(--mj-surface,#fff); }
.is-side-panel .worklog-comments-body { flex:1; min-height:0; gap:0; padding:0; overflow:hidden; }
.is-side-panel .worklog-comments-history { order:0; flex:1; min-height:0; overflow:auto; overscroll-behavior:contain; scrollbar-width:thin; padding:var(--comment-panel-inset); }
.is-side-panel .worklog-comment-composer { order:1; flex:none; max-height:60%; overflow:auto; scrollbar-width:thin; margin:0 var(--comment-panel-inset) var(--comment-panel-inset); border:1px solid var(--mj-border,#e2e8f0); border-radius:12px; padding:var(--comment-panel-inset); background:var(--mj-surface-muted,#f8fafc); }
.is-side-panel .worklog-comment-composer textarea { min-height:76px; max-height:160px; resize:vertical; }
.is-side-panel .worklog-comment-audiences { flex-wrap:wrap; }
.is-side-panel .worklog-comment-audiences > button { margin-left:auto; }
.worklog-comment-feed { display:flex; flex-direction:column; gap:12px; margin:0; padding:0; list-style:none; }
.worklog-comment-item { display:grid; grid-template-columns:var(--comment-avatar-size) minmax(0,1fr); gap:var(--comment-item-gap); min-width:0; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; padding:var(--comment-panel-inset); background:var(--mj-surface,#fff); }
.worklog-comment-item-header { display:grid; grid-column:1 / -1; grid-template-columns:var(--comment-avatar-size) minmax(0,1fr) auto; align-items:start; gap:var(--comment-item-gap); }
.worklog-comment-avatar { display:grid; width:var(--comment-avatar-size); height:var(--comment-avatar-size); place-items:center; overflow:hidden; border-radius:6px; background:var(--mj-primary-soft,#eff6ff); color:var(--mj-primary,#2563eb); font-size:14px; font-weight:600; }
.worklog-comment-avatar img { width:100%; height:100%; object-fit:cover; }
.worklog-comment-identity { display:flex; flex-wrap:wrap; align-items:center; gap:2px 6px; min-width:0; }
.worklog-comment-author-name { color:var(--mj-text,#0f172a); font-size:13px; font-weight:600; overflow-wrap:anywhere; }
.worklog-comment-identity time { color:var(--mj-muted,#64748b); font-size:12px; line-height:18px; font-variant-numeric:tabular-nums; }
.worklog-comment-item .worklog-comment-content { grid-column:2; min-width:0; margin:0; white-space:pre-wrap; overflow-wrap:anywhere; color:var(--mj-text,#0f172a); font-size:13px; line-height:1.7; }
.is-side-panel .worklog-comment-empty { padding:20px 0; color:var(--mj-muted,#64748b); text-align:center; font-size:13px; }
.is-side-panel .worklog-comment-scope-button { padding:6px 2px; }
</style>
