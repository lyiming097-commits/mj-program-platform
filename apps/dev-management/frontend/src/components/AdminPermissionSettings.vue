<script setup>
import { computed, nextTick, onActivated, onDeactivated, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  Building2,
  ChevronDown,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  UserMinus,
  UserRound,
  UsersRound,
  X,
} from "@lucide/vue";

import { apiGet, apiPost } from "@/api";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { APP_CAPABILITIES, hasAppCapability } from "@/access";
import VersionMainPermissionSettings from "./VersionMainPermissionSettings.vue";
import PermissionEmployeePicker from "./PermissionEmployeePicker.vue";
import PermissionEmployeeSources from "./PermissionEmployeeSources.vue";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import DevManagementLoadingState from "@/components/DevManagementLoadingState.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { useDevManagementReferenceData } from "@/data/useDevManagementReferenceData";

const props = defineProps({ session: { type: Object, default: null }, initialItem: { type: String, default: "" } });
const emit = defineEmits(["dirty-change", "confirm-open-change", "saved", "item-change"]);
const MAIN_ITEM = "main-permissions";
const canManageApp = computed(() => hasAppCapability(props.session, APP_CAPABILITIES.PERMISSION_MANAGE));
const mainAllowed = computed(() => props.session?.canUseSystemAdmin === true || Object.values(props.session?.versionMainAccess || {}).some(flags => flags.manage));
const mainRef = ref(null);
const mainDirty = ref(false);
const mainBusy = ref(false);
let pendingLeave = null;
let generation = 0;
let activated = true;
let disposed = false;

const { loadMetadata, options } = useDevManagementReferenceData();
const PERMISSIONS = computed(() => {
  const items = canManageApp.value ? options.permissionRoles.map((permission) => ({
  id: permission.value,
  label: permission.label,
  note: permission.note || "",
  assignable: permission.assignable !== false,
  source: permission.source || "permissionRules",
})) : [];
  const participantIndex = items.findIndex(item => item.id === "project_participant");
  items.splice(participantIndex < 0 ? items.length : participantIndex + 1, 0, { id: MAIN_ITEM, label: "版本主干读写权限", note: "统一维护产品档案默认主干、资料夹、资料区及各项读写名单。", assignable: false, source: "versionMainPermissions" });
  return items;
});
const PERMISSION_IDS = computed(() => new Set(PERMISSIONS.value.map((permission) => permission.id)));
const ASSIGNABLE_PERMISSION_IDS = computed(() => new Set(
  PERMISSIONS.value.filter((permission) => permission.assignable).map((permission) => permission.id),
));
const SCOPE_DEPARTMENT = "department";
const SCOPE_DEPARTMENT_WITH_SUB = "departmentSub";
const SCOPE_EMPLOYEE = "employee";
const SCOPE_EXCLUDED_EMPLOYEE = "excludedEmployee";
const scopeLabels = computed(() => new Map(
  options.permissionScopeTypes.map((scope) => [scope.value, scope.label]),
));
const VALID_SCOPES = computed(() => new Set(options.permissionScopeTypes.map((scope) => (
  scope.value === SCOPE_DEPARTMENT_WITH_SUB ? SCOPE_DEPARTMENT : scope.value
))));

const loading = ref(false);
const initialLoadComplete = ref(!canManageApp.value);
const initialLoading = computed(() => !initialLoadComplete.value);
const saving = ref(false);
const errorMessage = ref("");
const saveSucceeded = ref(false);
const departmentTree = ref([]);
const departments = ref([]);
const employees = ref([]);
const rules = ref([]);
const revision = ref("");
const orgRevision = ref("");
const snapshot = ref("[]");
const expandedDepartmentIds = ref(new Set());
const sourcePickerInput = ref(null);
const refreshConfirmOpen = ref(false);
const selectedPermissionId = ref(props.initialItem || (canManageApp.value ? "" : MAIN_ITEM));
const mainSelected = computed(() => selectedPermissionId.value === MAIN_ITEM);
const mainVisited = ref(mainSelected.value);
const combinedDirty = computed(() => permissionDirty.value || mainDirty.value);
const combinedBusy = computed(() => loading.value || saving.value || mainBusy.value);
watch(mainSelected, value => { if (value) mainVisited.value = true; });
watch(() => props.initialItem, value => { if (value && PERMISSION_IDS.value.has(value)) selectedPermissionId.value = value; });

const sourcePicker = reactive({
  open: false,
  scopeType: SCOPE_DEPARTMENT,
  keyword: "",
});

const activePermission = computed(() => (
  PERMISSIONS.value.find((permission) => permission.id === selectedPermissionId.value) || PERMISSIONS.value[0] || null
));
const activePermissionAssignable = computed(() => Boolean(activePermission.value?.assignable));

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
const sourceGroups = computed(() => [
  { id: SCOPE_DEPARTMENT, label: scopeLabels.value.get(SCOPE_DEPARTMENT) || "", icon: Building2, empty: "未添加部门" },
  { id: SCOPE_EMPLOYEE, label: scopeLabels.value.get(SCOPE_EMPLOYEE) || "", icon: UserRound, empty: "未添加人员" },
].map((group) => ({
  ...group,
  rows: rulesFor(group.id),
})));
const memberRows = computed(() => memberRowsForRules(rules.value));
const excludedRows = computed(() => excludedRowsForRules(rules.value));
const sourceTotal = computed(() => departmentSources.value.length + employeeSources.value.length);
const permissionDirty = computed(() => (
  !loading.value && snapshot.value !== serializeRules(rules.value)
));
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
    pinyin: normalizeId(item?.pinyin),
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
    if (!ASSIGNABLE_PERMISSION_IDS.value.has(rule.permission) || !VALID_SCOPES.value.has(rule.scopeType) || !rule.targetId) return;
    const key = ruleKey(rule);
    if (seen.has(key)) return;
    seen.add(key);
    normalized.push({
      ...rule,
      targetName: targetNameForRule(rule),
      includeSubDepartments: rule.scopeType === SCOPE_DEPARTMENT && rule.includeSubDepartments,
    });
  });

  return normalized.filter((rule) => (
    rule.scopeType !== SCOPE_EXCLUDED_EMPLOYEE
    || departmentIncludedUserIds(normalized, rule.permission).has(rule.targetId)
  ));
}

function rulesFor(scopeType, items = rules.value, permissionId = selectedPermissionId.value) {
  return items
    .filter((rule) => rule.permission === permissionId && rule.scopeType === scopeType)
    .sort((left, right) => (
      left.sortOrder - right.sortOrder
      || targetNameForRule(left).localeCompare(targetNameForRule(right), "zh-Hans-CN")
    ));
}

function departmentIdsForRules(items, permissionId = selectedPermissionId.value) {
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

function departmentIncludedUserIds(items, permissionId = selectedPermissionId.value) {
  const departmentIds = departmentIdsForRules(items, permissionId);
  return new Set(employees.value
    .filter((employee) => employeeDepartmentIds(employee).some((id) => departmentIds.has(id)))
    .map((employee) => employee.id));
}

function baseMemberRows(items, permissionId = selectedPermissionId.value) {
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

function excludedUserIds(items, permissionId = selectedPermissionId.value) {
  return new Set(rulesFor(SCOPE_EXCLUDED_EMPLOYEE, items, permissionId).map((rule) => rule.targetId));
}

function memberRowsForRules(items, permissionId = selectedPermissionId.value) {
  const excluded = excludedUserIds(items, permissionId);
  return baseMemberRows(items, permissionId).filter((row) => !excluded.has(row.userId));
}

function excludedRowsForRules(items, permissionId = selectedPermissionId.value) {
  const excluded = excludedUserIds(items, permissionId);
  return baseMemberRows(items, permissionId).filter((row) => row.includedByDepartment && excluded.has(row.userId));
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

function roleSummary(permissionId) {
  const roleRules = rules.value.filter((rule) => rule.permission === permissionId);
  return {
    members: memberRowsForRules(rules.value, permissionId).length,
    sources: roleRules.filter((rule) => [SCOPE_DEPARTMENT, SCOPE_EMPLOYEE].includes(rule.scopeType)).length,
    excluded: excludedRowsForRules(rules.value, permissionId).length,
  };
}

function selectPermission(permissionId) {
  if (combinedBusy.value || !PERMISSION_IDS.value.has(permissionId)) return;
  selectedPermissionId.value = permissionId;
  emit("item-change", permissionId);
  closeSourcePicker();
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
    permission: selectedPermissionId.value,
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
    rule.permission !== selectedPermissionId.value
    || rule.scopeType !== SCOPE_DEPARTMENT
    || !childIds.has(rule.targetId)
  ));
}

function toggleDepartmentSource(row) {
  if (!activePermissionAssignable.value || !row?.id || forcedDepartmentIds.value.has(row.id)) return;
  const existing = departmentSourceMap.value.get(row.id);
  const next = existing
    ? rules.value.filter((rule) => ruleKey(rule) !== ruleKey(existing))
    : [...rules.value, makeDepartmentSource(row)];
  rules.value = normalizeRules(next);
}

function setDepartmentIncludeSubDepartments(row, checked) {
  if (!activePermissionAssignable.value || !row?.id || forcedDepartmentIds.value.has(row.id)) return;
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
  if (!activePermissionAssignable.value || !row?.id) return;
  const existing = employeeSourceMap.value.get(row.id);
  if (existing) {
    rules.value = normalizeRules(rules.value.filter((rule) => !(
      rule.permission === selectedPermissionId.value
      && rule.scopeType === SCOPE_EMPLOYEE
      && rule.targetId === row.id
    )));
    return;
  }
  const withoutExclusion = rules.value.filter((rule) => !(
    rule.permission === selectedPermissionId.value
    && rule.scopeType === SCOPE_EXCLUDED_EMPLOYEE
    && rule.targetId === row.id
  ));
  rules.value = normalizeRules([
    ...withoutExclusion,
    {
      permission: selectedPermissionId.value,
      scopeType: SCOPE_EMPLOYEE,
      targetId: row.id,
      targetName: row.name,
      sortOrder: employeeSources.value.length,
      includeSubDepartments: false,
    },
  ]);
}

function removeRule(ruleToRemove) {
  if (!activePermissionAssignable.value) return;
  rules.value = normalizeRules(rules.value.filter((rule) => ruleKey(rule) !== ruleKey(ruleToRemove)));
}

function excludeMember(row) {
  if (!activePermissionAssignable.value) return;
  const withoutDirectAndExistingExclusion = rules.value.filter((rule) => (
    rule.permission !== selectedPermissionId.value
    || (
      !(rule.scopeType === SCOPE_EMPLOYEE && rule.targetId === row.userId)
      && !(rule.scopeType === SCOPE_EXCLUDED_EMPLOYEE && rule.targetId === row.userId)
    )
  ));
  const next = row.includedByDepartment ? [
    ...withoutDirectAndExistingExclusion,
    {
      permission: selectedPermissionId.value,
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
  if (!activePermissionAssignable.value) return;
  rules.value = normalizeRules(rules.value.filter((rule) => !(
    rule.permission === selectedPermissionId.value
    && rule.scopeType === SCOPE_EXCLUDED_EMPLOYEE
    && rule.targetId === row.userId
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
  if (!activePermissionAssignable.value) return;
  sourcePicker.open = true;
  sourcePicker.scopeType = scopeType;
  sourcePicker.keyword = "";
  if (scopeType === SCOPE_DEPARTMENT) expandDepartmentPickerDefaults();
  nextTick(() => sourcePickerInput.value?.focus?.());
}

function closeSourcePicker() {
  sourcePicker.open = false;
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
  if (event.key !== "Escape" || event.defaultPrevented || !sourcePicker.open) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  closeSourcePicker();
}

async function loadData() {
  if (!canManageApp.value) return;
  const token = ++generation;
  const execute = async () => {
    loading.value = true;
    errorMessage.value = "";
    saveSucceeded.value = false;
    const [permissionResult, directoryResult, metadataResult] = await Promise.allSettled([
      apiGet("/api/dev-management/permissions"),
      apiGet("/api/dev-management/permissions/directory"),
      loadMetadata(),
    ]);
    try {
      if (permissionResult.status === "rejected") throw permissionResult.reason;
      if (directoryResult.status === "rejected") throw directoryResult.reason;
      if (metadataResult.status === "rejected") throw metadataResult.reason;
      if (disposed || !activated || token !== generation || !canManageApp.value) return;
      const permissionData = permissionResult.value;
      const directoryData = directoryResult.value;
      if (!PERMISSION_IDS.value.has(selectedPermissionId.value)) {
        selectedPermissionId.value = PERMISSIONS.value[0]?.id || "";
      }
      const tree = normalizeDepartmentTree(directoryData?.departments || []);
      departmentTree.value = tree;
      departments.value = flattenDepartments(tree, []);
      employees.value = (Array.isArray(directoryData?.employees) ? directoryData.employees : [])
        .map(normalizeEmployee)
        .filter((employee) => employee.id);
      expandedDepartmentIds.value = new Set(tree.map((department) => department.id));
      revision.value = normalizeId(permissionData?.revision);
      orgRevision.value = normalizeId(directoryData?.orgRevision);
      rules.value = normalizeRules(permissionData?.items || []);
      snapshot.value = serializeRules(rules.value);
    } catch (error) {
      if (disposed || !activated || token !== generation) return;
      errorMessage.value = error instanceof Error ? error.message : "权限加载失败";
    } finally {
      if (!disposed && token === generation) { loading.value = false; initialLoadComplete.value = true; }
    }
  };

  return execute();
}

function refreshData() {
  requestLeave(() => { if (mainSelected.value) mainRef.value?.refresh(); else void loadData(); });
}

function requestLeave(action) {
  if (combinedBusy.value || refreshConfirmOpen.value) return false;
  closeSourcePicker();
  mainRef.value?.closePicker();
  if (!combinedDirty.value) { closeSourcePicker(); action(); return true; }
  pendingLeave = action;
  refreshConfirmOpen.value = true;
  emit("confirm-open-change", true);
  return true;
}

function cancelRefresh() {
  pendingLeave = null;
  refreshConfirmOpen.value = false;
  emit("confirm-open-change", false);
}

function discardAndRefresh() {
  const action = pendingLeave;
  pendingLeave = null;
  rules.value = normalizeRules(snapshot.value ? JSON.parse(snapshot.value) : []);
  mainRef.value?.discardChanges();
  closeSourcePicker();
  refreshConfirmOpen.value = false;
  emit("confirm-open-change", false);
  action?.();
}

async function saveRules() {
  if (!permissionDirty.value || saving.value || !activePermissionAssignable.value) return;
  saving.value = true;
  errorMessage.value = "";
  saveSucceeded.value = false;
  try {
    const data = await apiPost("/api/dev-management/permissions", {
      items: rulesForApi(rules.value),
      revision: revision.value,
      orgRevision: orgRevision.value,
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
    errorMessage.value = error instanceof Error ? error.message : "权限保存失败";
  } finally {
    saving.value = false;
  }
}

watch(combinedDirty, (dirty) => emit("dirty-change", dirty), { immediate: true });
watch(mainAllowed, allowed => { if (!allowed) { mainDirty.value = false; mainBusy.value = false; } });
watch(canManageApp, allowed => {
  if (!allowed) { generation++; loading.value = false; rules.value = []; snapshot.value = "[]"; departments.value = []; employees.value = []; closeSourcePicker(); initialLoadComplete.value = true; selectedPermissionId.value = MAIN_ITEM; }
  else if (activated) void loadData();
});

onActivated(() => { activated = true; if (canManageApp.value && !initialLoadComplete.value && !loading.value) void loadData(); });
onDeactivated(() => { activated = false; generation++; loading.value = false; closeSourcePicker(); });

defineExpose({
  hasPendingChanges: () => combinedDirty.value || combinedBusy.value,
  requestLeave,
  refresh: loadData,
  busy: combinedBusy,
});
onMounted(() => {
  window.addEventListener("keydown", handleWindowKeydown);

  if (canManageApp.value) void loadData();
});

onBeforeUnmount(() => {
  disposed = true; generation++;
  window.removeEventListener("keydown", handleWindowKeydown);

  emit("confirm-open-change", false);
  emit("dirty-change", false);
});
</script>

<template>
  <div class="permission-page flex min-h-0 w-full flex-col gap-4" :aria-busy="combinedBusy">
    <span v-if="loading && initialLoadComplete" class="sr-only" role="status" aria-live="polite">权限数据更新中</span>
    <div  class="flex flex-wrap items-start justify-between gap-3" :inert="initialLoading">
      <h1 class="pd-permission-page-title truncate">权限分配</h1>
      <div class="flex shrink-0 items-center gap-2">
        <button
          type="button"
          class="inline-flex h-9 items-center gap-2 rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
          :disabled="combinedBusy"
          @click="refreshData"
        >
          <RefreshCw class="h-4 w-4" />
          刷新
        </button>
        <button
          v-if="!mainSelected && activePermissionAssignable"
          type="button"
          class="inline-flex h-9 min-w-[82px] items-center justify-center gap-2 rounded-md bg-blue-600 px-4 text-sm font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300"
          :disabled="combinedBusy || !permissionDirty"
          @click="saveRules"
        >
          {{ saveButtonText }}
        </button>
      </div>
    </div>

    <div
      v-if="errorMessage"
      class="rounded-md border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700"
      role="alert"
    >
      {{ errorMessage }}
    </div>

    <DevManagementLoadingState :active="initialLoading" label="正在加载权限..." />

    <div v-if="!initialLoading" class="permission-layout grid min-h-0 gap-4" :inert="loading || saving">
      <section  class="flex min-h-0 flex-col rounded-md border border-slate-200 bg-white shadow-sm">
        <div class="border-b border-slate-100 px-4 py-3">
          <div class="flex items-center gap-2">
            <ShieldCheck class="h-4 w-4 text-blue-600" />
            <h2 class="text-sm font-semibold text-slate-900">权限项</h2>
          </div>
        </div>
        <div class="grid min-h-0 flex-1 content-start gap-2 overflow-auto p-3">
          <button
            v-for="permission in PERMISSIONS"
            :key="permission.id"
            type="button"
            class="flex w-full items-start gap-3 rounded-md border px-3 py-3 text-left transition-colors"
            :class="selectedPermissionId === permission.id
              ? 'border-blue-200 bg-blue-50 shadow-sm'
              : 'border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50'"
            @click="selectPermission(permission.id)"
            :aria-pressed="selectedPermissionId === permission.id"
            :disabled="combinedBusy"
          >
            <span
              class="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md"
              :class="selectedPermissionId === permission.id ? 'bg-blue-600 text-white' : 'bg-slate-100 text-slate-500'"
            >
              <UsersRound class="h-4 w-4" />
            </span>
            <span class="min-w-0 flex-1">
              <span
                class="block truncate text-sm font-semibold"
                :class="selectedPermissionId === permission.id ? 'text-blue-900' : 'text-slate-800'"
              >{{ permission.label }}</span>
              <span class="mt-1 block text-xs leading-5 text-slate-500">{{ permission.note }}</span>
              <span class="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-400">
                <template v-if="permission.assignable">
                  <span>{{ roleSummary(permission.id).members }} 人</span>
                  <span>{{ roleSummary(permission.id).sources }} 来源</span>
                  <span v-if="roleSummary(permission.id).excluded">{{ roleSummary(permission.id).excluded }} 排除</span>
                </template>
                <span v-else>{{ permission.id === MAIN_ITEM ? '独立配置权限' : '由项目成员关系或任务指派产生' }}</span>
              </span>
            </span>
          </button>
        </div>
      </section>

      <VersionMainPermissionSettings v-if="mainVisited && mainAllowed" v-show="mainSelected" ref="mainRef" :session="session" :embedded="true" :active="mainSelected" :suspended="refreshConfirmOpen"
        @dirty-change="mainDirty = $event" @busy-change="mainBusy = $event" @confirm-open-change="$emit('confirm-open-change', $event)" @saved="$emit('saved')" />
      <section v-if="mainSelected && !mainAllowed" class="rounded-md border border-slate-200 bg-white p-4 text-sm text-slate-500">版本主干读写权限仅由系统管理员和统一主干权限管理员配置。</section>
      <section v-show="!mainSelected" class="flex min-h-0 flex-col overflow-hidden rounded-md border border-slate-200 bg-white shadow-sm">
        <div class="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 px-4 py-3">
          <div class="min-w-0">
            <div class="flex items-center gap-2">
              <UsersRound class="h-4 w-4 text-blue-600" />
              <h2 class="truncate text-sm font-semibold text-slate-900">{{ activePermission?.label || "权限项不可用" }}</h2>
            </div>
            <p class="mt-1 text-xs text-slate-500">
              {{ activePermissionAssignable
                ? `${memberRows.length} 人有效 · ${excludedRows.length} 人已排除`
                : "项目负责人和项目成员自动获得该权限" }}
            </p>
          </div>
          <div v-if="activePermissionAssignable" class="flex items-center gap-2 rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-500">
            <ShieldCheck class="h-3.5 w-3.5" />
            <span>{{ sourceTotal }} 个来源</span>
          </div>
          <div v-else class="flex items-center gap-2 rounded-md bg-blue-50 px-2 py-1 text-xs font-medium text-blue-700">
            <UsersRound class="h-3.5 w-3.5" />
            <span>动态权限</span>
          </div>
        </div>

        <template v-if="activePermissionAssignable">
        <div class="grid gap-3 border-b border-slate-100 p-4 xl:grid-cols-2">
          <template v-for="group in sourceGroups" :key="group.id">
          <PermissionEmployeeSources v-if="group.id === SCOPE_EMPLOYEE" :label="group.label" :employees="employees" :ids="employeeSources.map(source => source.targetId)" :disabled="loading || saving" @add="openSourcePicker(SCOPE_EMPLOYEE)" @remove="removeRule(employeeSourceMap.get($event))" />
          <div v-else
            class="overflow-hidden rounded-md border border-slate-200 bg-white"
          >
            <div class="flex items-center justify-between gap-3 border-b border-slate-100 bg-slate-50 px-3 py-2">
              <div class="flex min-w-0 items-center gap-2">
                <component :is="group.icon" class="h-4 w-4 shrink-0 text-slate-500" />
                <span class="text-sm font-semibold text-slate-800">{{ group.label }}</span>
              </div>
              <button
                type="button"
                class="inline-flex h-7 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-medium text-white hover:bg-blue-700"
                @click.stop="openSourcePicker(group.id)"
              >
                <Plus class="h-3.5 w-3.5" />
                添加
              </button>
            </div>
            <div class="min-h-[64px] p-3">
              <div v-if="group.rows.length" class="flex flex-wrap gap-2">
                <span
                  v-for="source in group.rows"
                  :key="ruleKey(source)"
                  class="inline-flex h-8 max-w-full items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5 text-xs font-medium text-slate-700"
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
                    class="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-sm text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                    :aria-label="`移除${sourceDisplayName(source)}`"
                    @click="removeRule(source)"
                  >
                    <X class="h-3 w-3" />
                  </button>
                </span>
              </div>
              <div v-else class="flex h-10 items-center text-sm text-slate-400">{{ group.empty }}</div>
            </div>
          </div>
          </template>
        </div>

        <div class="min-h-0 flex-1 overflow-auto">
          <table v-if="memberRows.length || excludedRows.length" class="w-full min-w-[720px] table-fixed border-collapse text-sm">
            <colgroup>
              <col style="width: 24%" />
              <col style="width: 30%" />
              <col style="width: 26%" />
              <col style="width: 10%" />
              <col style="width: 10%" />
            </colgroup>
            <thead class="sticky top-0 z-20 bg-slate-50">
              <tr class="text-left text-xs text-slate-500">
                <th class="border-b border-slate-200 px-4 py-2 font-semibold">姓名</th>
                <th class="border-b border-slate-200 px-4 py-2 font-semibold">所在部门</th>
                <th class="border-b border-slate-200 px-4 py-2 font-semibold">权限来源</th>
                <th class="border-b border-slate-200 px-4 py-2 text-center font-semibold">状态</th>
                <th class="border-b border-slate-200 px-4 py-2 text-center font-semibold">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in memberRows" :key="`member:${row.userId}`" class="hover:bg-slate-50">
                <td class="border-b border-slate-100 px-4 py-3">
                  <div class="flex min-w-0 items-center gap-3">
                    <div class="flex h-8 w-8 shrink-0 items-center justify-center overflow-hidden rounded-md bg-blue-50 text-xs font-semibold text-blue-700">
                      <img
                        v-if="row.employee.avatarUrl"
                        :src="row.employee.avatarUrl"
                        :alt="row.name"
                        class="h-full w-full object-cover"
                        referrerpolicy="no-referrer"
                      />
                      <span v-else>{{ employeeInitial(row.employee) }}</span>
                    </div>
                    <span class="min-w-0 truncate font-medium text-slate-900">{{ row.name }}</span>
                  </div>
                </td>
                <td class="border-b border-slate-100 px-4 py-3 text-slate-500">
                  <div class="truncate" :title="row.departmentText">{{ row.departmentText }}</div>
                </td>
                <td class="border-b border-slate-100 px-4 py-3 text-slate-500">
                  <div class="truncate" :title="row.sourceText">{{ row.sourceText || "-" }}</div>
                </td>
                <td class="border-b border-slate-100 px-4 py-3 text-center">
                  <span class="rounded-md bg-emerald-50 px-2 py-1 text-xs font-medium text-emerald-700">有效</span>
                </td>
                <td class="border-b border-slate-100 px-4 py-3 text-center">
                  <button
                    type="button"
                    class="inline-flex h-7 items-center gap-1 rounded-md px-2 text-xs font-medium text-slate-500 hover:bg-rose-50 hover:text-rose-600"
                    @click="excludeMember(row)"
                  >
                    <UserMinus class="h-3.5 w-3.5" />
                    排除
                  </button>
                </td>
              </tr>

              <tr v-for="row in excludedRows" :key="`excluded:${row.userId}`" class="bg-slate-50 text-slate-400">
                <td class="border-b border-slate-100 px-4 py-3">
                  <div class="flex min-w-0 items-center gap-3">
                    <div class="flex h-8 w-8 shrink-0 items-center justify-center overflow-hidden rounded-md bg-slate-100 text-xs font-semibold text-slate-400">
                      <img
                        v-if="row.employee.avatarUrl"
                        :src="row.employee.avatarUrl"
                        :alt="row.name"
                        class="h-full w-full object-cover opacity-50"
                        referrerpolicy="no-referrer"
                      />
                      <span v-else>{{ employeeInitial(row.employee) }}</span>
                    </div>
                    <span class="min-w-0 truncate font-medium line-through">{{ row.name }}</span>
                  </div>
                </td>
                <td class="border-b border-slate-100 px-4 py-3">
                  <div class="truncate" :title="row.departmentText">{{ row.departmentText }}</div>
                </td>
                <td class="border-b border-slate-100 px-4 py-3">
                  <div class="truncate" :title="row.sourceText">{{ row.sourceText || "-" }}</div>
                </td>
                <td class="border-b border-slate-100 px-4 py-3 text-center">
                  <span class="rounded-md bg-slate-200 px-2 py-1 text-xs font-medium text-slate-500">已排除</span>
                </td>
                <td class="border-b border-slate-100 px-4 py-3 text-center">
                  <button
                    type="button"
                    class="inline-flex h-7 items-center rounded-md px-2 text-xs font-medium text-blue-600 hover:bg-blue-50"
                    @click="restoreExcludedMember(row)"
                  >
                    恢复
                  </button>
                </td>
              </tr>
            </tbody>
          </table>

          <div v-else class="flex h-full min-h-[220px] items-center justify-center text-sm text-slate-400">
            暂无权限成员
          </div>
        </div>
        </template>

        <div v-else class="flex min-h-[260px] flex-1 items-center justify-center p-6">
          <div class="max-w-lg rounded-md border border-blue-100 bg-blue-50 px-5 py-4 text-sm leading-6 text-blue-900">
            <strong class="block font-semibold">项目参与者无需在此分配</strong>
            <p class="mt-1 text-blue-700">项目负责人和参与者拥有参与项目内的全部管理权限，可在项目详情中维护成员。被指派未删除任务的员工及按现有规则继承范围的部门主管也拥有对应项目权限，任务完成后仍保留；最后一个任务被改派、清空或删除后重新计算，其他已有授权不受影响。任务指派不会写入手动成员名单，也不授予其他项目或系统配置权限。</p>
          </div>
        </div>
      </section>
    </div>

    <DevManagementLayerTransition kind="dialog">
      <div
      v-if="sourcePicker.open && (sourcePicker.scopeType === SCOPE_DEPARTMENT)"
      v-backdrop-dismiss="closeSourcePicker"
      class="dev-management-modal-layer fixed inset-0 z-[170] flex items-center justify-center bg-slate-950/40 p-4"
    >
      <div
        class="permission-picker flex max-h-[calc(100dvh-32px)] max-w-[calc(var(--platform-layout-width)-32px)] flex-col overflow-hidden rounded-md bg-white shadow-xl"
        :class="sourcePicker.scopeType === SCOPE_DEPARTMENT ? 'h-[640px] w-[760px]' : 'h-[560px] w-[560px]'"
        role="dialog"
        aria-modal="true"
        :aria-label="`添加${sourcePicker.scopeType === SCOPE_DEPARTMENT ? '部门' : '人员'}`"
        data-dev-management-layer-panel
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
                    :checked="departmentSourceChecked(row.id)"
                    :disabled="forcedDepartmentIds.has(row.id)"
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
                    :checked="departmentSourceMap.get(row.id)?.includeSubDepartments"
                    :disabled="forcedDepartmentIds.has(row.id)"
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
            <div class="grid shrink-0 grid-cols-[minmax(0,1fr)_200px] border-b border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-500"><div>人员</div><div class="text-right">部门</div></div>
            <div class="min-h-0 flex-1 overflow-y-auto">
              <div v-for="row in sourceEmployeeRows" :key="row.id" class="grid min-h-12 cursor-pointer grid-cols-[minmax(0,1fr)_200px] items-center gap-3 border-b border-slate-100 px-3 py-2.5 last:border-b-0 hover:bg-blue-50/50" :class="row.selected ? 'bg-blue-50 text-blue-700' : 'text-slate-700'" @click="toggleEmployeeSource(row)">
                <div class="flex min-w-0 items-center gap-3"><input type="checkbox" class="h-4 w-4 shrink-0 rounded border-slate-300 text-blue-600 focus:ring-blue-500" :checked="row.selected" @click.stop @change="toggleEmployeeSource(row)" /><span class="min-w-0 truncate text-sm font-semibold">{{ row.name }}</span></div>
                <div class="truncate text-right text-xs text-slate-400" :title="row.meta">{{ row.meta }}</div>
              </div>
              <div v-if="!sourceEmployeeRows.length" class="px-3 py-8 text-center text-sm text-slate-400">无匹配数据</div>
            </div>
          </div>
        </div>
      </div>
      </div>
    </DevManagementLayerTransition>
    <PermissionEmployeePicker :open="sourcePicker.open && sourcePicker.scopeType === SCOPE_EMPLOYEE" :employees="employees" :selected="employeeSources.map(source => source.targetId)" :disabled="saving || loading" @toggle="toggleEmployeeSource" @close="closeSourcePicker" />

    <UnsavedChangesDialog
      :open="refreshConfirmOpen"
      message="当前权限配置尚未保存，继续后本次修改不会保留。"
      fallback-focus-selector=".permission-page button[aria-pressed='true']"
      @cancel="cancelRefresh"
      @confirm="discardAndRefresh"
    />
  </div>
</template>

<style scoped>
.pd-permission-page-title {
  margin: 0;
  color: var(--pd-page-title-color);
  font-family: var(--pd-title-font-family);
  font-size: var(--pd-page-title-size);
  font-weight: var(--pd-page-title-weight);
  line-height: var(--pd-page-title-line-height);
  letter-spacing: 0;
}

.permission-page {
  min-height: 100%;
}

.permission-layout {
  grid-template-columns: minmax(0, 1fr);
}

.permission-page {
    height: 100%;
    min-height: 0;
    overflow: hidden;
  }

.permission-layout {
    grid-template-columns: clamp(260px, 22%, 320px) minmax(0, 1fr);
    min-height: 0;
    flex: 1 1 auto;
    overflow: hidden;
  }
</style>
