<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { Search, X } from "@lucide/vue";
import { matchesDirectorySearchKeyword } from "@platform-ui/directory-search.js";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { departmentSettingsRows } from "@/taskDepartmentSettingsTree";
import { flattenApplicationDepartments } from "@/taskDepartmentOrder";

const props = defineProps({
  items: { type: Array, default: () => [] },
  departments: { type: Array, default: () => [] },
  busy: { type: Boolean, default: false },
  covered: { type: Boolean, default: false },
  embedded: { type: Boolean, default: false },
  error: { type: String, default: "" },
});
const emit = defineEmits(["change", "manage"]);
const root = ref(null);
const panel = ref(null);
const titleId = `department-settings-${useId()}`;
const list = ref(null);
const open = ref(false);
const searchInput = ref(null);
const search = ref("");
let dialogTrigger = null;
let managementTrigger = null;
let restoreManagementFocus = false;
const rows = computed(() => departmentSettingsRows(props.items, props.departments));
const departmentById = computed(() => new Map(flattenApplicationDepartments(props.departments).map((row) => [String(row.id), row])));
const matchingIds = computed(() => !search.value.trim() ? null : new Set(rows.value.filter((row) => {
  const department = departmentById.value.get(String(row.id)) || row;
  return matchesDirectorySearchKeyword(search.value, {
    names: [row.name], ids: [department.authDepartmentId || row.id],
    pinyin: [department.pinyin], pinyinInitials: [department.pinyinInitials],
  });
}).map((row) => String(row.id))));
const filteredRows = computed(() => departmentSettingsRows(props.items, props.departments, matchingIds.value));
function toggleVisibility(id) {
  if (props.busy || props.covered) return;
  const updated = props.items.map((row) => row.id === id ? { ...row, hidden: !row.hidden } : row);
  emit("change", updated);
}
function openDialog(triggerElement) {
  if (props.busy || props.covered) return false;
  if (open.value) return true;
  dialogTrigger = triggerElement?.focus ? triggerElement : root.value?.querySelector("button") || null;
  open.value = true;
  return true;
}
function toggle(event) {
  if (open.value) close();
  else openDialog(event?.currentTarget);
}
function close() {
  if (!props.busy && !props.covered) open.value = false;
}
function manage(item, event) {
  if (props.busy || props.covered || item.canManagePermissions !== true) return;
  managementTrigger = event.currentTarget;
  restoreManagementFocus = true;
  emit("manage", item);
}
function handleKeydown(event) {
  if (!open.value || props.covered) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    close();
  } else if (event.key === "Tab") {
    const controls = [...panel.value.querySelectorAll('button:not(:disabled), input:not(:disabled), [tabindex="0"]')]
      .filter(element => element.getClientRects().length);
    const active = document.activeElement;
    if (!controls.length) { event.preventDefault(); panel.value.focus(); }
    else if (event.shiftKey && (active === controls[0] || !panel.value.contains(active))) {
      event.preventDefault(); controls.at(-1).focus();
    } else if (!event.shiftKey && (active === controls.at(-1) || !panel.value.contains(active))) {
      event.preventDefault(); controls[0].focus();
    }
  }
}
watch(search, () => { if (list.value) list.value.scrollTop = 0; });
watch([() => props.covered, () => props.busy], async ([covered, busy]) => {
  if (covered || busy || !(props.embedded || open.value) || !restoreManagementFocus) return;
  await nextTick();
  if (props.covered || props.busy || !(props.embedded || open.value)) return;
  // Saving can close the child before the workspace refresh has finished.
  // Wait for buttons to be usable; permission changes may remove the trigger.
  const target = managementTrigger?.isConnected && !managementTrigger.disabled
    ? managementTrigger : searchInput.value;
  target?.focus({ preventScroll: true });
  managementTrigger = null;
  restoreManagementFocus = false;
});
watch(open, async (value) => {
  if (value) {
    window.addEventListener("keydown", handleKeydown, true);
    await nextTick();
    if (open.value) searchInput.value?.focus();
  } else {
    window.removeEventListener("keydown", handleKeydown, true);
    search.value = "";
    await nextTick();
    if (open.value) return;
    const target = dialogTrigger?.isConnected && !dialogTrigger.disabled
      ? dialogTrigger : root.value?.querySelector("button:not(:disabled)");
    target?.focus({ preventScroll: true });
    dialogTrigger = null;
  }
});
onBeforeUnmount(() => window.removeEventListener("keydown", handleKeydown, true));
defineExpose({ openDialog });
</script>

<template>
  <div v-if="$slots.trigger" ref="root" class="department-tree-settings">
    <slot name="trigger" :open="open" :toggle="toggle" />
  </div>
    <Teleport to="body" :disabled="embedded">
    <div v-if="embedded || open" :class="{ 'department-tree-settings-backdrop': !embedded }" :inert="covered" :aria-hidden="covered ? 'true' : undefined" v-backdrop-dismiss="embedded ? null : close">
    <section ref="panel" :class="embedded ? 'department-tree-settings-embedded' : 'department-tree-settings-dialog'" :role="embedded ? undefined : 'dialog'" :aria-modal="embedded || covered ? undefined : 'true'" :aria-labelledby="embedded ? undefined : titleId" :aria-busy="busy" tabindex="-1" data-ai-surface="task.department.settings" @click.stop @keydown.stop>
      <header v-if="!embedded">
        <h2 :id="titleId">应用部门显示与排序</h2>
        <button type="button" class="department-tree-settings-close" aria-label="关闭应用部门设置" :disabled="busy" @click="close"><X :size="18" aria-hidden="true" /></button>
      </header>
      <div ref="list" class="department-tree-settings-list" :aria-busy="busy" role="region" aria-label="应用部门列表">
        <table class="department-tree-settings-table" aria-label="应用部门显示与排序">
          <colgroup><col class="department-tree-settings-number-column" /><col /><col class="department-tree-settings-operation-column" /></colgroup>
          <thead>
            <tr><th scope="col">序号</th><th scope="col">应用部门</th><th scope="col">操作</th></tr>
            <tr class="department-tree-settings-filters">
              <td />
              <td>
                <div class="department-tree-settings-search">
                  <Search :size="14" aria-hidden="true" />
                  <input ref="searchInput" v-model="search" type="text" aria-label="搜索应用部门" placeholder="名称、编号或拼音" :disabled="busy" autocomplete="off" />
                  <button v-if="search" type="button" aria-label="清空应用部门搜索" :disabled="busy" @click="search = ''; searchInput?.focus()"><X :size="14" aria-hidden="true" /></button>
                </div>
              </td>
              <td />
            </tr>
          </thead>
          <tbody>
        <tr v-for="(item, index) in filteredRows" :key="item.id" class="department-tree-settings-row" :class="{ 'is-hidden': item.hidden, 'is-visible': !item.hidden }" :data-department-id="item.id">
          <td class="department-tree-settings-number">{{ index + 1 }}</td>
          <td><span class="department-tree-settings-department"><span class="department-tree-settings-marker" :class="{ 'is-shown': !item.hidden }" aria-hidden="true" /><span class="department-tree-settings-name">{{ item.name }}</span></span></td>
          <td>
          <div class="department-tree-settings-actions">
          <span class="department-tree-settings-manage-slot">
            <button v-if="item.canManagePermissions === true" type="button" class="department-tree-settings-manage" :disabled="busy"
              :aria-label="`管理${item.name}`" aria-haspopup="dialog" @click="manage(item, $event)">管理</button>
          </span>
          <button type="button" class="department-tree-settings-visibility" :class="{ 'is-shown': !item.hidden }" :disabled="busy"
            :aria-label="`${item.name}：${item.hidden ? '隐藏' : '显示'}`" :aria-description="`单击${item.hidden ? '显示' : '隐藏'}应用部门`"
            :aria-pressed="!item.hidden" @click="toggleVisibility(item.id)">{{ item.hidden ? '隐藏' : '显示' }}</button>
          </div>
          </td>
        </tr>
        <tr v-if="!filteredRows.length"><td colspan="3" class="department-tree-settings-empty"><span class="department-tree-settings-note" role="status">{{ rows.length ? '没有匹配的应用部门' : '暂无有权查看的应用部门' }}</span></td></tr>
          </tbody>
        </table>
      </div>
      <p v-if="error" class="department-tree-settings-error" role="alert">{{ error }}</p>
      <footer v-if="!embedded">
        <span class="department-tree-settings-note" role="status">{{ busy ? '正在保存…' : '自动保存，仅对自己生效' }}</span>
        <button type="button" class="department-tree-settings-done" :disabled="busy" @click="close">完成</button>
      </footer>
    </section>
    </div>
    </Teleport>
</template>

<style scoped>
.department-tree-settings-backdrop { position: fixed; inset: 0; z-index: 170; display: flex; align-items: center; justify-content: center; padding: 24px; background: rgb(15 23 42 / 40%); }
.department-tree-settings-dialog { --department-dialog-width: 640px; --department-dialog-height: 640px; display: flex; flex-direction: column; gap: 12px; width: min(var(--department-dialog-width), 100%); height: min(var(--department-dialog-height), calc(100dvh - 48px)); min-height: 0; border: 1px solid var(--mj-color-border, #e2e8f0); border-radius: 12px; background: var(--mj-color-surface, #fff); box-shadow: 0 20px 40px rgb(15 23 42 / 16%); padding: 16px; color: var(--mj-color-text-secondary, #475569); font-size: 13px; outline: none; }
.department-tree-settings-dialog header { display: flex; flex-shrink: 0; align-items: center; justify-content: space-between; gap: 12px; }
.department-tree-settings-dialog footer { display: grid; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); flex-shrink: 0; align-items: center; gap: 12px; }
.department-tree-settings-dialog footer .department-tree-settings-done { grid-column: 2; justify-self: center; }
.department-tree-settings-dialog h2 { margin: 0; color: var(--mj-color-text-primary, #0f172a); font-size: 16px; }
.department-tree-settings-note { color: var(--mj-color-text-muted, #64748b); font-size: 12px; }
.department-tree-settings-close { display: inline-flex; align-items: center; justify-content: center; width: 32px; height: 32px; border: 0; border-radius: 8px; background: transparent; color: var(--mj-color-text-muted, #64748b); cursor: pointer; }
.department-tree-settings-close:hover:not(:disabled) { background: var(--mj-color-primary-soft, #eff6ff); color: var(--mj-color-primary, #2563eb); }
.department-tree-settings-done { height: 34px; padding: 0 18px; border: 1px solid var(--mj-color-primary, #2563eb); border-radius: 8px; background: var(--mj-color-primary, #2563eb); color: #fff; font: inherit; cursor: pointer; }
.department-tree-settings-close:disabled, .department-tree-settings-done:disabled { opacity: .45; cursor: default; }
.department-tree-settings-close:focus-visible, .department-tree-settings-done:focus-visible { outline: 2px solid var(--mj-color-primary, #2563eb); outline-offset: 2px; }
.department-tree-settings-search { display: flex; flex-shrink: 0; align-items: center; gap: 6px; height: 30px; padding: 0 8px; border: 1px solid var(--mj-color-border, #e2e8f0); border-radius: 8px; background: var(--mj-color-surface, #fff); color: var(--mj-color-text-muted, #64748b); font-size: 12px; }
.department-tree-settings-search:focus-within { border-color: var(--mj-color-primary, #2563eb); }
.department-tree-settings-search input { width: 100%; min-width: 0; height: 100%; padding: 0; border: 0; outline: none; background: transparent; color: var(--mj-color-text-primary, #0f172a); font: inherit; }
.department-tree-settings-search input::placeholder { color: var(--mj-color-text-muted, #64748b); }
.department-tree-settings-search > svg { flex-shrink: 0; }
.department-tree-settings-search button { display: inline-flex; align-items: center; justify-content: center; flex: 0 0 22px; height: 22px; padding: 0; border: 0; border-radius: 4px; background: transparent; color: inherit; cursor: pointer; }
.department-tree-settings-search button:hover:not(:disabled) { color: var(--mj-color-primary, #2563eb); background: var(--mj-color-primary-soft, #eff6ff); }
.department-tree-settings-search button:focus-visible { outline: 2px solid var(--mj-color-primary, #2563eb); }
.department-tree-settings-search button:disabled { opacity: .35; cursor: default; }
.department-tree-settings-list { --department-tree-line: #cbd5e1; --department-marker-size: 10px; --department-action-width: 48px; --department-action-gap: 6px; flex: 1; min-height: 0; overflow: auto; overscroll-behavior: contain; border: 1px solid var(--mj-color-border, #e2e8f0); border-radius: 8px; }
.department-tree-settings-embedded { min-width: 0; font-size: 13px; outline: none; }
.department-tree-settings-embedded .department-tree-settings-list { overflow: visible; }
.department-tree-settings-embedded .department-tree-settings-table thead { position: static; }
.department-tree-settings-table { width: 100%; table-layout: fixed; border-collapse: separate; border-spacing: 0; }
.department-tree-settings-number-column { width: 48px; }
.department-tree-settings-number { text-align: center; color: var(--mj-color-text-muted, #64748b); font-variant-numeric: tabular-nums; }
.department-tree-settings-operation-column { width: calc(2 * var(--department-action-width) + var(--department-action-gap) + 24px); }
.department-tree-settings-table th, .department-tree-settings-table td { padding: 4px 10px; border-bottom: 1px solid var(--mj-color-table-border, #e5edf6); vertical-align: middle; }
.department-tree-settings-table th:not(:last-child), .department-tree-settings-table td:not(:last-child) { border-right: 1px solid var(--mj-color-table-border, #e5edf6); }
.department-tree-settings-table thead { position: sticky; top: 0; z-index: 1; background: var(--mj-color-surface, #fff); }
.department-tree-settings-table th { height: 34px; background: linear-gradient(180deg, #f8fafc, #eef3f8); color: var(--mj-color-text-primary, #0f172a); font-size: 13px; font-weight: 700; text-align: center; }
.department-tree-settings-filters td { padding-block: 6px; background: var(--mj-color-surface-muted, #f8fafc); }
.department-tree-settings-row td { height: 42px; }
.department-tree-settings-row:nth-child(even) { background: var(--mj-color-surface-muted, #f8fafc); }
.department-tree-settings-row:hover { background: var(--mj-color-primary-soft, #eff6ff); }
.department-tree-settings-department { display: flex; align-items: center; gap: 8px; }
.department-tree-settings-empty { height: 100px; text-align: center; }
.department-tree-settings-marker { flex: 0 0 var(--department-marker-size); width: var(--department-marker-size); height: var(--department-marker-size); border: 1px solid var(--department-tree-line); border-radius: 50%; background: transparent; }
.department-tree-settings-marker.is-shown { border-color: var(--mj-color-primary, #2563eb); background: var(--mj-color-primary, #2563eb); }
.department-tree-settings-row.is-hidden .department-tree-settings-name { color: #94a3b8; }
.department-tree-settings-row.is-visible { background: var(--mj-color-primary-soft, #eff6ff); }
.department-tree-settings-row.is-visible .department-tree-settings-name { color: var(--mj-color-primary, #2563eb); }
.department-tree-settings-name { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.department-tree-settings-actions { display: grid; grid-template-columns: repeat(2, var(--department-action-width)); align-items: center; gap: var(--department-action-gap); flex: none; }
.department-tree-settings-manage-slot { display: flex; width: var(--department-action-width); }
.department-tree-settings-row button { display: inline-flex; justify-content: center; align-items: center; width: var(--department-action-width); height: 28px; padding: 0; flex-shrink: 0; border: 1px solid transparent; border-radius: 6px; background: transparent; color: var(--mj-color-text-muted, #64748b); font: inherit; font-size: 12px; cursor: pointer; }
.department-tree-settings-row button:hover:not(:disabled) { color: var(--mj-color-primary, #2563eb); background: var(--mj-color-primary-soft, #eff6ff); }
.department-tree-settings-row .department-tree-settings-manage { border-color: var(--task-warning, #d97706); background: var(--mj-color-surface, #fff); color: var(--task-warning, #d97706); }
.department-tree-settings-row .department-tree-settings-manage:hover:not(:disabled) { border-color: var(--task-warning, #d97706); color: var(--task-warning, #d97706); background: var(--mj-color-surface-muted, #f8fafc); }
.department-tree-settings-row .department-tree-settings-visibility { border-color: var(--mj-color-border, #e2e8f0); background: var(--mj-color-surface-muted, #f8fafc); }
.department-tree-settings-row .department-tree-settings-visibility:hover:not(:disabled) { color: var(--mj-color-text-secondary, #475569); background: var(--mj-color-border, #e2e8f0); }
.department-tree-settings-row .department-tree-settings-visibility.is-shown { border-color: var(--mj-color-primary, #2563eb); background: var(--mj-color-primary, #2563eb); color: var(--mj-color-surface, #fff); }
.department-tree-settings-row .department-tree-settings-visibility.is-shown:hover:not(:disabled) { border-color: var(--mj-color-primary-hover, #1d4ed8); background: var(--mj-color-primary-hover, #1d4ed8); color: var(--mj-color-surface, #fff); }
.department-tree-settings-row button:focus-visible { outline: 2px solid var(--mj-color-primary, #2563eb); outline-offset: 1px; }
.department-tree-settings-row button:disabled { opacity: .35; cursor: default; }
.department-tree-settings-error { color: #dc2626; margin: 8px 0 0; }
</style>
