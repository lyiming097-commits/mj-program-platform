<script setup>
import { matchesEmployeeSearch } from './employee-search.js';
import { CRM_SALES_GRADES as CRM_ORG_SALES_GRADES, CRM_SALES_GRADE_BADGES as CRM_ORG_SALES_GRADE_BADGES } from './sales-grades.js';
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import CrmDepartedMembers from "./CrmDepartedMembers_web.vue";
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';
import { loadRegionDirectory, regionDirectory, matchesRegion } from './region-directory.js';
import {
  Building2,
  ChevronDown,
  Layers3,
  LoaderCircle,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Trash2,
  UserRound,
  UsersRound,
  X,
} from "@lucide/vue";

const props = defineProps({
  loadCrmPermissionDirectory: { type: Function, required: true },
  loadCrmSalesOrgSettings: { type: Function, required: true },
  loadCrmDepartedMembers: { type: Function, default: null },
  saveCrmSalesOrgSettings: { type: Function, required: true },
  loadCrmRegions: { type: Function, default: null },
  compact: { type: Boolean, default: false },
});
const emit = defineEmits(["dirty-change", "saved", "open-territories"]);

const CRM_ORG_SOURCE_TYPES = [
  { id: "department", label: "部门", icon: Building2, empty: "未添加部门" },
  { id: "employee", label: "人员", icon: UserRound, empty: "未添加人员" },
];
const CRM_ORG_MEMBER_LEVELS = ["组长", "副组长", "组员"];
const CRM_ORG_MEMBER_LEVEL_BADGES = {
  组长: "border-blue-200 bg-blue-50 text-blue-700",
  副组长: "border-amber-200 bg-amber-50 text-amber-700",
  组员: "border-emerald-200 bg-emerald-50 text-emerald-700",
};
const CRM_ORG_DEFAULT_MEMBER_LEVEL = "组员";
const CRM_ORG_MEMBER_LEVEL_ORDER = {
  组长: 0,
  副组长: 1,
  组员: 2,
};
const CRM_ORG_UNASSIGNED_REGION_ID = "crm-region-unassigned";
const CRM_ORG_UNASSIGNED_DEPARTMENT_ID = "crm-dept-unassigned";
const CRM_ORG_UNASSIGNED_DEPARTMENT_NAME = "未分配部门";
const CRM_ORG_OTHER_REGION_ID = "crm-region-other";
const CRM_ORG_OTHER_DEPARTMENT_ID = "crm-dept-other";
const DEPARTED_VIEW_ID = "departed-members-view";
const SALES_ORG_FLOATING_SELECTOR = "[data-sales-org-floating]";

const loading = ref(true);
const saving = ref(false);
const editing = ref(false);
const managementScope = ref(null);
const globalManagement = computed(() => props.compact || !managementScope.value || managementScope.value.isAdmin);
const memberCandidateIds = computed(() => new Set(managementScope.value?.memberCandidateIds || []));
const hasManagementAccess = computed(() => !managementScope.value || managementScope.value.canManage);
const canEdit = computed(() => hasManagementAccess.value && (props.compact || (editing.value && !saving.value && !loading.value)));
function managesRegion(region) {
  return globalManagement.value || managementScope.value?.regionIds?.includes(region?.id);
}
const savedDraftSnapshot = ref("[]");
const discardOpen = ref(false);
const editButton = ref(null);
const errorMessage = ref("");
const saveSucceeded = ref(false);
const departments = ref([]);
const departmentTree = ref([]);
const employees = ref([]);
const crmRegionDrafts = ref([]);
const settingsSnapshot = ref("");
const settingsBaselineReady = ref(false);
const activeRegionId = ref("");
const activeDepartmentId = ref("");
const viewingDeparted = computed(() => !props.compact && activeRegionId.value === DEPARTED_VIEW_ID);
const visibleRegions = computed(() => crmRegionDrafts.value.filter(region => props.compact
  || !isOtherRegion(region) || region.departments.some(dept => activeMembersForDepartment(dept).length || dept.sources.length)));
function displayRegionName(region) {
  return !props.compact && isOtherRegion(region) ? "其他在职成员" : region?.name || "未命名大区";
}
function displayDepartmentName(department) {
  return !props.compact && isOtherDepartment(department) ? "其他在职成员" : department?.name || "成员维护";
}
function selectDepartedMembers() {
  closeFloatingPickers();
  activeRegionId.value = DEPARTED_VIEW_ID;
  activeDepartmentId.value = "";
}
const regionChoices = ref([]);
const supervisorPickerInput = ref(null);
const sourcePickerInput = ref(null);
const mentorPickerInput = ref(null);
const regionPickerInput = ref(null);

const supervisorPicker = reactive({
  open: false,
  keyword: "",
});
const sourcePicker = reactive({
  open: false,
  type: "department",
  keyword: "",
});
const expandedDepartmentIds = ref(new Set());
const mentorPicker = reactive({
  open: false,
  userId: "",
  keyword: "",
});
const memberRegionPicker = reactive({
  open: false,
  userId: "",
  keyword: "",
});
const deleteConfirm = reactive({
  open: false,
  type: "",
  regionId: "",
  departmentId: "",
  name: "",
});

const sourceTypeLabelMap = computed(() => Object.fromEntries(CRM_ORG_SOURCE_TYPES.map((item) => [item.id, item.label])));
const employeeById = computed(() => new Map(employees.value.map((employee) => [employee.userId, employee])));
const departmentByIdMap = computed(() => new Map(departments.value.map((department) => [department.id, department])));
const activeRegion = computed(() => (
  crmRegionDrafts.value.find((region) => region.id === activeRegionId.value) || crmRegionDrafts.value[0] || null
));
const activeDepartment = computed(() => {
  const region = activeRegion.value;
  if (!region) return null;
  return region.departments.find((department) => department.id === activeDepartmentId.value) || region.departments[0] || null;
});
const activeSupervisor = computed(() => employeeByUserId(activeRegion.value?.supervisorUserId || ""));
const settingsDirty = computed(() => (
  settingsBaselineReady.value && settingsSnapshot.value !== serializeSettings(crmRegionDrafts.value)
));
const pendingPickerDirty = computed(() => {
  if (
    supervisorPicker.open
    && supervisorPicker.keyword.trim() !== employeeLabel(activeSupervisor.value).trim()
  ) return true;
  if (mentorPicker.open) {
    const row = activeMemberRows.value.find((item) => item.employee.userId === mentorPicker.userId);
    const currentMentorName = employeeLabel(employeeByUserId(row?.mentorUserId || "")).trim();
    if (mentorPicker.keyword.trim() !== currentMentorName) return true;
  }
  return Boolean(memberRegionPicker.open && memberRegionPicker.keyword.trim());
});
const hasUnsavedSettings = computed(() => (
  settingsBaselineReady.value && (settingsDirty.value || pendingPickerDirty.value)
));
const saveButtonText = computed(() => (saveSucceeded.value && !hasUnsavedSettings.value ? "√已保存" : "保存"));
const provinceChoices = computed(() => {
  return regionDirectory.items.map(item => item.name);
});
const filteredSupervisorChoices = computed(() => {
  const q = supervisorPicker.keyword.trim().toLowerCase();
  return employees.value
    .filter((employee) => employeeMatches(employee, q))
    .slice(0, 100);
});
const filteredSourceChoices = computed(() => {
  if (sourcePicker.type === "department") return sourceDepartmentRows.value;
  return sourceEmployeeRows.value;
});
const activeDepartmentSourceMap = computed(() => {
  const rows = activeDepartment.value?.sources || [];
  return new Map(rows
    .filter((source) => source.type === "department" && source.targetId)
    .map((source) => [String(source.targetId), source]));
});
const activeEmployeeSourceMap = computed(() => {
  const rows = activeDepartment.value?.sources || [];
  return new Map(rows
    .filter((source) => source.type === "employee" && source.targetId)
    .map((source) => [String(source.targetId), source]));
});
const forcedDepartmentSourceIds = computed(() => {
  const forced = new Set();
  (activeDepartment.value?.sources || []).forEach((source) => {
    if (source.type !== "department" || !sourceIncludesSubDepartments(source)) return;
    const department = departmentById(source.targetId);
    (department?.childIds || []).forEach((childId) => forced.add(String(childId)));
  });
  return forced;
});
const activeMemberRows = computed(() => memberRowsForDepartment(activeDepartment.value));
const activeIncludedEmployees = computed(() => activeMembersForDepartment(activeDepartment.value));
const activeExcludedEmployees = computed(() => excludedEmployeesForDepartment(activeDepartment.value));
const activeHistoricalMembers = computed(() => historicalMembersForDepartment(activeDepartment.value));
const activeOtherDepartmentRows = computed(() => {
  const activeRows = activeMemberRows.value.map((row) => ({
    key: `active:${row.employee.userId}`,
    name: employeeLabel(row.employee),
    userId: row.employee.userId,
    status: row.excluded ? "已排除" : "在职",
    active: !row.excluded,
  }));
  const historicalRows = activeHistoricalMembers.value.map((member, index) => ({
    key: `historical:${member.userId || member.name}:${index}`,
    name: member.name,
    userId: member.userId,
    status: member.status || "离职",
    active: false,
  }));
  return props.compact ? [...activeRows, ...historicalRows] : activeRows;
});
const filteredMentorChoices = computed(() => {
  const q = mentorPicker.keyword.trim().toLowerCase();
  return employees.value
    .filter((employee) => employee.userId !== mentorPicker.userId)
    .filter((employee) => employeeMatches(employee, q))
    .slice(0, 100);
});
const sourceGroups = computed(() => CRM_ORG_SOURCE_TYPES
  .filter((type) => !isOtherDepartment(activeDepartment.value) || type.id === "employee")
  .map((type) => ({
    ...type,
    rows: sourcesByType(activeDepartment.value, type.id),
  })));
const filteredDepartmentTree = computed(() => {
  const q = sourcePicker.keyword.trim().toLowerCase();
  return filterDepartmentTree(departmentTree.value, q);
});
const sourceDepartmentRows = computed(() => flattenSourceDepartmentRows(
  filteredDepartmentTree.value,
  0,
  [],
  Boolean(sourcePicker.keyword.trim()),
));
const sourceEmployeeRows = computed(() => {
  const q = sourcePicker.keyword.trim().toLowerCase();
  return employees.value
    .filter(employee => globalManagement.value || memberCandidateIds.value.has(employee.userId) || activeEmployeeSourceMap.value.has(employee.userId))
    .map((employee) => {
      const id = String(employee.userId || "").trim();
      return {
        id,
        name: employeeLabel(employee),
        meta: employeeDepartmentLabel(employee),
        employee,
        selected: activeEmployeeSourceMap.value.has(id),
      };
    })
    .filter((row) => row.id)
    .filter((row) => !q || employeeMatches(row.employee, q))
    .sort((left, right) => {
      if (left.selected !== right.selected) return left.selected ? -1 : 1;
      return left.name.localeCompare(right.name, "zh-Hans-CN");
    });
});

function createCrmOrgId(prefix) {
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
}

function normalizeMemberLevel(level) {
  const value = String(level || "").trim();
  return CRM_ORG_MEMBER_LEVELS.includes(value) ? value : CRM_ORG_DEFAULT_MEMBER_LEVEL;
}

function collectDepartmentIds(nodes = []) {
  const ids = [];
  nodes.forEach((node) => {
    const deptId = String(node?.deptId ?? node?.dept_id ?? node?.id ?? "").trim();
    if (deptId) ids.push(deptId);
    ids.push(...collectDepartmentIds(Array.isArray(node?.children) ? node.children : []));
  });
  return ids;
}

function normalizeDirectoryDepartmentTree(nodes = [], depth = 0) {
  return (Array.isArray(nodes) ? nodes : [])
    .map((node) => {
      const id = String(node?.deptId ?? node?.dept_id ?? node?.id ?? "").trim();
      if (!id) return null;
      const children = normalizeDirectoryDepartmentTree(node?.children || [], depth + 1);
      const name = String(node?.name || id).trim();
      const sortOrder = Number(node?.sortOrder ?? node?.sort_order);
      return {
        id,
        deptId: id,
        name,
        pinyinInitials: String(node?.pinyinInitials ?? node?.pinyin_initials ?? "").trim().toLowerCase(),
        departmentPathText: String(node?.departmentPathText ?? node?.department_path_text ?? "").trim(),
        depth,
        parentId: String(node?.parentDeptId ?? node?.parent_dept_id ?? "").trim(),
        managerUserId: String(node?.managerUserId ?? node?.manager_user_id ?? "").trim(),
        sortOrder: Number.isFinite(sortOrder) ? sortOrder : 0,
        childIds: collectDepartmentIds(children),
        children,
      };
    })
    .filter(Boolean);
}

function flattenDirectoryDepartments(nodes = [], depth = 0, output = []) {
  nodes.forEach((node) => {
    const id = String(node?.id ?? node?.deptId ?? node?.dept_id ?? "").trim();
    const children = Array.isArray(node?.children) ? node.children : [];
    const name = String(node?.name || id).trim();
    const sortOrder = Number(node?.sortOrder ?? node?.sort_order);
    if (id) {
      output.push({
        id,
        deptId: id,
        name,
        pinyinInitials: String(node?.pinyinInitials ?? node?.pinyin_initials ?? "").trim().toLowerCase(),
        departmentPathText: String(node?.departmentPathText ?? node?.department_path_text ?? "").trim(),
        depth,
        parentId: String(node?.parentId ?? node?.parentDeptId ?? node?.parent_dept_id ?? "").trim(),
        managerUserId: String(node?.managerUserId ?? node?.manager_user_id ?? "").trim(),
        sortOrder: Number.isFinite(sortOrder) ? sortOrder : 0,
        childIds: collectDepartmentIds(children),
      });
    }
    flattenDirectoryDepartments(children, depth + 1, output);
  });
  return output;
}

function normalizeEmployeeDepartment(item) {
  const id = String(item?.deptId ?? item?.dept_id ?? item?.id ?? "").trim();
  const name = String(item?.name || id).trim();
  return id || name ? {
    id,
    name,
    pinyinInitials: String(item?.pinyinInitials ?? item?.pinyin_initials ?? "").trim().toLowerCase(),
    departmentPathText: String(item?.departmentPathText ?? item?.department_path_text ?? "").trim(),
  } : null;
}

function normalizeDirectoryEmployee(item) {
  const userId = String(item?.userId ?? item?.id ?? "").trim();
  if (!userId) return null;
  return {
    pinyin: item?.pinyin || "",
    userId,
    name: String(item?.rawName || item?.name || userId).trim(),
    displayName: String(item?.name || item?.rawName || userId).trim(),
    pinyinInitials: String(item?.pinyinInitials ?? item?.pinyin_initials ?? "").trim().toLowerCase(),
    avatarUrl: item?.avatarUrl || item?.avatar_url || "",
    status: String(item?.status || "").trim(),
    accountStatus: String(item?.accountStatus || item?.account_status || "").trim(),
    departments: (Array.isArray(item?.departments) ? item.departments : [])
      .map(normalizeEmployeeDepartment)
      .filter(Boolean),
  };
}

function normalizeSource(source) {
  const type = String(source?.type || "").trim();
  if (!sourceTypeLabelMap.value[type]) return null;
  const targetId = String(source?.targetId || source?.target_id || "").trim();
  if (!targetId) return null;
  const payload = {
    id: String(source?.id || "").trim() || createCrmOrgId("source"),
    type,
    targetId,
    targetName: String(source?.targetName || source?.target_name || "").trim(),
  };
  if (type === "department") {
    payload.includeSubDepartments = sourceIncludesSubDepartments(source);
  }
  return payload;
}

function normalizeHistoricalMember(item) {
  const name = String(item?.name || "").trim();
  if (!name) return null;
  return {
    name,
    userId: String(item?.userId || item?.user_id || "").trim(),
    status: String(item?.status || "离职").trim() || "离职",
  };
}

function normalizeSettings(rows = []) {
  return (Array.isArray(rows) ? rows : [])
    .map((region, regionIndex) => {
      const departments = (Array.isArray(region?.departments) ? region.departments : [])
        .map((department, departmentIndex) => {
          const memberLevels = Object.fromEntries(Object.entries(department?.memberLevels || department?.member_levels || {})
            .map(([userId, level]) => [String(userId || "").trim(), normalizeMemberLevel(level)])
            .filter(([userId]) => userId));
          const memberSalesGrades = Object.fromEntries(Object.entries(department?.memberSalesGrades || {})
            .map(([userId, grade]) => [String(userId || "").trim(), String(grade || "").trim()])
            .filter(([userId, grade]) => userId && CRM_ORG_SALES_GRADES.includes(grade)));
          const memberMentors = Object.fromEntries(Object.entries(department?.memberMentors || department?.member_mentors || {})
            .map(([userId, mentorUserId]) => [String(userId || "").trim(), String(mentorUserId || "").trim()])
            .filter(([userId, mentorUserId]) => userId && mentorUserId));
          const memberBusinessUsers = Object.fromEntries(Object.entries(department?.memberBusinessUsers || department?.member_business_users || {})
            .map(([userId, businessUserId]) => [String(userId || "").trim(), String(businessUserId || "").trim()])
            .filter(([userId, businessUserId]) => userId && businessUserId));
          const memberPlannedRegions = Object.fromEntries(Object.entries(department?.memberPlannedRegions || department?.member_planned_regions || {})
            .map(([userId, provinces]) => [
              String(userId || "").trim(),
              uniqueStrings(Array.isArray(provinces) ? provinces : []),
            ])
            .filter(([userId]) => userId));
          return {
            id: String(department?.id || "").trim() || createCrmOrgId(`crm-dept-${regionIndex}-${departmentIndex}`),
            name: String(department?.name || `CRM部门${departmentIndex + 1}`).trim(),
            sources: (Array.isArray(department?.sources) ? department.sources : [])
              .map(normalizeSource)
              .filter(Boolean),
            excludedUserIds: uniqueStrings(department?.excludedUserIds || department?.excluded_user_ids || []),
            memberLevels,
            memberSalesGrades,
            memberMentors,
            memberBusinessUsers,
            memberPlannedRegions,
            memberTerritorySummaries: department?.memberTerritorySummaries || {},
            historicalMembers: (Array.isArray(department?.historicalMembers)
              ? department.historicalMembers
              : Array.isArray(department?.historical_members)
                ? department.historical_members
                : [])
              .map(normalizeHistoricalMember)
              .filter(Boolean),
          };
        });
      return {
        id: String(region?.id || "").trim() || createCrmOrgId(`region-${regionIndex}`),
        name: String(region?.name || `销售大区${regionIndex + 1}`).trim(),
        supervisorUserId: String(region?.supervisorUserId || region?.supervisor_user_id || "").trim(),
        departments,
      };
    })
    .filter((region) => region.id);
}

function unassignedDepartmentPayload() {
  return {
    id: CRM_ORG_UNASSIGNED_DEPARTMENT_ID,
    name: CRM_ORG_UNASSIGNED_DEPARTMENT_NAME,
    sources: [],
    excludedUserIds: [],
    memberLevels: {},
    memberSalesGrades: {},
    memberMentors: {},
    memberBusinessUsers: {},
    memberPlannedRegions: {},
    historicalMembers: [],
  };
}

function isUnassignedRegion(region) {
  return String(region?.id || "") === CRM_ORG_UNASSIGNED_REGION_ID;
}

function isUnassignedDepartment(department) {
  return String(department?.id || "") === CRM_ORG_UNASSIGNED_DEPARTMENT_ID;
}

function isOtherRegion(region) {
  return String(region?.id || "") === CRM_ORG_OTHER_REGION_ID;
}

function isOtherDepartment(department) {
  return String(department?.id || "") === CRM_ORG_OTHER_DEPARTMENT_ID;
}

function isProtectedRegion(region) {
  return isUnassignedRegion(region) || isOtherRegion(region);
}

function isProtectedDepartment(department) {
  return isUnassignedDepartment(department) || isOtherDepartment(department);
}

function referencedMemberIds(department) {
  const ids = new Set();
  Object.keys(department?.memberLevels || {}).forEach((userId) => ids.add(String(userId || "").trim()));
  Object.keys(department?.memberSalesGrades || {}).forEach((userId) => ids.add(String(userId || "").trim()));
  Object.keys(department?.memberMentors || {}).forEach((userId) => ids.add(String(userId || "").trim()));
  Object.keys(department?.memberBusinessUsers || {}).forEach((userId) => ids.add(String(userId || "").trim()));
  Object.keys(department?.memberPlannedRegions || {}).forEach((userId) => ids.add(String(userId || "").trim()));
  uniqueStrings(department?.excludedUserIds || []).forEach((userId) => ids.add(userId));
  ids.delete("");
  return ids;
}

function memberIdsForUnassignedDepartment(department) {
  if (!isUnassignedDepartment(department)) return [];
  return [...referencedMemberIds(department)]
    .filter((userId) => employeeByUserId(userId))
    .sort((left, right) => employeeLabel(employeeByUserId(left)).localeCompare(employeeLabel(employeeByUserId(right)), "zh-Hans-CN"));
}

function ensureUnassignedRegion(rows) {
  let region = rows.find(isUnassignedRegion);
  if (!region) {
    region = {
      id: CRM_ORG_UNASSIGNED_REGION_ID,
      name: CRM_ORG_UNASSIGNED_DEPARTMENT_NAME,
      supervisorUserId: "",
      departments: [],
    };
    rows.push(region);
  }
  let department = (region.departments || []).find(isUnassignedDepartment);
  if (!department) {
    department = unassignedDepartmentPayload();
    region.departments = [department, ...(region.departments || [])];
  }
  return department;
}

function copyMemberMetadata(sourceDepartment, targetDepartment, userId) {
  const normalizedUserId = String(userId || "").trim();
  if (!normalizedUserId) return;
  targetDepartment.memberLevels = {
    ...(targetDepartment.memberLevels || {}),
    [normalizedUserId]: normalizeMemberLevel(sourceDepartment?.memberLevels?.[normalizedUserId]),
  };
  if (sourceDepartment?.memberSalesGrades?.[normalizedUserId]) {
    targetDepartment.memberSalesGrades = {
      ...(targetDepartment.memberSalesGrades || {}),
      [normalizedUserId]: sourceDepartment.memberSalesGrades[normalizedUserId],
    };
  }
  if (sourceDepartment?.memberMentors?.[normalizedUserId]) {
    targetDepartment.memberMentors = {
      ...(targetDepartment.memberMentors || {}),
      [normalizedUserId]: String(sourceDepartment.memberMentors[normalizedUserId] || "").trim(),
    };
  }
  if (sourceDepartment?.memberBusinessUsers?.[normalizedUserId]) {
    targetDepartment.memberBusinessUsers = {
      ...(targetDepartment.memberBusinessUsers || {}),
      [normalizedUserId]: String(sourceDepartment.memberBusinessUsers[normalizedUserId] || "").trim(),
    };
  }
  const plannedRegions = plannedRegionsFor(sourceDepartment, normalizedUserId);
  if (plannedRegions.length) {
    targetDepartment.memberPlannedRegions = {
      ...(targetDepartment.memberPlannedRegions || {}),
      [normalizedUserId]: plannedRegions,
    };
  }
}

function removeMemberMetadata(department, userId) {
  const normalizedUserId = String(userId || "").trim();
  if (!department || !normalizedUserId) return;
  const nextLevels = { ...(department.memberLevels || {}) };
  const nextGrades = { ...(department.memberSalesGrades || {}) };
  const nextMentors = { ...(department.memberMentors || {}) };
  const nextBusinessUsers = { ...(department.memberBusinessUsers || {}) };
  const nextRegions = { ...(department.memberPlannedRegions || {}) };
  delete nextLevels[normalizedUserId];
  delete nextGrades[normalizedUserId];
  delete nextMentors[normalizedUserId];
  delete nextBusinessUsers[normalizedUserId];
  delete nextRegions[normalizedUserId];
  department.memberLevels = nextLevels;
  department.memberSalesGrades = nextGrades;
  department.memberMentors = nextMentors;
  department.memberBusinessUsers = nextBusinessUsers;
  department.memberPlannedRegions = nextRegions;
  department.excludedUserIds = uniqueStrings(department.excludedUserIds).filter((id) => id !== normalizedUserId);
}

function normalizeCurrentDirectoryEmployees(rows = []) {
  return (Array.isArray(rows) ? rows : [])
    .map(normalizeDirectoryEmployee)
    .filter((employee) => (
      employee
      && employee.status === "在职"
      && employee.accountStatus === "启用"
    ))
    .sort((left, right) => employeeLabel(left).localeCompare(employeeLabel(right), "zh-Hans-CN"));
}

function relocateCurrentMemberMetadata(rows) {
  const groups = rows.flatMap(region => region.departments || []);
  const memberships = new Map(groups.map(group => [group.id, new Set(
    isUnassignedDepartment(group) ? [] : availableEmployeesForDepartment(group).map(employee => employee.userId),
  )]));
  const fields = ["memberLevels", "memberSalesGrades", "memberMentors", "memberBusinessUsers", "memberPlannedRegions"];
  const orphanSources = new Map();
  for (const group of groups) {
    for (const userId of referencedMemberIds(group)) {
      if (!employeeByUserId(userId) || memberships.get(group.id).has(userId)) continue;
      if (!orphanSources.has(userId)) orphanSources.set(userId, []);
      orphanSources.get(userId).push(group);
    }
  }
  for (const [userId, sources] of orphanSources) {
    const destinations = groups.filter(group => memberships.get(group.id).has(userId));
    if (destinations.length !== 1) continue;
    const destination = destinations[0];
    for (const field of fields) {
      if (Object.hasOwn(destination[field], userId)) continue;
      const values = sources.filter(source => Object.hasOwn(source[field], userId)).map(source => source[field][userId]);
      if (new Set(values.map(value => JSON.stringify(value))).size > 1) {
        throw new Error(`${employeeLabel(employeeByUserId(userId))}在旧部门的配置有冲突，请核对后再保存`);
      }
      if (values.length) destination[field][userId] = Array.isArray(values[0]) ? [...values[0]] : values[0];
    }
    if (sources.some(source => source.excludedUserIds.includes(userId))) {
      destination.excludedUserIds = uniqueStrings([...destination.excludedUserIds, userId]);
    }
    sources.forEach(source => removeMemberMetadata(source, userId));
  }
}

function prepareSettingsForDisplay(rows = []) {
  const normalized = normalizeSettings(rows);
  if (!globalManagement.value) return normalized;
  // The directory and settings may arrive on either side of an organization refresh.
  // Match the server's unique-destination rule before creating an unassigned bucket.
  if (!props.compact) relocateCurrentMemberMetadata(normalized);
  let unassignedDepartment = null;
  normalized.forEach((region) => {
    if (isUnassignedRegion(region)) return;
    if (region.supervisorUserId && !employeeByUserId(region.supervisorUserId)) {
      region.supervisorUserId = "";
    }
    (region.departments || []).forEach((department) => {
      if (isUnassignedDepartment(department)) return;
      const sourceOrphanIds = new Set();
      department.sources = (department.sources || []).filter((source) => {
        if (source.type !== "employee") return true;
        const userId = String(source.targetId || "").trim();
        const employee = employeeByUserId(userId);
        if (employee) return true;
        sourceOrphanIds.add(userId);
        return false;
      });
      const availableIds = new Set(availableEmployeesForDepartment(department)
        .map((employee) => employee.userId)
        .filter((userId) => !sourceOrphanIds.has(userId)));
      const orphanIds = new Set([...sourceOrphanIds]);
      referencedMemberIds(department).forEach((userId) => {
        const employee = employeeByUserId(userId);
        if (!availableIds.has(userId) || !employee) orphanIds.add(userId);
      });
      orphanIds.forEach((userId) => {
        if (!employeeByUserId(userId)) return;
        if (!unassignedDepartment) unassignedDepartment = ensureUnassignedRegion(normalized);
        copyMemberMetadata(department, unassignedDepartment, userId);
        removeMemberMetadata(department, userId);
      });
      cleanupDepartmentMaps(department);
    });
  });
  if (unassignedDepartment && !memberIdsForUnassignedDepartment(unassignedDepartment).length) {
    normalized.forEach((region) => {
      if (!isUnassignedRegion(region)) return;
      region.departments = (region.departments || []).filter((department) => !isUnassignedDepartment(department));
    });
  }
  if (!props.compact) {
    normalized.filter(isUnassignedRegion).forEach(region => {
      region.departments = region.departments.filter(department => (
        referencedMemberIds(department).size || department.sources.length || department.historicalMembers.length
      ));
    });
  }
  return normalized.filter((region) => !isUnassignedRegion(region) || (region.departments || []).length);
}

function normalizeForSave(rows = crmRegionDrafts.value) {
  return normalizeSettings(rows).map((region) => ({
    id: region.id,
    name: region.name,
    supervisorUserId: region.supervisorUserId,
    departments: region.departments.map((department) => ({
      id: department.id,
      name: department.name,
      sources: department.sources.map((source) => ({
        id: source.id,
        type: source.type,
        targetId: source.targetId,
        targetName: sourceDisplayName(source),
        ...(source.type === "department" ? { includeSubDepartments: sourceIncludesSubDepartments(source) } : {}),
      })),
      excludedUserIds: uniqueStrings(department.excludedUserIds),
      memberLevels: Object.fromEntries(Object.entries(department.memberLevels || {})
        .map(([userId, level]) => [String(userId || "").trim(), normalizeMemberLevel(level)])
        .filter(([userId]) => userId)),
      memberSalesGrades: { ...department.memberSalesGrades },
      memberMentors: Object.fromEntries(Object.entries(department.memberMentors || {})
        .map(([userId, mentorUserId]) => [String(userId || "").trim(), String(mentorUserId || "").trim()])
        .filter(([userId, mentorUserId]) => userId && mentorUserId && userId !== mentorUserId)),
      memberBusinessUsers: Object.fromEntries(Object.entries(department.memberBusinessUsers || {})
        .map(([userId, businessUserId]) => [String(userId || "").trim(), String(businessUserId || "").trim()])
        .filter(([userId, businessUserId]) => userId && businessUserId && userId !== businessUserId)),
      memberPlannedRegions: Object.fromEntries(Object.entries(department.memberPlannedRegions || {})
        .map(([userId, regions]) => [String(userId || "").trim(), uniqueStrings(regions)])
        .filter(([userId, regions]) => userId && regions.length)),
      historicalMembers: historicalMembersForDepartment(department),
    })),
  }));
}

function canonicalizeSettingsValue(value) {
  if (Array.isArray(value)) return value.map(canonicalizeSettingsValue);
  if (!value || typeof value !== "object") return value;
  return Object.fromEntries(
    Object.keys(value)
      .sort()
      .map((key) => [key, canonicalizeSettingsValue(value[key])]),
  );
}

function serializeSettings(rows = crmRegionDrafts.value) {
  return JSON.stringify(canonicalizeSettingsValue(normalizeForSave(rows)));
}

function uniqueStrings(values = []) {
  return [...new Set((Array.isArray(values) ? values : [])
    .map((value) => String(value || "").trim())
    .filter(Boolean))];
}

function employeeLabel(employee) {
  return employee?.name || employee?.displayName || employee?.userId || "";
}

function employeeByUserId(userId) {
  return employeeById.value.get(String(userId || "").trim()) || null;
}

function departmentById(departmentId) {
  return departmentByIdMap.value.get(String(departmentId || "").trim()) || null;
}

function employeeDepartmentLabel(employee) {
  const names = (employee?.departments || []).map((department) => department.name).filter(Boolean);
  return names.length ? names.join(" / ") : "未分配部门";
}

function employeeMatches(employee, keyword) {
  if (!keyword) return true;
  if (!props.compact && matchesEmployeeSearch(keyword, employee)) return true;
  const departmentKeywords = (employee?.departments || [])
    .flatMap((department) => [
      department.name,
      department.id,
      department.pinyinInitials,
      department.departmentPathText,
    ])
    .filter(Boolean)
    .join(" ");
  return [
    employeeLabel(employee),
    employee.userId,
    employee.pinyinInitials,
    employeeDepartmentLabel(employee),
    departmentKeywords,
  ].filter(Boolean).join(" ").toLowerCase().includes(keyword);
}

function sourceTypeLabel(type) {
  return sourceTypeLabelMap.value[type] || type || "";
}

function sourceIncludesSubDepartments(source) {
  if (!source || source.type !== "department") return false;
  if (Object.prototype.hasOwnProperty.call(source, "includeSubDepartments")) {
    return Boolean(source.includeSubDepartments);
  }
  if (Object.prototype.hasOwnProperty.call(source, "include_sub_departments")) {
    return Boolean(source.include_sub_departments);
  }
  return true;
}

function sourceDisplayName(source) {
  if (!source) return "";
  if (source.type === "department") {
    return departmentById(source.targetId)?.name || source.targetName || source.targetId;
  }
  if (source.type === "employee") {
    return employeeLabel(employeeByUserId(source.targetId)) || source.targetName || source.targetId;
  }
  return source.targetName || source.targetId || "";
}

function sourceEmployeeIds(source) {
  if (!source?.targetId) return [];
  if (source.type === "employee") return [source.targetId];
  if (source.type !== "department") return [];
  const department = departmentById(source.targetId);
  const departmentIds = new Set([
    source.targetId,
    ...(sourceIncludesSubDepartments(source) ? (department?.childIds || []) : []),
  ].map((item) => String(item || "").trim()));
  return employees.value
    .filter((employee) => (employee.departments || []).some((item) => departmentIds.has(String(item?.id || "").trim())))
    .map((employee) => employee.userId)
    .filter(Boolean);
}

function canAddDepartmentSource(row, includeSubDepartments = false) {
  return globalManagement.value || sourceEmployeeIds({ type: 'department', targetId: row.id, includeSubDepartments })
    .every(userId => memberCandidateIds.value.has(userId));
}

function sourcesByType(department, type) {
  return (department?.sources || []).filter((source) => source.type === type);
}

function availableEmployeesForDepartment(department) {
  if (!department) return [];
  if (isUnassignedDepartment(department)) {
    return memberIdsForUnassignedDepartment(department)
      .map(employeeByUserId)
      .filter(Boolean);
  }
  const ids = new Set();
  (department.sources || []).forEach((source) => {
    sourceEmployeeIds(source).forEach((userId) => ids.add(userId));
  });
  return [...ids]
    .map(employeeByUserId)
    .filter(Boolean)
    .sort((left, right) => employeeLabel(left).localeCompare(employeeLabel(right), "zh-Hans-CN"));
}

function activeMembersForDepartment(department) {
  const excluded = new Set(department?.excludedUserIds || []);
  return availableEmployeesForDepartment(department).filter((employee) => !excluded.has(employee.userId));
}

function excludedEmployeesForDepartment(department) {
  const excluded = new Set(department?.excludedUserIds || []);
  return availableEmployeesForDepartment(department).filter((employee) => excluded.has(employee.userId));
}

function memberLevelFor(department, userId) {
  return normalizeMemberLevel(department?.memberLevels?.[userId]);
}

function plannedRegionsFor(department, userId) {
  return uniqueStrings(department?.memberPlannedRegions?.[userId] || []);
}

function historicalMembersForDepartment(department) {
  return (Array.isArray(department?.historicalMembers) ? department.historicalMembers : [])
    .map(normalizeHistoricalMember)
    .filter(Boolean);
}

function employeeSelectOptions(excludedUserId = "") {
  return employees.value
    .filter((employee) => employee.userId !== excludedUserId)
    .map((employee) => ({
      value: employee.userId,
      label: employeeLabel(employee),
      searchText: `${employeeDepartmentLabel(employee)} ${employee.userId}`,
    }));
}

function memberRowsForDepartment(department) {
  if (!department) return [];
  const excluded = new Set(department.excludedUserIds || []);
  return availableEmployeesForDepartment(department)
    .map((employee) => ({
      employee,
      excluded: excluded.has(employee.userId),
      level: memberLevelFor(department, employee.userId),
      salesGrade: department.memberSalesGrades?.[employee.userId] || "",
      mentorUserId: String(department.memberMentors?.[employee.userId] || "").trim(),
      businessUserId: String(department.memberBusinessUsers?.[employee.userId] || "").trim(),
      plannedRegions: plannedRegionsFor(department, employee.userId),
    }))
    .sort((left, right) => {
      if (left.excluded !== right.excluded) return left.excluded ? 1 : -1;
      const leftOrder = CRM_ORG_MEMBER_LEVEL_ORDER[left.level] ?? 99;
      const rightOrder = CRM_ORG_MEMBER_LEVEL_ORDER[right.level] ?? 99;
      if (leftOrder !== rightOrder) return leftOrder - rightOrder;
      return employeeLabel(left.employee).localeCompare(employeeLabel(right.employee), "zh-Hans-CN");
    });
}

function cleanupDepartmentMaps(department) {
  if (!department) return;
  const availableIds = new Set(availableEmployeesForDepartment(department).map((employee) => employee.userId));
  department.excludedUserIds = uniqueStrings(department.excludedUserIds).filter((userId) => availableIds.has(userId));
  department.memberLevels = Object.fromEntries(Object.entries(department.memberLevels || {}).filter(([userId]) => availableIds.has(userId)));
  department.memberSalesGrades = Object.fromEntries(Object.entries(department.memberSalesGrades || {}).filter(([userId]) => availableIds.has(userId)));
  department.memberMentors = Object.fromEntries(Object.entries(department.memberMentors || {})
    .filter(([userId, mentorUserId]) => (
      availableIds.has(userId)
      && Boolean(employeeByUserId(mentorUserId))
      && mentorUserId !== userId
    )));
  department.memberBusinessUsers = Object.fromEntries(Object.entries(department.memberBusinessUsers || {})
    .filter(([userId, businessUserId]) => (
      availableIds.has(userId)
      && Boolean(employeeByUserId(businessUserId))
      && businessUserId !== userId
    )));
  department.memberPlannedRegions = Object.fromEntries(Object.entries(department.memberPlannedRegions || {})
    .filter(([userId]) => availableIds.has(userId)));
}

function resetActiveSelection() {
  if (viewingDeparted.value) return;
  const region = crmRegionDrafts.value.find((item) => item.id === activeRegionId.value) || crmRegionDrafts.value[0] || null;
  activeRegionId.value = region?.id || "";
  const department = region?.departments?.find((item) => item.id === activeDepartmentId.value) || region?.departments?.[0] || null;
  activeDepartmentId.value = department?.id || "";
}

function defaultSettings() {
  const firstDepartment = departments.value[0] || null;
  const firstEmployee = employees.value[0] || null;
  return [{
    id: createCrmOrgId("region"),
    name: "默认大区",
    supervisorUserId: firstEmployee?.userId || "",
    departments: [{
      id: createCrmOrgId("crm-dept"),
      name: firstDepartment?.name ? `CRM-${firstDepartment.name}` : "CRM部门",
      sources: firstDepartment ? [{
        id: createCrmOrgId("source"),
        type: "department",
        targetId: firstDepartment.id,
        targetName: firstDepartment.name,
      }] : [],
      excludedUserIds: [],
      memberLevels: {},
      memberSalesGrades: {},
      memberMentors: {},
      memberBusinessUsers: {},
      memberPlannedRegions: {},
      historicalMembers: [],
    }],
  }];
}

function closeFloatingPickers() {
  supervisorPicker.open = false;
  supervisorPicker.keyword = "";
  sourcePicker.open = false;
  sourcePicker.keyword = "";
  mentorPicker.open = false;
  mentorPicker.userId = "";
  mentorPicker.keyword = "";
  memberRegionPicker.open = false;
  memberRegionPicker.userId = "";
  memberRegionPicker.keyword = "";
}

function handleDocumentPointerDown(event) {
  const target = event?.target;
  if (target?.closest?.(SALES_ORG_FLOATING_SELECTOR)) return;
  closeFloatingPickers();
}

function addRegion() {
  if (!canEdit.value || !globalManagement.value) return;
  closeFloatingPickers();
  const region = {
    id: createCrmOrgId("region"),
    name: `新建大区${crmRegionDrafts.value.length + 1}`,
    supervisorUserId: "",
    departments: [],
  };
  crmRegionDrafts.value = [...crmRegionDrafts.value, region];
  activeRegionId.value = region.id;
  activeDepartmentId.value = "";
}

function selectRegion(region) {
  closeFloatingPickers();
  activeRegionId.value = region?.id || "";
  activeDepartmentId.value = region?.departments?.[0]?.id || "";
}

function requestDeleteRegion(region) {
  if (!canEdit.value || !globalManagement.value) return;
  if (!region || isProtectedRegion(region) || crmRegionDrafts.value.length <= 1) return;
  Object.assign(deleteConfirm, {
    open: true,
    type: "region",
    regionId: region.id,
    departmentId: "",
    name: region.name || "未命名大区",
  });
}

function addDepartment() {
  if (!canEdit.value || !managesRegion(activeRegion.value)) return;
  const region = activeRegion.value;
  if (!region || isProtectedRegion(region)) return;
  closeFloatingPickers();
  const department = {
    id: createCrmOrgId("crm-dept"),
    name: `CRM部门${(region.departments || []).length + 1}`,
    sources: [],
    excludedUserIds: [],
    memberLevels: {},
    memberSalesGrades: {},
    memberMentors: {},
    memberBusinessUsers: {},
    memberPlannedRegions: {},
    historicalMembers: [],
  };
  region.departments = [...(region.departments || []), department];
  activeDepartmentId.value = department.id;
}

function selectDepartment(department) {
  closeFloatingPickers();
  activeDepartmentId.value = department?.id || "";
}

function requestDeleteDepartment(region, department) {
  if (!canEdit.value || !managesRegion(region)) return;
  if (!region || !department || isProtectedDepartment(department)) return;
  Object.assign(deleteConfirm, {
    open: true,
    type: "department",
    regionId: region.id,
    departmentId: department.id,
    name: department.name || "未命名部门",
  });
}

function closeDeleteConfirm() {
  deleteConfirm.open = false;
}

function confirmDelete() {
  if (!canEdit.value) return;
  if (!deleteConfirm.open) return;
  if (deleteConfirm.type === "region") {
    crmRegionDrafts.value = crmRegionDrafts.value.filter((region) => region.id !== deleteConfirm.regionId);
  } else if (deleteConfirm.type === "department") {
    const region = crmRegionDrafts.value.find((item) => item.id === deleteConfirm.regionId);
    if (region) {
      region.departments = (region.departments || []).filter((department) => department.id !== deleteConfirm.departmentId);
    }
  }
  resetActiveSelection();
  closeDeleteConfirm();
}

function openSupervisorPicker() {
  if (!canEdit.value) return;
  closeFloatingPickers();
  supervisorPicker.open = true;
  supervisorPicker.keyword = employeeLabel(activeSupervisor.value);
  nextTick(() => {
    supervisorPickerInput.value?.focus?.();
    supervisorPickerInput.value?.select?.();
  });
}

function setSupervisor(employee) {
  if (!canEdit.value || !globalManagement.value) return;
  if (!activeRegion.value) return;
  activeRegion.value.supervisorUserId = employee?.userId || "";
  supervisorPicker.open = false;
}

function clearSupervisor() {
  if (!canEdit.value || !globalManagement.value) return;
  if (!activeRegion.value) return;
  activeRegion.value.supervisorUserId = "";
  supervisorPicker.open = false;
}

function handleSupervisorKeydown(event) {
  if (event.key === "Escape") {
    supervisorPicker.open = false;
    return;
  }
  if (event.key !== "Enter") return;
  const first = filteredSupervisorChoices.value[0];
  if (!first) return;
  event.preventDefault();
  setSupervisor(first);
}

function openSourcePicker(type) {
  if (!canEdit.value) return;
  if (!activeDepartment.value || isUnassignedDepartment(activeDepartment.value)) return;
  closeFloatingPickers();
  sourcePicker.open = true;
  sourcePicker.type = type;
  sourcePicker.keyword = "";
  if (type === "department") {
    expandDepartmentPickerDefaults();
  }
  nextTick(() => {
    sourcePickerInput.value?.focus?.();
    sourcePickerInput.value?.select?.();
  });
}

function addSource(row) {
  if (!canEdit.value) return;
  const department = activeDepartment.value;
  if (!department || !row?.id) return;
  if ((department.sources || []).some((source) => source.type === sourcePicker.type && source.targetId === row.id)) {
    if (sourcePicker.type !== "department") sourcePicker.open = false;
    return;
  }
  const source = {
    id: createCrmOrgId("source"),
    type: sourcePicker.type,
    targetId: row.id,
    targetName: row.name,
  };
  if (sourcePicker.type === "department") source.includeSubDepartments = false;
  department.sources = [...(department.sources || []), source];
  cleanupDepartmentMaps(department);
  if (sourcePicker.type !== "department") sourcePicker.open = false;
}

function removeSource(department, sourceId) {
  if (!canEdit.value) return;
  if (!department) return;
  department.sources = (department.sources || []).filter((source) => source.id !== sourceId);
  cleanupDepartmentMaps(department);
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
  if (sourcePicker.type === "department") {
    toggleDepartmentSource(first);
    return;
  }
  toggleEmployeeSource(first);
}

function departmentMatchesSearch(department, keyword) {
  if (!keyword) return true;
  return [
    department.name,
    department.id,
    department.pinyinInitials,
    department.departmentPathText,
  ].filter(Boolean).join(" ").toLowerCase().includes(keyword);
}

function filterDepartmentTree(nodes = [], keyword = "") {
  if (!keyword) return nodes;
  return nodes
    .map((department) => {
      const children = filterDepartmentTree(department.children || [], keyword);
      if (!departmentMatchesSearch(department, keyword) && !children.length) return null;
      return { ...department, children };
    })
    .filter(Boolean);
}

function flattenSourceDepartmentRows(nodes = [], depth = 0, output = [], forceExpanded = false) {
  nodes.forEach((department) => {
    const children = Array.isArray(department.children) ? department.children : [];
    output.push({
      ...department,
      depth,
      hasChildren: children.length > 0,
      meta: `${sourceEmployeeIds({
        type: "department",
        targetId: department.id,
        includeSubDepartments: true,
      }).length}人`,
    });
    if (children.length && (forceExpanded || expandedDepartmentIds.value.has(department.id))) {
      flattenSourceDepartmentRows(children, depth + 1, output, forceExpanded);
    }
  });
  return output;
}

function expandDepartmentPickerDefaults() {
  const next = new Set(expandedDepartmentIds.value);
  departmentTree.value.forEach((department) => next.add(department.id));
  (activeDepartment.value?.sources || [])
    .filter((source) => source.type === "department")
    .forEach((source) => {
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
    id: createCrmOrgId("source"),
    type: "department",
    targetId: String(row.id),
    targetName: row.name,
    includeSubDepartments: Boolean(includeSubDepartments),
  };
}

function removeDescendantDepartmentSources(department, row) {
  const childIds = new Set((departmentById(row.id)?.childIds || []).map((id) => String(id)));
  if (!childIds.size) return;
  department.sources = (department.sources || []).filter((source) => (
    source.type !== "department" || !childIds.has(String(source.targetId))
  ));
}

function toggleDepartmentSource(row) {
  if (!canEdit.value) return;
  const department = activeDepartment.value;
  if (!department || !row?.id || departmentSourceForced(row.id)) return;
  const source = activeDepartmentSourceMap.value.get(String(row.id));
  if (source) {
    department.sources = (department.sources || []).filter((item) => item.id !== source.id);
  } else {
    department.sources = [...(department.sources || []), makeDepartmentSource(row, false)];
  }
  cleanupDepartmentMaps(department);
}

function setDepartmentIncludeSubDepartments(row, checked) {
  if (!canEdit.value) return;
  const department = activeDepartment.value;
  if (!department || !row?.id || departmentSourceForced(row.id)) return;
  const source = activeDepartmentSourceMap.value.get(String(row.id));
  if (source) {
    source.includeSubDepartments = Boolean(checked);
  } else if (checked) {
    department.sources = [...(department.sources || []), makeDepartmentSource(row, true)];
  }
  if (checked) {
    removeDescendantDepartmentSources(department, row);
    const next = new Set(expandedDepartmentIds.value);
    next.add(String(row.id));
    expandedDepartmentIds.value = next;
  }
  cleanupDepartmentMaps(department);
}

function employeeSourceChecked(employeeId) {
  return activeEmployeeSourceMap.value.has(String(employeeId || ""));
}

function makeEmployeeSource(row) {
  return {
    id: createCrmOrgId("source"),
    type: "employee",
    targetId: String(row.id),
    targetName: row.name,
  };
}

function toggleEmployeeSource(row) {
  if (!canEdit.value) return;
  const department = activeDepartment.value;
  if (!department || !row?.id) return;
  const source = activeEmployeeSourceMap.value.get(String(row.id));
  if (source) {
    department.sources = (department.sources || []).filter((item) => item.id !== source.id);
  } else {
    department.sources = [...(department.sources || []), makeEmployeeSource(row)];
  }
  cleanupDepartmentMaps(department);
}

function toggleExcluded(department, userId) {
  if (!canEdit.value) return;
  if (!department || !userId) return;
  const excluded = new Set(department.excludedUserIds || []);
  if (excluded.has(userId)) excluded.delete(userId);
  else excluded.add(userId);
  department.excludedUserIds = [...excluded];
  cleanupDepartmentMaps(department);
}

function setSalesGrade(department, userId, grade) {
  if (!canEdit.value || !department || !userId) return;
  const nextGrades = { ...(department.memberSalesGrades || {}) };
  if (CRM_ORG_SALES_GRADES.includes(grade)) nextGrades[userId] = grade;
  else delete nextGrades[userId];
  department.memberSalesGrades = nextGrades;
}

function setMemberLevel(department, userId, level) {
  if (!canEdit.value) return;
  if (!department || !userId) return;
  const normalizedLevel = normalizeMemberLevel(level);
  const nextLevels = { ...(department.memberLevels || {}) };
  if (normalizedLevel === "组长") {
    Object.keys(nextLevels).forEach((id) => {
      if (id !== userId && nextLevels[id] === "组长") {
        nextLevels[id] = CRM_ORG_DEFAULT_MEMBER_LEVEL;
      }
    });
  }
  nextLevels[userId] = normalizedLevel;
  department.memberLevels = nextLevels;
}

function openMentorPicker(userId) {
  if (!canEdit.value) return;
  const row = activeMemberRows.value.find((item) => item.employee.userId === userId);
  if (!activeDepartment.value || !row || row.excluded) return;
  closeFloatingPickers();
  mentorPicker.open = true;
  mentorPicker.userId = userId;
  mentorPicker.keyword = employeeLabel(employeeByUserId(row.mentorUserId));
  nextTick(() => {
    const input = Array.isArray(mentorPickerInput.value)
      ? mentorPickerInput.value.find(Boolean)
      : mentorPickerInput.value;
    input?.focus?.();
    input?.select?.();
  });
}

function mentorPickerOpenFor(userId) {
  return mentorPicker.open && mentorPicker.userId === userId;
}

function setMentor(department, userId, mentorUserId) {
  if (!canEdit.value) return;
  if (!department || !userId) return;
  const nextMentors = { ...(department.memberMentors || {}) };
  const normalizedMentorUserId = String(mentorUserId || "").trim();
  if (normalizedMentorUserId && normalizedMentorUserId !== userId) {
    nextMentors[userId] = normalizedMentorUserId;
  } else {
    delete nextMentors[userId];
  }
  department.memberMentors = nextMentors;
  mentorPicker.open = false;
}

function setBusinessUser(department, userId, businessUserId) {
  if (!canEdit.value) return;
  if (!department || !userId) return;
  const nextBusinessUsers = { ...(department.memberBusinessUsers || {}) };
  const normalizedBusinessUserId = String(businessUserId || "").trim();
  if (normalizedBusinessUserId && normalizedBusinessUserId !== userId) {
    nextBusinessUsers[userId] = normalizedBusinessUserId;
  } else {
    delete nextBusinessUsers[userId];
  }
  department.memberBusinessUsers = nextBusinessUsers;
}

function handleMentorKeydown(event) {
  if (event.key === "Escape") {
    mentorPicker.open = false;
    return;
  }
  if (event.key !== "Enter") return;
  const first = filteredMentorChoices.value[0];
  if (!first) return;
  event.preventDefault();
  setMentor(activeDepartment.value, mentorPicker.userId, first.userId);
}

function openMemberRegionPicker(userId) {
  const row = activeMemberRows.value.find((item) => item.employee.userId === userId);
  if (!activeDepartment.value || !row || row.excluded) return;
  closeFloatingPickers();
  memberRegionPicker.open = true;
  memberRegionPicker.userId = userId;
  memberRegionPicker.keyword = "";
  nextTick(() => {
    const input = Array.isArray(regionPickerInput.value)
      ? regionPickerInput.value.find(Boolean)
      : regionPickerInput.value;
    input?.focus?.();
    input?.select?.();
  });
}

function memberRegionPickerOpenFor(userId) {
  return memberRegionPicker.open && memberRegionPicker.userId === userId;
}

function filteredMemberRegionChoices(department, userId) {
  const selected = new Set(plannedRegionsFor(department, userId));
  const q = memberRegionPicker.keyword.trim().toLowerCase();
  return provinceChoices.value
    .filter((province) => !selected.has(province))
    .filter((province) => !q || matchesRegion(q, province));
}

function addMemberRegion(department, userId, province) {
  if (!department || !userId) return;
  const normalizedProvince = String(province || "").trim();
  if (!normalizedProvince) return;
  const current = plannedRegionsFor(department, userId);
  department.memberPlannedRegions = {
    ...(department.memberPlannedRegions || {}),
    [userId]: [...current, normalizedProvince],
  };
  memberRegionPicker.open = false;
}

function removeMemberRegion(department, userId, province) {
  if (!department || !userId) return;
  const nextRegions = plannedRegionsFor(department, userId).filter((item) => item !== province);
  const nextMap = { ...(department.memberPlannedRegions || {}) };
  if (nextRegions.length) nextMap[userId] = nextRegions;
  else delete nextMap[userId];
  department.memberPlannedRegions = nextMap;
}

function handleMemberRegionKeydown(event, department, userId) {
  if (event.key === "Escape") {
    memberRegionPicker.open = false;
    return;
  }
  if (event.key !== "Enter") return;
  const first = filteredMemberRegionChoices(department, userId)[0];
  if (!first) return;
  event.preventDefault();
  addMemberRegion(department, userId, first);
}

function exactEmployeePickerChoice(keyword, excludedUserId = "") {
  const normalizedKeyword = String(keyword || "").trim().toLowerCase();
  if (!normalizedKeyword) return null;
  const matches = employees.value.filter((employee) => (
    employee.userId !== excludedUserId
    && [employeeLabel(employee), employee.userId]
      .some((value) => String(value || "").trim().toLowerCase() === normalizedKeyword)
  ));
  return matches.length === 1 ? matches[0] : null;
}

function commitPendingPickerValues() {
  if (supervisorPicker.open) {
    const keyword = supervisorPicker.keyword.trim();
    const currentSupervisorName = employeeLabel(activeSupervisor.value).trim();
    if (keyword !== currentSupervisorName) {
      if (!keyword) clearSupervisor();
      else {
        const employee = exactEmployeePickerChoice(keyword);
        if (!employee) throw new Error("请先从下拉列表中选择大区主管");
        setSupervisor(employee);
      }
    }
  }
  if (mentorPicker.open) {
    const keyword = mentorPicker.keyword.trim();
    const row = activeMemberRows.value.find((item) => item.employee.userId === mentorPicker.userId);
    const currentMentorName = employeeLabel(employeeByUserId(row?.mentorUserId || "")).trim();
    if (keyword !== currentMentorName) {
      if (!keyword) setMentor(activeDepartment.value, mentorPicker.userId, "");
      else {
        const employee = exactEmployeePickerChoice(keyword, mentorPicker.userId);
        if (!employee) throw new Error("请先从下拉列表中选择师傅");
        setMentor(activeDepartment.value, mentorPicker.userId, employee.userId);
      }
    }
  }
  if (memberRegionPicker.open && memberRegionPicker.keyword.trim()) {
    const province = provinceChoices.value.find((item) => item === memberRegionPicker.keyword.trim());
    if (!province) throw new Error("请先从下拉列表中选择规划区域");
    addMemberRegion(activeDepartment.value, memberRegionPicker.userId, province);
  }
  closeFloatingPickers();
}

async function loadRegionChoices() {
  try {
    const data = await loadRegionDirectory();
    regionChoices.value = (Array.isArray(data?.items) ? data.items : [])
      .map((item) => String(item?.name || item || "").trim())
      .filter(Boolean);
  } catch (error) {
    regionChoices.value = [];
    errorMessage.value = error?.message || '区域加载失败';
  }
}

function startEditing() {
  if (loading.value || saving.value || !settingsBaselineReady.value) return;
  closeFloatingPickers();
  saveSucceeded.value = false;
  errorMessage.value = "";
  editing.value = true;
}

async function finishEditing() {
  closeFloatingPickers();
  closeDeleteConfirm();
  discardOpen.value = false;
  editing.value = false;
  await nextTick();
  if (!saving.value) editButton.value?.focus();
}

function discardChanges() {
  if (saving.value) return;
  crmRegionDrafts.value = JSON.parse(savedDraftSnapshot.value);
  resetActiveSelection();
  errorMessage.value = "";
  saveSucceeded.value = false;
  finishEditing();
}

function cancelEditing() {
  if (saving.value) return;
  if (hasUnsavedSettings.value) discardOpen.value = true;
  else discardChanges();
}

async function loadData() {
  if (!props.compact && (saving.value || editing.value)) return;
  loading.value = true;
  errorMessage.value = "";
  saveSucceeded.value = false;
  try {
    const [settingsData] = await Promise.all([
      props.loadCrmSalesOrgSettings(),
      props.compact ? loadRegionChoices() : Promise.resolve(),
    ]);
    managementScope.value = settingsData?.managementScope || null;
    const directoryData = !globalManagement.value && settingsData?.directory
      ? settingsData.directory : await props.loadCrmPermissionDirectory();
    departmentTree.value = normalizeDirectoryDepartmentTree(directoryData?.departments || []);
    departments.value = flattenDirectoryDepartments(departmentTree.value);
    employees.value = normalizeCurrentDirectoryEmployees(directoryData?.employees || []);

    const backendSettings = Array.isArray(settingsData?.salesOrgSettings) ? settingsData.salesOrgSettings : [];
    const normalized = prepareSettingsForDisplay(backendSettings);
    crmRegionDrafts.value = normalized.length || !globalManagement.value ? normalized : defaultSettings();
    resetActiveSelection();
    settingsSnapshot.value = serializeSettings(crmRegionDrafts.value);
    savedDraftSnapshot.value = JSON.stringify(crmRegionDrafts.value);
    settingsBaselineReady.value = true;
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "销售组织加载失败";
  } finally {
    loading.value = false;
  }
}

async function saveSettings() {
  if (saving.value || loading.value || !canEdit.value) return;
  errorMessage.value = "";
  saveSucceeded.value = false;
  try {
    commitPendingPickerValues();
    const payload = normalizeForSave(crmRegionDrafts.value);
    saving.value = true;
    closeFloatingPickers();
    const response = await props.saveCrmSalesOrgSettings(payload);
    const persistedData = response?.managementScope ? response : await props.loadCrmSalesOrgSettings();
    if (!Array.isArray(persistedData?.salesOrgSettings)) {
      throw new Error("服务器未返回已保存的销售组织配置，请刷新后重试");
    }
    const savedSettings = persistedData.salesOrgSettings;
    if (globalManagement.value && serializeSettings(savedSettings) !== serializeSettings(payload)) {
      throw new Error("保存结果与提交内容不一致，请刷新后重试");
    }
    crmRegionDrafts.value = normalizeSettings(savedSettings);
    managementScope.value = persistedData?.managementScope || managementScope.value;
    resetActiveSelection();
    settingsSnapshot.value = serializeSettings(crmRegionDrafts.value);
    savedDraftSnapshot.value = JSON.stringify(crmRegionDrafts.value);
    settingsBaselineReady.value = true;
    saveSucceeded.value = true;
    if (!props.compact) await finishEditing();
    emit("saved");
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "销售组织保存失败";
  } finally {
    saving.value = false;
    if (!props.compact && !editing.value) {
      await nextTick();
      editButton.value?.focus();
    }
  }
}

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointerDown);
  loadData();
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointerDown);
  emit("dirty-change", false);
});

watch(hasUnsavedSettings, (dirty) => {
  if (dirty) saveSucceeded.value = false;
  emit("dirty-change", dirty);
}, { immediate: true });

defineExpose({
  isBusy: () => saving.value,
  hasPendingChanges: () => hasUnsavedSettings.value || saving.value,
});
</script>

<template>
  <div class="flex w-full flex-col gap-4" :class="compact ? 'min-h-full px-0 pb-6' : 'min-h-full xl:h-full xl:min-h-0'">
    <div class="flex shrink-0 flex-wrap items-start gap-3" :class="compact ? 'justify-between' : 'justify-end'">
      <div v-if="compact">
        <h2 class="text-lg font-semibold text-slate-900">销售组织管理</h2>
        <p class="mt-1 text-sm text-slate-500">维护 CRM 大区、销售部门和业务员管理关系。</p>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <button
          v-if="compact || !editing"
          type="button"
          class="inline-flex h-9 items-center gap-2 rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-60"
          :disabled="loading || saving"
          @click="loadData"
        >
          <RefreshCw class="h-4 w-4" :class="{ 'animate-spin': loading }" />
          刷新
        </button>
        <button
          v-if="!compact && !editing && hasManagementAccess"
          ref="editButton"
          type="button"
          class="inline-flex h-9 items-center gap-2 rounded-md bg-blue-600 px-4 text-sm font-medium text-white hover:bg-blue-700 disabled:bg-blue-300"
          :disabled="loading || saving || !settingsBaselineReady"
          @click="startEditing"
        >
          <Pencil class="h-4 w-4" />
          编辑
        </button>
        <button
          v-if="!compact && editing"
          type="button"
          data-sales-org-floating
          class="inline-flex h-9 items-center gap-2 rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-60"
          :disabled="saving"
          @click="cancelEditing"
        >取消</button>
        <button
          v-if="compact || editing"
          type="button"
          data-sales-org-floating
          class="inline-flex h-9 items-center gap-2 rounded-md bg-blue-600 px-4 text-sm font-medium text-white hover:bg-blue-700 disabled:bg-blue-300"
          :disabled="loading || saving || !hasUnsavedSettings"
          @click="saveSettings"
        >
          <LoaderCircle v-if="saving" class="h-4 w-4 animate-spin" />
          {{ saveButtonText }}
        </button>
      </div>
    </div>

    <div v-if="errorMessage" role="alert" class="rounded-md border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
      {{ errorMessage }}
    </div>

    <div v-if="loading" class="rounded-md border border-slate-200 bg-white p-6 text-sm text-slate-500">
      正在加载销售组织...
    </div>

    <div
      v-else
      class="grid gap-4 xl:grid-cols-[260px_310px_minmax(0,1fr)]"
      :class="compact ? 'min-h-[640px]' : 'min-h-[640px] flex-1 xl:min-h-0 xl:grid-rows-[minmax(0,1fr)]'"
    >
      <section class="flex min-h-0 min-w-0 flex-col rounded-md border border-slate-200 bg-white shadow-sm">
        <div class="flex items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
          <div class="flex items-center gap-2">
            <Layers3 class="h-4 w-4 text-blue-600" />
            <h3 class="text-sm font-semibold text-slate-900">大区</h3>
          </div>
          <button
            v-if="compact || editing"
            type="button"
            class="inline-flex h-8 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-medium text-white hover:bg-blue-700"
            :disabled="!canEdit"
            v-show="globalManagement"
            @click="addRegion"
          >
            <Plus class="h-3.5 w-3.5" />
            新建
          </button>
        </div>
        <div class="min-h-0 flex-1 space-y-2 overflow-auto p-3">
          <button
            v-for="region in visibleRegions"
            :key="region.id"
            type="button"
            class="group flex w-full items-start justify-between gap-2 rounded-md border px-3 py-2.5 text-left transition-colors"
            :class="region.id === activeRegionId ? 'border-blue-300 bg-blue-50 text-blue-800 shadow-sm' : 'border-slate-200 bg-white text-slate-700 hover:border-blue-200 hover:bg-blue-50/50'"
            @click="selectRegion(region)"
          >
            <span class="min-w-0">
              <span class="block truncate text-sm font-semibold">{{ displayRegionName(region) }}</span>
              <span v-if="compact || !isOtherRegion(region)" class="mt-1 flex min-w-0 items-center gap-1 text-xs" :class="region.id === activeRegionId ? 'text-blue-500' : 'text-slate-400'">
                <UserRound class="h-3.5 w-3.5 shrink-0" />
                <span class="truncate">{{ employeeLabel(employeeByUserId(region.supervisorUserId)) || "未设置主管" }}</span>
              </span>
            </span>
            <span
              v-if="canEdit && globalManagement && crmRegionDrafts.length > 1 && !isProtectedRegion(region)"
              class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-slate-400 hover:bg-red-50 hover:text-red-600"
              @click.stop="requestDeleteRegion(region)"
            >
              <Trash2 class="h-3.5 w-3.5" />
            </span>
          </button>
          <button v-if="!compact && globalManagement && loadCrmDepartedMembers" type="button" :aria-pressed="viewingDeparted" class="flex w-full items-center gap-2 rounded-md border px-3 py-3 text-left text-sm font-semibold transition-colors" :class="viewingDeparted ? 'border-blue-300 bg-blue-50 text-blue-800 shadow-sm' : 'border-slate-200 bg-white text-slate-700 hover:border-blue-200 hover:bg-blue-50/50'" @click="selectDepartedMembers">
            <UsersRound class="h-4 w-4" />离职成员
          </button>
        </div>
      </section>

      <CrmDepartedMembers v-if="viewingDeparted" :load-members="loadCrmDepartedMembers" />

      <section v-if="!viewingDeparted" class="flex min-h-0 min-w-0 flex-col rounded-md border border-slate-200 bg-white shadow-sm">
        <div class="border-b border-slate-100 px-4 py-3">
          <div class="flex items-center gap-2">
            <Building2 class="h-4 w-4 text-blue-600" />
            <h3 class="text-sm font-semibold text-slate-900">CRM 部门</h3>
          </div>
          <div v-if="activeRegion" class="mt-3 space-y-2">
            <label class="block">
              <span class="mb-1 block text-xs font-medium text-slate-500">大区名称</span>
              <span v-if="!compact && isOtherRegion(activeRegion)" class="flex h-9 items-center rounded-md border border-slate-200 bg-slate-50 px-3 text-sm font-medium text-slate-500">其他在职成员</span>
              <input
                v-else
                v-model.trim="activeRegion.name"
                :disabled="!canEdit || !managesRegion(activeRegion) || isProtectedRegion(activeRegion)"
                class="h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                :class="{ 'bg-slate-50 text-slate-500': isProtectedRegion(activeRegion) }"
              />
            </label>
            <div v-if="!isProtectedRegion(activeRegion)">
              <span class="mb-1 block text-xs font-medium text-slate-500">大区主管</span>
              <CrmSearchableSelect
                v-if="(compact || editing) && globalManagement"
                :disabled="!canEdit"
                :employee-directory="compact ? null : employees"
                :model-value="activeRegion.supervisorUserId"
                :options="employees.map(employee => ({ value: employee.userId, label: employeeLabel(employee), searchText: `${employeeDepartmentLabel(employee)} ${employee.userId}` }))"
                size="large"
                placeholder="选择主管"
                search-placeholder="搜索姓名、部门或ID"
                empty-text="无匹配成员"
                aria-label="大区主管"
                @change="$event ? setSupervisor(employeeByUserId($event)) : clearSupervisor()"
              />
              <span v-else aria-label="大区主管" class="flex h-9 items-center text-sm font-medium text-slate-800">
                {{ employeeLabel(activeSupervisor) || '—' }}
              </span>
            </div>
          </div>
        </div>

        <div class="flex items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
          <span class="text-sm font-semibold text-slate-800">部门列表</span>
          <button
            v-if="compact || editing"
            type="button"
            class="inline-flex h-8 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-60"
            :disabled="!canEdit || !activeRegion || isProtectedRegion(activeRegion)"
            v-show="managesRegion(activeRegion)"
            @click="addDepartment"
          >
            <Plus class="h-3.5 w-3.5" />
            新建
          </button>
        </div>
        <div class="min-h-0 flex-1 space-y-2 overflow-auto p-3">
          <div
            v-for="department in activeRegion?.departments || []"
            :key="department.id"
            class="group rounded-md border px-3 py-2 transition-colors"
            :class="department.id === activeDepartmentId ? 'border-blue-300 bg-blue-50 shadow-sm' : 'border-slate-200 bg-white hover:border-blue-200'"
            @click="selectDepartment(department)"
          >
            <div class="flex items-center justify-between gap-2">
              <span v-if="!compact && isOtherDepartment(department)" class="min-w-0 flex-1 px-1 py-1 text-sm font-semibold text-slate-500">其他在职成员</span>
              <input
                v-else
                v-model.trim="department.name"
                :aria-label="`CRM部门名称：${department.name}`"
                :readonly="!canEdit"
                :disabled="isProtectedDepartment(department)"
                class="min-w-0 flex-1 rounded-sm border border-transparent bg-transparent px-1 py-1 text-sm font-semibold text-slate-800 outline-none transition-colors focus:border-blue-300 focus:bg-white focus:ring-2 focus:ring-blue-50"
                :class="{ 'text-slate-500': isProtectedDepartment(department) }"
                @focus="selectDepartment(department)"
                @click.stop="!compact && selectDepartment(department)"
              />
              <button
                v-if="canEdit && managesRegion(activeRegion) && !isProtectedDepartment(department)"
                type="button"
                class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-slate-400 hover:bg-red-50 hover:text-red-600"
                @click.stop="requestDeleteDepartment(activeRegion, department)"
              >
                <Trash2 class="h-3.5 w-3.5" />
              </button>
            </div>
            <div class="mt-1 flex items-center justify-between gap-3 text-xs text-slate-400">
              <template v-if="isOtherDepartment(department)">
                <span class="truncate">在职 {{ activeMembersForDepartment(department).length }}</span>
                <span v-if="compact" class="truncate">历史 {{ historicalMembersForDepartment(department).length }}</span>
              </template>
              <template v-else>
                <span class="truncate">成员 {{ activeMembersForDepartment(department).length }}</span>
                <span class="truncate">排除 {{ excludedEmployeesForDepartment(department).length }}</span>
              </template>
            </div>
          </div>
          <div v-if="!activeRegion?.departments?.length" class="rounded-md border border-dashed border-slate-200 bg-slate-50 px-3 py-8 text-center text-sm text-slate-400">
            暂无 CRM 部门
          </div>
        </div>
      </section>

      <section v-if="!viewingDeparted" class="flex min-h-0 min-w-0 flex-col rounded-md border border-slate-200 bg-white shadow-sm">
        <div class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
          <div class="flex min-w-0 items-center gap-2">
            <UsersRound class="h-4 w-4 text-blue-600" />
            <div class="min-w-0">
              <h3 class="truncate text-sm font-semibold text-slate-900">{{ displayDepartmentName(activeDepartment) }}</h3>
              <p class="mt-0.5 text-xs text-slate-400">
                <template v-if="isOtherDepartment(activeDepartment)">
                  在职 {{ activeIncludedEmployees.length }}<template v-if="compact"> · 历史 {{ activeHistoricalMembers.length }}</template>
                </template>
                <template v-else>
                  成员 {{ activeIncludedEmployees.length }} · 排除 {{ activeExcludedEmployees.length }}
                </template>
              </p>
            </div>
          </div>
          <div class="flex items-center gap-2 rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-500">
            <ShieldCheck class="h-3.5 w-3.5" />
            <span>{{ hasUnsavedSettings ? "未保存" : "已同步" }}</span>
          </div>
        </div>

        <div v-if="!activeDepartment" class="flex min-h-0 flex-1 items-center justify-center p-8 text-sm text-slate-400">
          暂无可维护部门
        </div>

        <div v-else class="flex min-h-0 flex-1 flex-col overflow-hidden">
          <div
            class="grid gap-3 border-b border-slate-100 p-4"
            :class="isOtherDepartment(activeDepartment) ? 'lg:grid-cols-1' : 'lg:grid-cols-2'"
          >
            <div
              v-for="group in sourceGroups"
              :key="group.id"
              class="rounded-md border border-slate-200 bg-white"
            >
              <div class="flex items-center justify-between gap-3 border-b border-slate-100 bg-slate-50 px-3 py-2">
                <div class="flex min-w-0 items-center gap-2">
                  <component :is="group.icon" class="h-4 w-4 shrink-0 text-slate-500" />
                  <span class="text-sm font-semibold text-slate-800">{{ group.label }}</span>
                </div>
                <button
                  v-if="canEdit && !isUnassignedDepartment(activeDepartment)"
                  type="button"
                  data-sales-org-floating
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
                    :key="source.id"
                    class="inline-flex h-8 max-w-[260px] items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5 text-xs font-medium text-slate-700"
                  >
                    <span class="min-w-0 truncate">{{ sourceDisplayName(source) }}</span>
                    <span
                      v-if="source.type === 'department' && sourceIncludesSubDepartments(source)"
                      class="shrink-0 rounded-sm border border-amber-300 bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold leading-none text-amber-700"
                    >
                      含下级
                    </span>
                    <button
                      v-if="canEdit"
                      type="button"
                      :aria-label="`移除${sourceDisplayName(source)}`"
                      class="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-sm text-slate-400 hover:bg-red-50 hover:text-red-500"
                      @click="removeSource(activeDepartment, source.id)"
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

          <div v-if="isOtherDepartment(activeDepartment)" class="min-h-0 flex-1 overflow-auto">
            <table class="w-full min-w-[520px] table-fixed border-collapse text-sm">
              <caption class="sr-only">其他部门人员名单</caption>
              <colgroup>
                <col style="width:34%" />
                <col style="width:42%" />
                <col style="width:24%" />
              </colgroup>
              <thead class="sticky top-0 z-20 bg-slate-50">
                <tr class="text-center text-xs text-slate-500">
                  <th scope="col" class="border-b border-slate-200 px-3 py-2 font-semibold">姓名</th>
                  <th scope="col" class="border-b border-slate-200 px-3 py-2 font-semibold">员工 ID</th>
                  <th scope="col" class="border-b border-slate-200 px-3 py-2 font-semibold">状态</th>
                </tr>
              </thead>
              <tbody>
                <tr v-if="!activeOtherDepartmentRows.length">
                  <td colspan="3" class="px-4 py-12 text-center text-sm text-slate-400">暂无人员</td>
                </tr>
                <tr
                  v-for="row in activeOtherDepartmentRows"
                  :key="row.key"
                  class="hover:bg-slate-50"
                >
                  <td class="border-b border-slate-100 px-3 py-2.5 text-center font-semibold text-slate-900">
                    {{ row.name }}
                  </td>
                  <td class="break-all border-b border-slate-100 px-3 py-2.5 text-center font-mono text-xs text-slate-600">
                    {{ row.userId || "无" }}
                  </td>
                  <td class="border-b border-slate-100 px-3 py-2.5 text-center">
                    <span
                      class="inline-flex min-h-7 items-center rounded-sm px-2 text-xs font-semibold"
                      :class="row.active ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-600'"
                    >
                      {{ row.status }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div v-else class="min-h-0 flex-1 overflow-auto">
            <table class="w-full table-fixed border-collapse text-sm" :class="compact ? 'min-w-[920px]' : 'min-w-[780px]'">
              <caption class="sr-only">销售部门成员名单</caption>
              <colgroup v-if="compact">
                <col style="width:15%" />
                <col style="width:11%" />
                <col style="width:18%" />
                <col style="width:18%" />
                <col style="width:28%" />
                <col style="width:10%" />
              </colgroup>
              <colgroup v-else>
                <col style="width:18%" />
                <col style="width:12%" />
                <col style="width:18%" />
                <col style="width:18%" />
                <col style="width:20%" />
                <col style="width:14%" />
              </colgroup>
              <thead class="sticky top-0 z-20 bg-slate-50">
                <tr class="text-center text-xs text-slate-500">
                  <th scope="col" class="border-b border-slate-200 px-3 py-2 font-semibold">姓名</th>
                  <th scope="col" class="border-b border-slate-200 px-3 py-2 font-semibold">{{ compact ? '级别' : '身份' }}</th>
                  <th v-if="!compact" scope="col" class="border-b border-slate-200 px-3 py-2 font-semibold">级别</th>
                  <th scope="col" class="border-b border-slate-200 px-3 py-2 font-semibold">师傅</th>
                  <th scope="col" class="border-b border-slate-200 px-3 py-2 font-semibold">商务</th>
                  <th v-if="compact" scope="col" class="border-b border-slate-200 px-3 py-2 font-semibold">规划区域</th>
                  <th scope="col" class="border-b border-slate-200 px-3 py-2 font-semibold">状态</th>
                </tr>
              </thead>
              <tbody>
                <tr v-if="!activeMemberRows.length">
                  <td colspan="6" class="px-4 py-12 text-center text-sm text-slate-400">暂无成员</td>
                </tr>
                <tr
                  v-for="row in activeMemberRows"
                  :key="row.employee.userId"
                  class="transition-colors"
                  :class="row.excluded ? 'bg-slate-50 text-slate-400' : 'hover:bg-blue-50/40'"
                >
                  <td class="border-b border-slate-100 px-3 py-2 text-center">
                    <button
                      type="button"
                      class="mx-auto block max-w-full truncate font-semibold transition-colors"
                      :disabled="!canEdit"
                      :class="row.excluded ? 'text-slate-400 line-through decoration-slate-400 decoration-2' : 'text-slate-900 hover:text-blue-700'"
                      @click="toggleExcluded(activeDepartment, row.employee.userId)"
                    >
                      {{ employeeLabel(row.employee) }}
                    </button>
                  </td>
                  <td class="border-b border-slate-100 px-3 py-2 text-center">
                    <CrmSearchableSelect
                      v-if="compact || editing"
                      :model-value="row.level"
                      :options="CRM_ORG_MEMBER_LEVELS"
                      class="mx-auto w-[78px]"
                      :clearable="false"
                      :disabled="!canEdit || row.excluded"
                      align-right
                      :search-placeholder="compact ? '搜索等级' : '搜索身份'"
                      :aria-label="`${employeeLabel(row.employee)}的${compact ? '成员等级' : '身份'}`"
                      @change="setMemberLevel(activeDepartment, row.employee.userId, $event)"
                    />
                    <span
                      v-else
                      :aria-label="`${employeeLabel(row.employee)}的身份`"
                      class="inline-flex h-7 items-center justify-center rounded-md border px-2.5 text-xs font-semibold"
                      :class="CRM_ORG_MEMBER_LEVEL_BADGES[row.level]"
                    >{{ row.level }}</span>
                  </td>
                  <td v-if="!compact" class="border-b border-slate-100 px-3 py-2 text-center">
                    <CrmSearchableSelect
                      v-if="editing"
                      :model-value="row.salesGrade"
                      :options="CRM_ORG_SALES_GRADES"
                      :disabled="!canEdit || row.excluded"
                      placeholder="选择级别"
                      search-placeholder="搜索级别"
                      :aria-label="`${employeeLabel(row.employee)}的业务员级别`"
                      @change="setSalesGrade(activeDepartment, row.employee.userId, $event)"
                    />
                    <span v-else :aria-label="`${employeeLabel(row.employee)}的业务员级别`">
                      <span v-if="row.salesGrade" class="inline-flex h-7 items-center justify-center rounded-md border px-2.5 text-xs font-semibold" :class="CRM_ORG_SALES_GRADE_BADGES[row.salesGrade]">{{ row.salesGrade }}</span>
                      <span v-else class="text-slate-400">—</span>
                    </span>
                  </td>
                  <td class="border-b border-slate-100 px-3 py-2 text-center">
                    <CrmSearchableSelect
                      v-if="compact || editing"
                      :employee-directory="compact ? null : employees"
                      :model-value="row.mentorUserId"
                      :options="employeeSelectOptions(row.employee.userId)"
                      :disabled="!canEdit || row.excluded"
                      placeholder="选择师傅"
                      search-placeholder="搜索姓名、部门或ID"
                      empty-text="无匹配成员"
                      :aria-label="`${employeeLabel(row.employee)}的师傅`"
                      @change="setMentor(activeDepartment, row.employee.userId, $event)"
                    />
                    <span
                      v-else
                      :aria-label="`${employeeLabel(row.employee)}的师傅`"
                      class="block truncate leading-8"
                      :class="row.excluded ? 'text-slate-400' : 'text-slate-700'"
                      :title="employeeLabel(employeeByUserId(row.mentorUserId)) || '—'"
                    >{{ employeeLabel(employeeByUserId(row.mentorUserId)) || '—' }}</span>
                  </td>
                  <td class="border-b border-slate-100 px-3 py-2 text-center">
                    <CrmSearchableSelect
                      v-if="compact || editing"
                      :employee-directory="compact ? null : employees"
                      :model-value="row.businessUserId"
                      :options="employeeSelectOptions(row.employee.userId)"
                      :disabled="!canEdit || row.excluded"
                      placeholder="选择商务"
                      search-placeholder="搜索姓名、部门或ID"
                      empty-text="无匹配成员"
                      :aria-label="`${employeeLabel(row.employee)}的商务`"
                      @change="setBusinessUser(activeDepartment, row.employee.userId, $event)"
                    />
                    <span
                      v-else
                      :aria-label="`${employeeLabel(row.employee)}的商务`"
                      class="block truncate leading-8"
                      :class="row.excluded ? 'text-slate-400' : 'text-slate-700'"
                      :title="employeeLabel(employeeByUserId(row.businessUserId)) || '—'"
                    >{{ employeeLabel(employeeByUserId(row.businessUserId)) || '—' }}</span>
                  </td>
                  <td v-if="compact" class="border-b border-slate-100 px-3 py-2 text-left">
                    <div class="flex min-w-0 flex-wrap items-center gap-1.5">
                      <span
                        v-for="province in row.plannedRegions"
                        :key="`${row.employee.userId}-region-${province}`"
                        class="inline-flex h-7 max-w-[112px] items-center gap-1 rounded-sm border border-blue-600 bg-blue-600 px-2 text-xs font-medium text-white"
                      >
                        <span class="truncate">{{ province }}</span>
                        <button
                          v-if="!row.excluded"
                          type="button"
                          class="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-sm text-blue-100 hover:bg-blue-700 hover:text-white"
                          @click.stop="removeMemberRegion(activeDepartment, row.employee.userId, province)"
                        >
                          <X class="h-3 w-3" />
                        </button>
                      </span>
                      <span v-if="!row.plannedRegions.length" class="text-xs text-slate-400">暂无规划区域</span>
                      <div v-if="!row.excluded" class="relative">
                        <button
                          type="button"
                          data-sales-org-floating
                          class="inline-flex h-7 items-center rounded-sm border border-dashed border-blue-300 bg-white px-2 text-xs font-medium text-blue-700 transition-colors hover:bg-blue-50"
                          @click.stop="openMemberRegionPicker(row.employee.userId)"
                        >
                          添加
                        </button>
                        <div
                          v-if="memberRegionPickerOpenFor(row.employee.userId)"
                          data-sales-org-floating
                          class="absolute right-0 top-8 z-40 w-[220px] rounded-md border border-slate-200 bg-white p-2 text-left shadow-lg"
                          @mousedown.stop
                          @click.stop
                        >
                          <input
                            ref="regionPickerInput"
                            v-model.trim="memberRegionPicker.keyword"
                            class="mb-1.5 h-8 w-full rounded-sm border border-slate-200 bg-white px-2 text-xs text-slate-700 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                            placeholder="搜索省份"
                            @keydown="handleMemberRegionKeydown($event, activeDepartment, row.employee.userId)"
                          />
                          <div class="max-h-[220px] overflow-y-auto">
                            <button
                              v-for="province in filteredMemberRegionChoices(activeDepartment, row.employee.userId)"
                              :key="`${row.employee.userId}-region-choice-${province}`"
                              type="button"
                              class="flex h-8 w-full items-center rounded-sm px-2 text-left text-xs font-medium text-slate-600 transition-colors hover:bg-blue-50 hover:text-blue-700"
                              @click="addMemberRegion(activeDepartment, row.employee.userId, province)"
                            >
                              {{ province }}
                            </button>
                            <div v-if="!filteredMemberRegionChoices(activeDepartment, row.employee.userId).length" class="px-2 py-3 text-center text-xs text-slate-400">
                              无匹配省份
                            </div>
                          </div>
                        </div>
                      </div>
                    </div>
                  </td>
                  <td class="border-b border-slate-100 px-3 py-2 text-center">
                    <button
                      type="button"
                      class="inline-flex h-8 items-center justify-center rounded-md px-2.5 text-xs font-semibold transition-colors"
                      :disabled="!canEdit"
                      :class="row.excluded ? 'bg-slate-200 text-slate-500 hover:bg-slate-300' : 'bg-emerald-50 text-emerald-700 hover:bg-orange-50 hover:text-orange-700'"
                      @click="toggleExcluded(activeDepartment, row.employee.userId)"
                    >
                      {{ row.excluded ? "已排除" : "启用" }}
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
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
        :class="sourcePicker.type === 'department' ? 'h-[640px] w-[760px]' : 'h-[560px] w-[560px]'"
        @click.stop
      >
        <div class="flex items-center justify-between gap-3 border-b border-slate-100 px-4 py-4">
          <div>
            <div class="text-base font-semibold text-slate-900">添加{{ sourceTypeLabel(sourcePicker.type) }}</div>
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
              :placeholder="sourcePicker.type === 'department' ? '搜索部门或者首字母' : '搜索姓名或者首字母'"
              @keydown="handleSourceKeydown"
            />
          </div>
        </div>
        <div v-if="sourcePicker.type === 'department'" class="flex min-h-0 flex-1 p-3">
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
                    :disabled="departmentSourceForced(row.id) || (!departmentSourceChecked(row.id) && !canAddDepartmentSource(row))"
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
                    :disabled="departmentSourceForced(row.id) || (!departmentSourceIncludesChildren(row.id) && !canAddDepartmentSource(row, true))"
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

    <div
      v-if="deleteConfirm.open"
      class="fixed inset-0 z-[180] flex items-center justify-center bg-slate-950/40 p-4"
      v-backdrop-dismiss="closeDeleteConfirm"
    >
      <div class="w-[360px] max-w-[calc(100vw-32px)] rounded-md border border-slate-200 bg-white shadow-xl" @click.stop>
        <div class="border-b border-slate-100 px-4 py-3">
          <div class="text-sm font-semibold text-slate-900">删除{{ deleteConfirm.type === "region" ? "大区" : "CRM部门" }}</div>
          <div class="mt-1 text-xs leading-5 text-slate-500">{{ deleteConfirm.name }}</div>
        </div>
        <div class="flex justify-end gap-2 px-4 py-3">
          <button
            type="button"
            class="inline-flex h-8 items-center rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-600 hover:bg-slate-50"
            @click="closeDeleteConfirm"
          >
            取消
          </button>
          <button
            type="button"
            class="inline-flex h-8 items-center rounded-md bg-red-600 px-3 text-sm font-medium text-white hover:bg-red-700"
            @click="confirmDelete"
          >
            删除
          </button>
        </div>
      </div>
    </div>
    <PlatformUnsavedChangesDialog :open="discardOpen" @cancel="discardOpen = false" @confirm="discardChanges" />
  </div>
</template>
