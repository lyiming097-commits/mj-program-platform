import { computed, ref } from "vue";

import { listEmployeeDirectory } from "@/api/dev-management";
import { businessPersonName, isExternalPersonId } from "./business-person";
import {
  buildProductCategoryAOptions,
  buildProductCategoryBOptions,
  buildProductDomainOptions,
  buildProductOptions,
  nextProductScope,
  productCategoryAPathValue,
  productCategoryBPathValue,
} from "@/data/product-catalog-selection";
import { useSharedProductCatalog } from "@/data/useSharedProductCatalog";

let employeeIdentity = null;

function createPeopleDirectory(purpose) {
  const employees = ref([]);
  const departments = ref([]);
  const directoryOrgRevision = ref(null);
  const departmentsLoaded = ref(false);
  const employeeLoading = ref(false);
  const employeeError = ref("");
  const employeeLoaded = ref(false);
  const productCatalog = useSharedProductCatalog();
  const catalogProducts = productCatalog.items;
  const productTaxonomy = productCatalog.taxonomy;
  const productCatalogMeta = productCatalog.meta;
  const productLoading = productCatalog.loading;
  const productError = productCatalog.error;
  const productLoaded = productCatalog.loaded;

  let employeeRequest = null;
  let employeeGeneration = 0;
  function reset() {
    employeeGeneration += 1;
    employeeRequest = null;
    employees.value = [];
    departments.value = [];
    departmentsLoaded.value = false;
    directoryOrgRevision.value = null;
    employeeLoaded.value = false;
    employeeLoading.value = false;
    employeeError.value = "";
  }

  function applyExternalPersonChange(person, { deleted = false, identity = employeeIdentity } = {}) {
    if (identity !== employeeIdentity) return;
    employeeGeneration += 1;
    employeeRequest = null;
    employeeLoading.value = false;
    const userId = person.userId || `external:${person.id}`;
    employees.value = employees.value.filter((entry) => entry.userId !== userId);
    if (!deleted && employeeLoaded.value) {
      employees.value.push(normalizeEmployee({ ...person, userId, isExternal: true }));
      employees.value.sort((a, b) => a.name.localeCompare(b.name, "zh-CN") || a.userId.localeCompare(b.userId));
    }
    if (!employeeLoaded.value) loadEmployees().catch(() => {});
  }

  function normalizedText(value) {
    return String(value ?? "").trim();
  }

  function normalizeEmployee(item) {
    const userId = normalizedText(item?.userId ?? item?.user_id ?? item?.id);
    if (!userId) return null;
    const departments = Array.isArray(item?.departments) ? item.departments : [];
    const departmentNames = departments
      .map((department) => normalizedText(department?.name ?? department?.deptName ?? department?.deptId ?? department?.id))
      .filter(Boolean);
    return {
      ...item,
      userId,
      name: normalizedText(item?.rawName ?? item?.name) || userId,
      isExternal: item?.isExternal === true || isExternalPersonId(userId),
      pinyinInitials: normalizedText(item?.pinyinInitials ?? item?.pinyin_initials),
      departmentNames,
      departmentText: departmentNames.join(" / "),
    };
  }

  async function loadEmployees({ force = false, includeDepartments = false } = {}) {
    // One request owns a whole snapshot. An extended reader waits for a legacy
    // request, then fetches employees + departments together rather than mixing revisions.
    if (employeeRequest && includeDepartments) {
      const identity = employeeIdentity;
      await employeeRequest;
      if (identity !== employeeIdentity) return employees.value;
      if (!departmentsLoaded.value) return loadEmployees({ force: true, includeDepartments: true });
      return employees.value;
    }
    if (employeeRequest) return employeeRequest;
    includeDepartments ||= departmentsLoaded.value;
    if (employeeLoaded.value && !force && (!includeDepartments || departmentsLoaded.value)) return employees.value;
    employeeLoading.value = true;
    employeeError.value = "";
    const generation = ++employeeGeneration;
    employeeRequest = listEmployeeDirectory({ includeExternal: true, includeDepartments, purpose })
      .then((directory) => {
        if (generation !== employeeGeneration) return employees.value;
        if (includeDepartments && !Array.isArray(directory.departments)) throw new Error("组织部门目录不可用，请刷新后重试");
        employees.value = directory.items
          .map(normalizeEmployee)
          .filter(Boolean)
          .sort((left, right) => left.name.localeCompare(right.name, "zh-CN") || left.userId.localeCompare(right.userId));
        employeeLoaded.value = true;
        departments.value = directory.departments || [];
        departmentsLoaded.value = includeDepartments;
        directoryOrgRevision.value = directory.orgRevision ?? null;
        return employees.value;
      })
      .catch((error) => {
        if (generation !== employeeGeneration) return employees.value;
        employeeError.value = error instanceof Error ? error.message : "人员目录加载失败";
        throw error;
      })
      .finally(() => {
        if (generation !== employeeGeneration) return;
        employeeLoading.value = false;
        employeeRequest = null;
      });
    return employeeRequest;
  }

  async function loadProductCatalog({ force = false } = {}) {
    const catalog = await (force ? productCatalog.reload() : productCatalog.load());
    return catalog.items;
  }

  async function loadDirectories(options = {}) {
    const results = await Promise.allSettled([loadEmployees(options), loadProductCatalog(options)]);
    const failed = results.find((result) => result.status === "rejected");
    if (failed) throw failed.reason instanceof Error ? failed.reason : new Error("组织或产品档案加载失败");
    return { employees: results[0].value, products: results[1].value };
  }

  function employeeById(userId) {
    const normalizedUserId = normalizedText(userId);
    return employees.value.find((employee) => employee.userId === normalizedUserId) || null;
  }

  function employeeSelectValue(userId, name = "") {
    const normalizedUserId = normalizedText(userId);
    if (normalizedUserId) return normalizedUserId;
    const normalizedName = normalizedText(name);
    if (!normalizedName) return "";
    const matches = employees.value.filter((employee) => !employee.isExternal && employee.name === normalizedName);
    return matches.length === 1 ? matches[0].userId : `snapshot:${normalizedName}`;
  }

  function employeeOptionsFor(userId = "", name = "") {
    const options = employees.value.map((employee) => ({
      value: employee.userId,
      label: businessPersonName(employee.userId, employee.name),
      keywords: [employee.userId, employee.pinyin, employee.pinyinInitials, employee.departmentText, employee.isExternal ? "外部人员" : ""].filter(Boolean).join(" "),
      directorySearch: { names: [businessPersonName(employee.userId, employee.name), employee.departmentText, employee.isExternal ? "外部人员" : ""], ids: [employee.userId], pinyin: [employee.pinyin], pinyinInitials: [employee.pinyinInitials] },
    }));
    const selectedValue = employeeSelectValue(userId, name);
    if (selectedValue && !options.some((option) => option.value === selectedValue)) {
      options.unshift({
        value: selectedValue,
        label: businessPersonName(userId, name),
        keywords: "历史负责人",
      });
    }
    return options;
  }

  function employeeSelection(userId) {
    const employee = employeeById(userId);
    return employee ? { userId: employee.userId, name: employee.name } : { userId: "", name: "" };
  }

  const activeProducts = computed(() => catalogProducts.value.filter((product) => product.isActive));
  const employeeOptions = computed(() => employeeOptionsFor());
  const productDomainOptions = computed(() => buildProductDomainOptions(activeProducts.value));

  function productCategoryAOptionsFor(productDomain, snapshot = null) {
    return buildProductCategoryAOptions(activeProducts.value, { productDomain, snapshot });
  }

  function productCategoryBOptionsFor(productDomain, productCategoryA, snapshot = null) {
    return buildProductCategoryBOptions(activeProducts.value, { productDomain, productCategoryA, snapshot });
  }

  function productOptionsFor(productDomain, productCategoryA, productCategoryB, snapshot = null) {
    return buildProductOptions(activeProducts.value, {
      productDomain,
      productCategoryA,
      productCategoryB,
      snapshot,
    });
  }

  function productSelection(productArchiveId) {
    return activeProducts.value.find((item) => Number(item.productArchiveId) === Number(productArchiveId)) || null;
  }

  function resolveProductScopeChange(scope, level, value) {
    return nextProductScope(scope, level, value, activeProducts.value);
  }

  return {
    reset,
    applyExternalPersonChange,
    employees,
    departments,
    departmentsLoaded,
    directoryOrgRevision,
    catalogProducts,
    activeProducts,
    productTaxonomy,
    productCatalogMeta,
    employeeLoading,
    productLoading,
    employeeError,
    productError,
    employeeLoaded,
    productLoaded,
    employeeOptions,
    productDomainOptions,
    employeeById,
    employeeOptionsFor,
    employeeSelectValue,
    employeeSelection,
    productCategoryAOptionsFor,
    productCategoryBOptionsFor,
    productOptionsFor,
    productSelection,
    productCategoryAPathValue,
    productCategoryBPathValue,
    resolveProductScopeChange,
    loadEmployees,
    loadProductCatalog,
    loadDirectories,
  };
}

const peopleDirectories = new Map();

export function setBusinessPeopleIdentity(identity) {
  if (employeeIdentity === identity) return;
  employeeIdentity = identity;
  for (const directory of peopleDirectories.values()) directory.reset();
}

export function businessPeopleIdentity() { return employeeIdentity; }

export function applyExternalPersonChange(person, options = {}) {
  for (const directory of peopleDirectories.values()) directory.applyExternalPersonChange(person, options);
}

export function useDevManagementDirectories({ purpose = "" } = {}) {
  if (!["", "assignment"].includes(purpose)) throw new Error("人员目录用途无效");
  if (!peopleDirectories.has(purpose)) peopleDirectories.set(purpose, createPeopleDirectory(purpose));
  return peopleDirectories.get(purpose);
}
