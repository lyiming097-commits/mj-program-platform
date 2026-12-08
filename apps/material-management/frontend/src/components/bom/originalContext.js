// Extracted BOM-only workspace behavior. Product and platform boundaries are explicit adapters.
import {computed} from "vue";
import {reactive} from "vue";
import {ref} from "vue";
import {apiDelete} from "@/api";
import {apiGet} from "@/api";
import {apiPut} from "@/api";
import {Building2} from "@lucide/vue";
import {UserRound} from "@lucide/vue";
import {nextTick} from "vue";
import {apiPatch} from "@/api";
import {apiPost} from "@/api";
export function createOriginalBomContext(adapters){
const {canManageBaseBomManagement,baseBomView,products,productCategoryRows,productListLoading,getProduct,notify,openOverlayProductDrawerFromBaseBom,openOverlayProductDrawerBomTab,openProductDrawerBomTab,loadProductDetail,selectedProduct,overlayProduct,ensureProductBomCombinationEditMode,snapshotForm,overlayProductBomCombinationGroupOptions,currentProductBomCombinationGroupOptions,overlayProductBomCombinationGroupId,selectedProductBomCombinationGroupId,openProductBomBind,openProductBomImport,openProductBomCreate,askConfirm,archiveSaving,archiveEndpoint,applyProductBomBindingResponse,formatApiError,saveProductBomQuantity,requestUnbindProductBom,openProductBomMaterialDetail,pendingBaseBomMaterialDetail,setBaseBomDraftDirty,requestNavigationWithDiscard,applyBaseBomMaterialChange,formatShortDateTime,productFieldPermissions,floatingLayerBinding,baseBomMaterialChange,activeModule,systemSettingsView,bomManagementSettingsView,productDrawerTitle}=adapters;
const PRODUCT_BOM_COMBINATION_FILTER_FIELDS = [
  { key: "materialCategory", label: "物料分类" },
  { key: "supplyType", label: "来源类型" },
  { key: "subjectLevelOne", label: "一级科目" },
  { key: "subjectLevelTwo", label: "二级科目" },
  { key: "subjectLevelThree", label: "三级科目" },
];

const PRODUCT_BOM_UNGROUPED_ID = "__ungrouped__";

const BOM_GROUP_SCOPE_SECTIONS = [
  { key: "departments", label: "部门", empty: "未添加部门", icon: Building2 },
  { key: "employees", label: "人员", empty: "未添加人员", icon: UserRound },
];

const BOM_PERMISSION_OPTIONS = [
  { key: "administrator", label: "管理员", description: "查看并维护物料档案和产品BOM" },
  { key: "viewer", label: "普通人员", description: "仅查看物料档案和产品BOM" },
];

function normalizeBaseBomMaterial(row = {}) {
  const deleted = Boolean(row.deleted || row.deletedAt || row.materialStatus === "废弃");
  const materialId = Number(row.materialId || row.id || 0);
  return {
    id: materialId,
    materialId,
    materialCode: String(row.materialCode || ""),
    materialName: String(row.materialName || ""),
    materialSpec: String(row.materialSpec || ""),
    unit: String(row.unit || ""),
    materialCategory: String(row.materialCategory || ""),
    supplyType: String(row.supplyType || ""),
    subjectLevelOne: String(row.subjectLevelOne || ""),
    subjectLevelTwo: String(row.subjectLevelTwo || ""),
    subjectLevelThree: String(row.subjectLevelThree || ""),
    materialStatus: deleted ? "废弃" : "启用",
    deleted,
    deletedAt: String(row.deletedAt || ""),
    remark: String(row.remark || ""),
    productId: String(row.productId || ""),
    sortOrder: Number(row.sortOrder || 0),
    quantity: normalizeQuantityText(row.quantity),
    revision: String(row.materialRevision || row.revision || ""),
    drawingConfirmed: normalizeConfirmationFlag(row.drawingConfirmed),
    drawingConfirmedAt: String(row.drawingConfirmedAt || ""),
    drawingConfirmationExpiresAt: String(row.drawingConfirmationExpiresAt || ""),
    drawingConfirmationStatus: String(row.drawingConfirmationStatus || "未确认"),
    drawingConfirmedBy: String(row.drawingConfirmedBy || ""),
    drawingConfirmedById: String(row.drawingConfirmedById || ""),
    drawingConfirmationExpired: normalizeConfirmationFlag(row.drawingConfirmationExpired),
    workshopSampleConfirmed: normalizeConfirmationFlag(row.workshopSampleConfirmed),
    workshopSampleConfirmedAt: String(row.workshopSampleConfirmedAt || ""),
    workshopSampleConfirmationExpiresAt: String(row.workshopSampleConfirmationExpiresAt || ""),
    workshopSampleConfirmationStatus: String(row.workshopSampleConfirmationStatus || "未确认"),
    workshopSampleConfirmedBy: String(row.workshopSampleConfirmedBy || ""),
    workshopSampleConfirmedById: String(row.workshopSampleConfirmedById || ""),
    workshopSampleConfirmationExpired: normalizeConfirmationFlag(row.workshopSampleConfirmationExpired),
  };
}

function normalizeConfirmationFlag(value) {
  if (value === true || value === 1) return true;
  return ["1", "true", "yes", "y", "on"].includes(String(value || "").trim().toLowerCase());
}

function normalizeBaseBomMaterials(rows = []) {
  return (Array.isArray(rows) ? rows : [])
    .map(row => normalizeBaseBomMaterial(row))
    .filter(row => row.id);
}

function normalizeBomCombinationQuantityWarning(row = {}) {
  return {
    materialId: Number(row.materialId || row.id || 0),
    materialCode: String(row.materialCode || ""),
    materialName: String(row.materialName || ""),
    availableQuantity: normalizeQuantityText(row.availableQuantity),
    requiredQuantity: normalizeQuantityText(row.requiredQuantity),
    shortageQuantity: normalizeQuantityText(row.shortageQuantity),
    missingFromProductBom: Boolean(row.missingFromProductBom),
    materialDiscarded: Boolean(row.materialDiscarded),
  };
}

function normalizeQuantityText(value, fallback = "1") {
  const raw = String(value ?? "").trim();
  if (!raw) return fallback;
  const numeric = Number(raw);
  if (!Number.isFinite(numeric) || numeric <= 0) return fallback;
  return raw.replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "") || fallback;
}

function normalizeBomCombination(row = {}) {
  const bomGroupId = String(row.bomGroupId || row.groupId || "").trim();
  return {
    id: Number(row.id || 0),
    productId: String(row.productId || ""),
    bomGroupId,
    bomGroupName: String(row.bomGroupName || row.groupName || (bomGroupId ? "" : "未分组")),
    name: String(row.name || ""),
    remark: String(row.remark || ""),
    sortOrder: Number(row.sortOrder || 0),
    createdBy: String(row.createdBy || ""),
    createdAt: String(row.createdAt || ""),
    updatedBy: String(row.updatedBy || ""),
    updatedAt: String(row.updatedAt || ""),
    revision: String(row.revision || ""),
    items: normalizeBaseBomMaterials(row.items || []),
    quantityWarnings: (Array.isArray(row.quantityWarnings) ? row.quantityWarnings : [])
      .map(item => normalizeBomCombinationQuantityWarning(item))
      .filter(item => item.materialId),
    canEdit: row.canEdit !== false,
  };
}

function normalizeBomCombinations(rows = []) {
  return (Array.isArray(rows) ? rows : [])
    .map(row => normalizeBomCombination(row))
    .filter(row => row.id);
}

const productPermissionDirectory = reactive({
  departments: [],
  employees: [],
  orgRevision: null,
});

const productPermissionLoading = ref(false);

const bomGroupSettings = reactive({
  groups: [],
  revision: 0,
  canManage: false,
});

const baseBomMaintenanceSettings = reactive({
  permissions: {
    administrator: { departments: [], employees: [], excludedEmployees: [] },
    viewer: { departments: [], employees: [], excludedEmployees: [] },
  },
  automaticAdministratorScopes: { departments: [], employees: [] },
  revision: 0,
  canManage: false,
  canMaintain: false,
  canView: false,
});

const selectedBaseBomPermissionKey = ref("administrator");

const baseBomMaintenanceSettingsLoading = ref(false);

const baseBomMaintenanceSettingsSaving = ref(false);

const baseBomMaintenanceSettingsLoaded = ref(false);

const baseBomMaintenanceSettingsSnapshot = ref("{}");

const baseBomMaintenanceSourcePicker = reactive({ open: false, scope: "", keyword: "" });

const baseBomMaintenanceSourceSearchInput = ref(null);

const baseBomMaintenanceExpandedDepartmentIds = ref(new Set());

const baseBomMaintenanceSaveState = ref("idle");

const bomGroupSettingsLoading = ref(false);

const bomGroupSettingsSaving = ref(false);

const bomGroupSettingsLoaded = ref(false);

const bomGroupSettingsSnapshot = ref("[]");

const selectedBomGroupId = ref("");

const bomGroupDraftName = ref("");

const bomGroupSourcePicker = reactive({ open: false, scope: "", keyword: "" });

const bomGroupSourceSearchInput = ref(null);

const bomGroupExpandedDepartmentIds = ref(new Set());

const bomGroupSaveState = ref("idle");

const productBomCombinationOpen = ref(false);

const productBomCombinationMode = ref("create");

const productBomCombinationTargetProductId = ref("");

const productBomCombinationStandalone = ref(false);

const productBomCombinationSaving = ref(false);

const productBomCombinationError = ref("");

const productBomCombinationForm = reactive({
  id: "",
  revision: "",
  productRevision: "",
  bomGroupId: "",
  name: "",
  remark: "",
  items: [],
});

const productBomCombinationFilters = reactive({
  keyword: "",
  materialCategory: "",
  supplyType: "",
  subjectLevelOne: "",
  subjectLevelTwo: "",
  subjectLevelThree: "",
});

const productBomCombinationFilterOpen = ref("");

const productBomCombinationFilterSearch = reactive({
  materialCategory: "",
  supplyType: "",
  subjectLevelOne: "",
  subjectLevelTwo: "",
  subjectLevelThree: "",
});

const productBomCombinationSnapshot = ref("");

const tableLongDragState = {
  el: null,
  pointerId: null,
  active: false,
  moved: false,
  dragDistance: 0,
  startX: 0,
  scrollLeft: 0,
  nextScrollLeft: 0,
  raf: 0,
};

const TABLE_LONG_DRAG_CLICK_SUPPRESS_DISTANCE = 5;

let suppressTableLongDragClickUntil = 0;

const productBomConfiguredGroups = computed(() => normalizeBomGroups(bomGroupSettings.groups || []));

const productBomCombinationTargetProduct = computed(() => {
  const targetId = String(productBomCombinationTargetProductId.value || "").trim();
  if (targetId) return getProduct(targetId);
  return selectedProduct.value || overlayProduct.value || null;
});

const productBomCombinationTargetBomRows = computed(() => normalizeBaseBomMaterials(productBomCombinationTargetProduct.value?.bomRows || []));

const productBomCombinationFilterOptions = computed(() => {
  const rows = productBomCombinationTargetBomRows.value;
  return PRODUCT_BOM_COMBINATION_FILTER_FIELDS.reduce((result, field) => {
    result[field.key] = uniqueOptions(rows.map(row => row[field.key]));
    return result;
  }, {});
});

const productBomCombinationFilteredFilterOptions = computed(() => (
  PRODUCT_BOM_COMBINATION_FILTER_FIELDS.reduce((result, field) => {
    const keyword = normalizeKeyword(productBomCombinationFilterSearch[field.key]);
    const options = productBomCombinationFilterOptions.value[field.key] || [];
    result[field.key] = keyword
      ? options.filter(option => normalizeKeyword(option).includes(keyword))
      : options;
    return result;
  }, {})
));

const productBomCombinationFilteredBomRows = computed(() => {
  const keyword = normalizeKeyword(productBomCombinationFilters.keyword);
  return productBomCombinationTargetBomRows.value.filter(material => {
    if (keyword && ![material.materialName, material.materialCode].some(value => normalizeKeyword(value).includes(keyword))) return false;
    return PRODUCT_BOM_COMBINATION_FILTER_FIELDS.every(field => (
      !productBomCombinationFilters[field.key]
      || String(material[field.key] || "").trim() === productBomCombinationFilters[field.key]
    ));
  });
});

const productBomCombinationFilterActiveCount = computed(() => [
  productBomCombinationFilters.keyword,
  ...PRODUCT_BOM_COMBINATION_FILTER_FIELDS.map(field => productBomCombinationFilters[field.key]),
].filter(value => String(value || "").trim()).length);

const productBomCombinationSelectedCount = computed(() => productBomCombinationForm.items.length);

const productBomCombinationFormWarnings = computed(() => {
  const materialById = new Map(productBomCombinationTargetBomRows.value.map(row => [Number(row.materialId || row.id || 0), row]));
  return productBomCombinationForm.items
    .map(item => {
      const material = materialById.get(Number(item.materialId || 0));
      if (!material) return null;
      const required = Number(productBomQuantityDisplay(item.quantity));
      const available = Number(productBomQuantityDisplay(material.quantity));
      if (!Number.isFinite(required) || !Number.isFinite(available) || required <= available) return null;
      return {
        materialId: Number(material.id || 0),
        materialCode: material.materialCode,
        materialName: material.materialName,
        availableQuantity: productBomQuantityDisplay(material.quantity),
        requiredQuantity: productBomQuantityDisplay(item.quantity),
        shortageQuantity: productBomQuantityDisplay(required - available),
      };
    })
    .filter(Boolean);
});

const productBomCombinationDirty = computed(() => Boolean(productBomCombinationOpen.value && productBomCombinationSnapshot.value !== snapshotForm(productBomCombinationForm)));

const productBomCombinationSaveDisabled = computed(() => (
  productBomCombinationSaving.value
  || archiveSaving.value
  || !productBomCombinationGroupCanCreate(productBomCombinationForm.bomGroupId)
  || !productBomCombinationForm.name.trim()
  || !productBomCombinationForm.items.length
  || productBomCombinationForm.items.some(item => !validBomQuantity(item.quantity))
));

const productPermissionDepartmentTree = computed(() => normalizeProductPermissionDepartmentTree(productPermissionDirectory.departments));

const productPermissionDepartmentOptions = computed(() => flattenProductPermissionDepartments(productPermissionDepartmentTree.value));

const productPermissionDepartmentByIdMap = computed(() => new Map(productPermissionDepartmentOptions.value.map(department => [String(department.id), department])));

const baseBomMaintenanceSettingsVisible = computed(() => (
  activeModule.value === "systemSettings"
  && productFieldPermissions.canManage
  && systemSettingsView.value === "bomManagement"
  && bomManagementSettingsView.value === "baseBomMaintenance"
));

const baseBomMaintenanceActiveDepartmentScopeMap = computed(() => new Map(
  baseBomMaintenanceScopeItems("departments").map(item => [String(item.id), item]),
));

const baseBomMaintenanceActiveEmployeeScopeMap = computed(() => new Map(
  baseBomMaintenanceScopeItems("employees").map(item => [String(item.id), item]),
));

const baseBomMaintenanceForcedDepartmentScopeIds = computed(() => {
  const forced = new Set();
  baseBomMaintenanceScopeItems("departments").forEach(item => {
    if (!productPermissionScopeItemIncludesSubDepartments(item)) return;
    const department = productPermissionDepartmentById(item.id);
    (department?.childIds || []).forEach(childId => forced.add(String(childId)));
  });
  return forced;
});

const baseBomMaintenanceFilteredDepartmentTree = computed(() => (
  filterProductPermissionDepartmentTree(productPermissionDepartmentTree.value, normalizeKeyword(baseBomMaintenanceSourcePicker.keyword))
));

const baseBomMaintenanceDepartmentPickerRows = computed(() => flattenBaseBomMaintenanceDepartmentPickerRows(
  baseBomMaintenanceFilteredDepartmentTree.value,
  0,
  Boolean(normalizeKeyword(baseBomMaintenanceSourcePicker.keyword)),
));

const baseBomMaintenanceEmployeePickerRows = computed(() => {
  const keyword = normalizeKeyword(baseBomMaintenanceSourcePicker.keyword);
  return productPermissionScopeOptions("employees")
    .map((employee, index) => ({
      ...employee,
      index,
      selected: baseBomMaintenanceEmployeeChecked(employee.id),
    }))
    .filter(employee => !keyword || productPermissionEmployeeMatches(employee, keyword))
    .sort((left, right) => {
      if (left.selected !== right.selected) return left.selected ? -1 : 1;
      return left.name.localeCompare(right.name, "zh-Hans-CN") || left.index - right.index;
    })
    .slice(0, 180);
});

const baseBomMaintenanceSourcePickerSection = computed(() => BOM_GROUP_SCOPE_SECTIONS.find(section => section.key === baseBomMaintenanceSourcePicker.scope) || BOM_GROUP_SCOPE_SECTIONS[0]);

const baseBomMaintenanceSourcePickerRows = computed(() => {
  if (baseBomMaintenanceSourcePicker.scope === "departments") return baseBomMaintenanceDepartmentPickerRows.value;
  if (baseBomMaintenanceSourcePicker.scope === "employees") return baseBomMaintenanceEmployeePickerRows.value;
  return [];
});

const baseBomMaintenanceSourceSearchPlaceholder = computed(() => (
  baseBomMaintenanceSourcePicker.scope === "departments" ? "搜索部门或者首字母" : "搜索姓名或者首字母"
));

const selectedBaseBomPermission = computed(() => (
  BOM_PERMISSION_OPTIONS.find(item => item.key === selectedBaseBomPermissionKey.value) || BOM_PERMISSION_OPTIONS[0]
));

const baseBomPermissionMemberRowsByKey = computed(() => Object.fromEntries(
  BOM_PERMISSION_OPTIONS.map(permission => [permission.key, baseBomMaintenanceMemberRowsForPermission(permission.key)]),
));

const baseBomPermissionCards = computed(() => BOM_PERMISSION_OPTIONS.map(permission => ({
  ...permission,
  memberCount: baseBomPermissionMemberRowsByKey.value[permission.key]?.length || 0,
  sourceCount: baseBomMaintenanceScopeItems("departments", permission.key).length
    + baseBomMaintenanceScopeItems("employees", permission.key).length,
})));

const baseBomMaintenanceMemberRows = computed(() => (
  baseBomPermissionMemberRowsByKey.value[selectedBaseBomPermissionKey.value] || []
));

const baseBomMaintenanceExcludedMemberRows = computed(() => baseBomMaintenanceScopeItems("excludedEmployees")
  .map(item => {
    const employee = productPermissionScopeOptions("employees").find(row => String(row.id) === String(item.id));
    return employee || { id: String(item.id), name: item.name || String(item.id), meta: "" };
  })
  .sort((left, right) => left.name.localeCompare(right.name, "zh-Hans-CN") || left.id.localeCompare(right.id)));

const baseBomMaintenanceDirty = computed(() => baseBomMaintenanceSettingsDirty());

const baseBomMaintenanceSaveButtonText = computed(() => {
  if (baseBomMaintenanceSettingsSaving.value) return "保存中...";
  if (baseBomMaintenanceSaveState.value === "saved" && !baseBomMaintenanceDirty.value) return "√已保存";
  return "保存";
});

const bomGroupSettingsVisible = computed(() => (
  activeModule.value === "systemSettings"
  && productFieldPermissions.canManage
  && systemSettingsView.value === "bomManagement"
  && bomManagementSettingsView.value === "bomGroups"
));

const selectedBomGroup = computed(() => bomGroupSettings.groups.find(group => String(group.id) === String(selectedBomGroupId.value)) || null);

const bomGroupActiveDepartmentScopeMap = computed(() => new Map(
  bomGroupScopeItems(selectedBomGroup.value, "departments").map(item => [String(item.id), item]),
));

const bomGroupActiveEmployeeScopeMap = computed(() => new Map(
  bomGroupScopeItems(selectedBomGroup.value, "employees").map(item => [String(item.id), item]),
));

const bomGroupForcedDepartmentScopeIds = computed(() => {
  const forced = new Set();
  bomGroupScopeItems(selectedBomGroup.value, "departments").forEach(item => {
    if (!productPermissionScopeItemIncludesSubDepartments(item)) return;
    const department = productPermissionDepartmentById(item.id);
    (department?.childIds || []).forEach(childId => forced.add(String(childId)));
  });
  return forced;
});

const bomGroupFilteredDepartmentTree = computed(() => (
  filterProductPermissionDepartmentTree(productPermissionDepartmentTree.value, normalizeKeyword(bomGroupSourcePicker.keyword))
));

const bomGroupDepartmentPickerRows = computed(() => flattenBomGroupDepartmentPickerRows(
  bomGroupFilteredDepartmentTree.value,
  0,
  Boolean(normalizeKeyword(bomGroupSourcePicker.keyword)),
));

const bomGroupEmployeePickerRows = computed(() => {
  const keyword = normalizeKeyword(bomGroupSourcePicker.keyword);
  return productPermissionScopeOptions("employees")
    .map((employee, index) => ({
      ...employee,
      index,
      selected: bomGroupEmployeeChecked(employee.id),
    }))
    .filter(employee => !keyword || productPermissionEmployeeMatches(employee, keyword))
    .sort((left, right) => {
      if (left.selected !== right.selected) return left.selected ? -1 : 1;
      return left.name.localeCompare(right.name, "zh-Hans-CN") || left.index - right.index;
    })
    .slice(0, 180);
});

const bomGroupSourcePickerSection = computed(() => BOM_GROUP_SCOPE_SECTIONS.find(section => section.key === bomGroupSourcePicker.scope) || BOM_GROUP_SCOPE_SECTIONS[0]);

const bomGroupSourcePickerRows = computed(() => {
  if (bomGroupSourcePicker.scope === "departments") return bomGroupDepartmentPickerRows.value;
  if (bomGroupSourcePicker.scope === "employees") return bomGroupEmployeePickerRows.value;
  return [];
});

const bomGroupSourceSearchPlaceholder = computed(() => (
  bomGroupSourcePicker.scope === "departments" ? "搜索部门或者首字母" : "搜索姓名或者首字母"
));

const bomGroupMemberRows = computed(() => {
  const group = selectedBomGroup.value;
  if (!group) return [];
  const departmentIds = new Set();
  const departmentSourceNames = [];
  bomGroupScopeItems(group, "departments").forEach(item => {
    const department = productPermissionDepartmentById(item.id);
    const ids = [String(item.id), ...(productPermissionScopeItemIncludesSubDepartments(item) ? (department?.childIds || []) : [])]
      .map(id => String(id || "").trim())
      .filter(Boolean);
    ids.forEach(id => departmentIds.add(id));
    departmentSourceNames.push(`${bomGroupScopeLabel("departments", item)}${productPermissionScopeItemIncludesSubDepartments(item) ? "（含下级）" : ""}`);
  });
  const directEmployeeIds = new Set(bomGroupScopeItems(group, "employees").map(item => String(item.id)));
  return productPermissionScopeOptions("employees")
    .filter(employee => (
      directEmployeeIds.has(employee.id)
      || productPermissionEmployeeDepartmentIds(employee).some(departmentId => departmentIds.has(departmentId))
    ))
    .map(employee => {
      const byEmployee = directEmployeeIds.has(employee.id);
      const byDepartment = productPermissionEmployeeDepartmentIds(employee).some(departmentId => departmentIds.has(departmentId));
      return {
        ...employee,
        sourceLabel: byEmployee && byDepartment ? "人员 + 部门" : (byEmployee ? "人员" : "部门"),
        sourceTitle: byEmployee ? "直接选择人员" : departmentSourceNames.join(" / "),
      };
    })
    .sort((left, right) => left.name.localeCompare(right.name, "zh-Hans-CN") || left.id.localeCompare(right.id));
});

const bomGroupDirty = computed(() => bomGroupSettingsDirty());

const bomGroupSaveButtonText = computed(() => {
  if (bomGroupSettingsSaving.value) return "保存中...";
  if (bomGroupSaveState.value === "saved" && !bomGroupDirty.value) return "√已保存";
  return "保存";
});

function uniqueOptions(values) {
  return [...new Set(values.map(value => String(value || "").trim()).filter(Boolean))];
}

function normalizeBoolean(value, fallback = false) {
  if (value === undefined || value === null || value === "") return fallback;
  if (typeof value === "boolean") return value;
  const normalized = String(value).trim().toLowerCase();
  if (["1", "true", "yes", "y", "on"].includes(normalized)) return true;
  if (["0", "false", "no", "n", "off"].includes(normalized)) return false;
  return fallback;
}

function normalizePermissionScopeItems(items = [], altIdKey = "id", options = {}) {
  const seen = new Set();
  return (Array.isArray(items) ? items : [])
    .map(item => {
      if (typeof item === "string" || typeof item === "number") return { id: String(item), name: String(item) };
      const includeSubDepartments = Boolean(options.includeSubDepartments) && normalizeBoolean(
        item?.includeSubDepartments ?? item?.include_sub_departments ?? item?.includeChildren ?? item?.include_children,
        false,
      );
      const result = {
        id: String(item?.id || item?.[altIdKey] || item?.targetId || "").trim(),
        name: String(item?.name || item?.label || "").trim(),
      };
      if (includeSubDepartments) result.includeSubDepartments = true;
      return result;
    })
    .filter(item => item.id)
    .filter(item => {
      if (seen.has(item.id)) return false;
      seen.add(item.id);
      return true;
    });
}

function productPermissionRevisionValue(value, fallback = null) {
  if (value === undefined || value === null || value === "") return fallback;
  const revision = Number(value);
  return Number.isSafeInteger(revision) && revision >= 0 ? revision : fallback;
}

function collectProductPermissionDepartmentIds(rows = []) {
  return (Array.isArray(rows) ? rows : []).flatMap(row => [
    String(row.id || row.deptId || "").trim(),
    ...collectProductPermissionDepartmentIds(row.children || []),
  ]).filter(Boolean);
}

function normalizeProductPermissionDepartmentTree(rows = [], depth = 0) {
  return (Array.isArray(rows) ? rows : [])
    .map(row => {
      const id = String(row?.deptId || row?.id || "").trim();
      if (!id) return null;
      const children = normalizeProductPermissionDepartmentTree(row?.children || [], depth + 1);
      const name = String(row?.name || row?.rawName || id).trim();
      return {
        id,
        deptId: id,
        name,
        rawName: String(row?.rawName || row?.name || id).trim(),
        pinyinInitials: String(row?.pinyinInitials || "").trim().toLowerCase(),
        departmentPathText: String(row?.departmentPathText || row?.department_path_text || "").trim(),
        parentId: String(row?.parentDeptId || row?.parent_dept_id || row?.parentId || "").trim(),
        depth,
        childIds: collectProductPermissionDepartmentIds(children),
        children,
      };
    })
    .filter(Boolean);
}

function flattenProductPermissionDepartments(rows = [], output = []) {
  (Array.isArray(rows) ? rows : []).forEach(row => {
    output.push({
      id: String(row.id || row.deptId || "").trim(),
      deptId: String(row.deptId || row.id || "").trim(),
      name: String(row.name || "").trim(),
      rawName: String(row.rawName || row.name || "").trim(),
      pinyinInitials: String(row.pinyinInitials || "").trim().toLowerCase(),
      departmentPathText: String(row.departmentPathText || "").trim(),
      depth: Number(row.depth || 0),
      level: Number(row.depth || 0),
      parentId: String(row.parentId || "").trim(),
      childIds: Array.isArray(row.childIds) ? row.childIds.map(id => String(id)).filter(Boolean) : [],
    });
    flattenProductPermissionDepartments(row.children || [], output);
  });
  return output.filter(item => item.id);
}

function productPermissionDepartmentById(departmentId) {
  return productPermissionDepartmentByIdMap.value.get(String(departmentId || "")) || null;
}

function productPermissionEmployeeDepartmentIds(employee) {
  return (employee?.departments || [])
    .map(department => String(department?.id || department?.deptId || "").trim())
    .filter(Boolean);
}

function productPermissionDepartmentUserCount(department, includeSubDepartments = false) {
  if (!department?.id) return 0;
  const departmentIds = new Set([
    department.id,
    ...(includeSubDepartments ? (department.childIds || []) : []),
  ].map(id => String(id)).filter(Boolean));
  return productPermissionDirectory.employees.filter(employee => (
    productPermissionEmployeeDepartmentIds(employee).some(departmentId => departmentIds.has(departmentId))
  )).length;
}

function productPermissionDepartmentMatches(department, keyword) {
  if (!keyword) return true;
  return [
    department?.name,
    department?.rawName,
    department?.id,
    department?.pinyinInitials,
    department?.departmentPathText,
  ].some(value => normalizeKeyword(value).includes(keyword));
}

function productPermissionEmployeeMatches(employee, keyword) {
  if (!keyword) return true;
  return [
    employee?.name,
    employee?.rawName,
    employee?.id,
    employee?.pinyinInitials,
    employee?.meta,
  ].some(value => normalizeKeyword(value).includes(keyword));
}

function filterProductPermissionDepartmentTree(rows = [], keyword = "") {
  if (!keyword) return rows;
  return rows
    .map(row => {
      const childRows = filterProductPermissionDepartmentTree(row.children || [], keyword);
      if (productPermissionDepartmentMatches(row, keyword)) return { ...row, children: row.children || [] };
      if (childRows.length) return { ...row, children: childRows };
      return null;
    })
    .filter(Boolean);
}

function productPermissionScopeItemIncludesSubDepartments(item) {
  return normalizeBoolean(item?.includeSubDepartments ?? item?.include_sub_departments ?? item?.includeChildren ?? item?.include_children, false);
}

function productPermissionScopeOptions(scope) {
  if (scope === "departments") return productPermissionDepartmentOptions.value;
  if (scope === "employees") {
    return productPermissionDirectory.employees
      .map(employee => {
        const id = String(employee.userId || employee.id || "").trim();
        return {
          id,
          userId: id,
          name: String(employee.name || employee.rawName || id).trim(),
          rawName: String(employee.rawName || employee.name || id).trim(),
          pinyinInitials: String(employee.pinyinInitials || "").trim().toLowerCase(),
          meta: (employee.departments || []).map(dept => dept.name).filter(Boolean).join(" / ") || "未分配部门",
          departments: Array.isArray(employee.departments) ? employee.departments : [],
        };
      })
      .filter(employee => employee.id);
  }
  return [];
}

async function loadProductPermissionDirectory() {
  if (!productFieldPermissions.canManage || productPermissionLoading.value) return;
  if (productPermissionDirectory.orgRevision !== null) return;
  productPermissionLoading.value = true;
  try {
    const data = await apiGet("/api/material-management/bom-permission-directory/");
    productPermissionDirectory.departments = Array.isArray(data.departments) ? data.departments : [];
    productPermissionDirectory.employees = Array.isArray(data.employees) ? data.employees : [];
    productPermissionDirectory.orgRevision = productPermissionRevisionValue(data.orgRevision);
  } catch (error) {
    notify(`权限目录加载失败：${formatApiError(error)}`);
  } finally {
    productPermissionLoading.value = false;
  }
}

function normalizeBomGroupScopes(scopes = {}) {
  return {
    departments: normalizePermissionScopeItems(scopes?.departments, "deptId", { includeSubDepartments: true }),
    employees: normalizePermissionScopeItems(scopes?.employees, "userId"),
  };
}

function makeBomGroupLocalId(index = 0) {
  return `LOCAL-BOM-GROUP-${Date.now()}-${index}-${Math.random().toString(36).slice(2, 7)}`;
}

function normalizeBomGroups(groups = []) {
  const seenNames = new Map();
  return (Array.isArray(groups) ? groups : [])
    .map((group, index) => {
      const name = String(group?.name || `BOM部门${index + 1}`).trim();
      const id = String(group?.id || makeBomGroupLocalId(index)).trim();
      return {
        id,
        name,
        scopes: normalizeBomGroupScopes(group?.scopes || group?.sources || {}),
        sortOrder: Number.isFinite(Number(group?.sortOrder)) ? Number(group.sortOrder) : index,
        updatedAt: String(group?.updatedAt || ""),
      };
    })
    .filter(group => group.id && group.name)
    .sort((left, right) => (left.sortOrder - right.sortOrder) || left.name.localeCompare(right.name, "zh-Hans-CN"))
    .map((group, index) => {
      let name = group.name;
      const normalizedName = normalizeKeyword(name);
      const seenCount = seenNames.get(normalizedName) || 0;
      seenNames.set(normalizedName, seenCount + 1);
      if (seenCount > 0) name = `${name}${seenCount + 1}`;
      return { ...group, name, sortOrder: index };
    });
}

function bomGroupPayloadGroups(groups = bomGroupSettings.groups) {
  return normalizeBomGroups(groups).map((group, index) => ({
    id: String(group.id || ""),
    name: String(group.name || "").trim(),
    scopes: normalizeBomGroupScopes(group.scopes || {}),
    sortOrder: index,
  }));
}

function bomGroupSnapshotValue(groups = bomGroupSettings.groups) {
  return JSON.stringify(bomGroupPayloadGroups(groups));
}

function normalizeBomPermissionScopes(scopes = {}) {
  return {
    ...normalizeBomGroupScopes(scopes),
    excludedEmployees: normalizePermissionScopeItems(scopes?.excludedEmployees, "userId"),
  };
}

function normalizeBomPermissions(permissions = []) {
  const rows = Array.isArray(permissions) ? permissions : [];
  return Object.fromEntries(BOM_PERMISSION_OPTIONS.map(permission => {
    const source = rows.find(item => String(item?.key || "") === permission.key);
    return [permission.key, normalizeBomPermissionScopes(source?.scopes || {})];
  }));
}

function baseBomMaintenancePayloadPermissions(permissions = baseBomMaintenanceSettings.permissions) {
  return BOM_PERMISSION_OPTIONS.map(permission => ({
    key: permission.key,
    name: permission.label,
    scopes: normalizeBomPermissionScopes(permissions?.[permission.key] || {}),
  }));
}

function baseBomMaintenanceSnapshotValue(permissions = baseBomMaintenanceSettings.permissions) {
  return JSON.stringify(baseBomMaintenancePayloadPermissions(permissions));
}

function setBaseBomMaintenanceSavedState(value) {
  baseBomMaintenanceSaveState.value = value;
}

function applyBaseBomMaintenanceSettingsPayload(payload = {}) {
  baseBomMaintenanceSettings.revision = Number(payload.revision || baseBomMaintenanceSettings.revision || 0);
  baseBomMaintenanceSettings.canManage = Boolean(payload.canManage);
  baseBomMaintenanceSettings.canMaintain = Boolean(payload.canMaintain || payload.canManage);
  baseBomMaintenanceSettings.canView = Boolean(payload.canView || payload.canMaintain || payload.canManage);
  baseBomMaintenanceSettings.permissions = normalizeBomPermissions(payload.permissions);
  baseBomMaintenanceSettings.automaticAdministratorScopes = normalizeBomGroupScopes(payload.automaticAdministratorScopes || {});
  baseBomMaintenanceSettingsSnapshot.value = baseBomMaintenanceSnapshotValue();
  baseBomMaintenanceSettingsLoaded.value = true;
  closeBaseBomMaintenanceSourcePicker();
  setBaseBomMaintenanceSavedState("idle");
}

async function loadBaseBomMaintenanceSettings(force = false) {
  if (baseBomMaintenanceSettingsLoading.value) return;
  if (baseBomMaintenanceSettingsLoaded.value && !force) return;
  baseBomMaintenanceSettingsLoading.value = true;
  try {
    const data = await apiGet(archiveEndpoint("/bom-permissions/"));
    applyBaseBomMaintenanceSettingsPayload(data);
  } catch (error) {
    notify(`BOM权限加载失败：${formatApiError(error)}`);
  } finally {
    baseBomMaintenanceSettingsLoading.value = false;
  }
}

function baseBomMaintenanceSettingsDirty() {
  return baseBomMaintenanceSnapshotValue() !== baseBomMaintenanceSettingsSnapshot.value;
}

function discardBaseBomMaintenanceSettingsChanges() {
  try {
    const permissions = JSON.parse(baseBomMaintenanceSettingsSnapshot.value || "[]");
    baseBomMaintenanceSettings.permissions = normalizeBomPermissions(permissions);
  } catch {
    baseBomMaintenanceSettings.permissions = normalizeBomPermissions([]);
  }
  closeBaseBomMaintenanceSourcePicker();
  setBaseBomMaintenanceSavedState("idle");
}

function selectBaseBomPermission(permissionKey) {
  if (!BOM_PERMISSION_OPTIONS.some(item => item.key === permissionKey)) return;
  selectedBaseBomPermissionKey.value = permissionKey;
  closeBaseBomMaintenanceSourcePicker();
}

function baseBomMaintenancePermissionScopes(permissionKey = selectedBaseBomPermissionKey.value) {
  const key = BOM_PERMISSION_OPTIONS.some(item => item.key === permissionKey) ? permissionKey : "administrator";
  if (!baseBomMaintenanceSettings.permissions?.[key]) {
    baseBomMaintenanceSettings.permissions[key] = normalizeBomPermissionScopes({});
  }
  return baseBomMaintenanceSettings.permissions[key];
}

function baseBomMaintenanceScopeItems(scope, permissionKey = selectedBaseBomPermissionKey.value) {
  const scopes = baseBomMaintenancePermissionScopes(permissionKey);
  return Array.isArray(scopes?.[scope]) ? scopes[scope] : [];
}

function baseBomMaintenanceScopeLabel(scope, item) {
  if (!item) return "";
  if (item.name) return item.name;
  const option = productPermissionScopeOptions(scope).find(row => String(row.id) === String(item.id));
  return option?.name || item.id;
}

function baseBomMaintenanceDepartmentForced(departmentId) {
  return baseBomMaintenanceForcedDepartmentScopeIds.value.has(String(departmentId || ""));
}

function baseBomMaintenanceDepartmentChecked(departmentId) {
  const id = String(departmentId || "");
  return baseBomMaintenanceActiveDepartmentScopeMap.value.has(id) || baseBomMaintenanceForcedDepartmentScopeIds.value.has(id);
}

function baseBomMaintenanceDepartmentIncludesChildren(departmentId) {
  const source = baseBomMaintenanceActiveDepartmentScopeMap.value.get(String(departmentId || ""));
  return productPermissionScopeItemIncludesSubDepartments(source);
}

function baseBomMaintenanceEmployeeChecked(employeeId) {
  return baseBomMaintenanceActiveEmployeeScopeMap.value.has(String(employeeId || ""));
}

function makeBaseBomMaintenanceDepartmentScope(row, includeSubDepartments = false) {
  return {
    id: String(row.id || row.deptId || "").trim(),
    name: String(row.name || row.rawName || row.id || "").trim(),
    ...(includeSubDepartments ? { includeSubDepartments: true } : {}),
  };
}

function makeBaseBomMaintenanceEmployeeScope(row) {
  return {
    id: String(row.id || row.userId || "").trim(),
    name: String(row.name || row.rawName || row.id || "").trim(),
  };
}

function baseBomMaintenanceScopeMatch(scopes, employee) {
  const directEmployeeIds = new Set((scopes?.employees || []).map(item => String(item.id)));
  const employeeDepartmentIds = new Set(productPermissionEmployeeDepartmentIds(employee));
  const matchingDepartments = (scopes?.departments || []).filter(item => {
    const department = productPermissionDepartmentById(item.id);
    const scopeDepartmentIds = [
      String(item.id),
      ...(productPermissionScopeItemIncludesSubDepartments(item) ? (department?.childIds || []) : []),
    ].map(id => String(id || "").trim()).filter(Boolean);
    return scopeDepartmentIds.some(id => employeeDepartmentIds.has(id));
  });
  return {
    byEmployee: directEmployeeIds.has(String(employee.id)),
    byDepartment: matchingDepartments.length > 0,
    departmentSources: matchingDepartments.map(item => (
      `${baseBomMaintenanceScopeLabel("departments", item)}${productPermissionScopeItemIncludesSubDepartments(item) ? "（含下级）" : ""}`
    )),
  };
}

function baseBomMaintenanceMemberRowsForPermission(permissionKey) {
  const scopes = baseBomMaintenancePermissionScopes(permissionKey);
  const excludedIds = new Set((scopes.excludedEmployees || []).map(item => String(item.id)));
  const systemAdministratorScopes = normalizeBomGroupScopes(baseBomMaintenanceSettings.automaticAdministratorScopes);
  return productPermissionScopeOptions("employees")
    .map(employee => {
      const explicitMatch = baseBomMaintenanceScopeMatch(scopes, employee);
      const systemAdministratorMatch = baseBomMaintenanceScopeMatch(systemAdministratorScopes, employee);
      if (systemAdministratorMatch.byEmployee || systemAdministratorMatch.byDepartment) return null;
      const explicitlyIncluded = explicitMatch.byEmployee || explicitMatch.byDepartment;
      if (!explicitlyIncluded || excludedIds.has(String(employee.id))) return null;
      return {
        ...employee,
        byEmployee: explicitMatch.byEmployee,
        byDepartment: explicitMatch.byDepartment,
        sourceLabel: explicitMatch.byEmployee && explicitMatch.byDepartment ? "人员 + 部门" : (explicitMatch.byEmployee ? "人员" : "部门"),
        sourceTitle: explicitMatch.byEmployee ? "直接选择人员" : explicitMatch.departmentSources.join(" / "),
      };
    })
    .filter(Boolean)
    .sort((left, right) => left.name.localeCompare(right.name, "zh-Hans-CN") || left.id.localeCompare(right.id));
}

function removeBaseBomMaintenanceDescendantDepartmentScopes(row, items) {
  const department = productPermissionDepartmentById(row.id);
  const childIds = new Set((department?.childIds || []).map(id => String(id)));
  if (!childIds.size) return items;
  return items.filter(item => !childIds.has(String(item.id)));
}

function toggleBaseBomMaintenanceDepartmentSource(row) {
  if (!row?.id || baseBomMaintenanceDepartmentForced(row.id)) return;
  const scopes = baseBomMaintenancePermissionScopes();
  const current = normalizePermissionScopeItems(scopes.departments, "deptId", { includeSubDepartments: true });
  if (current.some(item => item.id === String(row.id))) {
    scopes.departments = current.filter(item => item.id !== String(row.id));
    setBaseBomMaintenanceSavedState("idle");
    return;
  }
  scopes.departments = [...current, makeBaseBomMaintenanceDepartmentScope(row, false)];
  setBaseBomMaintenanceSavedState("idle");
}

function setBaseBomMaintenanceDepartmentIncludeSubDepartments(row, checked) {
  if (!row?.id || baseBomMaintenanceDepartmentForced(row.id)) return;
  const scopes = baseBomMaintenancePermissionScopes();
  const id = String(row.id);
  const current = normalizePermissionScopeItems(scopes.departments, "deptId", { includeSubDepartments: true });
  let nextItems = [];
  const hasSource = current.some(item => item.id === id);
  if (hasSource) {
    nextItems = current.map(item => (
      item.id === id
        ? { ...item, name: row.name || item.name || id, ...(checked ? { includeSubDepartments: true } : { includeSubDepartments: false }) }
        : item
    ));
  } else if (checked) {
    nextItems = [...current, makeBaseBomMaintenanceDepartmentScope(row, true)];
  } else {
    return;
  }
  if (checked) {
    nextItems = removeBaseBomMaintenanceDescendantDepartmentScopes(row, nextItems);
    const nextExpanded = new Set(baseBomMaintenanceExpandedDepartmentIds.value);
    nextExpanded.add(id);
    baseBomMaintenanceExpandedDepartmentIds.value = nextExpanded;
  }
  scopes.departments = nextItems.map(item => (
    productPermissionScopeItemIncludesSubDepartments(item)
      ? { id: item.id, name: item.name, includeSubDepartments: true }
      : { id: item.id, name: item.name }
  ));
  setBaseBomMaintenanceSavedState("idle");
}

function toggleBaseBomMaintenanceDepartmentExpanded(row) {
  if (!row?.hasChildren) return;
  const next = new Set(baseBomMaintenanceExpandedDepartmentIds.value);
  if (next.has(row.id)) next.delete(row.id);
  else next.add(row.id);
  baseBomMaintenanceExpandedDepartmentIds.value = next;
}

function expandBaseBomMaintenanceDepartmentPickerDefaults() {
  const next = new Set(baseBomMaintenanceExpandedDepartmentIds.value);
  productPermissionDepartmentTree.value.forEach(department => next.add(department.id));
  baseBomMaintenanceScopeItems("departments").forEach(item => {
    let current = productPermissionDepartmentById(item.id);
    while (current?.parentId) {
      next.add(current.parentId);
      current = productPermissionDepartmentById(current.parentId);
    }
    if (productPermissionScopeItemIncludesSubDepartments(item)) next.add(String(item.id));
  });
  baseBomMaintenanceExpandedDepartmentIds.value = next;
}

function flattenBaseBomMaintenanceDepartmentPickerRows(rows = [], depth = 0, forceOpen = false, output = []) {
  rows.forEach(row => {
    const hasChildren = Boolean(row.children?.length);
    output.push({
      id: row.id,
      name: row.name,
      rawName: row.rawName,
      pinyinInitials: row.pinyinInitials,
      departmentPathText: row.departmentPathText,
      department: row,
      depth,
      level: depth,
      hasChildren,
      expanded: forceOpen || baseBomMaintenanceExpandedDepartmentIds.value.has(row.id),
      meta: `${productPermissionDepartmentUserCount(row, true)}人`,
    });
    if (hasChildren && (forceOpen || baseBomMaintenanceExpandedDepartmentIds.value.has(row.id))) {
      flattenBaseBomMaintenanceDepartmentPickerRows(row.children, depth + 1, forceOpen, output);
    }
  });
  return output;
}

function toggleBaseBomMaintenanceEmployeeSource(row) {
  if (!row?.id) return;
  const scopes = baseBomMaintenancePermissionScopes();
  const current = normalizePermissionScopeItems(scopes.employees, "userId");
  if (current.some(item => item.id === String(row.id))) {
    scopes.employees = current.filter(item => item.id !== String(row.id));
    setBaseBomMaintenanceSavedState("idle");
    return;
  }
  scopes.employees = [...current, makeBaseBomMaintenanceEmployeeScope(row)];
  scopes.excludedEmployees = baseBomMaintenanceScopeItems("excludedEmployees")
    .filter(item => String(item.id) !== String(row.id));
  setBaseBomMaintenanceSavedState("idle");
}

function removeBaseBomMaintenanceScope(scope, item) {
  if (!item?.id) return;
  const scopes = baseBomMaintenancePermissionScopes();
  scopes[scope] = baseBomMaintenanceScopeItems(scope).filter(source => String(source.id) !== String(item.id));
  setBaseBomMaintenanceSavedState("idle");
}

function removeBaseBomMaintenanceMember(member) {
  if (!member?.id) return;
  const scopes = baseBomMaintenancePermissionScopes();
  scopes.employees = baseBomMaintenanceScopeItems("employees")
    .filter(item => String(item.id) !== String(member.id));
  if (member.byDepartment && !baseBomMaintenanceScopeItems("excludedEmployees").some(item => String(item.id) === String(member.id))) {
    scopes.excludedEmployees = [
      ...baseBomMaintenanceScopeItems("excludedEmployees"),
      makeBaseBomMaintenanceEmployeeScope(member),
    ];
  }
  setBaseBomMaintenanceSavedState("idle");
}

function restoreBaseBomMaintenanceMember(member) {
  if (!member?.id) return;
  const scopes = baseBomMaintenancePermissionScopes();
  scopes.excludedEmployees = baseBomMaintenanceScopeItems("excludedEmployees")
    .filter(item => String(item.id) !== String(member.id));
  setBaseBomMaintenanceSavedState("idle");
}

function openBaseBomMaintenanceSourcePicker(scope) {
  loadProductPermissionDirectory();
  baseBomMaintenanceSourcePicker.scope = scope;
  baseBomMaintenanceSourcePicker.keyword = "";
  if (scope === "departments") expandBaseBomMaintenanceDepartmentPickerDefaults();
  baseBomMaintenanceSourcePicker.open = true;
  nextTick(() => {
    baseBomMaintenanceSourceSearchInput.value?.focus?.();
    baseBomMaintenanceSourceSearchInput.value?.select?.();
  });
}

function closeBaseBomMaintenanceSourcePicker() {
  baseBomMaintenanceSourcePicker.open = false;
  baseBomMaintenanceSourcePicker.scope = "";
  baseBomMaintenanceSourcePicker.keyword = "";
}

function selectFirstBaseBomMaintenanceSourceOption() {
  const option = baseBomMaintenanceSourcePickerRows.value[0];
  if (!option) return;
  if (baseBomMaintenanceSourcePicker.scope === "departments") {
    toggleBaseBomMaintenanceDepartmentSource(option);
    return;
  }
  if (baseBomMaintenanceSourcePicker.scope === "employees") {
    toggleBaseBomMaintenanceEmployeeSource(option);
  }
}

function handleBaseBomMaintenanceSourcePickerKeydown(event) {
  if (event.key === "Escape") {
    closeBaseBomMaintenanceSourcePicker();
    return;
  }
  if (event.key !== "Enter") return;
  event.preventDefault();
  selectFirstBaseBomMaintenanceSourceOption();
}

async function saveBaseBomMaintenanceSettings() {
  if (baseBomMaintenanceSettingsSaving.value) return false;
  if (!productFieldPermissions.canManage) {
    notify("当前账号没有BOM权限设置权限");
    return false;
  }
  const hasAuthScopes = BOM_PERMISSION_OPTIONS.some(permission => (
    ["departments", "employees", "excludedEmployees"].some(scope => (
      baseBomMaintenanceScopeItems(scope, permission.key).length > 0
    ))
  ));
  if (hasAuthScopes && productPermissionDirectory.orgRevision === null) {
    notify("组织架构尚未加载成功，请重新进入BOM权限后再保存");
    return false;
  }
  baseBomMaintenanceSettingsSaving.value = true;
  try {
    const response = await apiPut(archiveEndpoint("/bom-permissions/"), {
      revision: baseBomMaintenanceSettings.revision,
      ...(productPermissionDirectory.orgRevision !== null ? { orgRevision: productPermissionDirectory.orgRevision } : {}),
      permissions: baseBomMaintenancePayloadPermissions(),
    });
    applyBaseBomMaintenanceSettingsPayload(response);
    setBaseBomMaintenanceSavedState("saved");
    notify("BOM权限已保存");
    return true;
  } catch (error) {
    notify(`BOM权限保存失败：${formatApiError(error)}`);
    return false;
  } finally {
    baseBomMaintenanceSettingsSaving.value = false;
  }
}

function setBomGroupSavedState(value) {
  bomGroupSaveState.value = value;
}

function applyBomGroupSettingsPayload(payload = {}) {
  bomGroupSettings.revision = Number(payload.revision || bomGroupSettings.revision || 0);
  bomGroupSettings.canManage = Boolean(payload.canManage);
  bomGroupSettings.groups = normalizeBomGroups(payload.groups || []);
  if (!selectedBomGroupId.value || !bomGroupSettings.groups.some(group => String(group.id) === String(selectedBomGroupId.value))) {
    selectedBomGroupId.value = bomGroupSettings.groups[0]?.id || "";
  }
  bomGroupSettingsSnapshot.value = bomGroupSnapshotValue();
  bomGroupSettingsLoaded.value = true;
  bomGroupDraftName.value = "";
  closeBomGroupSourcePicker();
  setBomGroupSavedState("idle");
}

async function loadBomGroupSettings(force = false) {
  if (bomGroupSettingsLoading.value) return;
  if (bomGroupSettingsLoaded.value && !force) return;
  bomGroupSettingsLoading.value = true;
  try {
    const data = await apiGet(archiveEndpoint("/bom-groups/"));
    applyBomGroupSettingsPayload(data);
  } catch (error) {
    notify(`BOM分组加载失败：${formatApiError(error)}`);
  } finally {
    bomGroupSettingsLoading.value = false;
  }
}

function bomGroupSettingsDirty() {
  return Boolean(bomGroupDraftName.value.trim()) || bomGroupSnapshotValue() !== bomGroupSettingsSnapshot.value;
}

function discardBomGroupSettingsChanges() {
  try {
    bomGroupSettings.groups = normalizeBomGroups(JSON.parse(bomGroupSettingsSnapshot.value || "[]"));
  } catch {
    bomGroupSettings.groups = [];
  }
  bomGroupDraftName.value = "";
  closeBomGroupSourcePicker();
  setBomGroupSavedState("idle");
  if (!bomGroupSettings.groups.some(group => String(group.id) === String(selectedBomGroupId.value))) {
    selectedBomGroupId.value = bomGroupSettings.groups[0]?.id || "";
  }
}

function uniqueBomGroupName(baseName) {
  const base = String(baseName || "BOM部门").trim() || "BOM部门";
  const existing = new Set(bomGroupSettings.groups.map(group => normalizeKeyword(group.name)).filter(Boolean));
  let next = base;
  let index = 2;
  while (existing.has(normalizeKeyword(next))) {
    next = `${base}${index}`;
    index += 1;
  }
  return next;
}

function addBomGroup() {
  const name = uniqueBomGroupName(bomGroupDraftName.value);
  const group = {
    id: makeBomGroupLocalId(bomGroupSettings.groups.length),
    name,
    scopes: normalizeBomGroupScopes({}),
    sortOrder: bomGroupSettings.groups.length,
  };
  bomGroupSettings.groups = [...bomGroupSettings.groups, group];
  selectedBomGroupId.value = group.id;
  bomGroupDraftName.value = "";
  setBomGroupSavedState("idle");
}

function selectBomGroup(group) {
  const id = String(group?.id || group || "").trim();
  if (!id) return;
  selectedBomGroupId.value = id;
}

function removeBomGroup(group) {
  if (!group) return;
  askConfirm({
    title: "确认删除BOM部门？",
    message: `将删除「${group.name || "未命名部门"}」的BOM分组设置。`,
    confirmText: "确认删除",
    tone: "danger",
    action: () => {
      bomGroupSettings.groups = bomGroupSettings.groups
        .filter(item => String(item.id) !== String(group.id))
        .map((item, index) => ({ ...item, sortOrder: index }));
      if (String(selectedBomGroupId.value) === String(group.id)) {
        selectedBomGroupId.value = bomGroupSettings.groups[0]?.id || "";
      }
      setBomGroupSavedState("idle");
    },
  });
}

function bomGroupScopeItems(group, scope) {
  return Array.isArray(group?.scopes?.[scope]) ? group.scopes[scope] : [];
}

function bomGroupScopeLabel(scope, item) {
  if (!item) return "";
  if (item.name) return item.name;
  const option = productPermissionScopeOptions(scope).find(row => String(row.id) === String(item.id));
  return option?.name || item.id;
}

function bomGroupDepartmentForced(departmentId) {
  return bomGroupForcedDepartmentScopeIds.value.has(String(departmentId || ""));
}

function bomGroupDepartmentChecked(departmentId) {
  const id = String(departmentId || "");
  return bomGroupActiveDepartmentScopeMap.value.has(id) || bomGroupForcedDepartmentScopeIds.value.has(id);
}

function bomGroupDepartmentIncludesChildren(departmentId) {
  const source = bomGroupActiveDepartmentScopeMap.value.get(String(departmentId || ""));
  return productPermissionScopeItemIncludesSubDepartments(source);
}

function bomGroupEmployeeChecked(employeeId) {
  return bomGroupActiveEmployeeScopeMap.value.has(String(employeeId || ""));
}

function makeBomGroupDepartmentScope(row, includeSubDepartments = false) {
  return {
    id: String(row.id || row.deptId || "").trim(),
    name: String(row.name || row.rawName || row.id || "").trim(),
    ...(includeSubDepartments ? { includeSubDepartments: true } : {}),
  };
}

function makeBomGroupEmployeeScope(row) {
  return {
    id: String(row.id || row.userId || "").trim(),
    name: String(row.name || row.rawName || row.id || "").trim(),
  };
}

function removeBomGroupDescendantDepartmentScopes(row, items) {
  const department = productPermissionDepartmentById(row.id);
  const childIds = new Set((department?.childIds || []).map(id => String(id)));
  if (!childIds.size) return items;
  return items.filter(item => !childIds.has(String(item.id)));
}

function toggleBomGroupDepartmentSource(row) {
  const group = selectedBomGroup.value;
  if (!group || !row?.id || bomGroupDepartmentForced(row.id)) return;
  if (!group.scopes) group.scopes = normalizeBomGroupScopes({});
  const current = normalizePermissionScopeItems(group.scopes.departments, "deptId", { includeSubDepartments: true });
  if (current.some(item => item.id === String(row.id))) {
    group.scopes.departments = current.filter(item => item.id !== String(row.id));
    setBomGroupSavedState("idle");
    return;
  }
  group.scopes.departments = [...current, makeBomGroupDepartmentScope(row, false)];
  setBomGroupSavedState("idle");
}

function setBomGroupDepartmentIncludeSubDepartments(row, checked) {
  const group = selectedBomGroup.value;
  if (!group || !row?.id || bomGroupDepartmentForced(row.id)) return;
  if (!group.scopes) group.scopes = normalizeBomGroupScopes({});
  const id = String(row.id);
  const current = normalizePermissionScopeItems(group.scopes.departments, "deptId", { includeSubDepartments: true });
  let nextItems = [];
  const hasSource = current.some(item => item.id === id);
  if (hasSource) {
    nextItems = current.map(item => (
      item.id === id
        ? { ...item, name: row.name || item.name || id, ...(checked ? { includeSubDepartments: true } : { includeSubDepartments: false }) }
        : item
    ));
  } else if (checked) {
    nextItems = [...current, makeBomGroupDepartmentScope(row, true)];
  } else {
    return;
  }
  if (checked) {
    nextItems = removeBomGroupDescendantDepartmentScopes(row, nextItems);
    const nextExpanded = new Set(bomGroupExpandedDepartmentIds.value);
    nextExpanded.add(id);
    bomGroupExpandedDepartmentIds.value = nextExpanded;
  }
  group.scopes.departments = nextItems.map(item => (
    productPermissionScopeItemIncludesSubDepartments(item)
      ? { id: item.id, name: item.name, includeSubDepartments: true }
      : { id: item.id, name: item.name }
  ));
  setBomGroupSavedState("idle");
}

function toggleBomGroupDepartmentExpanded(row) {
  if (!row?.hasChildren) return;
  const next = new Set(bomGroupExpandedDepartmentIds.value);
  if (next.has(row.id)) next.delete(row.id);
  else next.add(row.id);
  bomGroupExpandedDepartmentIds.value = next;
}

function expandBomGroupDepartmentPickerDefaults() {
  const next = new Set(bomGroupExpandedDepartmentIds.value);
  productPermissionDepartmentTree.value.forEach(department => next.add(department.id));
  bomGroupScopeItems(selectedBomGroup.value, "departments").forEach(item => {
    let current = productPermissionDepartmentById(item.id);
    while (current?.parentId) {
      next.add(current.parentId);
      current = productPermissionDepartmentById(current.parentId);
    }
    if (productPermissionScopeItemIncludesSubDepartments(item)) next.add(String(item.id));
  });
  bomGroupExpandedDepartmentIds.value = next;
}

function flattenBomGroupDepartmentPickerRows(rows = [], depth = 0, forceOpen = false, output = []) {
  rows.forEach(row => {
    const hasChildren = Boolean(row.children?.length);
    output.push({
      id: row.id,
      name: row.name,
      rawName: row.rawName,
      pinyinInitials: row.pinyinInitials,
      departmentPathText: row.departmentPathText,
      department: row,
      depth,
      level: depth,
      hasChildren,
      expanded: forceOpen || bomGroupExpandedDepartmentIds.value.has(row.id),
      meta: `${productPermissionDepartmentUserCount(row, true)}人`,
    });
    if (hasChildren && (forceOpen || bomGroupExpandedDepartmentIds.value.has(row.id))) {
      flattenBomGroupDepartmentPickerRows(row.children, depth + 1, forceOpen, output);
    }
  });
  return output;
}

function toggleBomGroupEmployeeSource(row) {
  const group = selectedBomGroup.value;
  if (!group || !row?.id) return;
  if (!group.scopes) group.scopes = normalizeBomGroupScopes({});
  const current = normalizePermissionScopeItems(group.scopes.employees, "userId");
  if (current.some(item => item.id === String(row.id))) {
    group.scopes.employees = current.filter(item => item.id !== String(row.id));
    setBomGroupSavedState("idle");
    return;
  }
  group.scopes.employees = [...current, makeBomGroupEmployeeScope(row)];
  setBomGroupSavedState("idle");
}

function removeBomGroupScope(scope, item) {
  const group = selectedBomGroup.value;
  if (!group || !item?.id) return;
  if (!group.scopes) group.scopes = normalizeBomGroupScopes({});
  group.scopes[scope] = bomGroupScopeItems(group, scope).filter(source => String(source.id) !== String(item.id));
  setBomGroupSavedState("idle");
}

function openBomGroupSourcePicker(scope) {
  if (!selectedBomGroup.value) return;
  loadProductPermissionDirectory();
  bomGroupSourcePicker.scope = scope;
  bomGroupSourcePicker.keyword = "";
  if (scope === "departments") expandBomGroupDepartmentPickerDefaults();
  bomGroupSourcePicker.open = true;
  nextTick(() => {
    bomGroupSourceSearchInput.value?.focus?.();
    bomGroupSourceSearchInput.value?.select?.();
  });
}

function closeBomGroupSourcePicker() {
  bomGroupSourcePicker.open = false;
  bomGroupSourcePicker.scope = "";
  bomGroupSourcePicker.keyword = "";
}

function selectFirstBomGroupSourceOption() {
  const option = bomGroupSourcePickerRows.value[0];
  if (!option || !selectedBomGroup.value) return;
  if (bomGroupSourcePicker.scope === "departments") {
    toggleBomGroupDepartmentSource(option);
    return;
  }
  if (bomGroupSourcePicker.scope === "employees") {
    toggleBomGroupEmployeeSource(option);
  }
}

function handleBomGroupSourcePickerKeydown(event) {
  if (event.key === "Escape") {
    closeBomGroupSourcePicker();
    return;
  }
  if (event.key !== "Enter") return;
  event.preventDefault();
  selectFirstBomGroupSourceOption();
}

function validateBomGroups() {
  const names = bomGroupSettings.groups.map(group => String(group.name || "").trim());
  if (names.some(name => !name)) {
    notify("BOM部门名称不能为空");
    return false;
  }
  const normalizedNames = names.map(name => normalizeKeyword(name));
  if (normalizedNames.length !== new Set(normalizedNames).size) {
    notify("BOM部门名称不能重复");
    return false;
  }
  return true;
}

async function saveBomGroupSettings() {
  if (bomGroupSettingsSaving.value) return false;
  if (!productFieldPermissions.canManage) {
    notify("当前账号没有BOM分组设置权限");
    return false;
  }
  if (!validateBomGroups()) return false;
  const hasAuthScopes = bomGroupSettings.groups.some(group => (
    bomGroupScopeItems(group, "departments").length || bomGroupScopeItems(group, "employees").length
  ));
  if (hasAuthScopes && productPermissionDirectory.orgRevision === null) {
    notify("组织架构尚未加载成功，请重新进入BOM分组设置后再保存");
    return false;
  }
  const selectedName = selectedBomGroup.value?.name || "";
  bomGroupSettingsSaving.value = true;
  try {
    const response = await apiPut(archiveEndpoint("/bom-groups/"), {
      revision: bomGroupSettings.revision,
      ...(productPermissionDirectory.orgRevision !== null ? { orgRevision: productPermissionDirectory.orgRevision } : {}),
      groups: bomGroupPayloadGroups(),
    });
    applyBomGroupSettingsPayload(response);
    if (selectedName) {
      const nextSelected = bomGroupSettings.groups.find(group => group.name === selectedName);
      selectedBomGroupId.value = nextSelected?.id || selectedBomGroupId.value;
    }
    setBomGroupSavedState("saved");
    notify("BOM分组已保存");
    return true;
  } catch (error) {
    notify(`BOM分组保存失败：${formatApiError(error)}`);
    return false;
  } finally {
    bomGroupSettingsSaving.value = false;
  }
}

function normalizeCaseInsensitiveText(value) {
  return String(value || "").toLocaleLowerCase();
}

function normalizeKeyword(value) {
  return normalizeCaseInsensitiveText(value).trim();
}

function sanitizeBomQuantityInput(value) {
  const raw = String(value ?? "").trim();
  if (!raw) return "";
  const normalized = raw.replace(/[^\d.]/g, "").replace(/^0+(\d)/, "$1");
  const firstDot = normalized.indexOf(".");
  if (firstDot < 0) return normalized.slice(0, 8);
  return `${normalized.slice(0, firstDot + 1)}${normalized.slice(firstDot + 1).replace(/\./g, "").slice(0, 4)}`.slice(0, 13);
}

function validBomQuantity(value) {
  const raw = String(value ?? "").trim();
  const numeric = Number(raw);
  return Boolean(raw && Number.isFinite(numeric) && numeric > 0 && numeric <= 99999999);
}

function productBomQuantityDisplay(value) {
  return normalizeQuantityText(value, "1");
}

function resetProductBomCombinationForm() {
  Object.assign(productBomCombinationForm, {
    id: "",
    revision: "",
    productRevision: "",
    bomGroupId: "",
    name: "",
    remark: "",
    items: [],
  });
  resetProductBomCombinationFilters();
  productBomCombinationError.value = "";
  productBomCombinationSnapshot.value = snapshotForm(productBomCombinationForm);
}

function resetProductBomCombinationFilters() {
  productBomCombinationFilters.keyword = "";
  PRODUCT_BOM_COMBINATION_FILTER_FIELDS.forEach(field => {
    productBomCombinationFilters[field.key] = "";
    productBomCombinationFilterSearch[field.key] = "";
  });
  productBomCombinationFilterOpen.value = "";
}

function productBomCombinationFilterLabel(key) {
  const field = PRODUCT_BOM_COMBINATION_FILTER_FIELDS.find(item => item.key === key);
  return productBomCombinationFilters[key] || field?.label || "筛选";
}

function productBomCombinationFilterButtonClass(key) {
  return {
    "is-active": Boolean(productBomCombinationFilters[key]),
    "is-open": productBomCombinationFilterOpen.value === key,
  };
}

function toggleProductBomCombinationFilter(key) {
  const nextOpen = productBomCombinationFilterOpen.value === key ? "" : key;
  productBomCombinationFilterOpen.value = nextOpen;
  if (!(key in productBomCombinationFilterSearch)) return;
  productBomCombinationFilterSearch[key] = "";
  if (nextOpen !== key) return;
  nextTick(() => {
    const input = document.querySelector(`[data-product-bom-combination-filter-key="${key}"] .crm-filter-search`);
    input?.focus?.();
    input?.select?.();
  });
}

function selectProductBomCombinationFilter(key, value) {
  productBomCombinationFilters[key] = String(value || "").trim();
  productBomCombinationFilterSearch[key] = "";
  productBomCombinationFilterOpen.value = "";
}

function clearProductBomCombinationFilter(key) {
  productBomCombinationFilters[key] = "";
  productBomCombinationFilterSearch[key] = "";
  productBomCombinationFilterOpen.value = "";
}

function clearProductBomCombinationFilters() {
  resetProductBomCombinationFilters();
}

function productBomCombinationFilteredFilterOptionsFor(key) {
  return productBomCombinationFilteredFilterOptions.value[key] || [];
}

function onProductBomCombinationFilterKeydown(event, key) {
  if (event.key === "Escape") {
    event.preventDefault();
    productBomCombinationFilterOpen.value = "";
    return;
  }
  if (event.key !== "Enter") return;
  event.preventDefault();
  const options = productBomCombinationFilteredFilterOptionsFor(key);
  if (options.length) selectProductBomCombinationFilter(key, options[0]);
}

function productBomCombinationTargetTitle() {
  return productDrawerTitle(productBomCombinationTargetProduct.value || selectedProduct.value || overlayProduct.value);
}

function productBomCombinationGroupKey(combination = {}) {
  return String(combination.bomGroupId || "").trim() || PRODUCT_BOM_UNGROUPED_ID;
}

function productBomCombinationGroupName(groupId, fallback = "") {
  const id = String(groupId || "").trim();
  if (!id || id === PRODUCT_BOM_UNGROUPED_ID) return fallback || "未分组";
  return productBomConfiguredGroups.value.find(group => String(group.id) === id)?.name || fallback || `BOM部门 ${id}`;
}

function productBomCombinationGroupOptions(rows = []) {
  const options = productBomConfiguredGroups.value.map(group => ({
    id: String(group.id || "").trim(),
    name: String(group.name || group.id || "").trim(),
    legacy: false,
    count: 0,
  })).filter(group => group.id);
  const byId = new Map(options.map(group => [group.id, group]));
  normalizeBomCombinations(rows).forEach(combination => {
    const groupId = productBomCombinationGroupKey(combination);
    if (!byId.has(groupId)) {
      byId.set(groupId, {
        id: groupId,
        name: productBomCombinationGroupName(groupId, combination.bomGroupName),
        legacy: groupId === PRODUCT_BOM_UNGROUPED_ID,
        count: 0,
      });
      options.push(byId.get(groupId));
    }
    byId.get(groupId).count += 1;
  });
  return options;
}

function filterProductBomCombinationsByGroup(rows = [], groupId = "") {
  const id = String(groupId || "").trim();
  if (!id) return normalizeBomCombinations(rows);
  return normalizeBomCombinations(rows).filter(combination => productBomCombinationGroupKey(combination) === id);
}

function productBomCombinationGroupCanCreate(groupId) {
  const id = String(groupId || "").trim();
  return Boolean(id && id !== PRODUCT_BOM_UNGROUPED_ID && productBomConfiguredGroups.value.some(group => String(group.id) === id));
}

function productBomCombinationWarningRows(combination = {}) {
  return Array.isArray(combination.quantityWarnings) ? combination.quantityWarnings : [];
}

function productBomCombinationWarningCount(combination = {}) {
  return productBomCombinationWarningRows(combination).length;
}

function productBomCombinationWarningText(combination = {}) {
  const warnings = productBomCombinationWarningRows(combination);
  if (!warnings.length) return "";
  return warnings.map(item => {
    const name = item.materialCode || item.materialName || `物料 ${item.materialId}`;
    return `${name}：需要 ${productBomQuantityDisplay(item.requiredQuantity)}，当前 ${productBomQuantityDisplay(item.availableQuantity)}，超 ${productBomQuantityDisplay(item.shortageQuantity)}`;
  }).join("\n");
}

function productBomCombinationItemHasWarning(combination = {}, item = {}) {
  const materialId = Number(item?.materialId || item?.id || 0);
  return productBomCombinationWarningRows(combination).some(warning => Number(warning.materialId || 0) === materialId);
}

function productBomCombinationFormItemHasWarning(material = {}) {
  const materialId = Number(material?.materialId || material?.id || 0);
  return productBomCombinationFormWarnings.value.some(warning => Number(warning.materialId || 0) === materialId);
}

function productBomCombinationCanEdit(combination = {}) {
  if (combination.canEdit === false) return false;
  const groupId = productBomCombinationGroupKey(combination);
  if (groupId === PRODUCT_BOM_UNGROUPED_ID) return Boolean(productFieldPermissions.canManage);
  return productBomCombinationGroupCanCreate(groupId);
}

function openProductBomCombinationCreate(product = selectedProduct.value || overlayProduct.value, options = {}) {
  if (!ensureProductBomCombinationEditMode("新增", product, null, options)) return;
  const productId = String(product?.id || "").trim();
  if (!productId) {
    notify("请先保存产品后再新增BOM组合");
    return;
  }
  if (!normalizeBaseBomMaterials(product?.bomRows || []).length) {
    notify("请先维护产品BOM后再创建组合");
    return;
  }
  productBomCombinationMode.value = "create";
  productBomCombinationTargetProductId.value = productId;
  productBomCombinationStandalone.value = Boolean(options.standalone);
  resetProductBomCombinationForm();
  productBomCombinationForm.productRevision = product.revision || "";
  const groupOptions = options.standalone
    ? productBomCombinationGroupOptions(product?.bomCombinationRows || [])
    : product === overlayProduct.value
    ? overlayProductBomCombinationGroupOptions.value
    : currentProductBomCombinationGroupOptions.value;
  const preferredGroupId = options.groupId || (product === overlayProduct.value
    ? overlayProductBomCombinationGroupId.value
    : selectedProductBomCombinationGroupId.value);
  productBomCombinationForm.bomGroupId = productBomCombinationGroupCanCreate(preferredGroupId)
    ? preferredGroupId
    : (groupOptions.find(group => productBomCombinationGroupCanCreate(group.id))?.id || "");
  if (!productBomCombinationForm.bomGroupId) {
    productBomCombinationError.value = "当前账号没有可维护的BOM部门，请先在系统设置里分配BOM部门";
    notify(productBomCombinationError.value);
    return;
  }
  productBomCombinationSnapshot.value = snapshotForm(productBomCombinationForm);
  productBomCombinationOpen.value = true;
}

function openProductBomCombinationEdit(combination, product = selectedProduct.value || overlayProduct.value, options = {}) {
  if (!ensureProductBomCombinationEditMode("编辑", product, combination, options)) return;
  const productId = String(product?.id || combination?.productId || "").trim();
  if (!productId || !combination?.id) return;
  productBomCombinationMode.value = "edit";
  productBomCombinationTargetProductId.value = productId;
  productBomCombinationStandalone.value = Boolean(options.standalone);
  resetProductBomCombinationFilters();
  Object.assign(productBomCombinationForm, {
    id: String(combination.id || ""),
    revision: String(combination.revision || ""),
    productRevision: product.revision || "",
    bomGroupId: productBomCombinationGroupKey(combination) === PRODUCT_BOM_UNGROUPED_ID ? "" : productBomCombinationGroupKey(combination),
    name: String(combination.name || ""),
    remark: String(combination.remark || ""),
    items: normalizeBaseBomMaterials(combination.items || []).map(item => ({
      materialId: Number(item.materialId || item.id || 0),
      quantity: productBomQuantityDisplay(item.quantity),
    })).filter(item => item.materialId),
  });
  productBomCombinationError.value = "";
  productBomCombinationSnapshot.value = snapshotForm(productBomCombinationForm);
  productBomCombinationOpen.value = true;
}

function closeProductBomCombination() {
  productBomCombinationOpen.value = false;
  productBomCombinationTargetProductId.value = "";
  productBomCombinationStandalone.value = false;
  productBomCombinationMode.value = "create";
  productBomCombinationSaving.value = false;
  resetProductBomCombinationForm();
}

function requestCloseProductBomCombination() {
  if (productBomCombinationSaving.value) return;
  if (!productBomCombinationDirty.value) {
    closeProductBomCombination();
    return;
  }
  askConfirm({
    title: "是否放弃修改",
    message: "当前BOM组合存在未保存内容，关闭后这些内容不会保留。",
    cancelText: "继续编辑",
    cancelTone: "primary",
    confirmText: "确认放弃",
    tone: "danger",
    action: closeProductBomCombination,
  });
}

function productBomCombinationItem(materialId) {
  return productBomCombinationForm.items.find(item => Number(item.materialId || 0) === Number(materialId || 0));
}

function productBomCombinationSelected(material) {
  return Boolean(productBomCombinationItem(material?.materialId || material?.id));
}

function toggleProductBomCombinationMaterial(material) {
  const materialId = Number(material?.materialId || material?.id || 0);
  if (!materialId || material?.deleted) return;
  const index = productBomCombinationForm.items.findIndex(item => Number(item.materialId || 0) === materialId);
  if (index >= 0) {
    productBomCombinationForm.items.splice(index, 1);
    return;
  }
  productBomCombinationForm.items.push({
    materialId,
    quantity: productBomQuantityDisplay(material?.quantity) || "1",
  });
}

function setProductBomCombinationQuantity(material, value) {
  const item = productBomCombinationItem(material?.materialId || material?.id);
  if (!item) return;
  item.quantity = sanitizeBomQuantityInput(value) || "1";
}

function productBomCombinationMaterialQuantity(material) {
  return productBomCombinationItem(material?.materialId || material?.id)?.quantity
    || productBomQuantityDisplay(material?.quantity)
    || "1";
}

function productBomCombinationRemainingQuantity(material) {
  const total = Number(productBomQuantityDisplay(material?.quantity));
  const item = productBomCombinationItem(material?.materialId || material?.id);
  if (!item) return productBomQuantityDisplay(material?.quantity);
  const combined = Number(productBomQuantityDisplay(item.quantity));
  if (!Number.isFinite(total) || !Number.isFinite(combined)) return "-";
  const remaining = Number((total - combined).toFixed(4));
  return Object.is(remaining, -0) ? "0" : String(remaining);
}

function productBomCombinationPayload(product) {
  return {
    productId: product.id,
    productRevision: productBomCombinationForm.productRevision,
    bomGroupId: productBomCombinationForm.bomGroupId,
    name: productBomCombinationForm.name.trim(),
    remark: productBomCombinationForm.remark.trim(),
    items: productBomCombinationForm.items.map(item => ({
      materialId: Number(item.materialId || 0),
      quantity: productBomQuantityDisplay(item.quantity),
    })),
  };
}

async function submitProductBomCombination(product) {
  const payload = productBomCombinationPayload(product);
  return productBomCombinationMode.value === "edit"
    ? apiPatch(archiveEndpoint(`/product-bom-combinations/${productBomCombinationForm.id}/`), {
        ...payload,
        revision: productBomCombinationForm.revision,
      })
    : apiPost(archiveEndpoint("/product-bom-combinations/"), payload);
}

async function saveProductBomCombination() {
  const product = productBomCombinationTargetProduct.value;
  const currentCombination = productBomCombinationMode.value === "edit"
    ? normalizeBomCombinations(product?.bomCombinationRows || []).find(item => String(item.id) === String(productBomCombinationForm.id))
    : null;
  if (!ensureProductBomCombinationEditMode(productBomCombinationMode.value === "edit" ? "编辑" : "新增", product, currentCombination, {
    standalone: productBomCombinationStandalone.value,
    groupId: productBomCombinationForm.bomGroupId,
  })) return;
  const productId = String(product?.id || "").trim();
  if (!productId) {
    productBomCombinationError.value = "当前产品不存在，请刷新后重试";
    return;
  }
  if (productBomCombinationSaveDisabled.value) {
    productBomCombinationError.value = !productBomCombinationGroupCanCreate(productBomCombinationForm.bomGroupId)
      ? "请选择可维护的BOM部门"
      : "请填写组合名称，并至少选择一个数量有效的BOM物料";
    return;
  }
  productBomCombinationSaving.value = true;
  archiveSaving.value = true;
  productBomCombinationError.value = "";
  try {
    const response = await submitProductBomCombination(product);
    applyProductBomBindingResponse(response);
    notify(productBomCombinationMode.value === "edit" ? "BOM组合已保存" : "BOM组合已新增");
    closeProductBomCombination();
  } catch (error) {
    productBomCombinationError.value = `BOM组合保存失败：${formatApiError(error)}`;
  } finally {
    archiveSaving.value = false;
    productBomCombinationSaving.value = false;
  }
}

function requestDeleteProductBomCombination(combination, product = selectedProduct.value || overlayProduct.value, options = {}) {
  if (!ensureProductBomCombinationEditMode("删除", product, combination, options)) return;
  const productId = String(product?.id || combination?.productId || "").trim();
  if (!productId || !combination?.id) return;
  askConfirm({
    title: "确认删除BOM组合？",
    message: `将删除「${combination.name || "未命名组合"}」，不会删除产品BOM物料。`,
    confirmText: "删除",
    tone: "danger",
    action: async () => {
      if (archiveSaving.value) return;
      archiveSaving.value = true;
      try {
        const response = await apiDelete(archiveEndpoint(`/product-bom-combinations/${combination.id}/`), {
          body: {
            productRevision: product.revision || "",
            revision: combination.revision || "",
          },
        });
        applyProductBomBindingResponse(response);
        notify("BOM组合已删除");
      } catch (error) {
        throw error;
      } finally {
        archiveSaving.value = false;
      }
    },
  });
}

function shouldIgnoreTableLongDrag(target) {
  return Boolean(target?.closest?.([
    "button",
    "a",
    "input",
    "textarea",
    "select",
    "label",
    "[role='button']:not(tr)",
    "[contenteditable='true']",
    ".product-table-filter",
    ".crm-filter-menu",
    ".crm-filter-trigger",
  ].join(",")));
}

function cleanupTableLongDrag() {
  if (tableLongDragState.raf) {
    window.cancelAnimationFrame(tableLongDragState.raf);
    tableLongDragState.raf = 0;
  }
  tableLongDragState.el?.classList.remove("is-table-long-dragging");
  delete tableLongDragState.el?.dataset.tableDragging;
  tableLongDragState.el = null;
  tableLongDragState.pointerId = null;
  tableLongDragState.active = false;
  tableLongDragState.moved = false;
  tableLongDragState.dragDistance = 0;
  tableLongDragState.nextScrollLeft = 0;
  window.removeEventListener("pointermove", moveTableLongDrag);
  window.removeEventListener("pointerup", endTableLongDrag, true);
  window.removeEventListener("pointercancel", endTableLongDrag, true);
}

function startTableLongDrag(event) {
  if (event.button !== undefined && event.button !== 0) return;
  if (shouldIgnoreTableLongDrag(event.target)) return;
  const el = event.currentTarget;
  if (!el || el.scrollWidth <= el.clientWidth) return;
  cleanupTableLongDrag();
  tableLongDragState.el = el;
  tableLongDragState.pointerId = event.pointerId;
  tableLongDragState.startX = event.clientX;
  tableLongDragState.scrollLeft = el.scrollLeft;
  tableLongDragState.nextScrollLeft = el.scrollLeft;
  tableLongDragState.active = true;
  tableLongDragState.moved = false;
  tableLongDragState.dragDistance = 0;
  el.dataset.tableDragging = "true";
  el.classList.add("is-table-long-dragging");
  window.addEventListener("pointermove", moveTableLongDrag, { passive: false });
  window.addEventListener("pointerup", endTableLongDrag, true);
  window.addEventListener("pointercancel", endTableLongDrag, true);
}

function moveTableLongDrag(event) {
  const state = tableLongDragState;
  if (!state.el || event.pointerId !== state.pointerId || !state.active) return;
  const dx = event.clientX - state.startX;
  if (dx === 0) return;
  state.dragDistance = Math.max(state.dragDistance, Math.abs(dx));
  state.moved = state.dragDistance >= TABLE_LONG_DRAG_CLICK_SUPPRESS_DISTANCE;
  if (state.moved) event.preventDefault();
  state.nextScrollLeft = state.scrollLeft - dx;
  if (state.raf) return;
  state.raf = window.requestAnimationFrame(() => {
    state.raf = 0;
    if (state.el && state.active) state.el.scrollLeft = state.nextScrollLeft;
  });
}

function endTableLongDrag(event) {
  const moved = tableLongDragState.moved && tableLongDragState.active;
  cleanupTableLongDrag();
  if (!moved) return;
  suppressTableLongDragClickUntil = Date.now() + 250;
  event?.preventDefault?.();
}

function captureTableLongDragClick(event) {
  if (Date.now() > suppressTableLongDragClickUntil) return;
  event.preventDefault();
  event.stopPropagation();
}
return {productBomCombinationGroupOptions,productBomConfiguredGroups,normalizeBomGroups,makeBomGroupLocalId,normalizeBomGroupScopes,normalizePermissionScopeItems,normalizeBoolean,normalizeKeyword,normalizeCaseInsensitiveText,bomGroupSettings,normalizeBomCombinations,normalizeBomCombination,normalizeBaseBomMaterials,normalizeBaseBomMaterial,normalizeQuantityText,normalizeConfirmationFlag,normalizeBomCombinationQuantityWarning,productBomCombinationGroupKey,PRODUCT_BOM_UNGROUPED_ID,productBomCombinationGroupName,filterProductBomCombinationsByGroup,productBomCombinationGroupCanCreate,productBomQuantityDisplay,openProductBomCombinationCreate,productBomCombinationMode,productBomCombinationTargetProductId,productBomCombinationStandalone,resetProductBomCombinationForm,productBomCombinationForm,resetProductBomCombinationFilters,productBomCombinationFilters,PRODUCT_BOM_COMBINATION_FILTER_FIELDS,productBomCombinationFilterSearch,productBomCombinationFilterOpen,productBomCombinationError,productBomCombinationSnapshot,productBomCombinationOpen,openProductBomCombinationEdit,requestDeleteProductBomCombination,sanitizeBomQuantityInput,loadBomGroupSettings,bomGroupSettingsLoading,bomGroupSettingsLoaded,applyBomGroupSettingsPayload,selectedBomGroupId,bomGroupSettingsSnapshot,bomGroupSnapshotValue,bomGroupPayloadGroups,bomGroupDraftName,closeBomGroupSourcePicker,bomGroupSourcePicker,setBomGroupSavedState,bomGroupSaveState,startTableLongDrag,shouldIgnoreTableLongDrag,cleanupTableLongDrag,tableLongDragState,moveTableLongDrag,TABLE_LONG_DRAG_CLICK_SUPPRESS_DISTANCE,endTableLongDrag,suppressTableLongDragClickUntil,captureTableLongDragClick,productBomCombinationWarningCount,productBomCombinationWarningRows,productBomCombinationWarningText,productBomCombinationItemHasWarning,productBomCombinationCanEdit,baseBomMaintenanceSettingsVisible,baseBomMaintenanceSettingsSaving,baseBomMaintenanceSettingsLoading,baseBomMaintenanceDirty,baseBomMaintenanceSettingsDirty,baseBomMaintenanceSnapshotValue,baseBomMaintenanceSettings,baseBomMaintenancePayloadPermissions,BOM_PERMISSION_OPTIONS,normalizeBomPermissionScopes,baseBomMaintenanceSettingsSnapshot,saveBaseBomMaintenanceSettings,baseBomMaintenanceScopeItems,selectedBaseBomPermissionKey,baseBomMaintenancePermissionScopes,productPermissionDirectory,applyBaseBomMaintenanceSettingsPayload,normalizeBomPermissions,baseBomMaintenanceSettingsLoaded,closeBaseBomMaintenanceSourcePicker,baseBomMaintenanceSourcePicker,setBaseBomMaintenanceSavedState,baseBomMaintenanceSaveState,baseBomMaintenanceSaveButtonText,baseBomPermissionCards,baseBomPermissionMemberRowsByKey,baseBomMaintenanceMemberRowsForPermission,productPermissionScopeOptions,productPermissionDepartmentOptions,flattenProductPermissionDepartments,productPermissionDepartmentTree,normalizeProductPermissionDepartmentTree,collectProductPermissionDepartmentIds,baseBomMaintenanceScopeMatch,productPermissionEmployeeDepartmentIds,productPermissionDepartmentById,productPermissionDepartmentByIdMap,productPermissionScopeItemIncludesSubDepartments,baseBomMaintenanceScopeLabel,selectBaseBomPermission,selectedBaseBomPermission,BOM_GROUP_SCOPE_SECTIONS,openBaseBomMaintenanceSourcePicker,loadProductPermissionDirectory,productPermissionLoading,productPermissionRevisionValue,expandBaseBomMaintenanceDepartmentPickerDefaults,baseBomMaintenanceExpandedDepartmentIds,baseBomMaintenanceSourceSearchInput,removeBaseBomMaintenanceScope,baseBomMaintenanceExcludedMemberRows,restoreBaseBomMaintenanceMember,baseBomMaintenanceMemberRows,removeBaseBomMaintenanceMember,makeBaseBomMaintenanceEmployeeScope,bomGroupSettingsVisible,selectedBomGroup,selectBomGroup,bomGroupScopeItems,removeBomGroup,addBomGroup,uniqueBomGroupName,bomGroupSettingsSaving,bomGroupDirty,bomGroupSettingsDirty,saveBomGroupSettings,validateBomGroups,bomGroupSaveButtonText,openBomGroupSourcePicker,expandBomGroupDepartmentPickerDefaults,bomGroupExpandedDepartmentIds,bomGroupSourceSearchInput,bomGroupScopeLabel,removeBomGroupScope,bomGroupMemberRows,baseBomMaintenanceSourcePickerSection,baseBomMaintenanceSourceSearchPlaceholder,handleBaseBomMaintenanceSourcePickerKeydown,selectFirstBaseBomMaintenanceSourceOption,baseBomMaintenanceSourcePickerRows,baseBomMaintenanceDepartmentPickerRows,flattenBaseBomMaintenanceDepartmentPickerRows,productPermissionDepartmentUserCount,baseBomMaintenanceFilteredDepartmentTree,filterProductPermissionDepartmentTree,productPermissionDepartmentMatches,baseBomMaintenanceEmployeePickerRows,baseBomMaintenanceEmployeeChecked,baseBomMaintenanceActiveEmployeeScopeMap,productPermissionEmployeeMatches,toggleBaseBomMaintenanceDepartmentSource,baseBomMaintenanceDepartmentForced,baseBomMaintenanceForcedDepartmentScopeIds,makeBaseBomMaintenanceDepartmentScope,toggleBaseBomMaintenanceEmployeeSource,toggleBaseBomMaintenanceDepartmentExpanded,baseBomMaintenanceDepartmentChecked,baseBomMaintenanceActiveDepartmentScopeMap,baseBomMaintenanceDepartmentIncludesChildren,setBaseBomMaintenanceDepartmentIncludeSubDepartments,removeBaseBomMaintenanceDescendantDepartmentScopes,bomGroupSourcePickerSection,bomGroupSourceSearchPlaceholder,handleBomGroupSourcePickerKeydown,selectFirstBomGroupSourceOption,bomGroupSourcePickerRows,bomGroupDepartmentPickerRows,flattenBomGroupDepartmentPickerRows,bomGroupFilteredDepartmentTree,bomGroupEmployeePickerRows,bomGroupEmployeeChecked,bomGroupActiveEmployeeScopeMap,toggleBomGroupDepartmentSource,bomGroupDepartmentForced,bomGroupForcedDepartmentScopeIds,makeBomGroupDepartmentScope,toggleBomGroupEmployeeSource,makeBomGroupEmployeeScope,toggleBomGroupDepartmentExpanded,bomGroupDepartmentChecked,bomGroupActiveDepartmentScopeMap,bomGroupDepartmentIncludesChildren,setBomGroupDepartmentIncludeSubDepartments,removeBomGroupDescendantDepartmentScopes,requestCloseProductBomCombination,productBomCombinationSaving,productBomCombinationDirty,closeProductBomCombination,productBomCombinationTargetTitle,productBomCombinationTargetProduct,productBomCombinationSelectedCount,productBomCombinationFormWarnings,productBomCombinationTargetBomRows,productBomCombinationFilterActiveCount,clearProductBomCombinationFilters,productBomCombinationFilterButtonClass,toggleProductBomCombinationFilter,productBomCombinationFilterLabel,clearProductBomCombinationFilter,onProductBomCombinationFilterKeydown,productBomCombinationFilteredFilterOptionsFor,productBomCombinationFilteredFilterOptions,productBomCombinationFilterOptions,uniqueOptions,selectProductBomCombinationFilter,productBomCombinationFilteredBomRows,toggleProductBomCombinationMaterial,productBomCombinationSelected,productBomCombinationItem,productBomCombinationRemainingQuantity,productBomCombinationMaterialQuantity,productBomCombinationFormItemHasWarning,setProductBomCombinationQuantity,productBomCombinationSaveDisabled,validBomQuantity,saveProductBomCombination,submitProductBomCombination,productBomCombinationPayload,loadBaseBomMaintenanceSettings,discardBaseBomMaintenanceSettingsChanges,discardBomGroupSettingsChanges,canManageBaseBomManagement,baseBomView,products,productCategoryRows,productListLoading,getProduct,notify,openOverlayProductDrawerFromBaseBom,openOverlayProductDrawerBomTab,openProductDrawerBomTab,loadProductDetail,selectedProduct,overlayProduct,ensureProductBomCombinationEditMode,snapshotForm,overlayProductBomCombinationGroupOptions,currentProductBomCombinationGroupOptions,overlayProductBomCombinationGroupId,selectedProductBomCombinationGroupId,openProductBomBind,openProductBomImport,openProductBomCreate,askConfirm,archiveSaving,archiveEndpoint,applyProductBomBindingResponse,formatApiError,saveProductBomQuantity,requestUnbindProductBom,openProductBomMaterialDetail,pendingBaseBomMaterialDetail,setBaseBomDraftDirty,requestNavigationWithDiscard,applyBaseBomMaterialChange,formatShortDateTime,productFieldPermissions,floatingLayerBinding,baseBomMaterialChange,activeModule,systemSettingsView,bomManagementSettingsView,productDrawerTitle};
}
