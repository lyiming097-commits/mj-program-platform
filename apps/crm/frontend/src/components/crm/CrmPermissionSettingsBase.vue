<script setup>
import { matchesEmployeeSearch } from './employee-search.js';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  Building2,
  ChevronDown,
  LoaderCircle,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  UserMinus,
  UserRound,
  UsersRound,
  X,
} from "@lucide/vue";
import CrmSalesOrgManagementBase from "@/components/crm/CrmSalesOrgManagementBase.vue";

const props = defineProps({
  subPage: { type: String, default: "crm-sales-org-management" },
  loadCrmPermissionDirectory: { type: Function, required: true },
  loadCrmPermissions: { type: Function, required: true },
  saveCrmPermissions: { type: Function, required: true },
  loadCrmSalesOrgSettings: { type: Function, required: true },
  loadCrmDepartedMembers: { type: Function, default: null },
  saveCrmSalesOrgSettings: { type: Function, required: true },
  loadCrmRegions: { type: Function, default: null },
  compact: { type: Boolean, default: false },
  desktopPermissions: Boolean,
});
const emit = defineEmits(["dirty-change", "saved", "open-territories"]);

const SCOPE_DEPARTMENT = "department";
const SCOPE_DEPARTMENT_WITH_SUB = "departmentSub";
const SCOPE_EMPLOYEE = "employee";
const SCOPE_EXCLUDED_EMPLOYEE = "excludedEmployee";

const PERMISSION_GROUPS = [
  {
    id: "admin",
    label: "CRM 管理员",
    note: "允许进入 CRM 设置并维护权限。",
  },
  {
    id: "attendance",
    label: "考勤管理",
    note: "允许查看所有业务员拜访与考勤。",
  },
  {
    id: "opportunity",
    label: "商机只读",
    note: "允许只读查看所有商机和产品统计。",
  },
  {
    id: "solution",
    label: "方案人员",
    note: "允许查看并操作本人负责的商机。",
  },
];

const SOURCE_GROUPS = [
  { id: SCOPE_DEPARTMENT, label: "部门", icon: Building2, empty: "未添加部门" },
  { id: SCOPE_EMPLOYEE, label: "人员", icon: UserRound, empty: "未添加人员" },
];

const PERMISSION_RULE_SCOPES = new Set([SCOPE_DEPARTMENT, SCOPE_DEPARTMENT_WITH_SUB, SCOPE_EMPLOYEE, SCOPE_EXCLUDED_EMPLOYEE]);
const PERMISSION_SOURCE_SCOPES = new Set([SCOPE_DEPARTMENT, SCOPE_EMPLOYEE]);

const loading = ref(true);
const saving = ref(false);
const refreshConfirmOpen = ref(false);
const reloadRequired = ref(false);
const memberSearch = ref('');
const errorMessage = ref("");
const saveSucceeded = ref(false);
const departmentTree = ref([]);
const departments = ref([]);
const employees = ref([]);
const rules = ref([]);
let permissionVersions;
const permissionSnapshot = ref("");
const permissionBaselineReady = ref(false);
const salesOrgDirty = ref(false);
const salesOrgRef = ref(null);
const activePermissionId = ref(PERMISSION_GROUPS[0].id);
const expandedDepartmentIds = ref(new Set());
const sourcePickerInput = ref(null);

const sourcePicker = reactive({
  open: false,
  permission: PERMISSION_GROUPS[0].id,
  scopeType: SCOPE_DEPARTMENT,
  keyword: "",
});

const isSalesOrgPage = computed(() => props.subPage === "crm-sales-org-management");
const permissionById = computed(() => new Map(PERMISSION_GROUPS.map((item) => [item.id, item])));
const scopeById = computed(() => new Map(SOURCE_GROUPS.map((item) => [item.id, item])));
const departmentByIdMap = computed(() => new Map(departments.value.map((department) => [department.id, department])));
const employeeByIdMap = computed(() => new Map(employees.value.map((employee) => [employee.id, employee])));
const activePermission = computed(() => permissionById.value.get(activePermissionId.value) || PERMISSION_GROUPS[0]);

const activeSourceGroups = computed(() => SOURCE_GROUPS.map((group) => ({
  ...group,
  rows: rulesFor(activePermissionId.value, group.id),
})));

const activeMemberRows = computed(() => memberRowsForPermission(activePermissionId.value));
const activeExcludedRows = computed(() => excludedMemberRowsForPermission(activePermissionId.value));
function matchingMembers(items) {
  const query = memberSearch.value.trim();
  return props.desktopPermissions && query ? items.filter(row => employeeMatches(row.employee, query.toLowerCase())) : items;
}
const visibleMemberRows = computed(() => matchingMembers(activeMemberRows.value));
const visibleExcludedRows = computed(() => matchingMembers(activeExcludedRows.value));
const permissionDirty = computed(() => (
  permissionBaselineReady.value
  && permissionSnapshot.value !== serializePermissionRules(rules.value)
));
const saveButtonText = computed(() => (saveSucceeded.value && !permissionDirty.value ? "√已保存" : "保存"));
const activeSettingsDirty = computed(() => (
  isSalesOrgPage.value ? salesOrgDirty.value : permissionDirty.value
));
const activeDepartmentSourceMap = computed(() => new Map(
  rulesFor(sourcePicker.permission, SCOPE_DEPARTMENT)
    .map((source) => [String(source.targetId), source]),
));
const activeEmployeeSourceMap = computed(() => new Map(
  rulesFor(sourcePicker.permission, SCOPE_EMPLOYEE)
    .map((source) => [String(source.targetId), source]),
));
const forcedDepartmentSourceIds = computed(() => {
  const forced = new Set();
  rulesFor(sourcePicker.permission, SCOPE_DEPARTMENT).forEach((source) => {
    if (!sourceIncludesSubDepartments(source)) return;
    const department = departmentById(source.targetId);
    (department?.childIds || []).forEach((childId) => forced.add(String(childId)));
  });
  return forced;
});

const filteredDepartmentTree = computed(() => {
  const keyword = sourcePicker.keyword.trim().toLowerCase();
  return filterDepartmentTree(departmentTree.value, keyword);
});

const sourceDepartmentRows = computed(() => flattenSourceDepartmentRows(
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
      meta: departmentName(employee),
      employee,
      selected: employeeSourceChecked(employee.id),
      index,
    }))
    .filter((row) => row.id)
    .filter((row) => !keyword || employeeMatches(row.employee, keyword))
    .sort((left, right) => {
      if (left.selected !== right.selected) return left.selected ? -1 : 1;
      return left.name.localeCompare(right.name, "zh-Hans-CN") || left.index - right.index;
    })
    .slice(0, 160);
});

const filteredSourceChoices = computed(() => (
  sourcePicker.scopeType === SCOPE_DEPARTMENT ? sourceDepartmentRows.value : sourceEmployeeRows.value
));

function normalizeSortOrder(value, fallback = 0) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function normalizeId(value) {
  return String(value || "").trim();
}

function normalizeBoolean(value, fallback = false) {
  if (value === undefined || value === null) return fallback;
  if (typeof value === "boolean") return value;
  const normalized = String(value).trim().toLowerCase();
  if (["1", "true", "yes", "y", "on"].includes(normalized)) return true;
  if (["0", "false", "no", "n", "off"].includes(normalized)) return false;
  return fallback;
}

function ruleKey(permission, scopeType, targetId) {
  return `${permission}:${scopeType}:${targetId}`;
}

function permissionAllowsScope(permission, scopeType) {
  return Boolean(permissionById.value.has(permission) && PERMISSION_RULE_SCOPES.has(scopeType));
}

function collectDepartmentIds(nodes = []) {
  const ids = [];
  nodes.forEach((node) => {
    const id = normalizeId(node?.id ?? node?.deptId ?? node?.dept_id);
    if (id) ids.push(id);
    ids.push(...collectDepartmentIds(Array.isArray(node?.children) ? node.children : []));
  });
  return ids;
}

function normalizeDepartmentTree(nodes = [], depth = 0) {
  return (Array.isArray(nodes) ? nodes : [])
    .map((node) => {
      const id = normalizeId(node?.deptId ?? node?.dept_id ?? node?.id);
      if (!id) return null;
      const children = normalizeDepartmentTree(node?.children || [], depth + 1);
      const name = normalizeId(node?.name) || id;
      const sortOrder = Number(node?.sortOrder ?? node?.sort_order);
      return {
        id,
        deptId: id,
        name,
        pinyinInitials: normalizeId(node?.pinyinInitials ?? node?.pinyin_initials).toLowerCase(),
        departmentPathText: normalizeId(node?.departmentPathText ?? node?.department_path_text),
        depth,
        parentId: normalizeId(node?.parentDeptId ?? node?.parent_dept_id ?? node?.parentId),
        sortOrder: Number.isFinite(sortOrder) ? sortOrder : 0,
        childIds: collectDepartmentIds(children),
        children,
      };
    })
    .filter(Boolean);
}

function flattenDepartments(nodes = [], output = []) {
  nodes.forEach((node) => {
    output.push({
      id: node.id,
      deptId: node.deptId,
      name: node.name,
      pinyinInitials: node.pinyinInitials,
      departmentPathText: node.departmentPathText,
      depth: node.depth,
      parentId: node.parentId,
      sortOrder: node.sortOrder,
      childIds: node.childIds || [],
    });
    flattenDepartments(node.children || [], output);
  });
  return output;
}

function normalizeEmployeeDepartment(item) {
  const id = normalizeId(item?.deptId ?? item?.dept_id ?? item?.id);
  const name = normalizeId(item?.name) || id;
  return id || name ? {
    id,
    name,
    pinyinInitials: normalizeId(item?.pinyinInitials ?? item?.pinyin_initials).toLowerCase(),
    departmentPathText: normalizeId(item?.departmentPathText ?? item?.department_path_text),
  } : null;
}

function normalizeEmployee(item) {
  const id = normalizeId(item?.userId ?? item?.user_id ?? item?.id);
  const departmentsForEmployee = (Array.isArray(item?.departments) ? item.departments : [])
    .map(normalizeEmployeeDepartment)
    .filter(Boolean);
  return {
    pinyin: item?.pinyin || "",
    id,
    userId: id,
    name: normalizeId(item?.name ?? item?.rawName) || id,
    avatarUrl: normalizeId(item?.avatarUrl ?? item?.avatar_url),
    pinyinInitials: normalizeId(item?.pinyinInitials ?? item?.pinyin_initials).toLowerCase(),
    departments: departmentsForEmployee,
  };
}

function normalizeRule(item) {
  const permission = normalizeId(item?.permission);
  const rawScopeType = normalizeId(item?.scopeType ?? item?.scope_type);
  const includeSubDepartments = (
    rawScopeType === SCOPE_DEPARTMENT_WITH_SUB
    || normalizeBoolean(item?.includeSubDepartments ?? item?.include_sub_departments, false)
  );
  const scopeType = rawScopeType === SCOPE_DEPARTMENT_WITH_SUB ? SCOPE_DEPARTMENT : rawScopeType;
  const targetId = normalizeId(item?.targetId ?? item?.target_id);
  return {
    id: item?.id,
    permission,
    scopeType,
    targetId,
    targetName: normalizeId(item?.targetName ?? item?.target_name),
    sortOrder: normalizeSortOrder(item?.sortOrder ?? item?.sort_order, 0),
    includeSubDepartments: scopeType === SCOPE_DEPARTMENT ? includeSubDepartments : false,
  };
}

function departmentById(departmentId) {
  return departmentByIdMap.value.get(normalizeId(departmentId)) || null;
}

function employeeById(employeeId) {
  return employeeByIdMap.value.get(normalizeId(employeeId)) || null;
}

function employeeLabel(employee) {
  return normalizeId(employee?.name) || normalizeId(employee?.id) || "";
}

function departmentName(employee) {
  const names = (employee?.departments || []).map((department) => department.name).filter(Boolean);
  return names.length ? names.join(" / ") : "未分配部门";
}

function employeeInitial(employee) {
  return employeeLabel(employee).slice(0, 1) || "?";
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
  if (!props.compact && matchesEmployeeSearch(keyword, employee)) return true;
  const departmentKeywords = (employee?.departments || [])
    .map((department) => [
      department.name,
      department.id,
      department.pinyinInitials,
      department.departmentPathText,
    ].filter(Boolean).join(" "))
    .join(" ");
  return [
    employee?.name,
    employee?.id,
    employee?.pinyinInitials,
    departmentKeywords,
  ].filter(Boolean).join(" ").toLowerCase().includes(keyword);
}

function filterDepartmentTree(nodes = [], keyword = "") {
  if (!keyword) return nodes;
  return nodes
    .map((node) => {
      const childRows = filterDepartmentTree(node.children || [], keyword);
      if (departmentMatches(node, keyword)) {
        return { ...node, children: node.children || [] };
      }
      if (childRows.length) {
        return { ...node, children: childRows };
      }
      return null;
    })
    .filter(Boolean);
}

function flattenSourceDepartmentRows(nodes = [], depth = 0, forceOpen = false, output = []) {
  nodes.forEach((node) => {
    const hasChildren = Boolean(node.children?.length);
    output.push({
      id: node.id,
      name: node.name,
      department: node,
      depth,
      hasChildren,
      expanded: forceOpen || expandedDepartmentIds.value.has(node.id),
      meta: `${departmentUserCount(node, true)}人`,
    });
    if (hasChildren && (forceOpen || expandedDepartmentIds.value.has(node.id))) {
      flattenSourceDepartmentRows(node.children, depth + 1, forceOpen, output);
    }
  });
  return output;
}

function departmentUserCount(department, includeSubDepartments = false) {
  if (!department?.id) return 0;
  const departmentIds = new Set([
    department.id,
    ...(includeSubDepartments ? (department.childIds || []) : []),
  ].map((item) => normalizeId(item)).filter(Boolean));
  return employees.value.filter((employee) => (
    employeeDepartmentIds(employee).some((departmentId) => departmentIds.has(departmentId))
  )).length;
}

function rulesFor(permission, scopeType) {
  return rules.value
    .filter((rule) => rule.permission === permission && rule.scopeType === scopeType)
    .sort((left, right) => {
      const leftOrder = normalizeSortOrder(left.sortOrder, 0);
      const rightOrder = normalizeSortOrder(right.sortOrder, 0);
      if (leftOrder !== rightOrder) return leftOrder - rightOrder;
      return sourceDisplayName(left).localeCompare(sourceDisplayName(right), "zh-Hans-CN");
    });
}

function sourceRulesForPermission(permission) {
  return rules.value.filter((rule) => rule.permission === permission && PERMISSION_SOURCE_SCOPES.has(rule.scopeType));
}

function selectedCount(permission) {
  return memberRowsForPermission(permission).length;
}

function sourceCount(permission) {
  return sourceRulesForPermission(permission).length;
}

function excludedCount(permission) {
  return excludedMemberRowsForPermission(permission).length;
}

function sourceDisplayName(rule) {
  if (!rule) return "";
  if (rule.scopeType === SCOPE_DEPARTMENT) {
    return departmentById(rule.targetId)?.name || rule.targetName || rule.targetId;
  }
  if (rule.scopeType === SCOPE_EMPLOYEE || rule.scopeType === SCOPE_EXCLUDED_EMPLOYEE) {
    return employeeLabel(employeeById(rule.targetId)) || rule.targetName || rule.targetId;
  }
  return rule.targetName || rule.targetId || "";
}

function departmentCascadeIds(department) {
  if (!department?.id) return [];
  return [department.id, ...(department.childIds || [])]
    .map((item) => normalizeId(item))
    .filter(Boolean);
}

function sourceTypeLabel(type) {
  return scopeById.value.get(type)?.label || type || "";
}

function sourceIncludesSubDepartments(source) {
  return Boolean(source?.includeSubDepartments);
}

function expandDepartmentPickerDefaults() {
  const next = new Set(expandedDepartmentIds.value);
  departmentTree.value.forEach((department) => next.add(department.id));
  rulesFor(sourcePicker.permission, SCOPE_DEPARTMENT).forEach((source) => {
    let current = departmentById(source.targetId);
    while (current?.parentId) {
      next.add(current.parentId);
      current = departmentById(current.parentId);
    }
    if (sourceIncludesSubDepartments(source)) next.add(String(source.targetId));
  });
  expandedDepartmentIds.value = next;
}

function toggleSourceDepartmentExpanded(row) {
  if (!row?.hasChildren) return;
  const next = new Set(expandedDepartmentIds.value);
  if (next.has(row.id)) next.delete(row.id);
  else next.add(row.id);
  expandedDepartmentIds.value = next;
}

function departmentSourceForced(departmentId) {
  return forcedDepartmentSourceIds.value.has(String(departmentId));
}

function departmentSourceChecked(departmentId) {
  const id = String(departmentId || "");
  return activeDepartmentSourceMap.value.has(id) || forcedDepartmentSourceIds.value.has(id);
}

function departmentSourceIncludesChildren(departmentId) {
  const source = activeDepartmentSourceMap.value.get(String(departmentId || ""));
  return Boolean(source && sourceIncludesSubDepartments(source));
}

function makeDepartmentSource(row, includeSubDepartments = false) {
  return {
    permission: sourcePicker.permission,
    scopeType: SCOPE_DEPARTMENT,
    targetId: String(row.id),
    targetName: row.name,
    sortOrder: rulesFor(sourcePicker.permission, SCOPE_DEPARTMENT).length,
    includeSubDepartments: Boolean(includeSubDepartments),
  };
}

function removeDescendantDepartmentSources(permission, row, items = rules.value) {
  const childIds = new Set((departmentById(row.id)?.childIds || []).map((id) => String(id)));
  if (!childIds.size) return items;
  return items.filter((source) => (
    source.permission !== permission
    || source.scopeType !== SCOPE_DEPARTMENT
    || !childIds.has(String(source.targetId))
  ));
}

function toggleDepartmentSource(row) {
  if (!row?.id || departmentSourceForced(row.id)) return;
  const permission = sourcePicker.permission;
  const source = activeDepartmentSourceMap.value.get(String(row.id));
  const nextRules = source
    ? rules.value.filter((item) => !(
      item.permission === permission
      && item.scopeType === SCOPE_DEPARTMENT
      && String(item.targetId) === String(row.id)
    ))
    : [...rules.value, makeDepartmentSource(row, false)];
  rules.value = normalizePermissionRulesForSave(nextRules);
}

function setDepartmentIncludeSubDepartments(row, checked) {
  if (!row?.id || departmentSourceForced(row.id)) return;
  const permission = sourcePicker.permission;
  const source = activeDepartmentSourceMap.value.get(String(row.id));
  let nextRules = [];
  if (source) {
    nextRules = rules.value.map((item) => (
      item.permission === permission
      && item.scopeType === SCOPE_DEPARTMENT
      && String(item.targetId) === String(row.id)
        ? { ...item, includeSubDepartments: Boolean(checked) }
        : item
    ));
  } else if (checked) {
    nextRules = [...rules.value, makeDepartmentSource(row, true)];
  } else {
    return;
  }
  if (checked) {
    nextRules = removeDescendantDepartmentSources(permission, row, nextRules);
    const next = new Set(expandedDepartmentIds.value);
    next.add(String(row.id));
    expandedDepartmentIds.value = next;
  }
  rules.value = normalizePermissionRulesForSave(nextRules);
}

function employeeSourceChecked(employeeId) {
  return activeEmployeeSourceMap.value.has(String(employeeId || ""));
}

function makeEmployeeSource(row) {
  return {
    permission: sourcePicker.permission,
    scopeType: SCOPE_EMPLOYEE,
    targetId: String(row.id),
    targetName: row.name,
    sortOrder: rulesFor(sourcePicker.permission, SCOPE_EMPLOYEE).length,
  };
}

function toggleEmployeeSource(row) {
  if (!row?.id) return;
  const permission = sourcePicker.permission;
  const source = activeEmployeeSourceMap.value.get(String(row.id));
  const nextRules = source
    ? rules.value.filter((item) => !(
      item.permission === permission
      && item.scopeType === SCOPE_EMPLOYEE
      && String(item.targetId) === String(row.id)
    ))
    : [
      ...rules.value.filter((item) => !(
        item.permission === permission
        && item.scopeType === SCOPE_EXCLUDED_EMPLOYEE
        && String(item.targetId) === String(row.id)
      )),
      makeEmployeeSource(row),
    ];
  rules.value = normalizePermissionRulesForSave(nextRules);
}

function openSourcePicker(scopeType) {
  if (!scopeById.value.has(scopeType)) return;
  sourcePicker.open = true;
  sourcePicker.permission = activePermissionId.value;
  sourcePicker.scopeType = scopeType;
  sourcePicker.keyword = "";
  if (scopeType === SCOPE_DEPARTMENT) {
    expandDepartmentPickerDefaults();
  }
  nextTick(() => {
    sourcePickerInput.value?.focus?.();
    sourcePickerInput.value?.select?.();
  });
}

function closeSourcePicker() {
  sourcePicker.open = false;
}

function handleSourceKeydown(event) {
  if (event.key === "Escape") {
    sourcePicker.open = false;
    return;
  }
  if (event.key !== "Enter") return;
  const first = filteredSourceChoices.value[0];
  if (!first) return;
  event.preventDefault();
  if (sourcePicker.scopeType === SCOPE_DEPARTMENT) {
    toggleDepartmentSource(first);
    return;
  }
  toggleEmployeeSource(first);
}

function removeRule(rule) {
  const key = ruleKey(rule.permission, rule.scopeType, rule.targetId);
  rules.value = normalizePermissionRulesForSave(
    rules.value.filter((item) => ruleKey(item.permission, item.scopeType, item.targetId) !== key),
  );
}

function employeeDepartmentIds(employee) {
  return (employee?.departments || []).map((department) => normalizeId(department.id)).filter(Boolean);
}

function employeeDepartmentNamesForIds(employee, departmentIds) {
  const selected = new Set([...departmentIds].map((item) => normalizeId(item)));
  return (employee?.departments || [])
    .filter((department) => selected.has(normalizeId(department.id)))
    .map((department) => department.name)
    .filter(Boolean);
}

function departmentIdsForPermissionSources(permission, items = rules.value) {
  const departmentIds = new Set();
  items
    .filter((rule) => rule.permission === permission && rule.scopeType === SCOPE_DEPARTMENT)
    .forEach((rule) => {
      const department = departmentById(rule.targetId);
      if (!department) {
        const targetId = normalizeId(rule.targetId);
        if (targetId) departmentIds.add(targetId);
        return;
      }
      const ids = sourceIncludesSubDepartments(rule) ? departmentCascadeIds(department) : [department.id];
      ids.forEach((departmentId) => departmentIds.add(departmentId));
    });
  return departmentIds;
}

function departmentIncludedUserIds(permission, items = rules.value) {
  const departmentIds = departmentIdsForPermissionSources(permission, items);
  if (!departmentIds.size) return new Set();
  return new Set(employees.value
    .filter((employee) => employeeDepartmentIds(employee).some((departmentId) => departmentIds.has(departmentId)))
    .map((employee) => employee.id));
}

function memberBaseRowsForPermission(permission, items = rules.value) {
  const employeeRules = items.filter((rule) => rule.permission === permission && rule.scopeType === SCOPE_EMPLOYEE);
  const departmentIds = departmentIdsForPermissionSources(permission, items);
  const directEmployeeIds = new Set(employeeRules.map((rule) => normalizeId(rule.targetId)).filter(Boolean));
  return employees.value
    .map((employee) => {
      const matchedDepartmentNames = employeeDepartmentNamesForIds(employee, departmentIds);
      const includedByDepartment = matchedDepartmentNames.length > 0;
      const includedByEmployee = directEmployeeIds.has(employee.id);
      if (!includedByDepartment && !includedByEmployee) return null;
      const sourceParts = [
        ...(includedByEmployee ? ["人员"] : []),
        ...matchedDepartmentNames,
      ];
      return {
        userId: employee.id,
        name: employee.name,
        employee,
        departmentText: departmentName(employee),
        sourceText: sourceParts.join(" / "),
        includedByDepartment,
        includedByEmployee,
      };
    })
    .filter(Boolean)
    .sort((left, right) => (
      left.name.localeCompare(right.name, "zh-Hans-CN")
      || left.userId.localeCompare(right.userId)
    ));
}

function excludedUserIdsForPermission(permission, items = rules.value) {
  return new Set(items
    .filter((rule) => rule.permission === permission && rule.scopeType === SCOPE_EXCLUDED_EMPLOYEE)
    .map((rule) => normalizeId(rule.targetId))
    .filter(Boolean));
}

function memberRowsForPermission(permission, items = rules.value) {
  const excluded = excludedUserIdsForPermission(permission, items);
  return memberBaseRowsForPermission(permission, items).filter((row) => !excluded.has(row.userId));
}

function excludedMemberRowsForPermission(permission, items = rules.value) {
  const excluded = excludedUserIdsForPermission(permission, items);
  return memberBaseRowsForPermission(permission, items)
    .filter((row) => row.includedByDepartment && excluded.has(row.userId));
}

function excludeMember(row) {
  const permission = activePermissionId.value;
  const userId = normalizeId(row?.userId);
  if (!permission || !userId) return;
  let nextRules = rules.value.filter((rule) => !(
    rule.permission === permission
    && rule.scopeType === SCOPE_EMPLOYEE
    && rule.targetId === userId
  ));
  if (row.includedByDepartment && !nextRules.some((rule) => (
    rule.permission === permission
    && rule.scopeType === SCOPE_EXCLUDED_EMPLOYEE
    && rule.targetId === userId
  ))) {
    const employee = employeeById(userId);
    nextRules = [
      ...nextRules,
      {
        permission,
        scopeType: SCOPE_EXCLUDED_EMPLOYEE,
        targetId: userId,
        targetName: employeeLabel(employee) || row.name,
        sortOrder: 0,
      },
    ];
  }
  rules.value = normalizePermissionRulesForSave(nextRules);
}

function restoreExcludedMember(row) {
  const permission = activePermissionId.value;
  const userId = normalizeId(row?.userId);
  if (!permission || !userId) return;
  rules.value = rules.value.filter((rule) => !(
    rule.permission === permission
    && rule.scopeType === SCOPE_EXCLUDED_EMPLOYEE
    && rule.targetId === userId
  ));
}

function targetNameForRule(rule) {
  if (rule.scopeType === SCOPE_DEPARTMENT) {
    return departmentById(rule.targetId)?.name || rule.targetName || "";
  }
  if (rule.scopeType === SCOPE_EMPLOYEE || rule.scopeType === SCOPE_EXCLUDED_EMPLOYEE) {
    return employeeLabel(employeeById(rule.targetId)) || rule.targetName || "";
  }
  return rule.targetName || "";
}

function normalizePermissionRulesForSave(items = rules.value) {
  const normalized = [];
  const seen = new Set();
  (Array.isArray(items) ? items : []).forEach((item, index) => {
    const rule = normalizeRule(item);
    if (!permissionAllowsScope(rule.permission, rule.scopeType) || !rule.targetId) return;
    const key = ruleKey(rule.permission, rule.scopeType, rule.targetId);
    if (seen.has(key)) return;
    seen.add(key);
    normalized.push({
      permission: rule.permission,
      scopeType: rule.scopeType,
      targetId: rule.targetId,
      targetName: targetNameForRule(rule),
      sortOrder: normalizeSortOrder(rule.sortOrder, index),
      includeSubDepartments: rule.scopeType === SCOPE_DEPARTMENT && sourceIncludesSubDepartments(rule),
    });
  });
  const departmentUserIdsByPermission = new Map(PERMISSION_GROUPS.map((permission) => [
    permission.id,
    departmentIncludedUserIds(permission.id, normalized),
  ]));
  return normalized.filter((rule) => (
    rule.scopeType !== SCOPE_EXCLUDED_EMPLOYEE
    || departmentUserIdsByPermission.get(rule.permission)?.has(rule.targetId)
  ));
}

function permissionRulesForApi(items = rules.value) {
  return normalizePermissionRulesForSave(items).map((rule) => {
    const scopeType = (
      rule.scopeType === SCOPE_DEPARTMENT && sourceIncludesSubDepartments(rule)
        ? SCOPE_DEPARTMENT_WITH_SUB
        : rule.scopeType
    );
    return {
      permission: rule.permission,
      scopeType,
      targetId: rule.targetId,
      targetName: rule.targetName,
      sortOrder: rule.sortOrder,
      ...(scopeType === SCOPE_DEPARTMENT_WITH_SUB ? { includeSubDepartments: true } : {}),
    };
  });
}

function serializePermissionRules(items = rules.value) {
  return JSON.stringify(
    permissionRulesForApi(items)
      .map((rule) => ({
        permission: rule.permission,
        scopeType: rule.scopeType,
        targetId: rule.targetId,
        targetName: rule.targetName,
        sortOrder: normalizeSortOrder(rule.sortOrder, 0),
      }))
      .sort((left, right) => (
        `${left.permission}:${left.scopeType}:${left.targetId}`.localeCompare(
          `${right.permission}:${right.scopeType}:${right.targetId}`,
        )
      )),
  );
}

function handleSalesOrgDirtyChange(dirty) {
  salesOrgDirty.value = Boolean(dirty);
}

function selectPermission(permissionId) {
  if (!permissionById.value.has(permissionId)) return;
  activePermissionId.value = permissionId;
  memberSearch.value = '';
  closeSourcePicker();
}

function applyDirectory(directory) {
  const tree = normalizeDepartmentTree(directory.departments || []);
  departmentTree.value = tree;
  departments.value = flattenDepartments(tree, []);
  employees.value = (directory.employees || [])
    .map(normalizeEmployee)
    .filter((employee) => employee.id);
  expandedDepartmentIds.value = new Set(tree.map((department) => department.id));
}

async function loadDirectory({ forceRefresh = false } = {}) {
  const directory = await props.loadCrmPermissionDirectory(forceRefresh ? { refresh: 1 } : {});
  if (!props.desktopPermissions) applyDirectory(directory);
  return directory;
}

async function loadData({ forceDirectoryRefresh = false } = {}) {
  loading.value = true;
  errorMessage.value = "";
  saveSucceeded.value = false;
  try {
    const [permissionData, directory] = await Promise.all([
      props.loadCrmPermissions(),
      loadDirectory({ forceRefresh: forceDirectoryRefresh }),
    ]);
    if (props.desktopPermissions) {
      applyDirectory(directory);
      permissionVersions = {
        revision: String(permissionData.revision ?? ''),
        orgRevision: String(directory.orgRevision ?? ''),
      };
    }
    rules.value = normalizePermissionRulesForSave(
      (permissionData.items || [])
        .map(normalizeRule)
        .filter((rule) => permissionAllowsScope(rule.permission, rule.scopeType)),
    );
    permissionSnapshot.value = serializePermissionRules(rules.value);
    permissionBaselineReady.value = true;
    reloadRequired.value = false;
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "CRM 权限加载失败";
    if (props.desktopPermissions) reloadRequired.value = true;
  } finally {
    loading.value = false;
  }
}

async function refreshData() {
  if (props.desktopPermissions && permissionDirty.value) {
    refreshConfirmOpen.value = true;
    return;
  }
  await loadData({ forceDirectoryRefresh: true });
}

async function reloadAfterDiscard() {
  refreshConfirmOpen.value = false;
  await loadData({ forceDirectoryRefresh: true });
}

async function saveRules() {
  if (props.desktopPermissions && (saving.value || loading.value || reloadRequired.value || !permissionDirty.value)) return;
  saving.value = true;
  errorMessage.value = "";
  saveSucceeded.value = false;
  try {
    const validRules = permissionRulesForApi(rules.value);
    const data = await props.saveCrmPermissions(validRules, permissionVersions);
    if (props.desktopPermissions) {
      permissionVersions = {
        revision: String(data.revision ?? ''),
        orgRevision: String(data.orgRevision ?? permissionVersions.orgRevision),
      };
    }
    rules.value = normalizePermissionRulesForSave(
      (data.items || [])
        .map(normalizeRule)
        .filter((rule) => permissionAllowsScope(rule.permission, rule.scopeType)),
    );
    permissionSnapshot.value = serializePermissionRules(rules.value);
    permissionBaselineReady.value = true;
    saveSucceeded.value = true;
    if (props.desktopPermissions) emit('saved');
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "CRM 权限保存失败";
    if (props.desktopPermissions && Number(error?.status) === 409) reloadRequired.value = true;
  } finally {
    saving.value = false;
  }
}

watch(
  () => props.subPage,
  (subPage) => {
    if (subPage !== "crm-sales-org-management" && loading.value) {
      loadData();
    }
  },
);

watch(activeSettingsDirty, (dirty) => {
  if (!isSalesOrgPage.value && dirty) saveSucceeded.value = false;
  emit("dirty-change", dirty);
}, { immediate: true });

onMounted(() => {
  if (!isSalesOrgPage.value) {
    loadData();
  }
});

onBeforeUnmount(() => {
  emit("dirty-change", false);
});
defineExpose({
  isBusy: () => isSalesOrgPage.value ? Boolean(salesOrgRef.value?.isBusy?.()) : props.desktopPermissions && saving.value,
  hasPendingChanges: () => isSalesOrgPage.value
    ? Boolean(salesOrgRef.value?.hasPendingChanges?.())
    : activeSettingsDirty.value,
});
</script>

<template>
  <CrmSalesOrgManagementBase
    v-if="isSalesOrgPage"
    ref="salesOrgRef"
    :compact="compact"
    :load-crm-permission-directory="loadCrmPermissionDirectory"
    :load-crm-sales-org-settings="loadCrmSalesOrgSettings"
    :load-crm-departed-members="loadCrmDepartedMembers"
    :save-crm-sales-org-settings="saveCrmSalesOrgSettings"
    :load-crm-regions="loadCrmRegions"
    @dirty-change="handleSalesOrgDirtyChange"
    @open-territories="emit('open-territories', $event)"
    @saved="emit('saved')"
  />

  <div v-else class="mx-auto flex min-h-full w-full max-w-7xl flex-col gap-4" :class="{ 'px-0 pb-6': compact, 'desktop-permission': desktopPermissions }"
    :inert="desktopPermissions && refreshConfirmOpen || undefined" :aria-busy="desktopPermissions ? loading || saving : undefined">
    <div class="permission-toolbar flex flex-wrap items-start justify-between gap-3">
      <div class="min-w-0">
        <h2 class="truncate text-lg font-semibold text-slate-900">{{ desktopPermissions ? '权限设置' : 'CRM 权限分配' }}</h2>
      </div>
      <div class="permission-toolbar-actions flex shrink-0 items-center gap-2">
        <span v-if="desktopPermissions && permissionDirty" class="text-xs text-amber-700" role="status">有未保存的修改</span>
        <button
          type="button"
          class="inline-flex h-9 items-center gap-2 rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-60"
          :disabled="loading || saving"
          @click="refreshData"
        >
          <RefreshCw class="h-4 w-4" />
          刷新
        </button>
        <button
          type="button"
          class="permission-primary inline-flex h-9 items-center gap-2 rounded-md bg-blue-600 px-4 text-sm font-medium text-white hover:bg-blue-700 disabled:bg-blue-300"
          :disabled="loading || saving || !permissionDirty || desktopPermissions && reloadRequired"
          @click="saveRules"
        >
          <LoaderCircle v-if="saving" class="h-4 w-4 animate-spin" />
          {{ desktopPermissions ? (saving ? '保存中…' : '保存') : saveButtonText }}
        </button>
      </div>
    </div>

    <div v-if="errorMessage" class="rounded-md border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700" :role="desktopPermissions ? 'alert' : undefined">
      {{ errorMessage }}
      <span v-if="desktopPermissions && reloadRequired"> 请刷新并核对最新权限后再保存。</span>
    </div>

    <div v-if="loading" class="rounded-md border border-slate-200 bg-white p-6 text-sm text-slate-500">
      正在加载 CRM 权限...
    </div>

    <div v-else class="permission-layout grid min-h-[620px] gap-4 lg:grid-cols-[300px_minmax(0,1fr)]" :inert="desktopPermissions && saving || undefined">
      <section class="permission-roles flex min-h-0 flex-col rounded-md border border-slate-200 bg-white shadow-sm" :aria-label="desktopPermissions ? '权限项' : undefined">
        <div class="border-b border-slate-100 px-4 py-3">
          <div class="flex items-center gap-2">
            <ShieldCheck class="permission-accent h-4 w-4 text-blue-600" />
            <h3 class="text-sm font-semibold text-slate-900">权限项</h3>
          </div>
        </div>
        <div class="min-h-0 flex-1 overflow-auto p-3">
          <button
            v-for="permission in PERMISSION_GROUPS"
            :key="permission.id"
            type="button"
            class="mb-2 flex w-full items-start gap-3 rounded-md border px-3 py-3 text-left transition last:mb-0"
            :class="activePermissionId === permission.id ? 'border-blue-200 bg-blue-50 shadow-sm' : 'border-transparent bg-white hover:bg-slate-50'"
            :aria-pressed="desktopPermissions ? activePermissionId === permission.id : undefined"
            @click="selectPermission(permission.id)"
          >
            <span
              class="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md"
              :class="activePermissionId === permission.id ? 'bg-blue-600 text-white' : 'bg-slate-100 text-slate-500'"
            >
              <UsersRound class="h-4 w-4" />
            </span>
            <span class="min-w-0 flex-1">
              <span class="block truncate text-sm font-semibold" :class="activePermissionId === permission.id ? 'text-blue-900' : 'text-slate-800'">
                {{ permission.label }}
              </span>
              <span class="mt-1 block text-xs leading-5 text-slate-500">{{ permission.note }}</span>
              <span class="mt-2 flex items-center gap-2 text-xs text-slate-400">
                <span>{{ selectedCount(permission.id) }} 人</span>
                <span>{{ sourceCount(permission.id) }} 来源</span>
                <span v-if="excludedCount(permission.id)">{{ excludedCount(permission.id) }} 排除</span>
              </span>
            </span>
          </button>
        </div>
      </section>

      <section class="permission-selection flex min-h-0 flex-col rounded-md border border-slate-200 bg-white shadow-sm">
        <div class="permission-selection-header flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 px-4 py-3">
          <div class="min-w-0">
            <div class="flex items-center gap-2">
              <UsersRound class="permission-accent h-4 w-4 text-blue-600" />
              <h3 class="truncate text-sm font-semibold text-slate-900">{{ activePermission.label }}</h3>
            </div>
            <p class="mt-1 text-xs text-slate-500">
              {{ activeMemberRows.length }} 人有效 · {{ activeExcludedRows.length }} 人已排除
            </p>
          </div>
          <div class="flex items-center gap-2 rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-500">
            <ShieldCheck class="h-3.5 w-3.5" />
            <span>{{ sourceCount(activePermissionId) }} 个来源</span>
          </div>
        </div>

        <div class="permission-sources grid gap-3 border-b border-slate-100 p-4 xl:grid-cols-2">
          <h3 v-if="desktopPermissions" class="permission-column-title">授权来源</h3>
          <div
            v-for="group in activeSourceGroups"
            :key="group.id"
            class="rounded-md border border-slate-200 bg-white"
          >
            <div class="flex items-center justify-between gap-3 border-b border-slate-100 bg-slate-50 px-3 py-2">
              <div class="flex min-w-0 items-center gap-2">
                <component :is="group.icon" class="h-4 w-4 shrink-0 text-slate-500" />
                <span class="text-sm font-semibold text-slate-800">{{ group.label }}</span>
              </div>
              <button
                type="button"
                data-crm-permission-floating
                :aria-label="desktopPermissions ? `添加${group.label}` : undefined"
                class="permission-primary inline-flex h-7 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-medium text-white hover:bg-blue-700"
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
                  :key="ruleKey(source.permission, source.scopeType, source.targetId)"
                  class="inline-flex h-8 max-w-[260px] items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5 text-xs font-medium text-slate-700"
                >
                  <span class="min-w-0 truncate">{{ sourceDisplayName(source) }}</span>
                  <span
                    v-if="source.scopeType === SCOPE_DEPARTMENT && sourceIncludesSubDepartments(source)"
                    class="shrink-0 rounded-sm border border-amber-300 bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold leading-none text-amber-700"
                  >
                    含下级
                  </span>
                  <button
                    type="button"
                    :aria-label="desktopPermissions ? `移除${sourceDisplayName(source)}` : undefined"
                    class="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-sm text-slate-400 hover:bg-red-50 hover:text-red-500"
                    @click="removeRule(source)"
                  >
                    <X class="h-3 w-3" />
                  </button>
                </span>
              </div>
              <div v-else class="flex h-10 items-center text-sm text-slate-400">
                {{ group.empty }}
              </div>
            </div>
          </div>
        </div>

        <div class="permission-members min-h-0 flex-1 overflow-auto">
          <div v-if="desktopPermissions" class="permission-members-toolbar">
            <h3>生效预览</h3>
            <label class="permission-member-search" aria-label="搜索生效人员">
              <Search :size="14" aria-hidden="true" />
              <input v-model="memberSearch" type="search" aria-label="搜索姓名、部门或拼音" placeholder="搜索姓名、部门或拼音" />
            </label>
          </div>
          <div class="permission-member-scroll">
          <table v-if="visibleMemberRows.length || visibleExcludedRows.length" class="w-full min-w-[760px] table-fixed border-collapse text-sm"
            :aria-label="desktopPermissions ? '生效和排除人员' : undefined">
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
              <tr
                v-for="row in visibleMemberRows"
                :key="`${activePermissionId}:member:${row.userId}`"
                class="hover:bg-slate-50"
              >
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
                    {{ desktopPermissions ? '排除' : '踢掉' }}
                  </button>
                </td>
              </tr>
              <tr
                v-for="row in visibleExcludedRows"
                :key="`${activePermissionId}:excluded:${row.userId}`"
                class="bg-slate-50 text-slate-400"
              >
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
            {{ desktopPermissions && memberSearch.trim() ? '没有匹配人员' : '暂无权限成员' }}
          </div>
          </div>
        </div>
      </section>
    </div>

    <div
      v-if="sourcePicker.open"
      class="fixed inset-0 z-[170] flex items-center justify-center bg-slate-950/40 p-4"
      v-backdrop-dismiss="() => { sourcePicker.open = false }"
    >
      <div
        data-sales-org-floating
        class="flex max-h-[calc(100vh-72px)] max-w-[calc(100vw-32px)] flex-col rounded-md bg-white shadow-xl"
        :class="sourcePicker.scopeType === SCOPE_DEPARTMENT ? 'h-[640px] w-[760px]' : 'h-[560px] w-[560px]'"
        @click.stop
      >
        <div class="flex items-center justify-between gap-3 border-b border-slate-100 px-4 py-4">
          <div>
            <div class="text-base font-semibold text-slate-900">添加{{ sourceTypeLabel(sourcePicker.scopeType) }}</div>
          </div>
          <button type="button" class="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700" @click="sourcePicker.open = false">
            <X class="h-5 w-5" />
          </button>
        </div>
        <div class="border-b border-slate-100 px-4 py-3">
          <div class="flex h-10 items-center gap-2 rounded-md border border-slate-200 bg-white px-3">
            <Search class="h-4 w-4 text-slate-400" />
            <input
              ref="sourcePickerInput"
              v-model.trim="sourcePicker.keyword"
              class="min-w-0 flex-1 border-0 bg-transparent text-sm outline-none"
              :placeholder="sourcePicker.scopeType === SCOPE_DEPARTMENT ? '搜索部门或者首字母' : '搜索姓名或者首字母'"
              @keydown="handleSourceKeydown"
            />
          </div>
        </div>
        <div v-if="sourcePicker.scopeType === SCOPE_DEPARTMENT" class="flex min-h-0 flex-1 p-3">
          <div class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-md border border-slate-200">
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
                :class="departmentSourceForced(row.id) ? 'bg-slate-50 text-slate-400' : 'text-slate-700'"
                @click="toggleSourceDepartmentExpanded(row)"
              >
                <div class="flex min-w-0 items-center gap-2" :style="{ paddingLeft: `${Number(row.depth || 0) * 18}px` }">
                  <input
                    type="checkbox"
                    class="h-4 w-4 shrink-0 rounded border-slate-300 text-blue-600 focus:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-60"
                    :checked="departmentSourceChecked(row.id)"
                    :disabled="departmentSourceForced(row.id)"
                    @click.stop
                    @change="toggleDepartmentSource(row)"
                  />
                  <ChevronDown
                    class="h-4 w-4 shrink-0 text-slate-400 transition-transform"
                    :class="[
                      row.hasChildren && expandedDepartmentIds.has(row.id) ? 'rotate-0' : '-rotate-90',
                      row.hasChildren ? '' : 'opacity-0',
                    ]"
                  />
                  <span class="min-w-0 truncate text-sm font-medium">{{ row.name }}</span>
                </div>
                <label class="flex items-center justify-center gap-1.5 text-xs text-slate-500" @click.stop>
                  <input
                    type="checkbox"
                    class="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-60"
                    :checked="departmentSourceIncludesChildren(row.id)"
                    :disabled="departmentSourceForced(row.id)"
                    @change="setDepartmentIncludeSubDepartments(row, $event.target.checked)"
                  />
                  <span>包含</span>
                </label>
                <div class="truncate text-right text-xs text-slate-400">{{ row.meta }}</div>
              </div>
              <div v-if="!sourceDepartmentRows.length" class="px-3 py-8 text-center text-sm text-slate-400">
                无匹配数据
              </div>
            </div>
          </div>
        </div>
        <div v-else class="flex min-h-0 flex-1 p-3">
          <div class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-md border border-slate-200">
            <div class="grid shrink-0 grid-cols-[minmax(0,1fr)_220px] border-b border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-500">
              <div>人员</div>
              <div class="text-right">部门</div>
            </div>
            <div class="min-h-0 flex-1 overflow-y-auto">
              <div
                v-for="row in sourceEmployeeRows"
                :key="row.id"
                class="grid min-h-12 cursor-pointer grid-cols-[minmax(0,1fr)_220px] items-center gap-3 border-b border-slate-100 px-3 py-2.5 last:border-b-0 hover:bg-blue-50/50"
                :class="row.selected ? 'bg-blue-50 text-blue-700' : 'text-slate-700'"
                @click="toggleEmployeeSource(row)"
              >
                <div class="flex min-w-0 items-center gap-3.5">
                  <input
                    type="checkbox"
                    class="h-4 w-4 shrink-0 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                    :checked="employeeSourceChecked(row.id)"
                    @click.stop
                    @change="toggleEmployeeSource(row)"
                  />
                  <span class="min-w-0">
                    <span class="block truncate text-[15px] font-semibold leading-5">{{ row.name }}</span>
                  </span>
                </div>
                <div class="truncate text-right text-xs text-slate-400">{{ row.meta }}</div>
              </div>
              <div v-if="!sourceEmployeeRows.length" class="px-3 py-8 text-center text-sm text-slate-400">
                无匹配数据
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
    <PlatformUnsavedChangesDialog v-if="desktopPermissions" :open="refreshConfirmOpen" @cancel="refreshConfirmOpen = false" @confirm="reloadAfterDiscard" />
  </div>
</template>

<style scoped>
.desktop-permission {
  --permission-border: var(--mj-border, #e2e8f0);
  --permission-accent: #527262;
  --permission-accent-hover: #425f51;
  --permission-accent-ink: #274c3d;
  --permission-selected-surface: #e6efe9;
  --permission-selected-border: #8cae9a;
  height: 100%; min-height: 0; max-width: none; gap: 10px;
}
.desktop-permission .permission-primary { background-color: var(--permission-accent); }
.desktop-permission .permission-primary:hover:not(:disabled) { background-color: var(--permission-accent-hover); }
.desktop-permission .permission-primary:disabled { background-color: var(--permission-selected-surface); color: var(--permission-accent); }
.desktop-permission .permission-accent { color: var(--permission-accent); }
.desktop-permission .permission-roles button[aria-pressed='true'] { background-color: var(--permission-selected-surface); border-color: var(--permission-selected-border); }
.desktop-permission .permission-roles button[aria-pressed='true'] > span:first-child { background-color: var(--permission-accent); }
.desktop-permission .permission-roles button[aria-pressed='true'] > span:nth-child(2) > span:first-child { color: var(--permission-accent-ink); }
.desktop-permission input[type='checkbox'] { accent-color: var(--permission-accent); }
.desktop-permission .permission-toolbar { align-items: center; min-height: 44px; padding: 5px 10px 5px 12px; border: 1px solid var(--permission-border); border-radius: 8px; background: white; }
.desktop-permission .permission-toolbar h2 { font-size: 14px; }
.desktop-permission .permission-toolbar-actions button { height: 30px; padding-inline: 8px; font-size: 13px; }
.desktop-permission .permission-layout { grid-template-columns: minmax(155px, .75fr) minmax(170px, .85fr) minmax(0, 3fr); grid-template-rows: auto minmax(0, 1fr); flex: 1; gap: 10px; min-height: 0; }
.desktop-permission .permission-roles { grid-column: 1; grid-row: 1 / -1; min-width: 0; }
.desktop-permission .permission-roles button { align-items: center; gap: 6px; padding: 8px; }
.desktop-permission .permission-roles button > span:first-child { width: 24px; height: 24px; }
.desktop-permission .permission-selection { display: contents; }
.desktop-permission .permission-selection-header { grid-column: 2 / -1; grid-row: 1; align-items: center; min-width: 0; border: 1px solid var(--permission-border); border-radius: 8px; padding: 8px 10px; background: white; }
.desktop-permission .permission-sources, .desktop-permission .permission-members { min-width: 0; min-height: 0; border: 1px solid var(--permission-border); border-radius: 8px; background: white; }
.desktop-permission .permission-sources { grid-column: 2; grid-row: 2; display: flex; flex-direction: column; overflow: auto; padding: 8px; }
.desktop-permission .permission-column-title, .desktop-permission .permission-members-toolbar h3 { color: #0f172a; font-size: 13px; font-weight: 600; }
.desktop-permission .permission-column-title { padding: 3px 3px 0; }
.desktop-permission .permission-members { grid-column: 3; grid-row: 2; display: flex; flex-direction: column; overflow: hidden; }
.desktop-permission .permission-members-toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 5px; padding: 6px 8px 6px 10px; border-bottom: 1px solid var(--permission-border); }
.desktop-permission .permission-member-search { display: flex; align-items: center; gap: 5px; min-width: 0; width: min(240px, 100%); height: 30px; padding-inline: 7px; color: #64748b; border: 1px solid var(--permission-border); border-radius: 6px; }
.desktop-permission .permission-member-search:focus-within { border-color: var(--permission-accent); }
.desktop-permission .permission-member-search input { min-width: 0; flex: 1; font-size: 12px; color: #0f172a; outline: none; }
.permission-member-scroll { display: contents; }
.desktop-permission .permission-member-scroll { display: block; flex: 1; overflow: auto; min-height: 0; }
.desktop-permission table { min-width: 430px; font-size: 13px; }
.desktop-permission table :is(th, td) { padding: 5px 8px; }
.desktop-permission table :is(th, td):is(:nth-last-child(1), :nth-last-child(2)) { padding-inline: 2px; white-space: nowrap; }
.desktop-permission table td:first-child div { gap: 5px; }
.desktop-permission table td:first-child div div { width: 24px; height: 24px; }
</style>
