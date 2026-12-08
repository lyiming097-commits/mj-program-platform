<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { ArrowDown, ArrowUp, Pencil, Plus, RefreshCw, Search, UsersRound } from "@lucide/vue";
import { taskApi } from "@/taskApi";
import { directoryOptionFields, matchesDirectoryOption } from "@/useTaskDirectorySearch";
import { previewFromUsage, projectCustomMembership } from "@/customDepartments";
import Picker from "./examples/ExampleDetailEditPicker.vue";
import DepartmentMemberSources from "./DepartmentMemberSources.vue";
import ConfirmDialog from "./ConfirmDialog.vue";
import UnsavedChangesDialog from "./UnsavedChangesDialog.vue";

const props = defineProps({ session: Object, canManage: Boolean, embedded: Boolean });
const emit = defineEmits(["dirty-change", "busy-change", "saved", "error"]);
const groups = ref([]), directory = ref([]), people = ref([]), saved = ref("[]"), selected = ref("");
const search = ref(""), memberSearch = ref(""), writable = ref(false), loading = ref(false), saving = ref(false);
const error = ref(""), success = ref(""), revision = ref(""), orgRevision = ref(""), leaveDialog = ref(false);
let pendingLeave, seq = 0;
const dirty = computed(() => JSON.stringify(groups.value) !== saved.value);
const editing = ref(false), statusTarget = ref(null);
const canEdit = computed(() => props.canManage && writable.value && !loading.value && !saving.value);
const disabled = computed(() => !editing.value || !canEdit.value);
const group = computed(() => groups.value.find(row => row.id === selected.value));
const nameInput = ref(null), editButton = ref(null), addButton = ref(null);
const formId = useId();
const projection = computed(() => projectCustomMembership(groups.value, directory.value, people.value));
const memberships = computed(() => projection.value.memberships);
const totalPeople = computed(() => new Set([...memberships.value.values()].flatMap(set => [...set])).size);
const groupMatches = computed(() => groups.value.filter(g => {
  const origin = directory.value.find(d => d.name === g.name);
  return matchesDirectoryOption({ ...directoryOptionFields(origin || g, "department"), value: g.id, label: g.name }, search.value);
}));
const selectedMatchIndex = computed(() => groupMatches.value.findIndex(g => g.id === selected.value));
const personOptions = computed(() => people.value.map(p => ({ ...directoryOptionFields(p), type:"employee", value:String(p.userId), label:p.name })));
const managerOptions = computed(() => personOptions.value.filter(p => !group.value?.excludedIds.includes(p.value)));
const directoryNames = computed(() => new Map(directory.value.map(d => [String(d.deptId), d.name])));
const personRows = computed(() => personOptions.value.map((person, index) => ({
  ...person,
  departmentNames: [...new Set((people.value[index].departments || []).map(d =>
    directoryNames.value.get(String(d.deptId ?? d.id)) || d.name).filter(Boolean))],
})));
const roster = computed(() => {
  const current = group.value;
  if (!current) return { members: [], excluded: [] };
  const members = memberships.value.get(current.id);
  const excludedIds = new Set(current.excludedIds);
  const sources = projection.value.sourcesByGroup.get(current.id);
  const knownIds = new Set(personRows.value.map(p => p.value));
  const knownAndExcluded = personRows.value.concat(current.excludedIds.filter(id => !knownIds.has(id))
    .map(id => ({ value: id, label: id, departmentNames: [] })));
  const result = { members: [], excluded: [] };
  for (const person of knownAndExcluded) {
    const excluded = excludedIds.has(person.value);
    if ((!excluded && !members.has(person.value)) || !matchesDirectoryOption(person, memberSearch.value)) continue;
    const authority = [...(sources.get(person.value)?.values() || [])].map(source => {
      if (source.type === "person") return "人员 · 单独添加";
      if (source.type === "manager") return "人员 · 设为主管";
      const name = directoryNames.value.get(source.departmentId) || source.departmentId;
      return `系统部门 · ${name}${source.includeDescendants ? "（含下级）" : ""}`;
    });
    const manager = person.value === current.managerUserId;
    const row = { ...person, authority, manager, excluded };
    if (excluded) result.excluded.push(row);
    else if (manager) result.members.unshift(row);
    else result.members.push(row);
  }
  return result;
});
watch(dirty, value => { emit("dirty-change", value); if (value) success.value = ""; }, {flush:"sync"});
watch(saving, value => emit("busy-change", value), {flush:"sync"});
watch(selected, () => { memberSearch.value = ""; }, {flush:"sync"});
function accept(items, preferred) {
  groups.value = items;
  saved.value = JSON.stringify(items);
  selected.value = items.some(r => r.id === preferred) ? preferred : items[0]?.id || "";
}
async function load() {
  const turn = ++seq;
  error.value = success.value = "";
  loading.value = true;
  try {
    let data;
    try { data = await taskApi.getCustomDepartments(); }
    catch (e) { if (Number(e.status) !== 404) throw e; data = previewFromUsage(await taskApi.getDepartmentScope()); }
    if (turn !== seq) return;
    directory.value = data.directory;
    people.value = data.employees.filter(p => ["active","在职"].includes(p.status) && ["enabled","启用"].includes(p.accountStatus));
    orgRevision.value = String(data.orgRevision); revision.value = String(data.revision);
    writable.value = data.writable === true && data.departmentLifecycleVersion === 1;
    accept(data.items, selected.value);
  } catch (e) { if (turn === seq) { error.value = e.message; writable.value = false; } }
  finally { if (turn === seq) loading.value = false; }
}
function choose(id) { selected.value = id; }
function moveSelectedDepartment(offset) {
  if (disabled.value) return;
  const current = selectedMatchIndex.value;
  const target = current + offset;
  if (current < 0 || target < 0 || target >= groupMatches.value.length) return;
  // Reorder visible slots only, keeping departments outside the search in place.
  const from = groups.value.indexOf(groupMatches.value[current]);
  const to = groups.value.indexOf(groupMatches.value[target]);
  const next = [...groups.value];
  [next[from], next[to]] = [next[to], next[from]];
  groups.value = next;
}
async function create() {
  if (disabled.value) return;
  const id = "new-" + crypto.randomUUID();
  groups.value.push({id, name:"", enabled:true, managerUserId:"", sources:[], memberIds:[], excludedIds:[]});
  search.value = ""; choose(id);
  await nextTick();
  nameInput.value?.focus();
}
function startEditing() {
  if (!canEdit.value) return;
  editing.value = true;
  success.value = "";
  error.value = "";
}
async function finishEditing() {
  editing.value = false;
  statusTarget.value = null;
  await nextTick();
  editButton.value?.focus();
}
async function cancelEditing() {
  if (await requestLeave()) {
    error.value = "";
    await finishEditing();
  }
}
function confirmStatus() {
  const target = statusTarget.value;
  if (disabled.value || !target) return;
  target.enabled = target.enabled === false;
  statusTarget.value = null;
}
async function save() {
  if (disabled.value || !writable.value || !dirty.value) return;
  saving.value = true; error.value = "";
  const turn = seq, index = groups.value.indexOf(group.value);
  try {
    const result = await taskApi.saveCustomDepartments({items:groups.value, revision:revision.value, orgRevision:orgRevision.value});
    if (turn !== seq) return;
    revision.value = result.revision;
    accept(result.items, result.items[index]?.id);
    success.value = "应用部门设置已保存"; emit("saved");
    saving.value = false;
    await finishEditing();
  } catch (e) { if (turn === seq) error.value = e.message; }
  finally { if (turn === seq) saving.value = false; }
}
function discardDraft() { if (!saving.value) accept(JSON.parse(saved.value), selected.value); }
function requestLeave() {
  if (saving.value || pendingLeave) return Promise.resolve(false);
  if (!dirty.value) return Promise.resolve(true);
  leaveDialog.value = true; return new Promise(resolve => { pendingLeave = resolve; });
}
function finishLeave(ok) { if (ok) discardDraft(); leaveDialog.value = false; pendingLeave?.(ok); pendingLeave = null; }
async function refresh() {
  if (await requestLeave()) {
    editing.value = false;
    await load();
  }
}
watch([() => props.session?.userId, () => props.session?.sessionId, () => props.session?.actorUserId], () => {
  seq++;
  loading.value = false;
  accept([], ""); people.value = []; writable.value = false; saving.value = false; editing.value = false; statusTarget.value = null;
  if (props.session?.userId || props.session?.sessionId) load();
}, {immediate:true});
onBeforeUnmount(() => { seq++; pendingLeave?.(false); emit("dirty-change",false); emit("busy-change",false); });
defineExpose({ refresh, requestLeave, discardDraft });
</script>

<template>
  <section class="custom-departments" aria-label="应用部门设置">
    <header class="dept-toolbar">
      <div class="dept-intro">
        <h1>应用部门</h1>
        <p v-if="!loading && !error">{{ groups.length }} 个应用部门 · {{ totalPeople }} 位成员</p>
      </div>
      <div class="dept-actions">
        <span class="save-note" role="status">{{ success || (dirty ? '有未保存的更改' : '') }}</span>
        <button v-if="!editing" type="button" class="dept-button" :disabled="loading || saving" @click="refresh">
          <RefreshCw :size="14" aria-hidden="true" />刷新
        </button>
        <button v-if="!editing && canManage" ref="editButton" type="button" class="dept-button is-primary" :disabled="!canEdit" @click="startEditing">
          <Pencil :size="14" aria-hidden="true" />编辑
        </button>
        <button v-if="editing" type="button" class="dept-button" :disabled="saving" @click="cancelEditing">取消</button>
        <button v-if="editing" type="button" class="dept-button is-primary" :disabled="disabled || !dirty" :aria-busy="saving" @click="save">
          {{ saving ? '保存中' : '保存设置' }}
        </button>
      </div>
    </header>
    <p v-if="error" role="alert" class="dept-notice">{{ error }}</p>
    <p v-if="loading" role="status" class="dept-notice">正在读取应用部门和成员…</p>
    <p v-else-if="!writable && !error" role="status" class="dept-notice">当前服务尚不支持应用部门停用，更新服务后可编辑保存。</p>

    <div v-if="!loading" class="dept-layout">
      <section class="dept-directory" aria-label="应用部门列表">
        <header class="directory-heading">
          <h2>应用部门列表</h2>
          <button v-if="editing" ref="addButton" type="button" class="dept-button add-button" :disabled="disabled" @click="create">
            <Plus :size="14" aria-hidden="true" />新增应用部门
          </button>
        </header>
        <label class="dept-search">
          <Search :size="15" aria-hidden="true" />
          <input v-model="search" aria-label="搜索应用部门" type="search" placeholder="搜索应用部门" />
        </label>
        <ol class="directory-rows" aria-label="应用部门顺序">
          <li v-for="g in groupMatches" :key="g.id" class="department-entry">
            <button type="button" class="department-row" :aria-pressed="selected === g.id" @click="choose(g.id)">
              <span class="row-name">{{ g.name || '新应用部门' }}</span>
              <span class="row-count">{{ g.enabled === false ? '已停用' : `${memberships.get(g.id)?.size} 人` }}</span>
            </button>
            <button v-if="editing" type="button" class="dept-button department-status" :disabled="disabled"
              :aria-label="(g.enabled === false ? '启用应用部门 ' : '停用应用部门 ') + (g.name || '新应用部门')" @click="statusTarget = g">
              {{ g.enabled === false ? '启用' : '停用' }}
            </button>
          </li>
          <li v-if="!groupMatches.length" class="empty-state">{{ search ? '没有匹配的应用部门' : '暂无应用部门' }}</li>
        </ol>
        <div v-if="editing" class="department-order" role="group" aria-label="调整应用部门顺序">
          <button type="button" class="dept-button" :disabled="disabled || selectedMatchIndex <= 0" @click="moveSelectedDepartment(-1)">
            <ArrowUp :size="14" aria-hidden="true" />上移
          </button>
          <button type="button" class="dept-button"
            :disabled="disabled || selectedMatchIndex < 0 || selectedMatchIndex >= groupMatches.length - 1" @click="moveSelectedDepartment(1)">
            <ArrowDown :size="14" aria-hidden="true" />下移
          </button>
        </div>
      </section>

      <section v-if="group" class="dept-detail" aria-label="应用部门详情" :key="group.id">
        <section class="custom-dept-fields" aria-label="应用部门设置">
          <header class="detail-heading">
            <div class="detail-title">
              <span class="group-icon"><UsersRound :size="21" aria-hidden="true" /></span>
              <div>
                <h2>{{ group.name || '新应用部门' }}</h2>
                <p>{{ group.enabled === false ? '已停用 · 配置保留，启用后恢复' : '应用部门设置' }}</p>
              </div>
            </div>
          </header>
          <fieldset :disabled="editing && disabled">
            <legend class="sr-only">应用部门设置</legend>
            <label class="field">应用部门名称
              <input ref="nameInput" v-model="group.name" class="name-input" :readonly="!editing" maxlength="255" required />
            </label>
            <div class="field">
              <label :for="formId + '-manager'">应用部门主管</label>
              <Picker v-model="group.managerUserId" :input-id="formId + '-manager'" :options="managerOptions"
                :disabled="disabled" :read-only="!editing" aria-label="应用部门主管" placeholder="选择主管" read-only-empty-text="未设置" />
              <small>仅在任务系统内生效</small>
            </div>
            <DepartmentMemberSources v-model:sources="group.sources" v-model:member-ids="group.memberIds"
              v-model:excluded-ids="group.excludedIds" :directory="directory" :people="people"
              :person-options="personOptions" :manager-id="group.managerUserId" :disabled="disabled" :read-only="!editing" />
          </fieldset>
        </section>

        <section class="member-panel" aria-label="成员和身份">
          <div class="member-toolbar">
            <h3>应用部门成员 <span class="member-count">{{ memberships.get(group.id)?.size }}</span></h3>
            <label class="dept-search">
              <Search :size="15" aria-hidden="true" />
              <input v-model="memberSearch" aria-label="搜索应用部门成员" type="search" placeholder="搜索姓名、ID 或拼音" />
            </label>
          </div>
          <table aria-label="应用部门成员">
            <colgroup><col class="person-col" /><col class="role-col" /><col /><col /></colgroup>
            <thead><tr><th scope="col">成员</th><th scope="col">身份</th><th scope="col">钉钉部门</th><th scope="col">权限来源</th></tr></thead>
            <tbody v-for="(section, index) in [roster.members, roster.excluded]" :key="index">
              <tr v-if="index && section.length" class="excluded-heading">
                <th scope="rowgroup" colspan="4">已排除人员 · {{ section.length }} 人</th>
              </tr>
              <tr v-for="p in section" :key="p.value" :class="{ 'excluded-row': p.excluded }">
                <td class="person-name">{{ p.label }}</td>
                <td><span :class="{ 'manager-role': p.manager }">{{ p.excluded ? '已排除' : p.manager ? '主管' : '成员' }}</span></td>
                <td>{{ p.departmentNames.join('、') || '—' }}</td>
                <td>
                  <ul v-if="p.authority.length"><li v-for="(source, sourceIndex) in p.authority" :key="sourceIndex">{{ source }}</li></ul>
                  <span v-else>无当前来源</span>
                </td>
              </tr>
            </tbody>
          </table>
          <p v-if="!roster.members.length && !roster.excluded.length" class="empty-state">{{ memberSearch ? '没有匹配的成员' : '暂无成员' }}</p>
        </section>
      </section>
      <p v-else-if="!error" class="empty-state">暂无应用部门</p>
    </div>
    <UnsavedChangesDialog :open="leaveDialog" @cancel="finishLeave(false)" @confirm="finishLeave(true)" />
    <ConfirmDialog :open="Boolean(statusTarget)" :title="(statusTarget?.enabled === false ? '启用应用部门 ' : '停用应用部门 ') + (statusTarget?.name || '新应用部门')"
      :message="statusTarget?.enabled === false ? '保存后恢复该应用部门及按现有配置计算的成员和权限。' : '保存后隐藏该应用部门并停止应用部门成员、主管权限与新分配。现有任务和应用部门配置保留，可随时重新启用。'"
      :confirm-label="statusTarget?.enabled === false ? '确认启用' : '确认停用'" @confirm="confirmStatus" @cancel="statusTarget = null" />
  </section>
</template>

<style scoped>
.custom-departments {
  --section-gap: clamp(16px, 2vw, 28px);
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  height: 100%;
  overflow: hidden;
  border: 1px solid var(--task-border);
  border-radius: 8px;
  background: var(--task-surface);
  color: var(--task-text);
  font-size: 13px;
  container-type: inline-size;
}

.dept-toolbar, .directory-heading, .detail-heading, .member-toolbar, .dept-actions, .detail-title {
  display: flex;
  align-items: center;
  gap: 10px;
}
.dept-toolbar, .directory-heading, .detail-heading, .member-toolbar { justify-content: space-between; }
.dept-toolbar {
  flex-shrink: 0;
  padding: 12px var(--section-gap);
  border-bottom: 1px solid var(--task-border);
}
h1, h2, h3, p { margin: 0; }
h1 { font-size: 17px; font-weight: 700; }
.dept-intro p, .detail-title p, .row-count, .save-note { font-size: 12px; color: var(--task-muted); }
.dept-intro p { margin-top: 2px; }
.dept-button {
  display: inline-flex;
  flex: none;
  height: 32px;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 0 11px;
  border: 1px solid var(--task-control-border);
  border-radius: 6px;
  background: var(--task-surface);
  color: var(--task-body);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
}
.dept-button:not(:disabled):hover { background: var(--task-primary-soft); color: var(--task-primary-strong); }
.dept-button.is-primary {
  border-color: transparent;
  background: var(--task-primary);
  color: var(--task-surface);
}
.dept-button.is-primary:not(:disabled):hover { background: var(--task-primary-strong); color: white; }
.dept-button:disabled { cursor: not-allowed; color: var(--task-muted); }
.dept-button.is-primary:disabled { background: var(--task-surface-soft); border-color: var(--task-border); }
button:focus-visible, .dept-search:focus-within, .name-input:focus-visible {
  outline: 2px solid var(--task-primary);
  outline-offset: 1px;
}
.dept-notice { padding: 8px var(--section-gap); color: var(--task-body); background: var(--task-surface-soft); }
.dept-notice[role=alert] { color: var(--task-danger); background: var(--task-danger-soft); }

.dept-layout { display: grid; grid-template-columns: clamp(208px, 22%, 276px) minmax(0, 1fr); flex: 1; min-height: 0; }
.dept-directory {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
  padding: 16px 12px 0;
  border-right: 1px solid var(--task-border);
  background: var(--task-surface-soft);
}
.directory-heading h2, .member-toolbar h3 { font-size: 14px; font-weight: 650; }
.directory-heading { padding-inline: 3px; }
.directory-heading, .dept-directory > .dept-search { flex-shrink: 0; }
.add-button { height: 28px; padding-inline: 8px; }
.dept-search, .name-input {
  min-width: 0;
  height: 32px;
  border: 1px solid var(--task-control-border);
  border-radius: 6px;
  background: var(--task-surface);
}
.dept-search { display: flex; align-items: center; gap: 7px; padding-inline: 9px; color: var(--task-muted); }
.dept-search svg { flex: none; }
.dept-search input { width: 100%; min-width: 0; height: 100%; outline: 0; color: var(--task-text); font-size: 13px; }
.directory-rows { flex: 1; min-height: 0; overflow: auto; margin: 0; padding: 3px 3px 12px; list-style: none; }
.department-order { display: flex; flex: none; gap: 6px; padding-block: 12px; border-top: 1px solid var(--task-border); }
.department-order .dept-button { flex: 1; }
.department-entry { display: flex; align-items: center; gap: 4px; }
.department-row {
  display: flex;
  width: 100%;
  min-width: 0;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: 36px;
  margin-bottom: 2px;
  padding: 6px 10px;
  border-radius: 5px;
  text-align: left;
  color: var(--task-body);
  cursor: pointer;
}
.department-row:hover { background: var(--task-surface); }
.department-row[aria-pressed=true] {
  background: var(--task-primary-soft);
  color: var(--task-primary-strong);
  box-shadow: inset 3px 0 var(--task-primary);
  font-weight: 650;
}
.department-status { height: 28px; padding-inline: 8px; }
.row-name, .detail-title h2 { overflow-wrap: anywhere; }
.row-count { flex: none; font-weight: 400; font-variant-numeric: tabular-nums; }
.dept-detail {
  display: grid;
  grid-template-columns: clamp(224px, 30%, 560px) minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  min-width: 0;
  min-height: 0;
}
.custom-dept-fields, .member-panel {
  min-width: 0;
  overflow: auto;
  padding: 0 clamp(12px, 1.2vw, 24px) 16px;
}
.custom-dept-fields { border-right: 1px solid var(--task-border); }
.detail-heading, .member-toolbar { min-height: 72px; padding-block: 12px; border-bottom: 1px solid var(--task-border); }
.detail-title { min-width: 0; gap: 12px; }
.detail-title h2 { font-size: 20px; line-height: 1.35; font-weight: 700; }
.detail-title p { margin-top: 3px; }
.group-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 40px;
  height: 40px;
  border-radius: 8px;
  color: var(--task-tree-organization-icon);
  background: var(--task-warning-soft);
}
.custom-dept-fields fieldset { display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; padding-top: 16px; }
.field { display: grid; align-content: start; gap: 5px; min-width: 0; color: var(--task-body); }
.field small { font-size: 12px; color: var(--task-muted); }
.name-input { width: 100%; padding-inline: 10px; color: var(--task-text); }
.member-toolbar { flex-wrap: wrap; }
.member-toolbar .dept-search { width: 190px; max-width: 100%; }
.member-count { margin-left: 4px; font-size: 12px; font-weight: 500; color: var(--task-muted); }
table { margin-top: 12px; width: 100%; table-layout: fixed; border-collapse: separate; border-spacing: 0; }
.person-col { width: 22%; }
.role-col { width: 16%; }
td, th { padding: 9px clamp(6px, .85vw, 12px); text-align: left; overflow-wrap: anywhere; }
thead th { position: sticky; top: 0; background: var(--task-surface-soft); color: var(--task-muted); font-size: 12px; font-weight: 600; }
th:first-child { border-radius: 5px 0 0 5px; }
th:last-child { border-radius: 0 5px 5px 0; }
td { border-bottom: 1px solid var(--task-border); color: var(--task-body); }
.person-name { color: var(--task-text); font-weight: 550; }
.manager-role { color: var(--task-primary-strong); font-weight: 600; }
.excluded-heading th { border-top: 1px solid var(--task-border-strong); border-radius: 0; background: var(--task-surface-soft); color: var(--task-muted); font-size: 12px; }
.excluded-row td { color: var(--task-muted); }
.excluded-row .person-name { text-decoration: line-through; }
.empty-state { padding: 24px 8px; text-align: center; color: var(--task-muted); }
@container (max-width: 680px) {
  .dept-layout { grid-template-columns: 1fr; grid-template-rows: auto minmax(0, 1fr); }
  .dept-directory { gap: 6px; max-height: 168px; padding: 8px 12px; border-right: 0; border-bottom: 1px solid var(--task-border); }
  .directory-rows { padding-bottom: 2px; }
  .department-order { padding-block: 0; border-top: 0; }
  .department-row { min-height: 30px; }
}
@container (max-width: 460px) {
  .dept-detail { display: block; overflow: auto; }
  .custom-dept-fields, .member-panel { overflow: visible; }
  .custom-dept-fields { border-right: 0; border-bottom: 1px solid var(--task-border); }
  .dept-toolbar, .member-toolbar { flex-wrap: wrap; }
  .dept-actions { flex-wrap: wrap; gap: 6px; }
  .member-toolbar .dept-search { width: 100%; }
  .group-icon { display: none; }
}
</style>
