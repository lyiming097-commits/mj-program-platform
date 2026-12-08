<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { onBeforeRouteLeave, useRoute } from "vue-router";
import {
  Building2, ChevronDown, LoaderCircle, Plus, RefreshCw, Search,
  ShieldCheck, UserMinus, UserRound, UsersRound, X,
} from "lucide-vue-next";

import api from "../api";
import { apiErrorMessage, filterAvailableAssignmentRules } from "../utils/roleAssignments";
import { matchesSearch } from "../utils/search";
import { confirmDiscardChanges } from "../utils/unsavedChanges";

const DEPARTMENT = "department";
const DEPARTMENT_SUB = "departmentSub";
const EMPLOYEE = "employee";
const EXCLUDED = "excludedEmployee";

const loading = ref(true);
const saving = ref(false);
const errorMessage = ref("");
const roles = ref([]);
const rules = ref([]);
const departments = ref([]);
const departmentTree = ref([]);
const employees = ref([]);
const revision = ref(0);
const orgRevision = ref(null);
const snapshot = ref("");
const route = useRoute();
const activeRoleCode = ref(String(route.query.role || ""));
watch(() => route.query.role, (code) => {
  if (route.path === "/system/roles" && roles.value.some(role => role.code === code)) activeRoleCode.value = code;
});
const expandedDepartmentIds = ref(new Set());
const pickerInput = ref(null);
const picker = reactive({ open: false, scopeType: DEPARTMENT, keyword: "" });

const roleByCode = computed(() => new Map(roles.value.map((role) => [role.code, role])));
const activeRole = computed(() => roleByCode.value.get(activeRoleCode.value) || roles.value[0] || null);
const employeeById = computed(() => new Map(employees.value.map((item) => [item.id, item])));
const departmentById = computed(() => new Map(departments.value.map((item) => [item.id, item])));
const dirty = computed(() => !loading.value && serializeRules(rules.value) !== snapshot.value);
const sourceGroups = computed(() => [
  { id: DEPARTMENT, label: "部门", icon: Building2, empty: "未添加部门", rows: sourceRules(DEPARTMENT) },
  { id: EMPLOYEE, label: "人员", icon: UserRound, empty: "未添加人员", rows: sourceRules(EMPLOYEE) },
]);
const activeMembers = computed(() => memberRows(activeRoleCode.value).filter((row) => !row.excluded));
const excludedMembers = computed(() => memberRows(activeRoleCode.value).filter((row) => row.excluded && row.byDepartment));

function text(value) { return String(value ?? "").trim(); }
function ruleKey(rule) { return `${rule.roleCode}:${rule.scopeType}:${rule.targetId}`; }

function normalizeDepartmentNodes(nodes = [], depth = 0) {
  return nodes.map((node) => {
    const id = text(node.deptId ?? node.id);
    const children = normalizeDepartmentNodes(node.children || [], depth + 1);
    return {
      ...node, id, name: text(node.name) || id, depth,
      parentId: text(node.parentDeptId ?? node.parentId),
      childIds: children.flatMap((child) => [child.id, ...child.childIds]), children,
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
    ...item, id, name: text(item.name ?? item.rawName) || id,
    avatarUrl: text(item.avatarUrl),
    departments: (item.departments || []).map((department) => ({
      id: text(department.deptId ?? department.id),
      name: text(department.name),
    })).filter((department) => department.id),
  };
}

function normalizeRule(item) {
  return {
    roleCode: text(item.roleCode), scopeType: text(item.scopeType),
    targetId: text(item.targetId), targetName: text(item.targetName),
    sortOrder: Number(item.sortOrder) || 0,
  };
}

function apiRules(items = rules.value) {
  const normalized = items.map(normalizeRule).filter((rule) => (
    roleByCode.value.has(rule.roleCode)
    && [DEPARTMENT, DEPARTMENT_SUB, EMPLOYEE, EXCLUDED].includes(rule.scopeType)
    && rule.targetId
  ));
  return filterAvailableAssignmentRules(normalized, {
    departmentIds: departmentById.value.keys(),
    employeeIds: employeeById.value.keys(),
  });
}

function serializeRules(items) {
  return JSON.stringify(apiRules(items).map((rule) => ({
    roleCode: rule.roleCode, scopeType: rule.scopeType, targetId: rule.targetId,
    targetName: rule.targetName, sortOrder: rule.sortOrder,
  })).sort((left, right) => ruleKey(left).localeCompare(ruleKey(right))));
}

function sourceRules(scopeType) {
  return rules.value.filter((rule) => rule.roleCode === activeRoleCode.value && (
    scopeType === DEPARTMENT
      ? [DEPARTMENT, DEPARTMENT_SUB].includes(rule.scopeType)
      : rule.scopeType === scopeType
  ));
}

function sourceCount(roleCode) {
  return rules.value.filter((rule) => rule.roleCode === roleCode && [DEPARTMENT, DEPARTMENT_SUB, EMPLOYEE].includes(rule.scopeType)).length;
}

function departmentName(employee) {
  return employee.departments.map((item) => item.name).filter(Boolean).join(" / ") || "未分配部门";
}

function sourceName(rule) {
  if ([DEPARTMENT, DEPARTMENT_SUB].includes(rule.scopeType)) return departmentById.value.get(rule.targetId)?.name || rule.targetName;
  return employeeById.value.get(rule.targetId)?.name || rule.targetName;
}

function memberRows(roleCode) {
  const roleRules = rules.value.filter((rule) => rule.roleCode === roleCode);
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
    if (!byDepartment && !byEmployee) return null;
    return {
      userId: employee.id, name: employee.name, employee, byDepartment, byEmployee,
      excluded: excluded.has(employee.id), departmentText: departmentName(employee),
      sourceText: [...(byEmployee ? ["人员"] : []), ...matches.map(sourceName)].join(" / "),
    };
  }).filter(Boolean).sort((left, right) => left.name.localeCompare(right.name, "zh-Hans-CN"));
}

function selectedCount(roleCode) { return memberRows(roleCode).filter((row) => !row.excluded).length; }
function excludedCount(roleCode) { return memberRows(roleCode).filter((row) => row.excluded && row.byDepartment).length; }

function removeRule(rule) {
  const key = ruleKey(rule);
  rules.value = rules.value.filter((item) => ruleKey(item) !== key);
  cleanExclusions();
}

function cleanExclusions() {
  rules.value = rules.value.filter((rule) => rule.scopeType !== EXCLUDED || memberRows(rule.roleCode).some((row) => row.userId === rule.targetId && row.byDepartment));
}

function excludeMember(row) {
  rules.value = rules.value.filter((rule) => !(rule.roleCode === activeRoleCode.value && rule.scopeType === EMPLOYEE && rule.targetId === row.userId));
  if (row.byDepartment && !rules.value.some((rule) => rule.roleCode === activeRoleCode.value && rule.scopeType === EXCLUDED && rule.targetId === row.userId)) {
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
  const keyword = picker.keyword;
  nodes.forEach((node) => {
    const childMatches = keyword && flattenDepartmentNodes(node.children, []).some((child) => matchesSearch(keyword, child.name, child.id));
    const matches = matchesSearch(keyword, node.name, node.id) || childMatches;
    if (!matches) return;
    output.push({ ...node, depth });
    if (keyword || expandedDepartmentIds.value.has(node.id)) filteredDepartmentRows(node.children, depth + 1, output);
  });
  return output;
}

const departmentRows = computed(() => filteredDepartmentRows());
const employeeRows = computed(() => {
  return employees.value.filter((employee) => matchesSearch(picker.keyword, employee.name, employee.id, departmentName(employee)));
});

function toggleExpanded(row) {
  const next = new Set(expandedDepartmentIds.value);
  if (next.has(row.id)) next.delete(row.id); else next.add(row.id);
  expandedDepartmentIds.value = next;
}

async function loadData() {
  loading.value = true;
  errorMessage.value = "";
  try {
    const [assignmentResponse, directoryResponse] = await Promise.all([
      api.get("/roles/assignments"), api.get("/roles/assignments/directory"),
    ]);
    roles.value = assignmentResponse.data?.roles || [];
    revision.value = Number(assignmentResponse.data?.revision) || 0;
    activeRoleCode.value = roleByCode.value.has(activeRoleCode.value) ? activeRoleCode.value : roles.value[0]?.code || "";
    const tree = normalizeDepartmentNodes(directoryResponse.data?.departments || []);
    departmentTree.value = tree;
    departments.value = flattenDepartmentNodes(tree, []);
    employees.value = (directoryResponse.data?.employees || []).map(normalizeEmployee).filter((item) => item.id);
    orgRevision.value = directoryResponse.data?.orgRevision;
    rules.value = apiRules(assignmentResponse.data?.items || []);
    snapshot.value = serializeRules(rules.value);
    expandedDepartmentIds.value = new Set(tree.map((item) => item.id));
  } catch (error) {
    errorMessage.value = apiErrorMessage(error, "商城权限加载失败");
  } finally {
    loading.value = false;
  }
}

async function requestReload() {
  if (dirty.value && !(await confirmDiscardChanges({
    message: "当前商城权限调整尚未保存，刷新后将不会保留。",
  }))) return;
  await loadData();
}

function handleBeforeUnload(event) {
  if (!dirty.value) return;
  event.preventDefault();
  event.returnValue = "";
}

async function saveRules() {
  if (!dirty.value) return;
  saving.value = true;
  errorMessage.value = "";
  try {
    const response = await api.put("/roles/assignments", { items: apiRules(), revision: revision.value, orgRevision: orgRevision.value });
    rules.value = (response.data?.items || []).map(normalizeRule);
    revision.value = Number(response.data?.revision) || revision.value;
    orgRevision.value = response.data?.orgRevision ?? orgRevision.value;
    snapshot.value = serializeRules(rules.value);
  } catch (error) {
    errorMessage.value = apiErrorMessage(error, "商城权限保存失败");
  } finally {
    saving.value = false;
  }
}

onBeforeRouteLeave(async (_to, _from, next) => {
  if (!dirty.value) {
    next();
    return;
  }
  next(await confirmDiscardChanges({
    message: "当前商城权限调整尚未保存，退出后将不会保留。",
  }));
});

onMounted(() => {
  window.addEventListener("beforeunload", handleBeforeUnload);
  loadData();
});
onBeforeUnmount(() => window.removeEventListener("beforeunload", handleBeforeUnload));
</script>

<template>
  <div class="mx-auto flex min-h-full w-full max-w-7xl flex-col gap-4 pb-6">
    <header class="flex flex-wrap items-start justify-between gap-3">
      <h2 class="text-lg font-semibold text-slate-900">商城权限分配</h2>
      <div class="flex items-center gap-2">
        <button class="inline-flex h-9 items-center gap-2 rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-60" :disabled="loading || saving" @click="requestReload">
          <RefreshCw class="h-4 w-4" />刷新
        </button>
        <button class="inline-flex h-9 items-center gap-2 rounded-md bg-blue-600 px-4 text-sm font-medium text-white hover:bg-blue-700 disabled:bg-blue-300" :disabled="loading || saving || !dirty" @click="saveRules">
          <LoaderCircle v-if="saving" class="h-4 w-4 animate-spin" />{{ !dirty && !loading ? "已保存" : "保存" }}
        </button>
      </div>
    </header>

    <div v-if="errorMessage" class="rounded-md border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700" role="alert">{{ errorMessage }}</div>
    <div v-if="loading" class="rounded-md border border-slate-200 bg-white p-6 text-sm text-slate-500">正在加载商城权限...</div>

    <div v-else class="grid min-h-[620px] gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
      <section class="flex min-h-0 flex-col rounded-md border border-slate-200 bg-white shadow-sm">
        <div class="flex items-center gap-2 border-b border-slate-100 px-4 py-3"><ShieldCheck class="h-4 w-4 text-blue-600" /><h3 class="text-sm font-semibold text-slate-900">权限角色</h3></div>
        <div class="min-h-0 flex-1 overflow-auto p-3">
          <button v-for="role in roles" :key="role.code" type="button" class="mb-2 flex w-full items-start gap-3 rounded-md border px-3 py-3 text-left transition last:mb-0" :class="activeRoleCode === role.code ? 'border-blue-200 bg-blue-50 shadow-sm' : 'border-transparent hover:bg-slate-50'" @click="activeRoleCode = role.code; picker.open = false">
            <span class="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md" :class="activeRoleCode === role.code ? 'bg-blue-600 text-white' : 'bg-slate-100 text-slate-500'"><UsersRound class="h-4 w-4" /></span>
            <span class="min-w-0 flex-1"><span class="block truncate text-sm font-semibold" :class="activeRoleCode === role.code ? 'text-blue-900' : 'text-slate-800'">{{ role.name }}</span><span class="mt-1 block text-xs leading-5 text-slate-500">{{ role.note }}</span><span class="mt-2 flex gap-2 text-xs text-slate-400"><span>{{ selectedCount(role.code) }} 人</span><span>{{ sourceCount(role.code) }} 来源</span><span v-if="excludedCount(role.code)">{{ excludedCount(role.code) }} 排除</span></span></span>
          </button>
        </div>
      </section>

      <section class="flex min-h-0 flex-col rounded-md border border-slate-200 bg-white shadow-sm">
        <div class="flex items-start justify-between gap-3 border-b border-slate-100 px-4 py-3">
          <div><div class="flex items-center gap-2"><UsersRound class="h-4 w-4 text-blue-600" /><h3 class="text-sm font-semibold text-slate-900">{{ activeRole?.name }}</h3></div><p class="mt-1 text-xs text-slate-500">{{ activeMembers.length }} 人有效 · {{ excludedMembers.length }} 人已排除</p></div>
          <span class="rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-500">{{ sourceCount(activeRoleCode) }} 个来源</span>
        </div>
        <div class="grid gap-3 border-b border-slate-100 p-4 xl:grid-cols-2">
          <div v-for="group in sourceGroups" :key="group.id" class="rounded-md border border-slate-200">
            <div class="flex items-center justify-between border-b border-slate-100 bg-slate-50 px-3 py-2"><span class="flex items-center gap-2 text-sm font-semibold text-slate-800"><component :is="group.icon" class="h-4 w-4 text-slate-500" />{{ group.label }}</span><button class="inline-flex h-7 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-medium text-white hover:bg-blue-700" @click="openPicker(group.id)"><Plus class="h-3.5 w-3.5" />添加</button></div>
            <div class="min-h-16 p-3"><div v-if="group.rows.length" class="flex flex-wrap gap-2"><span v-for="source in group.rows" :key="ruleKey(source)" class="inline-flex h-8 max-w-[260px] items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5 text-xs font-medium text-slate-700"><span class="truncate">{{ sourceName(source) }}</span><span v-if="source.scopeType === DEPARTMENT_SUB" class="shrink-0 rounded-sm border border-amber-300 bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold leading-none text-amber-700">含下级</span><button class="text-slate-400 hover:text-rose-500" aria-label="移除授权来源" title="移除授权来源" @click="removeRule(source)"><X class="h-3 w-3" /></button></span></div><div v-else class="flex h-10 items-center text-sm text-slate-400">{{ group.empty }}</div></div>
          </div>
        </div>
        <div class="min-h-0 flex-1 overflow-auto">
          <table v-if="activeMembers.length || excludedMembers.length" class="w-full min-w-[760px] table-fixed border-collapse text-sm">
            <thead class="sticky top-0 z-10 bg-slate-50"><tr class="text-left text-xs text-slate-500"><th class="w-[24%] border-b px-4 py-2">姓名</th><th class="w-[30%] border-b px-4 py-2">所在部门</th><th class="w-[26%] border-b px-4 py-2">权限来源</th><th class="w-[10%] border-b px-4 py-2 text-center">状态</th><th class="w-[10%] border-b px-4 py-2 text-center">操作</th></tr></thead>
            <tbody>
              <tr v-for="row in activeMembers" :key="row.userId" class="hover:bg-slate-50"><td class="border-b border-slate-100 px-4 py-3"><span class="flex items-center gap-3"><span class="flex h-8 w-8 shrink-0 items-center justify-center overflow-hidden rounded-md bg-blue-50 text-xs font-semibold text-blue-700"><img v-if="row.employee.avatarUrl" :src="row.employee.avatarUrl" class="h-full w-full object-cover" />{{ row.employee.avatarUrl ? '' : row.name.slice(0, 1) }}</span><span class="truncate font-medium text-slate-900">{{ row.name }}</span></span></td><td class="truncate border-b border-slate-100 px-4 py-3 text-slate-500">{{ row.departmentText }}</td><td class="truncate border-b border-slate-100 px-4 py-3 text-slate-500">{{ row.sourceText }}</td><td class="border-b border-slate-100 px-4 py-3 text-center"><span class="rounded-md bg-emerald-50 px-2 py-1 text-xs text-emerald-700">有效</span></td><td class="border-b border-slate-100 px-4 py-3 text-center"><button class="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-rose-600" @click="excludeMember(row)"><UserMinus class="h-3.5 w-3.5" />踢掉</button></td></tr>
              <tr v-for="row in excludedMembers" :key="`excluded-${row.userId}`" class="bg-slate-50 text-slate-400"><td class="border-b border-slate-100 px-4 py-3 line-through">{{ row.name }}</td><td class="truncate border-b border-slate-100 px-4 py-3">{{ row.departmentText }}</td><td class="truncate border-b border-slate-100 px-4 py-3">{{ row.sourceText }}</td><td class="border-b border-slate-100 px-4 py-3 text-center"><span class="rounded-md bg-slate-200 px-2 py-1 text-xs">已排除</span></td><td class="border-b border-slate-100 px-4 py-3 text-center"><button class="text-xs text-blue-600" @click="restoreMember(row)">恢复</button></td></tr>
            </tbody>
          </table>
          <div v-else class="flex min-h-[220px] items-center justify-center text-sm text-slate-400">暂无权限成员</div>
        </div>
      </section>
    </div>

    <div v-if="picker.open" class="fixed inset-0 z-[170] flex items-center justify-center bg-slate-950/40 p-4" v-backdrop-dismiss="() => { picker.open = false }">
      <div class="flex max-h-[calc(100vh-72px)] w-[720px] max-w-[calc(100vw-32px)] flex-col rounded-md bg-white shadow-xl" :class="picker.scopeType === DEPARTMENT ? 'h-[640px]' : 'h-[560px]'" role="dialog" aria-modal="true" @click.stop @keydown.esc="picker.open = false">
        <div class="flex items-center justify-between border-b px-4 py-4"><h3 class="font-semibold text-slate-900">添加{{ picker.scopeType === DEPARTMENT ? '部门' : '人员' }}</h3><button class="text-slate-400" aria-label="关闭" title="关闭" @click="picker.open = false"><X class="h-5 w-5" /></button></div>
        <div class="border-b px-4 py-3"><label class="flex h-10 items-center gap-2 rounded-md border border-slate-200 px-3"><Search class="h-4 w-4 text-slate-400" /><input ref="pickerInput" v-model.trim="picker.keyword" class="min-w-0 flex-1 border-0 text-sm outline-none" :placeholder="picker.scopeType === DEPARTMENT ? '搜索部门' : '搜索姓名或部门'" /></label></div>
        <div class="min-h-0 flex-1 overflow-auto p-3">
          <div v-if="picker.scopeType === DEPARTMENT" class="overflow-hidden rounded-md border border-slate-200"><div class="grid grid-cols-[minmax(0,1fr)_132px_72px] bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-500"><span>部门</span><span class="text-center">包含子部门</span><span class="text-right">人数</span></div><div v-for="row in departmentRows" :key="row.id" class="grid min-h-10 grid-cols-[minmax(0,1fr)_132px_72px] items-center gap-2 border-t border-slate-100 px-3 py-2 hover:bg-blue-50/50"><div class="flex min-w-0 items-center gap-2" :style="{ paddingLeft: `${row.depth * 18}px` }"><input type="checkbox" class="h-4 w-4" :checked="departmentSelected(row.id)" @change="toggleDepartment(row)" /><button @click="toggleExpanded(row)"><ChevronDown class="h-4 w-4 text-slate-400 transition" :class="expandedDepartmentIds.has(row.id) ? '' : '-rotate-90'" /></button><span class="truncate text-sm font-medium">{{ row.name }}</span></div><label class="flex items-center justify-center gap-2 text-xs text-slate-500"><input type="checkbox" class="h-4 w-4" :checked="departmentIncludesSub(row.id)" @change="setDepartmentSub(row, $event.target.checked)" />包含</label><span class="text-right text-xs text-slate-400">{{ departmentUserCount(row) }}人</span></div></div>
          <div v-else class="overflow-hidden rounded-md border border-slate-200"><div class="grid grid-cols-[minmax(0,1fr)_220px] bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-500"><span>人员</span><span class="text-right">部门</span></div><label v-for="employee in employeeRows" :key="employee.id" class="grid min-h-12 cursor-pointer grid-cols-[minmax(0,1fr)_220px] items-center gap-3 border-t border-slate-100 px-3 py-2.5 hover:bg-blue-50/50"><span class="flex items-center gap-3"><input type="checkbox" class="h-4 w-4" :checked="employeeSelected(employee.id)" @change="toggleEmployee(employee)" /><span class="truncate text-sm font-semibold">{{ employee.name }}</span></span><span class="truncate text-right text-xs text-slate-400">{{ departmentName(employee) }}</span></label></div>
        </div>
      </div>
    </div>
  </div>
</template>
