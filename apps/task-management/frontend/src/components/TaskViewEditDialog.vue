<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { Building2, ShieldCheck, UserRound, UsersRound, X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";

import ExampleDetailEditPicker from "@/components/examples/ExampleDetailEditPicker.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { compactDepartmentPermissions, permissionChoiceKey, permissionPickerOptions, permissionDepartmentMembers } from "@/taskViewPermissions";

const props = defineProps({
  open: { type: Boolean, default: false },
  view: { type: Object, default: null },
  options: { type: Array, default: () => [] },
  busy: { type: Boolean, default: false },
  error: { type: String, default: "" },
  departmentMode: { type: Boolean, default: false },
  companyMode: { type: Boolean, default: false },
  nested: { type: Boolean, default: false },
  returnFocusTarget: { type: Object, default: null },
});
const emit = defineEmits(["cancel", "submit", "dirty-change"]);
const dialogRef = ref(null);
const dialogLayer = computed(() => props.nested ? 180 : 170);
const permissionMenuLayer = computed(() => props.nested ? 190 : 180);
const nameInputRef = ref(null);
const name = ref("");
const permissions = ref([]);
const localError = ref("");
const confirmDiscard = ref(false);
let initial = "";
let trigger = null;

const keyOf = (row) => `${row.scopeType}:${row.targetId}`;
const snapshot = () => JSON.stringify({
  name: name.value.trim(),
  permissions: permissions.value.map((row) => `${keyOf(row)}:${row.permissionLevel}`).sort(),
});
const dirty = computed(() => snapshot() !== initial);
watch(() => props.open && dirty.value, (value) => emit("dirty-change", value));
const nameLocked = computed(() => props.view?.key === "personal" || props.view?.id === "personal"
  || props.view?.canRenameView === false);
const defaultPermissions = computed(() => props.departmentMode ? props.view?.defaultPermissions || [] : []);
const fixedPermissions = computed(() => props.departmentMode
  ? (props.view?.defaultPermissions || props.view?.permissions || []).filter((row) => row.fixed) : []);
const fixedManageKeys = computed(() => fixedPermissions.value.map(keyOf));
const fixedPersonIds = computed(() => new Set(fixedPermissions.value.map((row) => String(row.targetId))));
function withFixedPermissions(rows) {
  if (!props.departmentMode) return rows;
  return [...fixedPermissions.value, ...rows.filter((row) => !(
    (row.permissionLevel === "manage" && fixedManageKeys.value.includes(keyOf(row)))
    || (row.scopeType === "excludedEmployee" && fixedPersonIds.value.has(String(row.targetId)))
  ))];
}
const selection = (level) => computed({
  get: () => permissions.value.filter((item) => item.scopeType !== "excludedEmployee" && item.permissionLevel === level).map(permissionChoiceKey),
  set: (keys) => {
    if (props.busy) return;
    const other = permissions.value.filter((item) => item.scopeType === "excludedEmployee" || item.permissionLevel !== level);
    const selected = [...new Set(keys)].map((key) => {
      const [scopeType, ...parts] = key.split(":");
      const targetId = parts.join(":");
      if (!["department", "employee"].includes(scopeType) || !targetId) return null;
      const source = permissions.value.find((row) => permissionChoiceKey(row) === key && row.permissionLevel === level)
        || defaultPermissions.value.find((row) => keyOf(row) === key && row.permissionLevel === level);
      return { ...source, scopeType: source?.scopeType || scopeType, targetId, permissionLevel: level };
    }).filter(Boolean);
    const selectedKeys = new Set(selected.map(permissionChoiceKey));
    const directIds = new Set(selected.filter((item) => item.scopeType === "employee").map((item) => item.targetId));
    permissions.value = compactDepartmentPermissions(withFixedPermissions([...other.filter((item) => (props.departmentMode || !selectedKeys.has(permissionChoiceKey(item)))
      && !(item.scopeType === "excludedEmployee" && directIds.has(item.targetId))), ...selected]), props.options);
    localError.value = "";
  },
});
const viewSelection = selection("view");
const manageSelection = selection("manage");
const manageOptions = computed(() => permissionPickerOptions(props.options));
const viewOptions = computed(() => permissionPickerOptions(props.options));
const rootPermissionMode = computed(() => props.departmentMode || props.companyMode);
const permissionTitle = computed(() => props.companyMode ? "公司任务" : props.departmentMode ? "应用部门" : "视图");
const dialogTitle = computed(() => props.companyMode ? "公司任务 · 权限管理" : props.departmentMode ? `${props.view?.name} · 应用部门权限` : "编辑视图");
const permissionPeople = computed(() => {
  if (!rootPermissionMode.value) return [];
  const people = new Map();
  const excludedIds = new Set(permissions.value.filter((rule) => rule.scopeType === "excludedEmployee").map((rule) => rule.targetId));
  const add = (person, level, source, type = "department", fixed = false) => {
    const id = String(person.id || person.userId || "");
    if (!id) return;
    const existing = people.get(id);
    const next = existing || { id, name: person.name || id, directLevel: "", inheritedLevel: "", sources: [] };
    next.fixed = next.fixed || fixed;
    const key = type === "employee" ? "directLevel" : "inheritedLevel";
    if (!next[key] || level === "manage") next[key] = level;
    if (!next.sources.some((item) => item.label === source && item.type === type)) next.sources.push({ label: source, type });
    people.set(id, next);
  };
  permissions.value.forEach((rule) => {
    if (rule.scopeType === "excludedEmployee") return;
    const option = props.options.find((item) => item.value === permissionChoiceKey(rule));
    if (!option) return;
    if (rule.scopeType === "employee") {
      const source = rule.sourceKind === "direct" ? rule
        : defaultPermissions.value.find((row) => keyOf(row) === keyOf(rule) && row.permissionLevel === rule.permissionLevel) || rule;
      const person = { id: rule.targetId, name: option.label };
      if (source.fixed) (source.sources || []).forEach((entry) => add(person, "manage",
        `应用部门主管 · ${entry.departmentName}`, "employee", true));
      else if (source.sourceKind === "member") add(person, rule.permissionLevel, `本应用部门成员 · ${source.sourceDepartmentName}`);
      else add(person, rule.permissionLevel, `${option.label} · 人员授权`, "employee");
    }
    else permissionDepartmentMembers(rule, props.options).forEach((person) => add(person, rule.permissionLevel,
      option.label));
  });
  // Keep saved exclusions visible even after their department source changes,
  // so a manager can remove that rule instead of leaving an invisible block.
  permissions.value.filter((rule) => rule.scopeType === "excludedEmployee").forEach((rule) => {
    if (!people.has(rule.targetId)) {
      const option = props.options.find((item) => item.value === `employee:${rule.targetId}`);
      people.set(rule.targetId, { id: rule.targetId, name: option?.label || rule.targetName || rule.targetId,
        directLevel: "", inheritedLevel: "", sources: [] });
    }
  });
  return [...people.values()].map((person) => {
    const excluded = excludedIds.has(person.id) && !person.directLevel && !person.fixed;
    const inheritedLevel = excludedIds.has(person.id) ? "" : person.inheritedLevel;
    const level = person.directLevel === "manage" || inheritedLevel === "manage"
      ? "manage" : person.directLevel || inheritedLevel;
    return { ...person, excluded, level };
  }).sort((a, b) => Number(b.fixed) - Number(a.fixed) || Number(a.excluded) - Number(b.excluded)
    || Number(b.level === "manage") - Number(a.level === "manage"));
});
const effectivePeople = computed(() => permissionPeople.value.filter((person) => !person.excluded));
const excludedPeople = computed(() => permissionPeople.value.filter((person) => person.excluded));

function excludePerson(person) {
  if (props.busy || person.fixed) return;
  permissions.value = permissions.value.filter((rule) => !(rule.targetId === person.id
    && ["employee", "excludedEmployee"].includes(rule.scopeType)));
  if (person.inheritedLevel) {
    permissions.value.push({ scopeType: "excludedEmployee", targetId: person.id, targetName: person.name, permissionLevel: "view" });
  }
  localError.value = "";
}
function restorePerson(person) {
  if (props.busy) return;
  permissions.value = permissions.value.filter((rule) => !(rule.scopeType === "excludedEmployee" && rule.targetId === person.id));
  for (const rule of defaultPermissions.value.filter((row) => String(row.targetId) === person.id && row.scopeType === "employee")) {
    if (!permissions.value.some((item) => keyOf(item) === keyOf(rule) && item.permissionLevel === rule.permissionLevel)) permissions.value.push({ ...rule });
  }
  permissions.value = withFixedPermissions(permissions.value);
  localError.value = "";
}
const focusableSelector = 'button:not([disabled]), input:not([disabled]), [role="combobox"]:not([disabled]), [tabindex]:not([tabindex="-1"])';

function requestClose() {
  if (props.busy || confirmDiscard.value) return;
  if (dirty.value) confirmDiscard.value = true;
  else emit("cancel");
}

function save() {
  if (props.busy) return;
  const value = name.value.trim();
  if (!rootPermissionMode.value && (!value || value.length > 60)) {
    localError.value = "视图名称须为1到60个字";
    (nameInputRef.value || dialogRef.value)?.focus();
    return;
  }
  localError.value = "";
  emit("submit", { ...(nameLocked.value ? {} : { name: value }), permissions: permissions.value });
}

function handleKeydown(event) {
  if (!props.open || confirmDiscard.value) return;
  const target = event.target;
  if (target instanceof Element && !dialogRef.value?.contains(target)
      && (event.key !== "Tab" || target.closest('[role="listbox"], [role="dialog"][aria-modal="true"], [role="alertdialog"]'))) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    requestClose();
  } else if (event.key === "Tab" && dialogRef.value) {
    const items = [...dialogRef.value.querySelectorAll(focusableSelector)]
      .filter((item) => item.getClientRects().length);
    const active = document.activeElement;
    if (!items.length) {
      event.preventDefault();
      dialogRef.value.focus();
    } else if (event.shiftKey && (active === dialogRef.value || active === items[0] || !dialogRef.value.contains(active))) {
      event.preventDefault();
      items.at(-1).focus();
    } else if (!event.shiftKey && (active === dialogRef.value || active === items.at(-1) || !dialogRef.value.contains(active))) {
      event.preventDefault();
      items[0].focus();
    }
  }
}

watch(() => [props.open, props.view?.viewId], async ([open], [wasOpen] = []) => {
  if (open && !wasOpen) {
    trigger = props.returnFocusTarget || document.activeElement;
    name.value = props.view?.name || "";
    permissions.value = compactDepartmentPermissions(withFixedPermissions((props.view?.permissions || []).map((row) => ({
      ...row,
      scopeType: row.scopeType, targetId: String(row.targetId), permissionLevel: row.permissionLevel, targetName: row.targetName,
    }))), props.options);
    initial = snapshot();
    localError.value = "";
    window.addEventListener("keydown", handleKeydown);
    await nextTick();
    (nameInputRef.value || dialogRef.value)?.focus();
  } else if (!open && wasOpen) {
    window.removeEventListener("keydown", handleKeydown);
    confirmDiscard.value = false;
    await nextTick();
    if (trigger?.isConnected) trigger.focus?.({ preventScroll: true });
    trigger = null;
  }
}, { immediate: true });

onBeforeUnmount(() => window.removeEventListener("keydown", handleKeydown));
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="task-view-edit-backdrop" :style="{ '--task-view-edit-layer': dialogLayer }" v-backdrop-dismiss="requestClose" data-ai-surface="task.view.edit-dialog">
      <section ref="dialogRef" class="task-view-edit-dialog" :class="{ 'is-department': rootPermissionMode }" role="dialog" aria-modal="true" aria-labelledby="task-view-edit-title" tabindex="-1" @click.stop>
        <header class="task-view-edit-header">
          <h2 id="task-view-edit-title">{{ dialogTitle }}</h2>
          <button type="button" :aria-label="companyMode ? '关闭公司任务权限' : departmentMode ? '关闭应用部门权限' : '关闭编辑视图'" :disabled="busy" @click="requestClose"><X :size="17" /></button>
        </header>
        <form class="task-view-edit-form" @submit.prevent="save">
          <div class="task-view-edit-body">
            <div v-if="rootPermissionMode" class="task-department-permission-layout">
              <section class="task-department-permission-config" :aria-label="`${permissionTitle}权限配置`">
                <header class="task-department-panel-heading"><ShieldCheck :size="16" aria-hidden="true" /><h3>权限设置</h3></header>
                <div class="task-department-permission-fields">
                  <fieldset>
                    <legend>管理权限</legend>
                    <p class="task-department-field-note">{{ companyMode ? '管理公司图及公司来源任务，可维护公司图授权' : '本应用部门主管置顶固定；本应用部门成员默认管理，可撤销' }}</p>
                    <ExampleDetailEditPicker v-model="manageSelection" :options="manageOptions" :disabled="busy" :locked-values="fixedManageKeys" :locked-first="departmentMode" multiple split-selected-types :aria-label="`${permissionTitle}管理权限`" placeholder="请选择应用部门或人员" search-placeholder="搜索应用部门或人员" empty-text="暂无可选应用部门或人员" :menu-layer="permissionMenuLayer" menu-width-class="w-full task-view-edit-menu" data-ai-field="task.view.permissions.manage" />
                  </fieldset>
                  <fieldset>
                    <legend>查看权限</legend>
                    <p class="task-department-field-note">{{ companyMode ? '查看公司图及公司来源任务' : '本应用部门成员默认查看，可独立撤销；管理始终包含查看' }}</p>
                    <ExampleDetailEditPicker v-model="viewSelection" :options="viewOptions" :disabled="busy" multiple split-selected-types :aria-label="`${permissionTitle}查看权限`" placeholder="请选择应用部门或人员" search-placeholder="搜索应用部门或人员" empty-text="暂无可选应用部门或人员" :menu-layer="permissionMenuLayer" menu-width-class="w-full task-view-edit-menu" data-ai-field="task.view.permissions.view" />
                  </fieldset>
                </div>
                <p v-if="companyMode" class="task-department-permission-help">各应用部门相互独立，授权覆盖所选应用部门的成员，右侧展示生效人员。直接人员授权优先于剔除，多条授权取最高权限。系统、应用管理员始终保留管理权。授权仅作用于公司图；其他来源的引用任务仍按原权限显示。</p>
                <p v-else class="task-department-permission-help">主管权限按应用部门设置生效，固定主管权限不能在此撤销。成员撤销持续到离开该应用部门，重新加入恢复默认管理和查看。额外授权取最高权限，系统、应用管理员保留最高权限；引用任务沿用来源权限。</p>
              </section>
              <section class="task-department-permission-members" :aria-label="`${permissionTitle}生效人员`">
                <header class="task-department-panel-heading">
                  <UsersRound :size="16" aria-hidden="true" /><h3>生效人员</h3>
                  <span class="task-department-member-count" role="status">{{ effectivePeople.length }} 人<span v-if="excludedPeople.length"> · 已剔除 {{ excludedPeople.length }} 人</span></span>
                </header>
                <div class="task-department-member-scroll">
                  <table class="task-department-member-table" :aria-label="`${permissionTitle}授权人员`">
                    <colgroup><col class="is-name" /><col class="is-level" /><col /><col class="is-action" /></colgroup>
                    <thead><tr><th scope="col">姓名</th><th scope="col">权限</th><th scope="col">权限来源</th><th scope="col">操作</th></tr></thead>
                    <tbody>
                      <tr v-for="person in permissionPeople" :key="person.id" :class="{ 'is-excluded': person.excluded }" :data-permission-person-id="person.id">
                        <td><span class="task-department-person-name"><span class="task-department-person-avatar" aria-hidden="true">{{ person.name.slice(0, 1) }}</span><span>{{ person.name }}</span></span></td>
                        <td><span class="task-department-level" :class="{ 'is-manage': person.level === 'manage' && !person.excluded }">{{ person.excluded ? '已剔除' : person.level === 'manage' ? '管理' : '查看' }}</span></td>
                        <td><div class="task-department-sources"><span v-for="source in person.sources" :key="`${source.type}:${source.label}`" class="task-department-source" :class="`is-${source.type}`"><Building2 v-if="source.type === 'department'" :size="12" aria-hidden="true" /><UserRound v-else :size="12" aria-hidden="true" />{{ source.label }}</span><span v-if="!person.sources.length" class="task-department-no-source">无当前授权来源</span></div></td>
                        <td>
                          <span v-if="person.fixed" class="task-department-no-source">主管固定</span>
                          <button v-else-if="person.excluded" type="button" class="task-department-member-action" :disabled="busy" :aria-label="`恢复${person.name}`" @click="restorePerson(person)">恢复</button>
                          <button v-else type="button" class="task-department-member-action is-remove" :disabled="busy" :aria-label="`剔除${person.name}`" @click="excludePerson(person)">剔除</button>
                        </td>
                      </tr>
                      <tr v-if="!permissionPeople.length"><td colspan="4" class="task-department-member-empty">暂无应用部门成员或额外授权人员</td></tr>
                    </tbody>
                  </table>
                </div>
              </section>
            </div>
            <template v-if="!rootPermissionMode">
              <label for="task-view-edit-name">视图名称</label>
              <input id="task-view-edit-name" ref="nameInputRef" v-model="name" maxlength="60" :readonly="nameLocked" :disabled="busy" :aria-invalid="Boolean(localError)" data-ai-field="task.view.name" @input="localError = ''" />
            <fieldset>
              <legend>管理权限</legend>
              <ExampleDetailEditPicker v-model="manageSelection" :options="manageOptions" :disabled="busy" multiple split-selected-types :aria-label="`${permissionTitle}管理权限`" placeholder="请选择应用部门或人员" search-placeholder="搜索应用部门或人员" empty-text="暂无可选应用部门或人员" :menu-layer="permissionMenuLayer" menu-width-class="w-full task-view-edit-menu" data-ai-field="task.view.permissions.manage" />
            </fieldset>
            <fieldset>
              <legend>查看权限</legend>
              <ExampleDetailEditPicker v-model="viewSelection" :options="viewOptions" :disabled="busy" multiple split-selected-types :aria-label="`${permissionTitle}查看权限`" placeholder="请选择应用部门或人员" search-placeholder="搜索应用部门或人员" empty-text="暂无可选应用部门或人员" :menu-layer="permissionMenuLayer" menu-width-class="w-full task-view-edit-menu" data-ai-field="task.view.permissions.view" />
            </fieldset>
            <p class="task-view-edit-note">各应用部门相互独立，授权覆盖所选应用部门的成员。视图所有者保留管理权限。任务内容仍按任务自身权限显示。</p>
            </template>
            <p v-if="localError || error" role="alert" class="task-view-edit-error">{{ localError || error }}</p>
          </div>
          <footer class="task-view-edit-actions">
            <button type="button" :disabled="busy" @click="requestClose">取消</button>
            <button type="submit" class="is-primary" :disabled="busy" data-ai-action="task.view.save">{{ busy ? "保存中" : "保存" }}</button>
          </footer>
        </form>
      </section>
    </div>
  </Teleport>
  <UnsavedChangesDialog :open="confirmDiscard" @cancel="confirmDiscard = false" @confirm="confirmDiscard = false; emit('cancel')" />
</template>

<style scoped>
.task-view-edit-backdrop { position: fixed; inset: 0; z-index: var(--task-view-edit-layer, 170); display: flex; align-items: center; justify-content: center; background: rgb(15 23 42 / 42%); padding: 20px; }
.task-view-edit-dialog { display: flex; width: min(460px, calc(100vw - 40px)); max-height: calc(100dvh - 40px); flex-direction: column; overflow: hidden; border: 1px solid #dbe3ee; border-radius: 8px; background: #fff; box-shadow: 0 20px 48px rgb(15 23 42 / 22%); color: #0f172a; }
.task-view-edit-header { display: flex; align-items: center; justify-content: space-between; border-bottom: 1px solid #dbe3ee; padding: 14px 18px; }
.task-view-edit-header h2 { margin: 0; font-size: 16px; line-height: 24px; }
.task-view-edit-header button { display: inline-flex; width: 32px; height: 32px; align-items: center; justify-content: center; border: 0; border-radius: 6px; background: transparent; color: #64748b; cursor: pointer; }
.task-view-edit-form { display: flex; min-height: 0; flex-direction: column; }
.task-view-edit-body { min-height: 0; overflow-y: auto; padding: 16px 18px 20px; }
.task-view-edit-body label, .task-view-edit-body legend { display: block; margin-bottom: 7px; font-size: 13px; font-weight: 650; color: #475569; }
.task-view-edit-body > input { width: 100%; height: 36px; border: 1px solid #dbe3ee; border-radius: 6px; padding: 0 10px; color: #0f172a; font: inherit; font-size: 13px; }
.task-view-edit-body fieldset { min-width: 0; margin: 16px 0 0; border: 0; padding: 0; }
.task-view-edit-note { margin: 12px 0 0; color: #64748b; font-size: 12px; line-height: 18px; }
.task-view-edit-error { margin: 10px 0 0; color: #dc2626; font-size: 12px; }
.task-view-edit-actions { display: flex; justify-content: flex-end; gap: 8px; border-top: 1px solid #dbe3ee; background: #f8fafc; padding: 12px 18px; }
.task-view-edit-actions button { height: 32px; min-width: 72px; border: 1px solid #dbe3ee; border-radius: 6px; background: #fff; padding: 0 12px; color: #475569; cursor: pointer; font-size: 12px; }
.task-view-edit-actions button.is-primary { border-color: #2563eb; background: #2563eb; color: #fff; }
.task-view-edit-actions button:disabled, .task-view-edit-header button:disabled { cursor: default; opacity: .5; }
.task-view-edit-dialog :focus-visible { outline: 2px solid #93c5fd; outline-offset: 2px; }
.task-view-edit-dialog.is-department { --permission-dialog-width: 980px; --permission-config-width: 330px; --permission-body-height: 490px; --permission-line: var(--mj-color-border, #e2e8f0); --permission-ink: var(--mj-color-text-primary, #0f172a); --permission-muted: var(--mj-color-text-muted, #64748b); --permission-blue: var(--mj-color-primary, #2563eb); width: min(var(--permission-dialog-width), calc(100vw - 40px)); }
.is-department .task-view-edit-body { padding: 0; overflow: hidden; display: flex; flex-direction: column; }
.task-department-permission-layout { display: grid; grid-template-columns: var(--permission-config-width) minmax(0, 1fr); height: min(var(--permission-body-height), calc(100dvh - 220px)); min-height: 0; }
.task-department-permission-config, .task-department-permission-members { display: flex; min-width: 0; min-height: 0; flex-direction: column; }
.task-department-permission-config { border-right: 1px solid var(--permission-line); overflow: auto; }
.task-department-panel-heading { display: flex; flex: 0 0 48px; align-items: center; gap: 8px; padding: 0 16px; border-bottom: 1px solid var(--permission-line); color: var(--permission-blue); }
.task-department-panel-heading h3 { margin: 0; color: var(--permission-ink); font-size: 14px; font-weight: 650; }
.task-department-member-count { margin-left: auto; color: var(--permission-muted); font-size: 12px; font-variant-numeric: tabular-nums; }
.task-department-permission-fields { padding: 0 16px 20px; }
.task-department-permission-fields fieldset + fieldset { margin-top: 26px; }
.task-department-field-note { margin: -2px 0 10px; color: var(--permission-muted); font-size: 12px; line-height: 18px; }
.task-department-permission-help { margin: auto 0 0; border-top: 1px solid var(--permission-line); padding: 14px 16px; background: var(--mj-color-surface-muted, #f8fafc); color: var(--permission-muted); font-size: 12px; line-height: 20px; }
.task-department-member-scroll { min-height: 0; flex: 1; overflow: auto; }
.task-department-member-table { width: 100%; border-collapse: collapse; table-layout: fixed; color: var(--permission-ink); font-size: 12px; }
.task-department-member-table col.is-name { width: 26%; }
.task-department-member-table col.is-level { width: 72px; }
.task-department-member-table col.is-action { width: 80px; }
.task-department-member-table th { position: sticky; top: 0; z-index: 1; padding: 10px 12px; background: var(--mj-color-surface-muted, #f8fafc); color: var(--permission-muted); font-weight: 600; text-align: left; border-bottom: 1px solid var(--permission-line); }
.task-department-member-table td { height: 48px; padding: 8px 12px; border-bottom: 1px solid var(--permission-line); vertical-align: middle; overflow-wrap: anywhere; }
.task-department-member-table tr:hover { background: var(--mj-color-surface-muted, #f8fafc); }
.task-department-person-name { display: flex; align-items: center; gap: 8px; }
.task-department-person-avatar { display: inline-flex; width: 28px; height: 28px; flex: 0 0 28px; align-items: center; justify-content: center; border-radius: 6px; background: var(--mj-color-primary-soft, #eff6ff); color: var(--permission-blue); }
.task-department-level { display: inline-flex; border-radius: 4px; padding: 3px 6px; background: var(--mj-color-surface-muted, #f1f5f9); color: var(--permission-muted); white-space: nowrap; }
.task-department-level.is-manage { background: var(--mj-color-primary-soft, #eff6ff); color: var(--permission-blue); }
.task-department-sources { display: flex; flex-wrap: wrap; gap: 4px; }
.task-department-source { display: inline-flex; align-items: center; gap: 3px; max-width: 100%; border: 1px solid var(--permission-line); border-radius: 4px; padding: 2px 5px; line-height: 18px; }
.task-department-source svg { flex-shrink: 0; }
.task-department-source.is-department { border-color: #fed7aa; background: #fff7ed; color: #c2410c; }
.task-department-source.is-employee { border-color: #bfdbfe; background: #eff6ff; color: var(--permission-blue); }
.task-department-member-action { border: 0; border-radius: 4px; background: transparent; padding: 5px 8px; color: var(--permission-blue); cursor: pointer; font: inherit; }
.task-department-member-action:hover:not(:disabled) { background: #eff6ff; }
.task-department-member-action.is-remove { color: #dc2626; }
.task-department-member-action.is-remove:hover:not(:disabled) { background: #fef2f2; }
.task-department-member-action:disabled { opacity: .5; cursor: default; }
.task-department-protected, .task-department-no-source { color: var(--permission-muted); }
.task-department-member-table tr.is-excluded { color: #94a3b8; background: #f8fafc; }
.is-excluded .task-department-person-name > span:last-child { text-decoration: line-through; }
.is-excluded .task-department-person-avatar, .is-excluded .task-department-source { background: #f1f5f9; color: #94a3b8; border-color: var(--permission-line); }
.task-department-member-table td.task-department-member-empty { height: 160px; text-align: center; color: var(--permission-muted); }
.is-department .task-view-edit-error { margin: 0; padding: 10px 18px; border-top: 1px solid #fecaca; background: #fef2f2; }
</style>
