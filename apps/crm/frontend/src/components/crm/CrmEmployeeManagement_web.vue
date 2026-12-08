<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, useId, watch } from 'vue';
import { Pencil, RefreshCw, Users } from '@lucide/vue';
import CrmEmployeeRegionColumns from './CrmEmployeeRegionColumns_web.vue';
import { formalEmployeeCount, useEmployeeManagement } from './use-employee-management_web.js';

const props = defineProps({
  crmPermission: { type: Object, default: () => ({}) },
});
const emit = defineEmits(['dirty-change', 'saved']);
const {
  people, groups, attendance, visitCounts, directory, selectedUserId, selectedPerson, selectedCodes,
  provinceSummaries, canEditPage, canEditSelected, loading, saving, dirty, error, regionError, saveError, load, save, discardEdits, editCodes,
} = useEmployeeManagement({ canManage: () => Boolean(props.crmPermission.canManageSalesOrg || props.crmPermission.canManageCrm) });

const editing = ref(false);
const pendingLeave = shallowRef(null);
const editButton = ref(null);
const cancelButton = ref(null);
const dialog = ref(null);
const continueButton = ref(null);
const layout = ref(null);
const split = ref(56);
const layoutWidth = ref(0);
const resizing = ref(false);
const titleIds = useId();
const totalFormal = computed(() => formalEmployeeCount(people.value));
const busy = computed(() => loading.value || saving.value);
let pointer = null;
let tableDrag = null;
let dialogOpener = null;
let resizeObserver;
const minimumSplit = computed(() => layoutWidth.value ? Math.min(45, 30000 / layoutWidth.value) : 30);
const maximumSplit = computed(() => layoutWidth.value ? Math.max(45, 100 - 37200 / layoutWidth.value) : 72);
const visibleSplit = computed(() => Math.max(minimumSplit.value, Math.min(maximumSplit.value, split.value)));

function showEmployee(person) {
  if (!saving.value) selectedUserId.value = person.userId;
}

function requestLeave(action = () => {}) {
  if (saving.value || pendingLeave.value) return;
  if (dirty.value) pendingLeave.value = action;
  else {
    editing.value = false;
    action();
  }
}

async function startEdit() {
  if (busy.value || !canEditPage.value) return;
  editing.value = true;
  await nextTick();
  cancelButton.value?.focus({ preventScroll: true });
}

async function finishLeave(action) {
  pendingLeave.value = null;
  editing.value = false;
  if (action) action();
  else {
    await nextTick();
    editButton.value?.focus({ preventScroll: true });
  }
}

function discardAndLeave() {
  if (busy.value) return;
  discardEdits();
  finishLeave(pendingLeave.value);
}

async function saveAndLeave() {
  if (busy.value) return;
  const action = pendingLeave.value;
  if (!await save()) return;
  emit('saved');
  finishLeave(action);
}

function stayEditing() {
  if (!saving.value) pendingLeave.value = null;
}

function reload() {
  requestLeave(load);
}

watch(pendingLeave, async action => {
  if (action) {
    dialogOpener = document.activeElement;
    dialog.value?.showModal();
    continueButton.value?.focus();
  } else {
    dialog.value?.close();
    await nextTick();
    if (dialogOpener?.isConnected && !dialogOpener.disabled) dialogOpener.focus({ preventScroll: true });
    dialogOpener = null;
  }
}, { flush: 'post' });

function changeSplit(percent) {
  split.value = Math.max(minimumSplit.value, Math.min(maximumSplit.value, percent));
}

function startResize(event) {
  if (pointer || event.button !== 0 || !layout.value) return;
  event.preventDefault();
  event.currentTarget.focus({ preventScroll: true });
  const width = layout.value.clientWidth;
  if (!width) return;
  event.currentTarget.setPointerCapture(event.pointerId);
  pointer = { id: event.pointerId, x: event.clientX, start: visibleSplit.value, width };
  resizing.value = true;
}

function moveResize(event) {
  if (pointer?.id === event.pointerId) changeSplit(pointer.start + (event.clientX - pointer.x) * 100 / pointer.width);
}

function stopResize(event) {
  if (pointer?.id !== event.pointerId) return;
  if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
  pointer = null;
  resizing.value = false;
}

function resizeByKey(event) {
  const requested = { ArrowLeft: visibleSplit.value - 3, ArrowRight: visibleSplit.value + 3,
    Home: minimumSplit.value, End: maximumSplit.value }[event.key];
  if (requested == null) return;
  event.preventDefault();
  changeSplit(requested);
}

function startTableDrag(event) {
  const table = event.currentTarget;
  if (event.button !== 0 || event.pointerType !== 'mouse' || table.scrollWidth <= table.clientWidth
    || event.target.closest('button, input, a')) return;
  tableDrag = { id: event.pointerId, x: event.clientX, left: table.scrollLeft, moved: false };
}

function moveTableDrag(event) {
  if (tableDrag?.id !== event.pointerId) return;
  const distance = event.clientX - tableDrag.x;
  if (!tableDrag.moved && Math.abs(distance) <= 5) return;
  if (!tableDrag.moved) {
    event.currentTarget.setPointerCapture(event.pointerId);
    tableDrag.moved = true;
  }
  event.preventDefault();
  event.currentTarget.scrollLeft = tableDrag.left - distance;
}

function endTableDrag(event) {
  if (tableDrag?.id === event.pointerId) tableDrag = null;
}

function scrollTableByKey(event) {
  if (event.target !== event.currentTarget || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
  event.preventDefault();
  event.currentTarget.scrollBy({ left: event.key === 'ArrowLeft' ? -64 : 64, behavior: 'instant' });
}

function beforeUnload(event) {
  if (!dirty.value && !saving.value) return;
  event.preventDefault();
  event.returnValue = '';
}

const departmentCount = group => group.formalCount == null ? `(${group.members.length}人)` : `(正式 ${group.formalCount}人)`;
watch(dirty, value => emit('dirty-change', value));
onMounted(() => {
  load();
  resizeObserver = new ResizeObserver(entries => { layoutWidth.value = entries[0].contentRect.width; });
  resizeObserver.observe(layout.value);
  window.addEventListener('beforeunload', beforeUnload);
});
onBeforeUnmount(() => {
  resizeObserver?.disconnect();
  window.removeEventListener('beforeunload', beforeUnload);
  emit('dirty-change', false);
});

defineExpose({ hasPendingChanges: () => dirty.value, isBusy: () => saving.value, requestLeave });
</script>

<template>
  <div class="employee-management" :class="{ 'is-resizing': resizing }" :style="{ '--employee-split': `${visibleSplit}%` }"
    :aria-busy="busy">
    <header class="employee-toolbar">
      <div class="employee-actions">
        <template v-if="editing">
          <button type="button" class="employee-button primary" :disabled="busy || !dirty || !canEditPage"
            @click="saveAndLeave">{{ saving ? '保存中…' : '保存' }}</button>
          <button ref="cancelButton" type="button" class="employee-button secondary" :disabled="busy"
            @click="discardAndLeave">取消</button>
        </template>
        <template v-else>
          <button type="button" class="employee-button" :disabled="busy" @click="reload">
            <RefreshCw :size="14" aria-hidden="true" />刷新
          </button>
          <button ref="editButton" type="button" class="employee-button primary"
            :disabled="busy || !canEditPage" @click="startEdit">
            <Pencil :size="14" aria-hidden="true" />编辑
          </button>
        </template>
      </div>
    </header>

    <div ref="layout" class="employee-layout">
      <section :id="`${titleIds}-employees`" class="employee-list" aria-label="业务员名单">
        <header class="employee-heading">
          <Users :size="16" aria-hidden="true" />
          <h2>业务员</h2>
          <span v-if="people.length">{{ totalFormal == null ? `${people.length} 人` : `正式 ${totalFormal} 人` }}</span>
        </header>
        <div v-if="error" class="employee-load-error" role="alert">{{ error }}</div>
        <div v-if="saveError && !pendingLeave" class="employee-load-error" role="alert">{{ saveError }}</div>
        <div v-if="loading && !groups.length" class="employee-empty" role="status">正在加载人员与区域…</div>
        <div v-else class="employee-table-scroll" role="region" aria-label="业务员表格，可横向滚动" tabindex="0" @keydown="scrollTableByKey"
          @pointerdown="startTableDrag" @pointermove="moveTableDrag" @pointerup="endTableDrag" @pointercancel="endTableDrag" @pointerleave="endTableDrag">
          <table class="employee-table" aria-label="按组织顺序排列的业务员">
            <colgroup>
              <col class="employee-department-col" />
              <col class="employee-name-col" />
              <col class="employee-category-col" />
              <col class="employee-grade-col" />
              <col class="employee-attendance-col" />
              <col class="employee-count-col" />
              <col />
            </colgroup>
            <thead><tr>
              <th scope="col">部门</th><th scope="col">姓名</th><th scope="col">岗位类别</th><th scope="col">业务员级别</th>
              <th scope="col">考勤</th><th scope="col" title="实际拜访数 / 当月参考值">月均拜访数</th><th scope="col">负责省份</th>
            </tr></thead>
            <tbody v-for="group in groups" :key="group.key" :aria-label="group.name">
              <tr v-for="({ person, grade }, index) in group.members" :key="person.userId" :class="{ 'employee-selected': selectedUserId === person.userId }"
                @click="showEmployee(person)">
                <th v-if="index === 0" scope="rowgroup" class="employee-department" :rowspan="group.members.length">
                  {{ group.name }}<small>{{ departmentCount(group) }}</small>
                </th>
                <td class="employee-name"><button type="button" :aria-pressed="selectedUserId === person.userId" :disabled="saving"
                  @click.stop="showEmployee(person)">{{ person.name }}</button></td>
                <td class="employee-metadata">{{ person.organizationJobCategory }}</td>
                <td class="employee-metadata">{{ grade || '未设置' }}</td>
                <td>
                  <input v-if="attendance.get(person.userId)?.enabled != null" class="employee-attendance" type="checkbox" :checked="attendance.get(person.userId).enabled"
                    :aria-label="`${person.name}需要考勤`" disabled />
                </td>
                <td>
                  <div v-if="visitCounts.has(person.userId) || attendance.get(person.userId)?.target != null" class="employee-count">
                    <strong v-if="visitCounts.has(person.userId)">{{ visitCounts.get(person.userId) }}</strong>
                    <span v-if="visitCounts.has(person.userId) && attendance.get(person.userId)?.target != null" class="employee-count-divider">/</span>
                    <span v-if="attendance.get(person.userId)?.target != null">{{ attendance.get(person.userId).target }}</span>
                  </div>
                </td>
                <td class="employee-provinces">
                  <div class="employee-province-labels">
                    <span v-for="province in provinceSummaries.get(person.userId)" :key="province.code" :title="province.description" class="employee-province-label">{{ province.label }}</span>
                    <span v-if="!provinceSummaries.get(person.userId)?.length" class="employee-no-province">—</span>
                  </div>
                </td>
              </tr>
            </tbody>
            <tbody v-if="!groups.length && !error"><tr><td colspan="7" class="employee-empty">暂无业务员</td></tr></tbody>
          </table>
        </div>
      </section>

      <div class="employee-splitter" role="separator" tabindex="0" aria-label="业务员与区域分配分栏" aria-orientation="vertical"
        :aria-controls="`${titleIds}-employees`" :aria-valuenow="Math.round(visibleSplit)" :aria-valuetext="`业务员名单 ${Math.round(visibleSplit)}%`"
        :aria-valuemin="Math.round(minimumSplit)" :aria-valuemax="Math.round(maximumSplit)" @keydown="resizeByKey" @pointerdown="startResize" @pointermove="moveResize"
        @pointerup="stopResize" @pointercancel="stopResize" @lostpointercapture="stopResize" />

      <CrmEmployeeRegionColumns :directory="directory" :person="selectedPerson" :codes="selectedCodes"
        :editable="editing && canEditSelected" :busy="busy" :error="regionError" @change="editing && editCodes($event)" @reload="reload" />
    </div>
  </div>

  <dialog ref="dialog" class="employee-exit-dialog" :aria-labelledby="`${titleIds}-dialog-title`" :aria-describedby="`${titleIds}-dialog-description`"
    :aria-busy="saving" @cancel.prevent="stayEditing">
    <h2 :id="`${titleIds}-dialog-title`">保存区域分配修改？</h2>
    <p :id="`${titleIds}-dialog-description`">选择不保存将恢复上次保存的区域分配。</p>
    <p v-if="saveError" class="employee-save-error" role="alert">{{ saveError }}</p>
    <footer>
      <button ref="continueButton" type="button" class="employee-button" :disabled="saving" @click="stayEditing">继续编辑</button>
      <button type="button" class="employee-button" :disabled="saving" @click="discardAndLeave">不保存</button>
      <button type="button" class="employee-button primary" :disabled="saving" @click="saveAndLeave">{{ saving ? '保存中…' : '保存' }}</button>
    </footer>
  </dialog>
</template>

<style scoped>
.employee-management { --employee-border: var(--mj-border, #dbe4ef); display: flex; flex-direction: column; box-sizing: border-box; height: 100%; min-height: 0; overflow: hidden; border: 1px solid var(--employee-border); border-radius: 8px; background: var(--mj-surface, #fff); color: var(--mj-text, #0f172a); }
.employee-management.is-resizing { cursor: col-resize; user-select: none; }
.employee-toolbar { display: flex; flex-shrink: 0; align-items: center; justify-content: flex-end; min-height: 44px; padding: 6px 10px; border-bottom: 1px solid var(--employee-border); }
.employee-layout { display: grid; grid-template-columns: minmax(0, var(--employee-split)) 12px minmax(0, 1fr); flex: 1; min-height: 0; }
.employee-list { display: flex; flex-direction: column; min-width: 0; min-height: 0; overflow: hidden; }
.employee-heading, .employee-actions { display: flex; align-items: center; gap: 6px; white-space: nowrap; }
.employee-heading { flex-shrink: 0; min-height: 36px; padding: 6px 10px; border-bottom: 1px solid var(--employee-border); }
.employee-heading svg { color: var(--mj-primary, #2563eb); }
.employee-heading h2 { font-size: 14px; font-weight: 600; }
.employee-heading span { color: var(--mj-muted, #64748b); font-size: 12px; }
.employee-actions { flex: none; }
.employee-button { display: inline-flex; align-items: center; justify-content: center; gap: 4px; height: 30px; padding: 0 8px; border: 1px solid var(--mj-border, #dbe4ef); border-radius: 6px; white-space: nowrap; background: var(--mj-surface, #fff); }
.employee-button.primary { border-color: var(--mj-primary, #2563eb); background: var(--mj-primary, #2563eb); color: #fff; }
.employee-button.secondary { background: var(--mj-surface-muted, #f1f5f9); color: var(--mj-text, #0f172a); }
.employee-button:disabled { cursor: default; opacity: .55; }
.employee-button:not(:disabled):hover { border-color: #94a3b8; }
.employee-button:focus-visible, .employee-table-scroll:focus-visible { outline: 2px solid var(--mj-primary, #2563eb); outline-offset: -2px; }
.employee-table-scroll { flex: 1; min-height: 0; overflow: auto; scrollbar-width: thin; }
.employee-table-scroll:active { user-select: none; }
.employee-table { width: 100%; min-width: 890px; table-layout: fixed; border-collapse: separate; border-spacing: 0; font-size: 13px; }
.employee-department-col { width: 108px; }
.employee-name-col { width: 88px; }
.employee-category-col { width: 90px; }
.employee-grade-col { width: 120px; }
.employee-attendance-col { width: 54px; }
.employee-count-col { width: 132px; }
.employee-table thead th { position: sticky; top: 0; z-index: 1; height: 36px; background: var(--mj-surface-muted, #f6f8fb); color: #475569; font-weight: 600; white-space: nowrap; }
.employee-table :is(th, td) { border-bottom: 1px solid var(--employee-border); text-align: center; }
.employee-table :is(thead th, .employee-department, .employee-name) { border-right: 1px solid var(--employee-border); }
.employee-table tbody tr:first-child > * { border-top: 1px solid #cbd5e1; }
.employee-table tbody:first-of-type tr:first-child > * { border-top: 0; }
.employee-table tbody td { height: 41px; }
.employee-table tbody tr:hover td { background: var(--mj-surface-muted, #f8fafc); }
.employee-table .employee-department { padding: 8px; color: #334155; font-weight: 500; vertical-align: middle; overflow-wrap: anywhere; }
.employee-department small { display: block; margin-top: 4px; color: var(--mj-muted, #64748b); font-size: 11px; }
.employee-name button { display: flex; align-items: center; justify-content: center; width: 100%; min-height: 40px; padding: 0 4px; border-left: 3px solid transparent; font-size: 16px; overflow-wrap: anywhere; }
.employee-name button:focus-visible { outline: 2px solid var(--mj-primary, #2563eb); outline-offset: -2px; }
.employee-selected .employee-name button { border-left-color: var(--mj-primary, #2563eb); background: var(--mj-primary-soft, #eff6ff); color: var(--mj-primary, #2563eb); }
.employee-table .employee-metadata { padding: 5px 6px; color: #475569; font-size: 12px; text-align: left; }
.employee-attendance { width: 15px; height: 15px; vertical-align: middle; accent-color: var(--mj-primary, #2563eb); }
.employee-count { display: flex; align-items: center; justify-content: center; gap: 4px; color: #475569; font-variant-numeric: tabular-nums; }
.employee-count strong { color: var(--mj-primary, #2563eb); font-weight: 600; }
.employee-count-divider, .employee-no-province { color: #94a3b8; }
.employee-provinces { padding: 4px 10px; }
.employee-province-labels { display: flex; gap: 6px; overflow-x: auto; scrollbar-width: none; }
.employee-province-label { flex: none; padding: 3px 6px; border-radius: 4px; background: #f1f5f9; color: #475569; font-size: 12px; white-space: nowrap; }
.employee-selected .employee-province-label { background: #dbeafe; color: #1d4ed8; }
.employee-splitter { position: relative; border-inline: 1px solid var(--employee-border); background: var(--mj-surface-muted, #f6f8fb); cursor: col-resize; touch-action: none; outline: none; }
.employee-splitter::before { content: ''; position: absolute; top: 50%; left: 50%; width: 6px; height: 46px; transform: translate(-50%, -50%); border: 1px solid #94a3b8; border-radius: 4px; background: #e2e8f0; }
.employee-splitter::after { content: ''; position: absolute; top: 50%; left: 50%; height: 20px; width: 1px; transform: translate(-50%, -50%); background: #64748b; }
.employee-splitter:hover, .employee-splitter:focus-visible { background: rgb(37 99 235 / 10%); }
.employee-empty, .employee-load-error { padding: 12px; color: var(--mj-muted, #64748b); text-align: center; }
.employee-load-error, .employee-exit-dialog p.employee-save-error { color: #b91c1c; }
.employee-exit-dialog { width: min(390px, calc(100vw - 32px)); margin: auto; padding: 16px; border: 1px solid var(--mj-border, #dbe4ef); border-radius: 8px; background: white; color: #0f172a; box-shadow: 0 10px 28px rgb(15 23 42 / 15%); }
.employee-exit-dialog::backdrop { background: rgb(15 23 42 / 34%); }
.employee-exit-dialog h2 { font-size: 16px; font-weight: 650; }
.employee-exit-dialog p { margin-top: 6px; color: #475569; font-size: 13px; overflow-wrap: anywhere; }
.employee-exit-dialog footer { display: flex; justify-content: flex-end; gap: 6px; margin-top: 16px; }
.employee-exit-dialog .employee-button { height: 34px; font-size: 13px; }
</style>
