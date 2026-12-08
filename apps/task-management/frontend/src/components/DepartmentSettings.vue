<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  Building2,
  Crown,
  ExternalLink,
  LoaderCircle,
  RefreshCw,
  Search,
  UserRound,
  UsersRound,
  X,
} from "@lucide/vue";

import { normalizeDepartment, normalizeMember, taskApi } from "@/taskApi";
import { directoryOptionFields, matchesDirectoryOption } from "@/useTaskDirectorySearch";
import { departmentUsagePreview, updateDepartmentUsageRule } from "@/departmentUsageScope";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import DepartmentTreeBranch from "@/components/DepartmentTreeBranch.vue";

const props = defineProps({
  session: { type: Object, default: () => ({}) },
  canManage: { type: Boolean, default: false },
  embedded: { type: Boolean, default: false },
});

const emit = defineEmits(["dirty-change", "busy-change", "saved", "error"]);

const loading = ref(true);
const errorMessage = ref("");
const departmentTree = ref([]);
const employees = ref([]);
const selectedDepartmentId = ref("");
const expandedDepartmentIds = ref(new Set());
const departmentKeyword = ref("");
const memberKeyword = ref("");
const orgRevision = ref("");
const revision = ref("");
const rules = ref([]);
const savedRules = ref("");
const saving = ref(false);
const ready = ref(false);
const scopeAvailable = ref(false);
const consolidationAvailable = ref(false);
const reloadConfirm = ref(false);
const leaveConfirm = ref(false);
let resolveLeave = null;
const impactConfirm = ref(false);
const impact = ref(null);
const successMessage = ref("");
const unavailableDepartmentCount = ref(0);
const dirty = computed(() => ready.value && JSON.stringify(rules.value) !== savedRules.value);
const preview = computed(() => departmentUsagePreview(flatDepartments.value, employees.value, rules.value));
const ruleById = computed(() => new Map(rules.value.map((row) => [row.departmentId, row])));
const blocked = computed(() => loading.value || saving.value || impactConfirm.value || !ready.value || !props.canManage);
const impactMessage = computed(() => `将停用 ${impact.value?.removedDepartmentCount || 0} 个系统部门，${impact.value?.removedUserCount || 0} 人不再由系统部门范围覆盖，涉及 ${impact.value?.existingTaskCount || 0} 个现有任务。任务、引用和历史全部保留；管理员仍可进入配置。`);
watch(dirty, (value) => emit("dirty-change", value), { flush: "sync" });
watch(saving, (value) => emit("busy-change", value), { flush: "sync" });

function updateRule(department, field, checked) {
  if (blocked.value) return;
  rules.value = updateDepartmentUsageRule(flatDepartments.value, rules.value, department, field, checked);
  successMessage.value = "";
}

function requestReload() {
  if (saving.value) return;
  if (dirty.value) reloadConfirm.value = true;
  else loadData();
}

function discardDraft() {
  if (saving.value) return;
  rules.value = JSON.parse(savedRules.value || "[]");
  impactConfirm.value = false;
}

function finishLeave(confirmed) {
  if (confirmed) discardDraft();
  leaveConfirm.value = false;
  const resolve = resolveLeave;
  resolveLeave = null;
  resolve?.(confirmed);
}

function requestLeave() {
  if (saving.value || resolveLeave) return Promise.resolve(false);
  if (!dirty.value) return Promise.resolve(true);
  leaveConfirm.value = true;
  return new Promise((resolve) => { resolveLeave = resolve; });
}

async function saveScope(confirmed = false) {
  if (!ready.value || !scopeAvailable.value || !consolidationAvailable.value || !props.canManage || saving.value || !dirty.value) return;
  saving.value = true;
  errorMessage.value = "";
  const sequence = loadSequence;
  const items = rules.value.map((row) => ({ ...row }));
  const payload = { items, revision: revision.value, orgRevision: orgRevision.value };
  try {
    if (!confirmed) {
      const result = await taskApi.previewDepartmentScope(payload);
      if (disposed || sequence !== loadSequence) return;
      if (Object.values(result.impact || {}).some((count) => count > 0)) {
        impact.value = result.impact;
        impactConfirm.value = true;
        return;
      }
    }
    const result = await taskApi.saveDepartmentScope({ ...payload, confirmImpact: confirmed });
    if (disposed || sequence !== loadSequence) return;
    revision.value = String(result.revision);
    savedRules.value = JSON.stringify(items);
    impactConfirm.value = false;
    successMessage.value = "系统部门使用范围已保存";
    emit("saved");
  } catch (reason) {
    if (disposed || sequence !== loadSequence) return;
    impactConfirm.value = false;
    errorMessage.value = `${reason?.message || "保存失败"}；修改已保留，请核对后重试。`;
  } finally {
    if (!disposed && sequence === loadSequence) saving.value = false;
  }
}
let loadSequence = 0;
let disposed = false;

function text(value) {
  return String(value ?? "").trim();
}

function hasIdentity() {
  return Boolean(props.session?.sessionId || props.session?.userId || props.session?.actorUserId);
}

function responseTree(payload) {
  if (Array.isArray(payload?.tree)) return payload.tree;
  if (Array.isArray(payload?.departments)) return payload.departments;
  if (Array.isArray(payload?.items)) return payload.items;
  return [];
}

function normalizeTree(rows = [], parentId = "", depth = 0, parentPath = []) {
  return (Array.isArray(rows) ? rows : []).map((item) => {
    const department = normalizeDepartment(item);
    if (!department.id) return null;
    const path = [...parentPath, department.name];
    const children = normalizeTree(department.children, department.id, depth + 1, path);
    return {
      ...department,
      parentId: department.parentId || parentId,
      depth,
      path,
      pathText: text(item.pathText ?? item.path_text) || path.join(" / "),
      authDepartmentId: text(item.authDepartmentId ?? item.auth_department_id),
      directorySource: text(item.directorySource ?? item.directory_source) || "dingtalk",
      children,
      searchText: [department.name, department.managerName, path.join(" ")]
        .map(text)
        .filter(Boolean)
        .join(" ")
        .toLowerCase(),
    };
  }).filter(Boolean);
}

function flattenTree(rows = [], output = []) {
  rows.forEach((department) => {
    output.push(department);
    flattenTree(department.children, output);
  });
  return output;
}

function treeWithMatches(rows, keyword) {
  if (!keyword) return rows;
  return rows.map((department) => {
    const children = treeWithMatches(department.children, keyword);
    if (!department.searchText.includes(keyword)
      && !matchesDirectoryOption({ ...directoryOptionFields(department, "department"), label: department.name }, keyword)
      && !children.length) return null;
    return { ...department, children };
  }).filter(Boolean);
}

function readSelectedDepartmentId() {
  return text(new URLSearchParams(window.location.search).get("departmentId"));
}

function writeSelectedDepartmentId(departmentId) {
  const url = new URL(window.location.href);
  if (departmentId) url.searchParams.set("departmentId", departmentId);
  else url.searchParams.delete("departmentId");
  window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
}

const flatDepartments = computed(() => flattenTree(departmentTree.value, []));
const maximumDepartmentDepth = computed(() => flatDepartments.value.reduce((depth, department) => Math.max(depth, department.depth), 0));
const departmentById = computed(() => new Map(flatDepartments.value.map((item) => [item.id, item])));
const selectedDepartment = computed(() => departmentById.value.get(selectedDepartmentId.value) || null);
const normalizedDepartmentKeyword = computed(() => departmentKeyword.value.trim().toLowerCase());
const visibleDepartmentTree = computed(() => treeWithMatches(
  departmentTree.value,
  normalizedDepartmentKeyword.value,
));
function isInDepartmentSubtree(department, rootId) {
  let current = department;
  const seen = new Set();
  while (current && !seen.has(current.id)) {
    if (current.id === rootId) return true;
    seen.add(current.id);
    current = departmentById.value.get(current.parentId);
  }
  return false;
}

const selectedDepartmentScope = computed(() => {
  if (!selectedDepartment.value) return { departments: new Set(), people: [], directCount: 0 };
  const rule = ruleById.value.get(selectedDepartment.value.authDepartmentId);
  const includedDepartments = new Set(flatDepartments.value
    .filter((department) => rule?.includeDescendants
      ? isInDepartmentSubtree(department, selectedDepartment.value.id)
      : department.id === selectedDepartment.value.id)
    .map((department) => department.authDepartmentId));
  const people = preview.value.people.filter((person) =>
    person.departmentIds.some((departmentId) => includedDepartments.has(departmentId))
  );
  const directCount = people.filter((person) => person.coverageSources
    .some((source) => source.id === selectedDepartmentId.value)).length;
  return { departments: includedDepartments, people, directCount };
});

const departmentMembers = computed(() => selectedDepartmentScope.value.people
  .map((person) => ({ ...person,
    departmentNames: person.departments.map((department) => department.name),
    coverageNames: person.coverageSources.map((department) => department.name),
  })));
const selectedMemberRows = computed(() => departmentMembers.value.filter((person) =>
  matchesDirectoryOption({ ...directoryOptionFields(person), label: person.name }, memberKeyword.value)));

function toggleExpanded(department) {
  if (!department?.children?.length) return;
  const next = new Set(expandedDepartmentIds.value);
  if (next.has(department.id)) next.delete(department.id);
  else next.add(department.id);
  expandedDepartmentIds.value = next;
}

function setExpanded(department, expanded) {
  if (!department?.children?.length) return;
  const next = new Set(expandedDepartmentIds.value);
  if (expanded) next.add(department.id);
  else next.delete(department.id);
  expandedDepartmentIds.value = next;
}

function selectDepartment(department) {
  if (!department) return;
  selectedDepartmentId.value = department.id;
  memberKeyword.value = "";
  writeSelectedDepartmentId(department.id);
}

function memberInitial(name) {
  const value = text(name);
  return value ? value.slice(-1) : "人";
}

async function loadData({ preserveSelection = true } = {}) {
  const sequence = ++loadSequence;
  if (!hasIdentity()) {
    loading.value = false;
    errorMessage.value = "尚未登录，请先登录后查看任务系统部门。";
    return;
  }
  loading.value = true;
  errorMessage.value = "";
  try {
    let payload;
    try {
      payload = await taskApi.getDepartmentScope();
    } catch (reason) {
      if (Number(reason?.status) !== 404) throw reason;
      // Unified preview uses the old production API until release. Read its
      // actual directory for local scope previews, without pretending to save.
      const legacy = await taskApi.listDepartments();
      payload = { ...legacy, scopeVersion: 0 };
    }
    if (disposed || sequence !== loadSequence) return;
    if (![0, 1].includes(payload.scopeVersion)) throw new Error("系统部门范围服务尚未更新，请发布后使用");
    scopeAvailable.value = payload.scopeVersion === 1;
    consolidationAvailable.value = payload.consolidationVersion === 1;
    departmentTree.value = normalizeTree(responseTree(payload));
    employees.value = (Array.isArray(payload?.employees) ? payload.employees : [])
      .map(normalizeMember)
      .filter((employee) => employee.id);
    orgRevision.value = text(payload?.orgRevision ?? payload?.org_revision);
    revision.value = text(payload.revision);
    unavailableDepartmentCount.value = Number(payload.unavailableDepartmentCount || 0);
    const scopeItems = scopeAvailable.value ? payload.items || []
      : flatDepartments.value.filter((department) => department.authDepartmentId).map((department) => ({ departmentId: department.authDepartmentId, includeDescendants: false }));
    rules.value = scopeItems.map((row) => ({ departmentId: String(row.departmentId), includeDescendants: row.includeDescendants === true }))
      .sort((a, b) => Number(a.departmentId) - Number(b.departmentId));
    savedRules.value = JSON.stringify(rules.value);
    ready.value = true;
    reloadConfirm.value = false;
    impactConfirm.value = false;
    saving.value = false;
    expandedDepartmentIds.value = new Set(departmentTree.value.map((department) => department.id));
    const preferredId = preserveSelection
      ? selectedDepartmentId.value || readSelectedDepartmentId()
      : readSelectedDepartmentId();
    const selected = flatDepartments.value.find((department) => department.id === preferredId)
      || flatDepartments.value[0]
      || null;
    selectedDepartmentId.value = selected?.id || "";
    writeSelectedDepartmentId(selected?.id || "");
  } catch (reason) {
    if (disposed || sequence !== loadSequence) return;
    errorMessage.value = Number(reason?.status) === 404 ? "系统部门范围服务尚未发布，发布后可配置；现有使用范围保持不变。"
      : reason instanceof Error ? reason.message : "任务系统部门加载失败，请重试";
    emit("error", errorMessage.value);
  } finally {
    if (!disposed && sequence === loadSequence) loading.value = false;
  }
}

watch(
  () => [props.session?.sessionId, props.session?.userId, props.session?.actorUserId],
  () => loadData({ preserveSelection: false }),
);

onMounted(() => {
  emit("dirty-change", false);
  loadData({ preserveSelection: false });
});

onBeforeUnmount(() => {
  finishLeave(false);
  disposed = true;
  loadSequence += 1;
  emit("dirty-change", false);
  emit("busy-change", false);
});

defineExpose({ refresh: requestReload, requestLeave, discardDraft });
</script>

<template>
  <section
    class="system-department-settings"
    :class="{ 'is-embedded': embedded }"
    data-ai-surface="task.system-departments"
  >
    <header class="system-department-page-header">
      <div>
        <h1>系统部门设置</h1>
        <p>独立显示 {{ rules.length }} 个系统部门 · 生效 {{ preview.people.length }} 人（去重）。勾选含下级，将下级系统部门人员并入本系统部门。</p>
      </div>
      <div class="system-department-page-actions">
        <span class="system-department-source" role="status">
          <Building2 :size="14" aria-hidden="true" />钉钉组织
          <template v-if="orgRevision"> · v{{ orgRevision }}</template>
        </span>
        <a
          class="system-department-button"
          href="/auth/settings/organization"
          target="_blank" rel="noopener"
          data-ai-action="task.system-departments.open-source"
        >钉钉组织架构<ExternalLink :size="14" aria-hidden="true" /></a>
        <button
          type="button"
          class="system-department-button"
          :disabled="loading || saving"
          data-ai-action="task.system-departments.refresh"
          @click="requestReload"
        ><RefreshCw :size="15" :class="{ 'is-spinning': loading }" aria-hidden="true" />刷新</button>
        <button type="button" class="system-department-button is-primary" :disabled="blocked || !dirty || !scopeAvailable || !consolidationAvailable"
          data-ai-action="task.system-departments.save" @click="saveScope()">{{ saving ? "保存中…" : "保存设置" }}</button>
      </div>
    </header>

    <div v-if="errorMessage" class="system-department-alert" role="alert">
      <span>{{ errorMessage }}</span>
      <button type="button" aria-label="关闭错误" title="关闭错误" @click="errorMessage = ''">
        <X :size="15" aria-hidden="true" />
      </button>
    </div>
    <p v-if="successMessage" class="system-department-success" role="status">{{ successMessage }}</p>
    <p v-if="ready && !scopeAvailable" class="system-department-preview-note" role="status">系统部门范围服务待发布：当前可试选并预览人员范围，发布后才能保存生效。</p>
    <p v-else-if="ready && !consolidationAvailable" class="system-department-preview-note" role="status">系统部门合并服务待发布：当前可试选，待服务更新后才能保存，确保原有系统部门任务完整显示。</p>
    <p v-if="unavailableDepartmentCount" class="system-department-success" role="status">{{ unavailableDepartmentCount }} 个原配置系统部门已不在平台目录中，已停止生效；下次保存时清理失效配置，原任务保留。</p>

    <div v-if="loading && !departmentTree.length" class="system-department-loading" role="status">
      <LoaderCircle :size="22" class="is-spinning" aria-hidden="true" />正在同步钉钉部门
    </div>

    <div v-else class="system-department-layout">
      <aside class="system-department-column system-department-tree-column" aria-label="任务系统部门">
        <header class="system-department-column-header">
          <h2><Building2 :size="17" aria-hidden="true" />系统部门启用范围</h2>
          <span>{{ flatDepartments.length }} 个系统部门</span>
        </header>
        <label class="system-department-search" for="task-system-department-search">
          <Search :size="15" aria-hidden="true" />
          <span class="sr-only">搜索任务系统部门</span>
          <input
            id="task-system-department-search"
            v-model.trim="departmentKeyword"
            name="taskDepartmentSearch"
            type="search"
            autocomplete="off"
            placeholder="搜索系统部门名称、ID或拼音"
          />
        </label>
        <div class="system-department-tree" role="tree" aria-label="任务系统部门树"
          :style="{ '--department-tree-max-depth': maximumDepartmentDepth }">
          <DepartmentTreeBranch
            v-for="department in visibleDepartmentTree"
            :key="department.id"
            :department="department"
            :expanded-ids="expandedDepartmentIds"
            :selected-department-id="selectedDepartmentId"
            :rule-by-id="ruleById"
            :covered-by-id="preview.covered"
            :blocked="blocked"
            :force-expanded="Boolean(normalizedDepartmentKeyword)"
            @toggle="toggleExpanded"
            @select="selectDepartment"
            @set-expanded="setExpanded"
            @update-rule="updateRule"
          />
          <div v-if="!visibleDepartmentTree.length" class="system-department-empty compact">
            {{ departmentKeyword ? "没有匹配的任务系统部门" : "暂无启用的钉钉部门" }}
          </div>
        </div>
      </aside>

      <section class="system-department-column system-department-detail-column" aria-label="任务系统部门资料">
        <template v-if="selectedDepartment">
          <header class="system-department-column-header">
            <div>
              <h2>{{ selectedDepartment.name }}</h2>
              <span>{{ selectedDepartment.pathText }}</span>
            </div>
          </header>
          <div class="system-department-detail-body">
            <section class="system-department-readonly-field" aria-labelledby="task-system-department-name-label">
              <span id="task-system-department-name-label">系统部门名称</span>
              <strong>{{ selectedDepartment.name }}</strong>
            </section>
            <section class="system-department-readonly-field" aria-labelledby="task-system-department-manager-label">
              <span id="task-system-department-manager-label">系统部门主管</span>
              <div v-if="selectedDepartment.managerUserId" class="system-department-manager-chip">
                <Crown :size="14" aria-hidden="true" />
                <span>{{ selectedDepartment.managerName || selectedDepartment.managerUserId }}</span>
              </div>
              <p v-else>未设置</p>
            </section>
            <section class="system-department-readonly-field" aria-labelledby="task-system-department-path-label">
              <span id="task-system-department-path-label">系统部门路径</span>
              <p>{{ selectedDepartment.pathText }}</p>
            </section>
            <p class="system-department-readonly-note">
              {{ ruleById.has(selectedDepartment.authDepartmentId) ? '此系统部门在任务系统中独立显示。' : '此系统部门在任务系统中不单独显示。' }}
              <template v-if="preview.covered.get(selectedDepartment.authDepartmentId)">
                人员归入“{{ preview.covered.get(selectedDepartment.authDepartmentId).name }}”。
              </template>
              <template v-else>直属人员未被启用范围覆盖。</template>
              勾选含下级时，会取消下级系统部门的独立展示并合并人员。需要单独保留的下级系统部门可再勾选启用。钉钉组织及原任务权限不变。
            </p>
          </div>
        </template>
        <div v-else class="system-department-empty">
          <Building2 :size="28" aria-hidden="true" />
          <strong>选择任务系统部门</strong>
          <span>查看系统部门主管和人员</span>
        </div>
      </section>

      <section class="system-department-column system-department-member-column" aria-label="任务系统部门成员">
        <template v-if="selectedDepartment">
          <header class="system-department-column-header system-department-member-header">
            <div>
              <h2><UsersRound :size="17" aria-hidden="true" />本系统部门范围内人员</h2>
              <span>范围 {{ departmentMembers.length }} 人 · 归入本系统部门 {{ selectedDepartmentScope.directCount }} 人</span>
            </div>
          </header>
          <div class="system-department-member-toolbar">
            <label class="system-department-search" for="task-system-department-member-search">
              <Search :size="15" aria-hidden="true" />
              <span class="sr-only">搜索任务系统部门成员</span>
              <input
                id="task-system-department-member-search"
                v-model.trim="memberKeyword"
                name="taskDepartmentMemberSearch"
                type="search"
                autocomplete="off"
                placeholder="搜索姓名、ID或拼音"
              />
            </label>
          </div>
          <div class="system-department-member-table-wrap">
            <table class="system-department-member-table">
              <caption class="sr-only">{{ selectedDepartment.name }}的有效成员</caption>
              <thead>
                <tr><th scope="col">姓名</th><th scope="col">钉钉部门</th><th scope="col">应用部门</th></tr>
              </thead>
              <tbody>
                <tr v-if="!selectedMemberRows.length">
                  <td colspan="3" class="system-department-table-empty">
                    <span>{{ memberKeyword ? "没有匹配的成员" : "当前系统部门未收纳人员" }}</span>
                  </td>
                </tr>
                <tr v-for="member in selectedMemberRows" :key="member.id">
                  <td>
                    <span class="system-department-person">
                      <img v-if="member.avatarUrl" :src="member.avatarUrl" alt="" />
                      <span v-else aria-hidden="true">{{ memberInitial(member.name) }}</span>
                      <span><strong>{{ member.name }}</strong><small>{{ member.id }}</small></span>
                    </span>
                  </td>
                  <td><span class="system-department-cell-text" :title="member.departmentNames.join(' / ')">{{ member.departmentNames.join("、") }}</span></td>
                  <td>
                    <span class="system-department-cell-text" :title="member.coverageNames.join('、')">{{ member.coverageNames.join('、') }}</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
        <div v-else class="system-department-empty">
          <UsersRound :size="28" aria-hidden="true" />
          <strong>具体人员</strong>
          <span>选择左侧系统部门后查看人员</span>
        </div>
      </section>
    </div>
    <UnsavedChangesDialog :open="reloadConfirm" title="重新加载系统部门设置" message="刷新会丢弃当前未保存的设置。" confirm-text="放弃并刷新"
      @cancel="reloadConfirm = false" @confirm="reloadConfirm = false; loadData()" />
    <UnsavedChangesDialog :open="leaveConfirm" @cancel="finishLeave(false)" @confirm="finishLeave(true)" />
    <UnsavedChangesDialog :open="impactConfirm" title="确认系统部门使用范围" :message="impactMessage" confirm-text="确认保存" :busy="saving"
      @cancel="impactConfirm = false" @confirm="saveScope(true)" />
  </section>
</template>

<style scoped>
.system-department-settings {
  --department-border: #e2e8f0;
  --department-soft: #f8fafc;
  --department-muted: #64748b;
  --department-text: #0f172a;
  display: flex;
  width: 100%;
  height: 100%;
  min-width: 0;
  min-height: 560px;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--department-border);
  border-radius: 6px;
  background: #fff;
  color: var(--department-text);
}
.system-department-settings.is-embedded { min-height: 520px; border: 0; }
.system-department-page-header,
.system-department-column-header,
.system-department-page-actions,
.system-department-button,
.system-department-source,
.system-department-search,
.system-department-manager-chip,
.system-department-person,
.system-department-role,
.system-department-subtree-toggle,
.system-department-loading,
.system-department-alert { display: flex; align-items: center; }
.system-department-page-header {
  min-height: 62px;
  justify-content: space-between;
  gap: 20px;
  border-bottom: 1px solid var(--department-border);
  padding: 10px 16px;
}
.system-department-page-header h1 { margin: 0; font-size: 16px; line-height: 24px; }
.system-department-page-header p { margin: 1px 0 0; color: var(--department-muted); font-size: 12px; line-height: 18px; }
.system-department-page-actions { gap: 8px; }
.system-department-source { gap: 5px; color: #2563eb; font-size: 12px; }
.system-department-button {
  height: 34px;
  justify-content: center;
  gap: 6px;
  border: 1px solid #dbe3ee;
  border-radius: 6px;
  background: #fff;
  padding: 0 11px;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
  text-decoration: none;
}
.system-department-button:hover:not(:disabled) { border-color: #bfdbfe; background: #eff6ff; color: #1d4ed8; }
.system-department-button:disabled { cursor: default; opacity: .55; }
.system-department-alert { justify-content: space-between; gap: 12px; border-bottom: 1px solid #fecaca; background: #fef2f2; padding: 9px 14px; color: #b91c1c; font-size: 12px; }
.system-department-alert button { display: inline-flex; border: 0; background: transparent; color: inherit; }
.system-department-loading { min-height: 320px; justify-content: center; gap: 8px; color: var(--department-muted); font-size: 13px; }
.is-spinning { animation: system-department-spin .8s linear infinite; }
@keyframes system-department-spin { to { transform: rotate(360deg); } }
.system-department-layout { display: grid; min-height: 0; flex: 1; grid-template-columns: minmax(320px, 1fr) minmax(190px, .65fr) minmax(310px, 1fr); }
.system-department-column { display: flex; min-width: 0; min-height: 0; flex-direction: column; border-right: 1px solid var(--department-border); }
.system-department-column:last-child { border-right: 0; }
.system-department-column-header { min-height: 58px; justify-content: space-between; gap: 12px; border-bottom: 1px solid var(--department-border); padding: 10px 12px; }
.system-department-column-header h2 { display: flex; align-items: center; gap: 6px; margin: 0; font-size: 14px; line-height: 20px; }
.system-department-column-header span { color: var(--department-muted); font-size: 12px; }
.system-department-search { height: 38px; flex: 0 0 auto; gap: 7px; margin: 10px 12px; border: 1px solid #dbe3ee; border-radius: 6px; padding: 0 10px; color: #94a3b8; }
.system-department-search:focus-within { border-color: #93c5fd; box-shadow: 0 0 0 2px #dbeafe; }
.system-department-search input { width: 100%; min-width: 0; border: 0; outline: 0; background: transparent; color: #334155; font-size: 12px; }
.system-department-tree {
  --department-frame-border: 1px;
  --department-frame-padding: 3px;
  --department-frame-inset: calc(var(--department-frame-border) + var(--department-frame-padding));
  --department-children-right-inset: 2px;
  --department-level-inset: calc(var(--department-frame-inset) + var(--department-children-right-inset));
  --department-control-gutter: calc((var(--department-tree-max-depth) + 1) * var(--department-level-inset) + 7px);
  min-height: 0;
  flex: 1;
  overflow: auto;
  padding: 6px 8px 12px;
}
.system-department-detail-body { display: flex; flex-direction: column; gap: 22px; padding: 18px 14px; }
.system-department-readonly-field { display: grid; gap: 7px; }
.system-department-readonly-field > span { color: var(--department-muted); font-size: 12px; }
.system-department-readonly-field > strong,
.system-department-readonly-field > p { margin: 0; color: #334155; font-size: 13px; line-height: 20px; }
.system-department-manager-chip { width: fit-content; max-width: 100%; gap: 6px; border-radius: 5px; background: #eff6ff; padding: 6px 9px; color: #1d4ed8; font-size: 12px; }
.system-department-readonly-note { margin: 4px 0 0; border-top: 1px solid var(--department-border); padding-top: 14px; color: #94a3b8; font-size: 12px; line-height: 20px; }
.system-department-member-header > div { min-width: 0; }
.system-department-subtree-toggle { gap: 6px; color: #475569; font-size: 12px; white-space: nowrap; }
.system-department-subtree-toggle input { width: 14px; height: 14px; accent-color: #2563eb; }
.system-department-member-toolbar { border-bottom: 1px solid var(--department-border); }
.system-department-member-toolbar .system-department-search { width: min(320px, calc(100% - 24px)); margin-left: auto; }
.system-department-member-table-wrap { min-height: 0; flex: 1; overflow: auto; }
.system-department-member-table { width: 100%; border-collapse: collapse; table-layout: fixed; }
.system-department-member-table th { position: sticky; top: 0; z-index: 1; background: var(--department-soft); color: var(--department-muted); font-size: 11px; font-weight: 600; text-align: left; }
.system-department-member-table th,
.system-department-member-table td { height: 52px; border-bottom: 1px solid #edf2f7; padding: 8px 12px; }
.system-department-member-table th:first-child { width: 42%; }
.system-department-member-table th:last-child { width: 28%; }
.system-department-person { min-width: 0; gap: 9px; }
.system-department-person > img,
.system-department-person > span:first-child { display: inline-flex; width: 30px; height: 30px; flex: 0 0 30px; align-items: center; justify-content: center; overflow: hidden; border-radius: 5px; background: #eff6ff; color: #2563eb; font-size: 12px; object-fit: cover; }
.system-department-person > span:last-child { display: grid; min-width: 0; }
.system-department-person strong,
.system-department-person small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.system-department-person strong { color: #334155; font-size: 12px; }
.system-department-person small { color: #94a3b8; font-size: 10px; }
.system-department-cell-text { display: block; overflow: hidden; color: #475569; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.system-department-role { width: fit-content; gap: 4px; border-radius: 5px; background: #f1f5f9; padding: 4px 6px; color: #64748b; font-size: 11px; }
.system-department-role.is-manager { background: #eff6ff; color: #2563eb; }
.system-department-empty { display: flex; min-height: 200px; flex: 1; flex-direction: column; align-items: center; justify-content: center; gap: 6px; padding: 24px; color: #94a3b8; font-size: 12px; text-align: center; }
.system-department-empty strong { color: #475569; font-size: 13px; }
.system-department-empty.compact { min-height: 120px; }
.system-department-table-empty { color: #94a3b8; font-size: 12px; text-align: center; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; }
.system-department-button.is-primary { background: #2563eb; color: #fff; border-color: #2563eb; }
.system-department-success { margin: 0; padding: 8px 16px; color: #166534; font-size: 12px; }
.system-department-preview-note { margin: 0; padding: 8px 16px; background: var(--task-primary-soft); color: var(--task-primary-strong); font-size: 12px; }
@media (min-width: 768px) and (max-width: 1200px) {
  .system-department-layout { grid-template-columns: minmax(310px, 1fr) minmax(310px, 1fr); grid-template-rows: minmax(180px, 1fr) 230px; }
  .system-department-tree-column { grid-column: 1; grid-row: 1; }
  .system-department-detail-column { grid-column: 1; grid-row: 2; overflow: auto; border-top: 1px solid var(--department-border); }
  .system-department-detail-body { gap: 12px; padding: 12px; }
  .system-department-member-column { grid-column: 2; grid-row: 1 / span 2; }
  .system-department-page-header { flex-wrap: wrap; gap: 8px; }
}
</style>
