import { computed, ref } from "vue";
import { apiGet } from "@/api";
const listEmployeeDirectory = () => apiGet("/api/prototype-management/directory/employees");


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
    pinyinInitials: normalizedText(item?.pinyinInitials ?? item?.pinyin_initials),
    departmentNames,
    departmentText: departmentNames.join(" / "),
  };
}

export function createEmployeeDirectory() {
  const employees = ref([]);
  const employeeLoading = ref(false);
  const employeeError = ref("");
  const employeeLoaded = ref(false);
  let employeeRequest = null;
  let employeeSequence = 0;

  function resetEmployees() {
    ++employeeSequence;
    employeeRequest = null;
    employees.value = [];
    employeeLoading.value = false;
    employeeError.value = "";
    employeeLoaded.value = false;
  }

  async function loadEmployees({ force = false } = {}) {
    if (employeeRequest && !force) return employeeRequest;
    if (employeeLoaded.value && !force) return employees.value;
    const sequence = ++employeeSequence;
    employeeLoading.value = true;
    employeeError.value = "";
    employeeRequest = listEmployeeDirectory()
      .then((directory) => {
        if (sequence !== employeeSequence) return [];
        employees.value = directory.items
          .map(normalizeEmployee)
          .filter(Boolean)
          .sort((left, right) => left.name.localeCompare(right.name, "zh-CN") || left.userId.localeCompare(right.userId));
        employeeLoaded.value = true;
        return employees.value;
      })
      .catch((error) => {
        if (sequence !== employeeSequence) return [];
        employeeError.value = error instanceof Error ? error.message : "人员目录加载失败";
        throw error;
      })
      .finally(() => {
        if (sequence !== employeeSequence) return;
        employeeLoading.value = false;
        employeeRequest = null;
      });
    return employeeRequest;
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
    const matches = employees.value.filter((employee) => employee.name === normalizedName);
    return matches.length === 1 ? matches[0].userId : `snapshot:${normalizedName}`;
  }

  function employeeOptionsFor(userId = "", name = "") {
    const options = employees.value.map((employee) => ({
      value: employee.userId,
      label: employee.name,
      keywords: [employee.userId, employee.pinyin, employee.pinyinInitials, employee.departmentText].filter(Boolean).join(" "),
    }));
    const selectedValue = employeeSelectValue(userId, name);
    if (selectedValue && !options.some((option) => option.value === selectedValue)) {
      options.unshift({
        value: selectedValue,
        label: normalizedText(name) || normalizedText(userId),
        keywords: "历史负责人",
      });
    }
    return options;
  }

  function employeeSelection(userId) {
    const employee = employeeById(userId);
    return employee ? { userId: employee.userId, name: employee.name } : { userId: "", name: "" };
  }


  const employeeOptions = computed(() => employeeOptionsFor());

  return { employees, employeeLoading, employeeError, employeeLoaded, employeeOptions, loadEmployees, resetEmployees, employeeById, employeeSelectValue, employeeOptionsFor, employeeSelection };
}
