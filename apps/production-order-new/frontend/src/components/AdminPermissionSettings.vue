<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  Building2,
  BriefcaseBusiness,
  ChevronDown,
  LoaderCircle,
  Plus,
  Search,
  ShieldCheck,
  UserMinus,
  UserRound,
  UsersRound,
  X,
} from "@lucide/vue";

import { apiGet, apiPost } from "@/api";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { useUnsavedChangesGuard } from "@/composables/useUnsavedChangesGuard";

const emit = defineEmits(["dirty-change", "busy-change", "confirm-open-change", "saved"]);

const PERMISSIONS = [
  { id: "admin", label: "管理员权限", memberLabel: "管理员", icon: ShieldCheck, note: "允许进入设置并维护权限。" },
  { id: "handler", label: "商务人员", memberLabel: "商务人员", icon: BriefcaseBusiness, note: "可发起订单申请，并按负责范围完善订单确认资料、核验通过。" },
  { id: "sales", label: "销售人员", memberLabel: "销售人员", icon: UsersRound, note: "可发起订单申请，申请资料全部非必填，由商务继续确认。" },
];
const PERMISSION_IDS = new Set(PERMISSIONS.map((permission) => permission.id));
const activePermissionId = ref("admin");
const activePermission = computed(() => PERMISSIONS.find((permission) => permission.id === activePermissionId.value));
const businessRolePermissionsReady = ref(false);
const loadFailed = ref(false);
const revisionConflict = ref(false);
const activePermissionSupported = computed(() => activePermissionId.value === "admin" || businessRolePermissionsReady.value);
const controlsDisabled = computed(() => loading.value || saving.value || loadFailed.value || revisionConflict.value || !activePermissionSupported.value);
const SCOPE_DEPARTMENT = "department";
const SCOPE_DEPARTMENT_WITH_SUB = "departmentSub";
const SCOPE_EMPLOYEE = "employee";
const SCOPE_EXCLUDED_EMPLOYEE = "excludedEmployee";
const SOURCE_GROUPS = [
  { id: SCOPE_DEPARTMENT, label: "部门", icon: Building2, empty: "未添加部门" },
  { id: SCOPE_EMPLOYEE, label: "人员", icon: UserRound, empty: "未添加人员" },
];
const VALID_SCOPES = new Set([
  SCOPE_DEPARTMENT,
  SCOPE_EMPLOYEE,
  SCOPE_EXCLUDED_EMPLOYEE,
]);

const loading = ref(true);
const saving = ref(false);
const errorMessage = ref("");
const saveSucceeded = ref(false);
const departmentTree = ref([]);
const departments = ref([]);
const employees = ref([]);
const rules = ref([]);
const revision = ref("");
const orgRevision = ref("");
const snapshot = ref("");
const expandedDepartmentIds = ref(new Set());
const sourcePickerInput = ref(null);
const refreshConfirmOpen = ref(false);
let sourcePickerTrigger = null;

const sourcePicker = reactive({
  open: false,
  scopeType: SCOPE_DEPARTMENT,
  keyword: "",
});

const departmentByIdMap = computed(() => new Map(
  departments.value.map((department) => [department.id, department]),
));
const employeeByIdMap = computed(() => new Map(
  employees.value.map((employee) => [employee.id, employee]),
));
const departmentSources = computed(() => rulesFor(SCOPE_DEPARTMENT));
const employeeSources = computed(() => rulesFor(SCOPE_EMPLOYEE));
const departmentSourceMap = computed(() => new Map(
  departmentSources.value.map((source) => [source.targetId, source]),
));
const employeeSourceMap = computed(() => new Map(
  employeeSources.value.map((source) => [source.targetId, source]),
));
const forcedDepartmentIds = computed(() => {
  const ids = new Set();
  departmentSources.value.forEach((source) => {
    if (!source.includeSubDepartments) return;
    const department = departmentById(source.targetId);
    (department?.childIds || []).forEach((id) => ids.add(id));
  });
  return ids;
});
const sourceGroups = computed(() => SOURCE_GROUPS.map((group) => ({
  ...group,
  rows: rulesFor(group.id),
})));
const memberRows = computed(() => memberRowsForRules(rules.value));
const excludedRows = computed(() => excludedRowsForRules(rules.value));
const permissionRows = computed(() => PERMISSIONS.map((permission) => ({
  ...permission,
  memberCount: memberRowsForRules(rules.value, permission.id).length,
  sourceCount: rulesFor(SCOPE_DEPARTMENT, rules.value, permission.id).length + rulesFor(SCOPE_EMPLOYEE, rules.value, permission.id).length,
})));
const permissionDirty = computed(() => (
  !loading.value && snapshot.value !== serializeRules(rules.value)
));
useUnsavedChangesGuard(
  () => permissionDirty.value || saving.value,
  { message: "当前权限调整尚未保存，离开后本次修改不会保留。" },
);
const saveButtonText = computed(() => (
  saveSucceeded.value && !permissionDirty.value ? "已保存" : "保存"
));
const filteredDepartmentTree = computed(() => filterDepartmentTree(
  departmentTree.value,
  sourcePicker.keyword.trim().toLowerCase(),
));
const sourceDepartmentRows = computed(() => flattenVisibleDepartments(
  filteredDepartmentTree.value,
  0,
  Boolean(sourcePicker.keyword.trim()),
));
const sourceEmployeeRows = computed(() => {
  const keyword = sourcePicker.keyword.trim().toLowerCase();
  return employees.value
    .map((employee, index) => ({
      id: employee.id,
      name: employee.name,
      meta: employeeDepartmentText(employee),
      employee,
      selected: employeeSourceMap.value.has(employee.id),
      index,
    }))
    .filter((row) => !keyword || employeeMatches(row.employee, keyword))
    .sort((left, right) => {
      if (left.selected !== right.selected) return left.selected ? -1 : 1;
      return left.name.localeCompare(right.name, "zh-Hans-CN") || left.index - right.index;
    })
    .slice(0, 160);
});

function normalizeId(value) {
  return String(value ?? "").trim();
}

function normalizeBoolean(value, fallback = false) {
  if (value === undefined || value === null) return fallback;
  if (typeof value === "boolean") return value;
  const normalized = String(value).trim().toLowerCase();
  if (["1", "true", "yes", "y", "on"].includes(normalized)) return true;
  if (["0", "false", "no", "n", "off"].includes(normalized)) return false;
  return fallback;
}

function normalizeSortOrder(value, fallback = 0) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function collectDepartmentIds(nodes = []) {
  const ids = [];
  nodes.forEach((node) => {
    if (node.id) ids.push(node.id);
    ids.push(...collectDepartmentIds(node.children || []));
  });
  return ids;
}

function normalizeDepartmentTree(nodes = [], depth = 0) {
  return (Array.isArray(nodes) ? nodes : [])
    .map((item) => {
      const id = normalizeId(item?.deptId ?? item?.dept_id ?? item?.id);
      if (!id) return null;
      const children = normalizeDepartmentTree(item?.children || [], depth + 1);
      return {
        id,
        name: normalizeId(item?.name) || id,
        parentId: normalizeId(item?.parentDeptId ?? item?.parent_dept_id ?? item?.parentId),
        pinyinInitials: normalizeId(item?.pinyinInitials ?? item?.pinyin_initials).toLowerCase(),
        departmentPathText: normalizeId(item?.departmentPathText ?? item?.department_path_text),
        sortOrder: normalizeSortOrder(item?.sortOrder ?? item?.sort_order),
        depth,
        childIds: collectDepartmentIds(children),
        children,
      };
    })
    .filter(Boolean)
    .sort((left, right) => (
      left.sortOrder - right.sortOrder
      || left.name.localeCompare(right.name, "zh-Hans-CN")
    ));
}

function flattenDepartments(nodes = [], output = []) {
  nodes.forEach((node) => {
    output.push({ ...node, children: undefined });
    flattenDepartments(node.children || [], output);
  });
  return output;
}

function normalizeEmployeeDepartment(item) {
  if (typeof item === "string" || typeof item === "number") {
    const id = normalizeId(item);
    return id ? { id, name: departmentById(id)?.name || id, pinyinInitials: "", departmentPathText: "" } : null;
  }
  const id = normalizeId(item?.deptId ?? item?.dept_id ?? item?.id);
  const name = normalizeId(item?.name) || departmentById(id)?.name || id;
  return id || name ? {
    id,
    name,
    pinyinInitials: normalizeId(item?.pinyinInitials ?? item?.pinyin_initials).toLowerCase(),
    departmentPathText: normalizeId(item?.departmentPathText ?? item?.department_path_text),
  } : null;
}

function normalizeEmployee(item) {
  const id = normalizeId(item?.userId ?? item?.user_id ?? item?.id);
  const rawDepartments = Array.isArray(item?.departments)
    ? item.departments
    : (Array.isArray(item?.departmentIds) ? item.departmentIds : []);
  return {
    id,
    name: normalizeId(item?.name ?? item?.rawName) || id,
    avatarUrl: normalizeId(item?.avatarUrl ?? item?.avatar_url),
    pinyinInitials: normalizeId(item?.pinyinInitials ?? item?.pinyin_initials).toLowerCase(),
    departments: rawDepartments.map(normalizeEmployeeDepartment).filter(Boolean),
  };
}

function normalizeRule(item, fallbackOrder = 0) {
  const permission = normalizeId(item?.permission);
  const rawScopeType = normalizeId(item?.scopeType ?? item?.scope_type);
  const includeSubDepartments = rawScopeType === SCOPE_DEPARTMENT_WITH_SUB
    || normalizeBoolean(item?.includeSubDepartments ?? item?.include_sub_departments);
  const scopeType = rawScopeType === SCOPE_DEPARTMENT_WITH_SUB
    ? SCOPE_DEPARTMENT
    : rawScopeType;
  return {
    permission,
    scopeType,
    targetId: normalizeId(item?.targetId ?? item?.target_id),
    targetName: normalizeId(item?.targetName ?? item?.target_name),
    sortOrder: normalizeSortOrder(item?.sortOrder ?? item?.sort_order, fallbackOrder),
    includeSubDepartments: scopeType === SCOPE_DEPARTMENT && includeSubDepartments,
  };
}

function departmentById(id) {
  return departmentByIdMap.value.get(normalizeId(id)) || null;
}

function employeeById(id) {
  return employeeByIdMap.value.get(normalizeId(id)) || null;
}

function employeeInitial(employee) {
  return normalizeId(employee?.name || employee?.id).slice(0, 1) || "?";
}

function employeeDepartmentIds(employee) {
  return (employee?.departments || []).map((department) => department.id).filter(Boolean);
}

function employeeDepartmentText(employee) {
  const names = (employee?.departments || []).map((department) => department.name).filter(Boolean);
  return names.length ? names.join(" / ") : "未分配部门";
}

function departmentMatches(department, keyword) {
  if (!keyword) return true;
  return [
    department?.name,
    department?.id,
    department?.pinyinInitials,
    department?.departmentPathText,
  ].filter(Boolean).join(" ").toLowerCase().includes(keyword);
}

function employeeMatches(employee, keyword) {
  if (!keyword) return true;
  const departmentKeywords = (employee?.departments || []).map((department) => [
    department.name,
    department.id,
    department.pinyinInitials,
    department.departmentPathText,
  ].filter(Boolean).join(" ")).join(" ");
  return [employee?.name, employee?.id, employee?.pinyinInitials, departmentKeywords]
    .filter(Boolean)
    .join(" ")
    .toLowerCase()
    .includes(keyword);
}

function filterDepartmentTree(nodes, keyword) {
  if (!keyword) return nodes;
  return nodes.map((node) => {
    const matchingChildren = filterDepartmentTree(node.children || [], keyword);
    if (departmentMatches(node, keyword)) return node;
    return matchingChildren.length ? { ...node, children: matchingChildren } : null;
  }).filter(Boolean);
}

function flattenVisibleDepartments(nodes, depth = 0, forceOpen = false, output = []) {
  nodes.forEach((node) => {
    const hasChildren = Boolean(node.children?.length);
    const expanded = forceOpen || expandedDepartmentIds.value.has(node.id);
    output.push({
      id: node.id,
      name: node.name,
      department: node,
      depth,
      hasChildren,
      expanded,
      memberCount: departmentUserCount(node, true),
    });
    if (hasChildren && expanded) {
      flattenVisibleDepartments(node.children, depth + 1, forceOpen, output);
    }
  });
  return output;
}

function departmentUserCount(department, includeSubDepartments = false) {
  const departmentIds = new Set([
    department?.id,
    ...(includeSubDepartments ? (department?.childIds || []) : []),
  ].filter(Boolean));
  return employees.value.filter((employee) => (
    employeeDepartmentIds(employee).some((id) => departmentIds.has(id))
  )).length;
}

function ruleKey(rule) {
  return `${rule.permission}:${rule.scopeType}:${rule.targetId}`;
}

function targetNameForRule(rule) {
  if (rule.scopeType === SCOPE_DEPARTMENT) {
    return departmentById(rule.targetId)?.name || rule.targetName || rule.targetId;
  }
  return employeeById(rule.targetId)?.name || rule.targetName || rule.targetId;
}

function normalizeRules(items = rules.value) {
  const normalized = [];
  const seen = new Set();
  (Array.isArray(items) ? items : []).forEach((item, index) => {
    const rule = normalizeRule(item, index);
    if (!PERMISSION_IDS.has(rule.permission) || !VALID_SCOPES.has(rule.scopeType) || !rule.targetId) return;
    const key = ruleKey(rule);
    if (seen.has(key)) return;
    seen.add(key);
    normalized.push({
      ...rule,
      targetName: targetNameForRule(rule),
      includeSubDepartments: rule.scopeType === SCOPE_DEPARTMENT && rule.includeSubDepartments,
    });
  });

  return normalized;
}

function rulesFor(scopeType, items = rules.value, permissionId = activePermissionId.value) {
  return items
    .filter((rule) => rule.permission === permissionId && rule.scopeType === scopeType)
    .sort((left, right) => (
      left.sortOrder - right.sortOrder
      || targetNameForRule(left).localeCompare(targetNameForRule(right), "zh-Hans-CN")
    ));
}

function departmentIdsForRules(items, permissionId = activePermissionId.value) {
  const ids = new Set();
  rulesFor(SCOPE_DEPARTMENT, items, permissionId).forEach((rule) => {
    const department = departmentById(rule.targetId);
    ids.add(rule.targetId);
    if (rule.includeSubDepartments) {
      (department?.childIds || []).forEach((id) => ids.add(id));
    }
  });
  return ids;
}

function baseMemberRows(items, permissionId = activePermissionId.value) {
  const departmentIds = departmentIdsForRules(items, permissionId);
  const directIds = new Set(rulesFor(SCOPE_EMPLOYEE, items, permissionId).map((rule) => rule.targetId));
  return employees.value.map((employee) => {
    const matchedDepartments = employee.departments.filter((department) => departmentIds.has(department.id));
    const includedByDepartment = matchedDepartments.length > 0;
    const includedByEmployee = directIds.has(employee.id);
    if (!includedByDepartment && !includedByEmployee) return null;
    return {
      userId: employee.id,
      name: employee.name,
      employee,
      departmentText: employeeDepartmentText(employee),
      sourceText: [
        ...(includedByEmployee ? ["人员"] : []),
        ...matchedDepartments.map((department) => department.name),
      ].join(" / "),
      includedByDepartment,
    };
  }).filter(Boolean).sort((left, right) => (
    left.name.localeCompare(right.name, "zh-Hans-CN") || left.userId.localeCompare(right.userId)
  ));
}

function excludedUserIds(items, permissionId = activePermissionId.value) {
  return new Set(rulesFor(SCOPE_EXCLUDED_EMPLOYEE, items, permissionId).map((rule) => rule.targetId));
}

function memberRowsForRules(items, permissionId = activePermissionId.value) {
  const excluded = excludedUserIds(items, permissionId);
  return baseMemberRows(items, permissionId).filter((row) => !excluded.has(row.userId));
}

function excludedRowsForRules(items) {
  return rulesFor(SCOPE_EXCLUDED_EMPLOYEE, items).map((rule) => ({ userId: rule.targetId, name: targetNameForRule(rule) }));
}

function rulesForApi(items = rules.value) {
  return normalizeRules(items).map((rule) => {
    const scopeType = rule.scopeType === SCOPE_DEPARTMENT && rule.includeSubDepartments
      ? SCOPE_DEPARTMENT_WITH_SUB
      : rule.scopeType;
    return {
      permission: rule.permission,
      scopeType,
      targetId: rule.targetId,
      targetName: targetNameForRule(rule),
      sortOrder: rule.sortOrder,
      ...(scopeType === SCOPE_DEPARTMENT_WITH_SUB ? { includeSubDepartments: true } : {}),
    };
  });
}

function serializeRules(items) {
  return JSON.stringify(rulesForApi(items).map((rule) => ({
    permission: rule.permission,
    scopeType: rule.scopeType,
    targetId: rule.targetId,
    targetName: rule.targetName,
    sortOrder: rule.sortOrder,
  })).sort((left, right) => (
    `${left.permission}:${left.scopeType}:${left.targetId}`.localeCompare(
      `${right.permission}:${right.scopeType}:${right.targetId}`,
    )
  )));
}

function sourceDisplayName(rule) {
  return targetNameForRule(rule);
}

function toggleDepartmentExpanded(row) {
  if (!row?.hasChildren) return;
  const next = new Set(expandedDepartmentIds.value);
  if (next.has(row.id)) next.delete(row.id);
  else next.add(row.id);
  expandedDepartmentIds.value = next;
}

function departmentSourceChecked(id) {
  return departmentSourceMap.value.has(id) || forcedDepartmentIds.value.has(id);
}

function makeDepartmentSource(row, includeSubDepartments = false) {
  return {
    permission: activePermissionId.value,
    scopeType: SCOPE_DEPARTMENT,
    targetId: row.id,
    targetName: row.name,
    sortOrder: departmentSources.value.length,
    includeSubDepartments,
  };
}

function removeDescendantDepartmentSources(row, items) {
  const childIds = new Set(departmentById(row.id)?.childIds || []);
  return items.filter((rule) => (
    rule.permission !== activePermissionId.value || rule.scopeType !== SCOPE_DEPARTMENT || !childIds.has(rule.targetId)
  ));
}

function toggleDepartmentSource(row) {
  if (controlsDisabled.value || !row?.id || forcedDepartmentIds.value.has(row.id)) return;
  const existing = departmentSourceMap.value.get(row.id);
  const next = existing
    ? rules.value.filter((rule) => ruleKey(rule) !== ruleKey(existing))
    : [...rules.value, makeDepartmentSource(row)];
  rules.value = normalizeRules(next);
}

function setDepartmentIncludeSubDepartments(row, checked) {
  if (controlsDisabled.value || !row?.id || forcedDepartmentIds.value.has(row.id)) return;
  const existing = departmentSourceMap.value.get(row.id);
  let next = rules.value;
  if (existing) {
    next = next.map((rule) => (
      ruleKey(rule) === ruleKey(existing) ? { ...rule, includeSubDepartments: checked } : rule
    ));
  } else if (checked) {
    next = [...next, makeDepartmentSource(row, true)];
  } else {
    return;
  }
  if (checked) {
    next = removeDescendantDepartmentSources(row, next);
    expandedDepartmentIds.value = new Set([...expandedDepartmentIds.value, row.id]);
  }
  rules.value = normalizeRules(next);
}

function toggleEmployeeSource(row) {
  if (controlsDisabled.value || !row?.id) return;
  const existing = employeeSourceMap.value.get(row.id);
  if (existing) {
    rules.value = normalizeRules(rules.value.filter((rule) => !(
      rule.permission === activePermissionId.value && rule.scopeType === SCOPE_EMPLOYEE && rule.targetId === row.id
    )));
    return;
  }
  const withoutExclusion = rules.value.filter((rule) => !(
    rule.permission === activePermissionId.value && rule.scopeType === SCOPE_EXCLUDED_EMPLOYEE && rule.targetId === row.id
  ));
  rules.value = normalizeRules([
    ...withoutExclusion,
    {
      permission: activePermissionId.value,
      scopeType: SCOPE_EMPLOYEE,
      targetId: row.id,
      targetName: row.name,
      sortOrder: employeeSources.value.length,
      includeSubDepartments: false,
    },
  ]);
}

function removeRule(ruleToRemove) {
  if (controlsDisabled.value) return;
  rules.value = normalizeRules(rules.value.filter((rule) => ruleKey(rule) !== ruleKey(ruleToRemove)));
}

function excludeMember(row) {
  if (controlsDisabled.value) return;
  const withoutDirectAndExistingExclusion = rules.value.filter((rule) => (
    rule.permission !== activePermissionId.value
    || rule.targetId !== row.userId
    || ![SCOPE_EMPLOYEE, SCOPE_EXCLUDED_EMPLOYEE].includes(rule.scopeType)
  ));
  const next = row.includedByDepartment ? [
    ...withoutDirectAndExistingExclusion,
    {
      permission: activePermissionId.value,
      scopeType: SCOPE_EXCLUDED_EMPLOYEE,
      targetId: row.userId,
      targetName: row.name,
      sortOrder: 0,
      includeSubDepartments: false,
    },
  ] : withoutDirectAndExistingExclusion;
  rules.value = normalizeRules(next);
}

function restoreExcludedMember(row) {
  if (controlsDisabled.value) return;
  rules.value = normalizeRules(rules.value.filter((rule) => !(
    rule.permission === activePermissionId.value && rule.scopeType === SCOPE_EXCLUDED_EMPLOYEE && rule.targetId === row.userId
  )));
}

function expandDepartmentPickerDefaults() {
  const next = new Set(departmentTree.value.map((department) => department.id));
  departmentSources.value.forEach((source) => {
    let current = departmentById(source.targetId);
    while (current?.parentId) {
      next.add(current.parentId);
      current = departmentById(current.parentId);
    }
    if (source.includeSubDepartments) next.add(source.targetId);
  });
  expandedDepartmentIds.value = next;
}

function openSourcePicker(scopeType) {
  if (controlsDisabled.value) return;
  sourcePickerTrigger = document.activeElement;
  sourcePicker.open = true;
  sourcePicker.scopeType = scopeType;
  sourcePicker.keyword = "";
  if (scopeType === SCOPE_DEPARTMENT) expandDepartmentPickerDefaults();
  nextTick(() => sourcePickerInput.value?.focus?.());
}

function closeSourcePicker() {
  sourcePicker.open = false;
  const trigger = sourcePickerTrigger;
  sourcePickerTrigger = null;
  nextTick(() => trigger?.focus?.());
}

function handleSourceKeydown(event) {
  if (event.key === "Escape") {
    closeSourcePicker();
    return;
  }
  if (event.key !== "Enter") return;
  const first = sourcePicker.scopeType === SCOPE_DEPARTMENT
    ? sourceDepartmentRows.value[0]
    : sourceEmployeeRows.value[0];
  if (!first) return;
  event.preventDefault();
  if (sourcePicker.scopeType === SCOPE_DEPARTMENT) toggleDepartmentSource(first);
  else toggleEmployeeSource(first);
}

function handleWindowKeydown(event) {
  if (event.key === "Escape" && sourcePicker.open) closeSourcePicker();
}

function syncPermissionToUrl() {
  const url = new URL(window.location.href);
  if (activePermissionId.value === "admin") url.searchParams.delete("settings-permission");
  else url.searchParams.set("settings-permission", activePermissionId.value);
  window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
}

function selectPermission(permissionId) {
  if (saving.value || sourcePicker.open || refreshConfirmOpen.value || !PERMISSION_IDS.has(permissionId)) return;
  activePermissionId.value = permissionId;
  syncPermissionToUrl();
}

function restorePermissionFromUrl() {
  const requested = new URLSearchParams(window.location.search).get("settings-permission") || "admin";
  selectPermission(PERMISSION_IDS.has(requested) ? requested : "admin");
}

function handlePermissionKeydown(event, index) {
  if (!["ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const nextIndex = event.key === "Home" ? 0 : event.key === "End" ? PERMISSIONS.length - 1
    : (index + (event.key === "ArrowDown" ? 1 : -1) + PERMISSIONS.length) % PERMISSIONS.length;
  selectPermission(PERMISSIONS[nextIndex].id);
  nextTick(() => document.getElementById(`order-permission-${activePermissionId.value}`)?.focus());
}

async function loadData() {
  loading.value = true;
  loadFailed.value = false;
  errorMessage.value = "";
  saveSucceeded.value = false;
  try {
    const [permissionData, directoryData] = await Promise.all([
      apiGet("/api/production-order-new/permissions"),
      apiGet("/api/production-order-new/permissions/directory"),
    ]);
    const tree = normalizeDepartmentTree(directoryData?.departments || []);
    departmentTree.value = tree;
    departments.value = flattenDepartments(tree, []);
    employees.value = (Array.isArray(directoryData?.employees) ? directoryData.employees : [])
      .map(normalizeEmployee)
      .filter((employee) => employee.id);
    expandedDepartmentIds.value = new Set(tree.map((department) => department.id));
    revision.value = normalizeId(permissionData?.revision);
    orgRevision.value = normalizeId(directoryData?.orgRevision);
    businessRolePermissionsReady.value = permissionData?.capabilities?.businessRolePermissions === true;
    revisionConflict.value = false;
    rules.value = normalizeRules(permissionData?.items || []);
    snapshot.value = serializeRules(rules.value);
  } catch (error) {
    loadFailed.value = true;
    errorMessage.value = error instanceof Error ? error.message : "权限加载失败";
  } finally {
    loading.value = false;
  }
}

function refreshData() {
  if (saving.value || loading.value) return;
  if (permissionDirty.value) {
    refreshConfirmOpen.value = true;
    emit("confirm-open-change", true);
    return;
  }
  loadData();
}

function cancelRefresh() {
  refreshConfirmOpen.value = false;
  emit("confirm-open-change", false);
}

function discardAndRefresh() {
  refreshConfirmOpen.value = false;
  emit("confirm-open-change", false);
  loadData();
}

async function saveRules() {
  if (!permissionDirty.value || controlsDisabled.value || sourcePicker.open) return;
  saving.value = true;
  errorMessage.value = "";
  saveSucceeded.value = false;
  try {
    const data = await apiPost("/api/production-order-new/permissions", {
      items: rulesForApi(rules.value),
      revision: revision.value,
      orgRevision: orgRevision.value,
      ...(businessRolePermissionsReady.value ? { businessRolePermissions: true } : {}),
    });
    revision.value = normalizeId(data?.revision) || revision.value;
    orgRevision.value = normalizeId(data?.orgRevision) || orgRevision.value;
    rules.value = normalizeRules(
      Array.isArray(data?.items) ? data.items : rulesForApi(rules.value),
    );
    snapshot.value = serializeRules(rules.value);
    saveSucceeded.value = true;
    emit("saved", data);
  } catch (error) {
    revisionConflict.value = error?.status === 409;
    errorMessage.value = error instanceof Error ? error.message : "权限保存失败";
  } finally {
    saving.value = false;
  }
}

watch(permissionDirty, (dirty) => emit("dirty-change", dirty), { immediate: true });
watch(saving, (busy) => emit("busy-change", busy), { immediate: true });

onMounted(() => {
  window.addEventListener("keydown", handleWindowKeydown);
  window.addEventListener("popstate", restorePermissionFromUrl);
  restorePermissionFromUrl();
  loadData();
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleWindowKeydown);
  window.removeEventListener("popstate", restorePermissionFromUrl);
  emit("confirm-open-change", false);
  emit("dirty-change", false);
  emit("busy-change", false);
});

defineExpose({
  hasPendingChanges: () => permissionDirty.value,
  refresh: refreshData,
  discardAndRefresh,
});
</script>

<template>
  <div class="flex h-full min-h-0 w-full flex-col overflow-hidden rounded-md border border-slate-200 bg-white shadow-sm">
    <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 bg-white px-5 py-3">
      <div class="min-w-0">
        <h2 class="truncate text-base font-bold text-slate-900">权限分配</h2>
      </div>
      <button
        type="button"
        class="inline-flex h-8 min-w-[82px] items-center justify-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300"
        :disabled="controlsDisabled || sourcePicker.open || !permissionDirty"
        :aria-busy="saving"
        data-ai-action="production-order.settings.permissions.save"
        @click="saveRules"
      >
        <LoaderCircle v-if="saving" class="h-3.5 w-3.5 animate-spin" />
        {{ saveButtonText }}
      </button>
    </header>

    <div
      v-if="errorMessage"
      class="shrink-0 border-b border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700"
      role="alert"
    >
      {{ errorMessage }}
      <button type="button" class="ml-3 text-blue-600 underline disabled:opacity-50" :disabled="loading || saving" @click="refreshData">重新加载</button>
    </div>

    <div
      v-if="loading"
      class="flex min-h-0 flex-1 items-center justify-center gap-2 bg-slate-50 p-6 text-sm text-slate-500"
      role="status"
    >
      <LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />
      正在加载权限...
    </div>

    <div v-else class="min-h-0 flex-1 overflow-auto bg-slate-50">
      <div class="grid h-full min-h-[520px] min-w-[1120px] grid-cols-[240px_390px_minmax(490px,1fr)] overflow-hidden">
        <aside class="flex min-h-0 flex-col border-r border-slate-200 bg-white">
          <header class="shrink-0 border-b border-slate-100 px-4 py-3">
            <h3 class="text-sm font-bold text-slate-900">权限选择</h3>
          </header>
          <nav class="min-h-0 flex-1 space-y-2 overflow-auto p-3" aria-label="权限选择">
            <button
              v-for="(permission, index) in permissionRows"
              :id="`order-permission-${permission.id}`"
              :key="permission.id"
              type="button"
              class="w-full rounded-md border px-3 py-3 text-left transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-500 disabled:cursor-not-allowed disabled:opacity-50"
              :class="activePermissionId === permission.id ? 'border-blue-300 bg-blue-50 text-blue-700 shadow-sm' : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'"
              :aria-label="permission.label"
              :aria-pressed="activePermissionId === permission.id"
              :disabled="saving || sourcePicker.open || refreshConfirmOpen"
              @click="selectPermission(permission.id)"
              @keydown="handlePermissionKeydown($event, index)"
            >
              <div class="flex items-center justify-between gap-2">
                <div class="flex min-w-0 items-center gap-2">
                  <component :is="permission.icon" class="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span class="truncate text-sm font-bold">{{ permission.label }}</span>
                </div>
                <span class="shrink-0 rounded bg-white px-1.5 py-0.5 text-[11px] font-bold text-slate-500">
                  {{ permission.id !== 'admin' && !businessRolePermissionsReady ? '待启用' : `${permission.memberCount} 人` }}
                </span>
              </div>
              <div class="mt-2 text-xs font-medium leading-5 text-slate-500">{{ permission.note }}</div>
              <div class="mt-1 text-[11px] font-medium text-slate-400">配置来源 {{ permission.sourceCount }}</div>
            </button>
          </nav>
        </aside>

        <section class="flex min-h-0 flex-col border-r border-slate-200 bg-white">
          <header class="shrink-0 border-b border-slate-100 px-4 py-3">
            <h3 class="text-sm font-bold text-slate-900">人员配置</h3>
            <div class="mt-0.5 truncate text-xs font-medium text-slate-400">{{ activePermission.label }}</div>
          </header>
          <div class="min-h-0 flex-1 overflow-auto bg-white">
            <p v-if="!activePermissionSupported" class="border-b border-slate-200 bg-slate-50 px-3 py-3 text-xs leading-5 text-slate-600" role="status">商务、销售权限配置尚未上线，当前仅可预览，暂不能保存。</p>
            <section
              v-for="group in sourceGroups"
              :key="group.id"
              class="border-b border-slate-100"
            >
              <header class="flex items-center justify-between gap-3 bg-slate-50 px-3 py-2.5">
                <div class="flex min-w-0 items-center gap-2 text-sm font-bold text-slate-800">
                  <component :is="group.icon" class="h-4 w-4 shrink-0 text-slate-500" />
                  <span>{{ group.label }}</span>
                </div>
                <button
                  type="button"
                  class="inline-flex h-7 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-40"
                  :aria-label="`添加${group.label}${activePermission.memberLabel}`"
                  :disabled="controlsDisabled"
                  @click.stop="openSourcePicker(group.id)"
                >
                  <Plus class="h-3.5 w-3.5" />
                  添加
                </button>
              </header>
              <div class="min-h-[74px] px-3 py-3">
                <div v-if="group.rows.length" class="flex flex-wrap gap-2">
                  <span
                    v-for="source in group.rows"
                    :key="ruleKey(source)"
                    class="inline-flex min-h-8 max-w-full items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-semibold text-slate-700"
                  >
                    <span class="min-w-0 truncate">{{ sourceDisplayName(source) }}</span>
                    <span
                      v-if="source.scopeType === SCOPE_DEPARTMENT && source.includeSubDepartments"
                      class="shrink-0 rounded-sm border border-amber-300 bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold leading-none text-amber-700"
                    >
                      含下级
                    </span>
                    <button
                      type="button"
                      class="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-sm text-slate-400 hover:bg-rose-50 hover:text-rose-600 disabled:cursor-not-allowed disabled:opacity-40"
                      :aria-label="`移除${sourceDisplayName(source)}`"
                      :disabled="controlsDisabled"
                      @click="removeRule(source)"
                    >
                      <X class="h-3 w-3" />
                    </button>
                  </span>
                </div>
                <div v-else class="py-2 text-sm font-medium text-slate-400">{{ group.empty }}</div>
              </div>
            </section>

            <section v-if="excludedRows.length" class="border-b border-slate-100">
              <header class="flex items-center justify-between bg-slate-50 px-3 py-2.5">
                <div class="text-sm font-bold text-slate-800">已排除人员</div>
                <div class="text-xs font-semibold text-slate-400">{{ excludedRows.length }} 人</div>
              </header>
              <div class="flex flex-wrap gap-2 px-3 py-3">
                <span
                  v-for="row in excludedRows"
                  :key="`excluded:${row.userId}`"
                  class="inline-flex min-h-8 max-w-full items-center gap-2 rounded-md border border-slate-200 bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-400 line-through"
                >
                  <span class="min-w-0 truncate">{{ row.name }}</span>
                  <button
                    type="button"
                    class="inline-flex h-5 shrink-0 items-center justify-center rounded px-1.5 text-blue-600 no-underline hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-40"
                    :aria-label="`恢复${row.name}`"
                    :disabled="controlsDisabled"
                    @click="restoreExcludedMember(row)"
                  >
                    恢复
                  </button>
                </span>
              </div>
            </section>
          </div>
        </section>

        <section class="flex min-h-0 min-w-0 flex-col overflow-hidden bg-white">
          <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
            <div class="flex min-w-0 items-center gap-2">
              <UserRound class="h-4 w-4 shrink-0 text-blue-600" />
              <div class="min-w-0">
                <h3 class="truncate text-sm font-bold text-slate-900">具体人员</h3>
                <div class="mt-0.5 truncate text-xs font-medium text-slate-400">{{ activePermission.label }}</div>
              </div>
            </div>
            <div class="shrink-0 rounded-md bg-slate-100 px-2 py-1 text-xs font-semibold text-slate-500">
              {{ memberRows.length }} 人
            </div>
          </header>
          <div class="min-h-0 flex-1 overflow-auto bg-white">
            <table class="w-full min-w-[540px] table-fixed border-collapse text-sm">
              <caption class="sr-only">{{ activePermission.label }}具体人员</caption>
              <colgroup>
                <col class="w-[145px]" />
                <col />
                <col class="w-[100px]" />
                <col class="w-[90px]" />
              </colgroup>
              <thead class="sticky top-0 z-10 bg-slate-50">
                <tr class="text-xs text-slate-500">
                  <th class="border-b border-slate-200 px-4 py-2 text-left font-semibold">姓名</th>
                  <th class="border-b border-slate-200 px-3 py-2 text-left font-semibold">所在部门</th>
                  <th class="border-b border-slate-200 px-3 py-2 text-left font-semibold">权限来源</th>
                  <th class="border-b border-slate-200 px-3 py-2 text-center font-semibold">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="(row, rowIndex) in memberRows"
                  :key="`member:${row.userId}`"
                  class="transition-colors hover:bg-blue-50/50"
                  :class="rowIndex % 2 === 1 ? 'bg-slate-50/45' : 'bg-white'"
                >
                  <td class="border-b border-slate-100 px-4 py-2">
                    <div class="flex min-w-0 items-center gap-3">
                      <div class="flex h-7 w-7 shrink-0 items-center justify-center overflow-hidden rounded-md bg-blue-50 text-xs font-bold text-blue-700">
                        <img
                          v-if="row.employee.avatarUrl"
                          :src="row.employee.avatarUrl"
                          :alt="row.name"
                          class="h-full w-full object-cover"
                          referrerpolicy="no-referrer"
                        />
                        <span v-else>{{ employeeInitial(row.employee) }}</span>
                      </div>
                      <div class="min-w-0">
                        <div class="truncate text-[14px] font-semibold leading-5 text-slate-900">{{ row.name }}</div>
                        <div class="truncate text-[11px] font-medium text-slate-400">{{ row.userId }}</div>
                      </div>
                    </div>
                  </td>
                  <td class="border-b border-slate-100 px-3 py-2">
                    <div class="truncate text-xs font-medium text-slate-600" :title="row.departmentText">
                      {{ row.departmentText }}
                    </div>
                  </td>
                  <td class="border-b border-slate-100 px-3 py-2">
                    <div class="truncate text-xs font-medium text-slate-500" :title="row.sourceText">
                      {{ row.sourceText || "-" }}
                    </div>
                  </td>
                  <td class="border-b border-slate-100 px-3 py-2 text-center">
                    <button
                      type="button"
                      class="inline-flex h-7 items-center gap-1 rounded-md px-2 text-xs font-medium text-slate-500 hover:bg-rose-50 hover:text-rose-600 disabled:cursor-not-allowed disabled:opacity-40"
                      :aria-label="`排除${row.name}`"
                      :disabled="controlsDisabled"
                      @click="excludeMember(row)"
                    >
                      <UserMinus class="h-3.5 w-3.5" />
                      排除
                    </button>
                  </td>
                </tr>
                <tr v-if="!memberRows.length">
                  <td colspan="4" class="px-3 py-12 text-center text-sm font-medium text-slate-400">暂无人员</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>

    <div
      v-if="sourcePicker.open"
      class="fixed inset-0 z-[170] flex items-center justify-center bg-slate-950/40 p-4"
      v-backdrop-dismiss="closeSourcePicker"
    >
      <div
        class="permission-picker flex max-h-[calc(100dvh-32px)] max-w-[calc(100vw-32px)] flex-col overflow-hidden rounded-md bg-white shadow-xl"
        :class="sourcePicker.scopeType === SCOPE_DEPARTMENT ? 'h-[640px] w-[760px]' : 'h-[560px] w-[560px]'"
        role="dialog"
        aria-modal="true"
        :aria-label="`添加${sourcePicker.scopeType === SCOPE_DEPARTMENT ? '部门' : '人员'}`"
        @click.stop
      >
        <div class="flex items-center justify-between gap-3 border-b border-slate-100 px-4 py-4">
          <h2 class="text-base font-semibold text-slate-900">
            添加{{ sourcePicker.scopeType === SCOPE_DEPARTMENT ? "部门" : "人员" }}
          </h2>
          <button
            type="button"
            class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700"
            aria-label="关闭"
            @click="closeSourcePicker"
          >
            <X class="h-5 w-5" />
          </button>
        </div>

        <div class="border-b border-slate-100 px-4 py-3">
          <div class="flex h-10 items-center gap-2 rounded-md border border-slate-200 bg-white px-3 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100">
            <Search class="h-4 w-4 text-slate-400" />
            <input
              ref="sourcePickerInput"
              v-model.trim="sourcePicker.keyword"
              class="min-w-0 flex-1 border-0 bg-transparent text-sm text-slate-900 outline-none placeholder:text-slate-400"
              :aria-label="sourcePicker.scopeType === SCOPE_DEPARTMENT ? '搜索部门' : '搜索人员'"
              :placeholder="sourcePicker.scopeType === SCOPE_DEPARTMENT ? '搜索部门或者首字母' : '搜索姓名或者首字母'"
              @keydown="handleSourceKeydown"
            />
          </div>
        </div>

        <div v-if="sourcePicker.scopeType === SCOPE_DEPARTMENT" class="min-h-0 flex-1 overflow-auto p-3">
          <div class="permission-department-list flex min-h-full min-w-[560px] flex-col overflow-hidden rounded-md border border-slate-200">
            <div class="grid shrink-0 grid-cols-[minmax(0,1fr)_132px_72px] border-b border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-500">
              <div>部门</div>
              <div class="text-center">包含子部门</div>
              <div class="text-right">人数</div>
            </div>
            <div class="min-h-0 flex-1 overflow-y-auto">
              <div
                v-for="row in sourceDepartmentRows"
                :key="row.id"
                class="grid min-h-10 cursor-pointer grid-cols-[minmax(0,1fr)_132px_72px] items-center gap-2 border-b border-slate-100 px-3 py-2 last:border-b-0 hover:bg-blue-50/50"
                :class="forcedDepartmentIds.has(row.id) ? 'bg-slate-50 text-slate-400' : 'text-slate-700'"
                @click="toggleDepartmentExpanded(row)"
              >
                <div class="flex min-w-0 items-center gap-2" :style="{ paddingLeft: `${row.depth * 18}px` }">
                  <input
                    type="checkbox"
                    class="h-4 w-4 shrink-0 rounded border-slate-300 text-blue-600 focus:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-60"
                    :aria-label="`${row.name}部门`"
                    :checked="departmentSourceChecked(row.id)"
                    :disabled="controlsDisabled || forcedDepartmentIds.has(row.id)"
                    @click.stop
                    @change="toggleDepartmentSource(row)"
                  />
                  <ChevronDown
                    class="h-4 w-4 shrink-0 text-slate-400 transition-transform"
                    :class="[
                      row.hasChildren && row.expanded ? 'rotate-0' : '-rotate-90',
                      row.hasChildren ? '' : 'opacity-0',
                    ]"
                  />
                  <span class="min-w-0 truncate text-sm font-medium">{{ row.name }}</span>
                </div>
                <label class="flex items-center justify-center gap-1.5 text-xs text-slate-500" @click.stop>
                  <input
                    type="checkbox"
                    class="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-60"
                    :aria-label="`${row.name}包含子部门`"
                    :checked="departmentSourceMap.get(row.id)?.includeSubDepartments || false"
                    :disabled="controlsDisabled || forcedDepartmentIds.has(row.id)"
                    @change="setDepartmentIncludeSubDepartments(row, $event.target.checked)"
                  />
                  <span>包含</span>
                </label>
                <div class="text-right text-xs text-slate-400">{{ row.memberCount }}</div>
              </div>
              <div v-if="!sourceDepartmentRows.length" class="px-3 py-8 text-center text-sm text-slate-400">
                无匹配数据
              </div>
            </div>
          </div>
        </div>

        <div v-else class="min-h-0 flex-1 overflow-auto p-3">
          <div class="permission-employee-list flex min-h-full min-w-[420px] flex-col overflow-hidden rounded-md border border-slate-200">
            <div class="grid shrink-0 grid-cols-[minmax(0,1fr)_200px] border-b border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-500">
              <div>人员</div>
              <div class="text-right">部门</div>
            </div>
            <div class="min-h-0 flex-1 overflow-y-auto">
              <div
                v-for="row in sourceEmployeeRows"
                :key="row.id"
                class="grid min-h-12 cursor-pointer grid-cols-[minmax(0,1fr)_200px] items-center gap-3 border-b border-slate-100 px-3 py-2.5 last:border-b-0 hover:bg-blue-50/50"
                :class="row.selected ? 'bg-blue-50 text-blue-700' : 'text-slate-700'"
                @click="toggleEmployeeSource(row)"
              >
                <div class="flex min-w-0 items-center gap-3">
                  <input
                    type="checkbox"
                    class="h-4 w-4 shrink-0 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                    :aria-label="`${row.name}${activePermission.memberLabel}`"
                    :disabled="controlsDisabled"
                    :checked="row.selected"
                    @click.stop
                    @change="toggleEmployeeSource(row)"
                  />
                  <span class="min-w-0 truncate text-sm font-semibold">{{ row.name }}</span>
                </div>
                <div class="truncate text-right text-xs text-slate-400" :title="row.meta">{{ row.meta }}</div>
              </div>
              <div v-if="!sourceEmployeeRows.length" class="px-3 py-8 text-center text-sm text-slate-400">
                无匹配数据
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <UnsavedChangesDialog
      :open="refreshConfirmOpen"
      message="当前权限配置尚未保存，刷新后本次修改不会保留。"
      @cancel="cancelRefresh"
      @confirm="discardAndRefresh"
    />
  </div>
</template>

<style scoped>
@media (max-width: 639px) {
  .permission-picker {
    height: min(720px, calc(100dvh - 24px)) !important;
    max-width: calc(100vw - 24px);
  }
}
</style>
