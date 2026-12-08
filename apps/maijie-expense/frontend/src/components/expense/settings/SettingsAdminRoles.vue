<script setup>
import { computed, nextTick, onMounted, reactive, ref, shallowRef, useTemplateRef } from "vue";
import { Building2, ChevronDown, LoaderCircle, Plus, RefreshCw, Search, ShieldCheck, UserMinus, UserRound, UsersRound, X } from "lucide-vue-next";

import { apiGet, apiPut } from "@/api";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import ExpensePagination from "@/components/expense/ExpensePagination.vue";
import ExpenseConfirmDialog from "@/components/expense/ExpenseConfirmDialog.vue";
import { useExpenseLeaveGuard } from "@/composables/useExpenseLeaveGuard";
import { useExpenseSettingsState } from "@/composables/useExpenseSettingsState";
import { useExpensePagination } from "@/composables/useExpensePagination";

const DEPARTMENT = "department";
const DEPARTMENT_SUB = "departmentSub";
const EMPLOYEE = "employee";
const EXCLUDED = "excludedEmployee";
const ALL_EMPLOYEES = "allEmployees";
const APPLICANT = "applicant";
const applicantPermissionVersion = shallowRef(0);

const emit = defineEmits(["saved", "error", "dirty-change", "busy-change"]);
const loading = shallowRef(true);
const loaded = shallowRef(false);
const saving = shallowRef(false);
const errorMessage = shallowRef("");
const roles = ref([]);
const rules = ref([]);
const departments = ref([]);
const departmentTree = ref([]);
const employees = ref([]);
const revision = shallowRef(0);
const orgRevision = shallowRef(0);
const snapshot = shallowRef("");
const activeRoleCode = shallowRef("");
const expandedDepartmentIds = ref(new Set());
const pickerInput = useTemplateRef("pickerInput");
const picker = reactive({ open: false, scopeType: DEPARTMENT, keyword: "" });
const removalTarget = shallowRef(null);

const roleByCode = computed(() => new Map(roles.value.map((role) => [role.code, role])));
const activeRole = computed(() => roleByCode.value.get(activeRoleCode.value) || roles.value[0] || null);
const applicantUnavailable = computed(() => activeRoleCode.value === APPLICANT && applicantPermissionVersion.value < 1);
const allEmployeeSource = computed(() => sourceRules(ALL_EMPLOYEES)[0]);
const employeeById = computed(() => new Map(employees.value.map((item) => [item.id, item])));
const departmentById = computed(() => new Map(departments.value.map((item) => [item.id, item])));
const dirty = computed(() => loaded.value && serializeRules(rules.value) !== snapshot.value);
const busy = computed(() => saving.value || loading.value);
useExpenseSettingsState(emit, dirty, busy);
const { confirmOpen, requestLeave, cancelLeave, discardLeave } = useExpenseLeaveGuard(dirty, busy);
const sourceGroups = computed(() => [
  { id: DEPARTMENT, label: "部门", icon: Building2, empty: "未添加部门", rows: sourceRules(DEPARTMENT) },
  { id: EMPLOYEE, label: "人员", icon: UserRound, empty: "未添加人员", rows: sourceRules(EMPLOYEE) },
]);
const activeMembers = computed(() => memberRows(activeRoleCode.value).filter((row) => !row.excluded));
const excludedMembers = computed(() => memberRows(activeRoleCode.value).filter((row) => row.excluded));
const allMembers = computed(() => [...activeMembers.value, ...excludedMembers.value]);
const { page: memberPage, pages: memberPages, rows: pagedMembers, setPage: setMemberPage } = useExpensePagination(allMembers, {
  resetSources: [activeRoleCode],
});
const pagedActiveMembers = computed(() => pagedMembers.value.filter((row) => !row.excluded));
const pagedExcludedMembers = computed(() => pagedMembers.value.filter((row) => row.excluded));

function text(value) { return String(value ?? "").trim(); }
function matchesSearch(keyword, ...values) {
  const query = text(keyword).toLowerCase();
  return !query || values.flat().some((value) => text(value).toLowerCase().includes(query));
}
function ruleKey(rule) { return `${rule.roleCode}:${rule.scopeType}:${rule.targetId}`; }

function normalizeDepartmentNodes(nodes = [], depth = 0) {
  return nodes.map((node) => {
    const id = text(node.deptId ?? node.id);
    const children = normalizeDepartmentNodes(node.children || [], depth + 1);
    return {
      ...node,
      id,
      name: text(node.name) || id,
      depth,
      parentId: text(node.parentDeptId ?? node.parentId),
      childIds: children.flatMap((child) => [child.id, ...child.childIds]),
      children,
    };
  }).filter((node) => node.id);
}

function flattenDepartmentNodes(nodes, output = []) {
  nodes.forEach((node) => {
    output.push(node);
    flattenDepartmentNodes(node.children, output);
  });
  return output;
}

function normalizeEmployee(item) {
  const id = text(item.userId ?? item.id);
  return {
    ...item,
    id,
    name: text(item.name ?? item.rawName) || id,
    avatarUrl: text(item.avatarUrl),
    departments: (item.departments || []).map((department) => ({
      id: text(department.deptId ?? department.id),
      name: text(department.name),
    })).filter((department) => department.id),
  };
}

function normalizeRule(item) {
  return {
    roleCode: text(item.roleCode),
    scopeType: text(item.scopeType),
    targetId: text(item.targetId),
    targetName: text(item.targetName),
    sortOrder: Number(item.sortOrder) || 0,
  };
}

function apiRules(items = rules.value) {
  return items.map(normalizeRule).filter((rule) => (
    roleByCode.value.has(rule.roleCode)
    && [DEPARTMENT, DEPARTMENT_SUB, EMPLOYEE, EXCLUDED, ALL_EMPLOYEES].includes(rule.scopeType)
    && rule.targetId
  ));
}

function serializeRules(items) {
  return JSON.stringify(apiRules(items).map((rule) => ({
    roleCode: rule.roleCode,
    scopeType: rule.scopeType,
    targetId: rule.targetId,
    targetName: rule.targetName,
    sortOrder: rule.sortOrder,
  })).sort((left, right) => ruleKey(left).localeCompare(ruleKey(right))));
}

function sourceRules(scopeType) {
  return rules.value.filter((rule) => rule.roleCode === activeRoleCode.value && (
    scopeType === DEPARTMENT ? [DEPARTMENT, DEPARTMENT_SUB].includes(rule.scopeType) : rule.scopeType === scopeType
  ));
}

function sourceCount(roleCode) {
  return rules.value.filter((rule) => rule.roleCode === roleCode && [DEPARTMENT, DEPARTMENT_SUB, EMPLOYEE, ALL_EMPLOYEES].includes(rule.scopeType)).length;
}

function departmentName(employee) {
  return employee.departments.map((item) => item.name).filter(Boolean).join(" / ") || "未分配部门";
}

function sourceName(rule) {
  if (rule.scopeType === ALL_EMPLOYEES) return "全体员工";
  if ([DEPARTMENT, DEPARTMENT_SUB].includes(rule.scopeType)) return departmentById.value.get(rule.targetId)?.name || rule.targetName;
  return employeeById.value.get(rule.targetId)?.name || rule.targetName;
}

function memberRows(roleCode) {
  const roleRules = rules.value.filter((rule) => rule.roleCode === roleCode);
  const byAllEmployees = roleCode === APPLICANT && roleRules.some((rule) => rule.scopeType === ALL_EMPLOYEES && rule.targetId === "*");
  const excluded = new Set(roleRules.filter((rule) => rule.scopeType === EXCLUDED).map((rule) => rule.targetId));
  const direct = new Set(roleRules.filter((rule) => rule.scopeType === EMPLOYEE).map((rule) => rule.targetId));
  const departmentSources = roleRules.filter((rule) => [DEPARTMENT, DEPARTMENT_SUB].includes(rule.scopeType));
  return employees.value.map((employee) => {
    const employeeDepartments = new Set(employee.departments.map((item) => item.id));
    const matches = departmentSources.filter((source) => {
      const department = departmentById.value.get(source.targetId);
      const ids = source.scopeType === DEPARTMENT_SUB ? [source.targetId, ...(department?.childIds || [])] : [source.targetId];
      return ids.some((id) => employeeDepartments.has(id));
    });
    const byDepartment = matches.length > 0;
    const byEmployee = direct.has(employee.id);
    if (!byDepartment && !byEmployee && !byAllEmployees && !excluded.has(employee.id)) return null;
    return {
      userId: employee.id,
      name: employee.name,
      employee,
      byDepartment,
      byEmployee,
      byAllEmployees,
      excluded: excluded.has(employee.id),
      departmentText: departmentName(employee),
      sourceText: [...(byAllEmployees ? ["全体员工"] : []), ...(byEmployee ? ["人员"] : []), ...matches.map(sourceName)].join(" / ") || "已排除",
    };
  }).filter(Boolean).sort((left, right) => left.name.localeCompare(right.name, "zh-CN"));
}

function selectedCount(roleCode) { return memberRows(roleCode).filter((row) => !row.excluded).length; }
function excludedCount(roleCode) { return memberRows(roleCode).filter((row) => row.excluded).length; }

function toggleAllEmployees() {
  if (applicantUnavailable.value || saving.value) return;
  if (allEmployeeSource.value) requestRemoveRule(allEmployeeSource.value);
  else rules.value.push({ roleCode: APPLICANT, scopeType: ALL_EMPLOYEES, targetId: "*", targetName: "全体员工", sortOrder: 0 });
}

function removeRule(rule) {
  const key = ruleKey(rule);
  rules.value = rules.value.filter((item) => ruleKey(item) !== key);
  cleanExclusions();
}

function requestRemoveRule(rule) { removalTarget.value = { kind: "rule", item: rule, name: sourceName(rule) }; }
function requestExcludeMember(row) { removalTarget.value = { kind: "member", item: row, name: row.name }; }
function cancelRemoval() { removalTarget.value = null; }
function confirmRemoval() {
  const target = removalTarget.value;
  removalTarget.value = null;
  if (target?.kind === "rule") removeRule(target.item);
  if (target?.kind === "member") excludeMember(target.item);
}

function cleanExclusions() {
  rules.value = rules.value.filter((rule) => rule.scopeType !== EXCLUDED || rule.roleCode === APPLICANT || memberRows(rule.roleCode).some((row) => row.userId === rule.targetId && row.byDepartment));
}

function excludeMember(row) {
  rules.value = rules.value.filter((rule) => !(rule.roleCode === activeRoleCode.value && rule.scopeType === EMPLOYEE && rule.targetId === row.userId));
  if ((row.byDepartment || row.byAllEmployees) && !rules.value.some((rule) => rule.roleCode === activeRoleCode.value && rule.scopeType === EXCLUDED && rule.targetId === row.userId)) {
    rules.value.push({ roleCode: activeRoleCode.value, scopeType: EXCLUDED, targetId: row.userId, targetName: row.name, sortOrder: 0 });
  }
}

function restoreMember(row) {
  rules.value = rules.value.filter((rule) => !(rule.roleCode === activeRoleCode.value && rule.scopeType === EXCLUDED && rule.targetId === row.userId));
}

function openPicker(scopeType) {
  picker.scopeType = scopeType;
  picker.keyword = "";
  picker.open = true;
  nextTick(() => pickerInput.value?.focus());
}

function departmentSelected(id) {
  return rules.value.some((rule) => rule.roleCode === activeRoleCode.value && [DEPARTMENT, DEPARTMENT_SUB].includes(rule.scopeType) && rule.targetId === id);
}

function departmentIncludesSub(id) {
  return rules.value.some((rule) => rule.roleCode === activeRoleCode.value && rule.scopeType === DEPARTMENT_SUB && rule.targetId === id);
}

function toggleDepartment(row) {
  if (departmentSelected(row.id)) {
    rules.value = rules.value.filter((rule) => !(rule.roleCode === activeRoleCode.value && [DEPARTMENT, DEPARTMENT_SUB].includes(rule.scopeType) && rule.targetId === row.id));
  } else {
    rules.value.push({ roleCode: activeRoleCode.value, scopeType: DEPARTMENT, targetId: row.id, targetName: row.name, sortOrder: sourceCount(activeRoleCode.value) });
  }
  cleanExclusions();
}

function setDepartmentSub(row, checked) {
  const wasSelected = departmentSelected(row.id);
  rules.value = rules.value.filter((rule) => !(rule.roleCode === activeRoleCode.value && [DEPARTMENT, DEPARTMENT_SUB].includes(rule.scopeType) && rule.targetId === row.id));
  if (checked || wasSelected) {
    rules.value.push({ roleCode: activeRoleCode.value, scopeType: checked ? DEPARTMENT_SUB : DEPARTMENT, targetId: row.id, targetName: row.name, sortOrder: sourceCount(activeRoleCode.value) });
  }
  cleanExclusions();
}

function employeeSelected(id) {
  return rules.value.some((rule) => rule.roleCode === activeRoleCode.value && rule.scopeType === EMPLOYEE && rule.targetId === id);
}

function toggleEmployee(employee) {
  if (employeeSelected(employee.id)) {
    rules.value = rules.value.filter((rule) => !(rule.roleCode === activeRoleCode.value && rule.scopeType === EMPLOYEE && rule.targetId === employee.id));
  } else {
    rules.value = rules.value.filter((rule) => !(rule.roleCode === activeRoleCode.value && rule.scopeType === EXCLUDED && rule.targetId === employee.id));
    rules.value.push({ roleCode: activeRoleCode.value, scopeType: EMPLOYEE, targetId: employee.id, targetName: employee.name, sortOrder: sourceCount(activeRoleCode.value) });
  }
}

function departmentUserCount(row, includeSub = true) {
  const ids = new Set([row.id, ...(includeSub ? row.childIds : [])]);
  return employees.value.filter((employee) => employee.departments.some((department) => ids.has(department.id))).length;
}

function filteredDepartmentRows(nodes = departmentTree.value, depth = 0, output = []) {
  const query = picker.keyword;
  nodes.forEach((node) => {
    const childMatches = query && flattenDepartmentNodes(node.children, []).some((child) => matchesSearch(query, child.name, child.id));
    if (!matchesSearch(query, node.name, node.id) && !childMatches) return;
    output.push({ ...node, depth });
    if (query || expandedDepartmentIds.value.has(node.id)) filteredDepartmentRows(node.children, depth + 1, output);
  });
  return output;
}

const departmentRows = computed(() => filteredDepartmentRows());
const employeeRows = computed(() => employees.value.filter((employee) => matchesSearch(picker.keyword, employee.name, employee.id, departmentName(employee))));

function toggleExpanded(row) {
  const next = new Set(expandedDepartmentIds.value);
  if (next.has(row.id)) next.delete(row.id); else next.add(row.id);
  expandedDepartmentIds.value = next;
}

async function loadData() {
  if (saving.value) return;
  loading.value = true;
  errorMessage.value = "";
  try {
    const [roleResponse, directoryResponse] = await Promise.all([
      apiGet("/api/maijie-expense/settings/roles"),
      apiGet("/api/maijie-expense/directory"),
    ]);
    roles.value = roleResponse.roles || [];
    applicantPermissionVersion.value = Number(roleResponse.applicantPermissionVersion || 0);
    if (!roles.value.some((role) => role.code === APPLICANT)) {
      roles.value.splice(1, 0, { code: APPLICANT, name: "申报人", note: "新建、编辑和提交本人的报销单" });
    }
    revision.value = Number(roleResponse.revision || 0);
    activeRoleCode.value = roleByCode.value.has(activeRoleCode.value) ? activeRoleCode.value : roles.value[0]?.code || "";
    const tree = normalizeDepartmentNodes(directoryResponse.departments || []);
    departmentTree.value = tree;
    departments.value = flattenDepartmentNodes(tree, []);
    employees.value = (directoryResponse.employees || []).map(normalizeEmployee).filter((item) => item.id);
    orgRevision.value = Number(directoryResponse.orgRevision || 0);
    rules.value = (roleResponse.items || []).map(normalizeRule);
    snapshot.value = serializeRules(rules.value);
    loaded.value = true;
    expandedDepartmentIds.value = new Set(tree.map((item) => item.id));
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "报销权限加载失败";
  } finally {
    loading.value = false;
  }
}

async function saveRules() {
  if (!dirty.value || saving.value || loading.value || !loaded.value) return;
  saving.value = true;
  errorMessage.value = "";
  try {
    const response = await apiPut("/api/maijie-expense/settings/roles", {
      items: apiRules(),
      revision: revision.value,
      orgRevision: orgRevision.value,
      applicantPermissionVersion: 1,
    });
    rules.value = (response.items || []).map(normalizeRule);
    revision.value = Number(response.revision || revision.value + 1);
    orgRevision.value = Number(response.orgRevision || orgRevision.value);
    snapshot.value = serializeRules(rules.value);
    emit("saved", "报销权限已保存");
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "报销权限保存失败";
    emit("error", errorMessage.value);
  } finally {
    saving.value = false;
  }
}

onMounted(loadData);
</script>

<template>
  <div class="mx-auto flex min-h-full w-full max-w-7xl flex-col gap-4 pb-6">
    <header class="flex flex-wrap items-start justify-between gap-3">
      <h2 class="text-lg font-semibold text-slate-900">报销权限分配</h2>
      <div class="flex items-center gap-2"><button type="button" class="expense-button-secondary" :disabled="loading || saving" @click="requestLeave(loadData)"><RefreshCw class="h-4 w-4" />刷新</button><button type="button" class="expense-button-primary" :disabled="loading || saving || !loaded || !dirty" @click="saveRules"><LoaderCircle v-if="saving" class="h-4 w-4 animate-spin" />{{ !dirty && !loading ? "已保存" : "保存" }}</button></div>
    </header>

    <p class="text-sm text-slate-500">申报人可提交本人的报销单；本页任一角色的实际生效人员可访问报销模块，管理员保留申报与配置权限。</p>

    <p v-if="errorMessage" class="rounded-md border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700" role="alert">{{ errorMessage }}</p>
    <div v-if="loading" class="rounded-md border border-slate-200 bg-white p-6 text-sm text-slate-500">正在加载报销权限...</div>

    <div v-else :inert="saving || !loaded" class="grid min-h-[620px] gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
      <section class="flex min-h-0 flex-col rounded-md border border-slate-200 bg-white shadow-sm">
        <div class="flex items-center gap-2 border-b border-slate-100 px-4 py-3"><ShieldCheck class="h-4 w-4 text-blue-600" /><h3 class="text-sm font-semibold text-slate-900">权限角色</h3></div>
        <div class="min-h-0 flex-1 overflow-auto p-3"><button v-for="role in roles" :key="role.code" type="button" class="mb-2 flex w-full items-start gap-3 rounded-md border px-3 py-3 text-left transition last:mb-0" :class="activeRoleCode === role.code ? 'border-blue-200 bg-blue-50 shadow-sm' : 'border-transparent hover:bg-slate-50'" @click="activeRoleCode = role.code; picker.open = false"><span class="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md" :class="activeRoleCode === role.code ? 'bg-blue-600 text-white' : 'bg-slate-100 text-slate-500'"><UsersRound class="h-4 w-4" /></span><span class="min-w-0 flex-1"><span class="block truncate text-sm font-semibold" :class="activeRoleCode === role.code ? 'text-blue-900' : 'text-slate-800'">{{ role.name }}</span><span class="mt-1 block text-xs leading-5 text-slate-500">{{ role.note }}</span><span v-if="role.code === APPLICANT && applicantPermissionVersion < 1" class="mt-2 block text-xs text-slate-400">待启用</span><span v-else class="mt-2 flex gap-2 text-xs text-slate-400"><span>{{ selectedCount(role.code) }} 人</span><span>{{ sourceCount(role.code) }} 来源</span><span v-if="excludedCount(role.code)">{{ excludedCount(role.code) }} 排除</span></span></span></button></div>
      </section>

      <section class="flex min-h-0 flex-col rounded-md border border-slate-200 bg-white shadow-sm">
        <div class="flex items-start justify-between gap-3 border-b border-slate-100 px-4 py-3"><div><div class="flex items-center gap-2"><UsersRound class="h-4 w-4 text-blue-600" /><h3 class="text-sm font-semibold text-slate-900">{{ activeRole?.name }}</h3></div><p v-if="!applicantUnavailable" class="mt-1 text-xs text-slate-500">{{ activeMembers.length }} 人有效 · {{ excludedMembers.length }} 人已排除</p></div><span v-if="!applicantUnavailable" class="rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-500">{{ sourceCount(activeRoleCode) }} 个来源</span></div>
        <p v-if="applicantUnavailable" class="p-4 text-sm text-slate-500" role="status">申报人权限待配套服务发布后启用，届时默认向全体员工开启。</p>
        <template v-else>
        <div v-if="activeRoleCode === APPLICANT" class="border-b border-slate-100 px-4 py-3">
          <label class="flex items-center gap-2 text-sm text-slate-800"><input type="checkbox" class="h-4 w-4" aria-label="全体员工申报权限" :checked="Boolean(allEmployeeSource)" @click.prevent="toggleAllEmployees" />全体员工</label>
          <p class="mt-1 text-xs text-slate-500">默认开启，包含后续新增员工；可在下方排除个别人员。</p>
        </div>
        <div class="grid gap-3 border-b border-slate-100 p-4 xl:grid-cols-2">
          <div v-for="group in sourceGroups" :key="group.id" class="rounded-md border border-slate-200">
            <div class="flex items-center justify-between border-b border-slate-100 bg-slate-50 px-3 py-2"><span class="flex items-center gap-2 text-sm font-semibold text-slate-800"><component :is="group.icon" class="h-4 w-4 text-slate-500" />{{ group.label }}</span><button type="button" class="expense-button-primary h-7 min-h-7 px-2.5 text-xs" @click="openPicker(group.id)"><Plus class="h-3.5 w-3.5" />添加</button></div>
            <div class="min-h-16 p-3"><div v-if="group.rows.length" class="flex flex-wrap gap-2"><span v-for="source in group.rows" :key="ruleKey(source)" class="inline-flex h-8 max-w-[260px] items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5 text-xs font-medium text-slate-700"><span class="truncate">{{ sourceName(source) }}</span><span v-if="source.scopeType === DEPARTMENT_SUB" class="shrink-0 rounded-sm border border-amber-300 bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold leading-none text-amber-700">含下级</span><button type="button" class="text-slate-400 hover:text-rose-500" aria-label="移除授权来源" title="移除授权来源" @click="requestRemoveRule(source)"><X class="h-3 w-3" /></button></span></div><div v-else class="flex h-10 items-center text-sm text-slate-400">{{ group.empty }}</div></div>
          </div>
        </div>
        <div class="min-h-0 flex-1 overflow-auto">
          <table v-if="allMembers.length" class="expense-grid-table w-full min-w-[760px] table-fixed border-collapse text-sm">
            <caption class="sr-only">{{ activeRole?.name }}权限成员</caption>
            <thead class="sticky top-0 z-10 bg-slate-50"><tr class="text-left text-xs text-slate-500"><th class="w-[24%] border-b px-4 py-2">姓名</th><th class="w-[30%] border-b px-4 py-2">所在部门</th><th class="w-[26%] border-b px-4 py-2">权限来源</th><th class="w-[10%] border-b px-4 py-2 text-center">状态</th><th class="w-[10%] border-b px-4 py-2 text-center">操作</th></tr></thead>
            <tbody>
              <tr v-for="row in pagedActiveMembers" :key="row.userId" class="hover:bg-slate-50"><td class="border-b border-slate-100 px-4 py-3"><span class="flex items-center gap-3"><span class="flex h-8 w-8 shrink-0 items-center justify-center overflow-hidden rounded-md bg-blue-50 text-xs font-semibold text-blue-700"><img v-if="row.employee.avatarUrl" :src="row.employee.avatarUrl" :alt="row.name" class="h-full w-full object-cover" />{{ row.employee.avatarUrl ? '' : row.name.slice(0, 1) }}</span><span class="truncate font-medium text-slate-900">{{ row.name }}</span></span></td><td class="truncate border-b border-slate-100 px-4 py-3 text-slate-500">{{ row.departmentText }}</td><td class="truncate border-b border-slate-100 px-4 py-3 text-slate-500">{{ row.sourceText }}</td><td class="border-b border-slate-100 px-4 py-3 text-center"><span class="rounded-md bg-emerald-50 px-2 py-1 text-xs text-emerald-700">有效</span></td><td class="border-b border-slate-100 px-4 py-3 text-center"><button type="button" class="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-rose-600" @click="requestExcludeMember(row)"><UserMinus class="h-3.5 w-3.5" />踢掉</button></td></tr>
              <tr v-for="row in pagedExcludedMembers" :key="`excluded-${row.userId}`" class="bg-slate-50 text-slate-400"><td class="border-b border-slate-100 px-4 py-3 line-through">{{ row.name }}</td><td class="truncate border-b border-slate-100 px-4 py-3">{{ row.departmentText }}</td><td class="truncate border-b border-slate-100 px-4 py-3">{{ row.sourceText }}</td><td class="border-b border-slate-100 px-4 py-3 text-center"><span class="rounded-md bg-slate-200 px-2 py-1 text-xs">已排除</span></td><td class="border-b border-slate-100 px-4 py-3 text-center"><button type="button" class="text-xs text-blue-600" @click="restoreMember(row)">恢复</button></td></tr>
            </tbody>
          </table>
          <div v-else class="flex min-h-[220px] items-center justify-center text-sm text-slate-400">暂无权限成员</div>
        </div>
        <ExpensePagination :page="memberPage" :pages="memberPages" :total="allMembers.length" aria-label="权限成员分页" @change="setMemberPage" />
        </template>
      </section>
    </div>

    <Teleport to="body"><div v-if="picker.open" class="fixed inset-0 z-[190] flex items-center justify-center bg-slate-950/40 p-4" v-backdrop-dismiss="() => { if (!saving) picker.open = false; }"><section class="flex max-h-[calc(100vh-72px)] w-[720px] max-w-[calc(100vw-32px)] flex-col rounded-md bg-white shadow-xl" :class="picker.scopeType === DEPARTMENT ? 'h-[640px]' : 'h-[560px]'" role="dialog" :inert="saving || !loaded" aria-modal="true" :aria-label="`添加${picker.scopeType === DEPARTMENT ? '部门' : '人员'}`" @click.stop @keydown.esc="picker.open = false"><header class="flex items-center justify-between border-b px-4 py-4"><h3 class="font-semibold text-slate-900">添加{{ picker.scopeType === DEPARTMENT ? '部门' : '人员' }}</h3><button type="button" class="expense-icon-button" aria-label="关闭" title="关闭" @click="picker.open = false"><X class="h-5 w-5" /></button></header><div class="border-b px-4 py-3"><label class="flex h-10 items-center gap-2 rounded-md border border-slate-200 px-3"><Search class="h-4 w-4 text-slate-400" /><input ref="pickerInput" v-model.trim="picker.keyword" class="min-w-0 flex-1 border-0 text-sm outline-none" :placeholder="picker.scopeType === DEPARTMENT ? '搜索部门' : '搜索姓名或部门'" /></label></div><div class="min-h-0 flex-1 overflow-auto p-3"><div v-if="picker.scopeType === DEPARTMENT" class="overflow-hidden rounded-md border border-slate-200"><div class="grid grid-cols-[minmax(0,1fr)_132px_72px] bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-500"><span>部门</span><span class="text-center">包含子部门</span><span class="text-right">人数</span></div><div v-for="row in departmentRows" :key="row.id" class="grid min-h-10 grid-cols-[minmax(0,1fr)_132px_72px] items-center gap-2 border-t border-slate-100 px-3 py-2 hover:bg-blue-50/50"><div class="flex min-w-0 items-center gap-2" :style="{ paddingLeft: `${row.depth * 18}px` }"><input type="checkbox" class="h-4 w-4" :aria-label="`选择${row.name}`" :checked="departmentSelected(row.id)" @change="toggleDepartment(row)" /><button type="button" :disabled="!row.children.length" :aria-label="`${expandedDepartmentIds.has(row.id) ? '收起' : '展开'}${row.name}`" @click="toggleExpanded(row)"><ChevronDown class="h-4 w-4 text-slate-400 transition" :class="expandedDepartmentIds.has(row.id) ? '' : '-rotate-90'" /></button><span class="truncate text-sm font-medium">{{ row.name }}</span></div><label class="flex items-center justify-center gap-2 text-xs text-slate-500"><input type="checkbox" class="h-4 w-4" :aria-label="`${row.name}包含子部门`" :checked="departmentIncludesSub(row.id)" @change="setDepartmentSub(row, $event.target.checked)" />包含</label><span class="text-right text-xs text-slate-400">{{ departmentUserCount(row) }}人</span></div></div><div v-else class="overflow-hidden rounded-md border border-slate-200"><div class="grid grid-cols-[minmax(0,1fr)_220px] bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-500"><span>人员</span><span class="text-right">部门</span></div><label v-for="employee in employeeRows" :key="employee.id" class="grid min-h-12 cursor-pointer grid-cols-[minmax(0,1fr)_220px] items-center gap-3 border-t border-slate-100 px-3 py-2.5 hover:bg-blue-50/50"><span class="flex items-center gap-3"><input type="checkbox" class="h-4 w-4" :aria-label="`选择${employee.name}`" :checked="employeeSelected(employee.id)" @change="toggleEmployee(employee)" /><span class="truncate text-sm font-semibold">{{ employee.name }}</span></span><span class="truncate text-right text-xs text-slate-400">{{ departmentName(employee) }}</span></label></div></div></section></div></Teleport>
    <Teleport to="body"><div v-if="removalTarget" class="fixed inset-0 z-[205] flex items-center justify-center bg-slate-950/35 p-4" v-backdrop-dismiss="cancelRemoval"><section class="w-full max-w-sm rounded-lg bg-white p-5 shadow-xl" role="dialog" :inert="saving || !loaded" aria-modal="true" aria-label="确认移除权限" @click.stop><h2 class="text-base font-bold text-slate-900">{{ removalTarget.kind === 'rule' ? '移除这个授权来源？' : '移除这个权限成员？' }}</h2><p class="mt-2 text-sm text-slate-500">{{ removalTarget.name }}。确认后仍需点击保存才会生效。</p><footer class="mt-5 flex justify-end gap-2"><button type="button" class="expense-button-secondary" @click="cancelRemoval">取消</button><button type="button" class="expense-button-warning" @click="confirmRemoval">确认移除</button></footer></section></div></Teleport>
    <ExpenseConfirmDialog :open="confirmOpen" @cancel="cancelLeave" @confirm="discardLeave" />
  </div>
</template>
