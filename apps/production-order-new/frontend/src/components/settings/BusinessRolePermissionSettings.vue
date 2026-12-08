<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  LoaderCircle,
  Plus,
  Search,
  ShieldCheck,
  UserMinus,
  UserRound,
  UsersRound,
  X,
} from "@lucide/vue";

const props = defineProps({
  employees: { type: Array, default: () => [] },
  assignments: { type: Array, default: () => [] },
  systemAdministrators: { type: Array, default: () => [] },
  ready: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  busy: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  dirty: { type: Boolean, default: false },
  error: { type: String, default: "" },
  saved: { type: Boolean, default: false },
});

const emit = defineEmits(["update:assignments", "update:system-administrators", "save"]);

const ROLE_GROUPS = [
  { id: "sales", label: "销售人员", note: "销售订单、合同及客户业务办理角色。" },
  { id: "handler", label: "经办人员", note: "订单接单、执行协调和发货业务办理角色。" },
  { id: "production", label: "生产人员", note: "生产任务、工序和车间业务办理角色。" },
  { id: "finance", label: "财务人员", note: "开票、收款、费用和财务审核办理角色。" },
  { id: "manager", label: "管理人员", note: "全量订单查看及业务管理角色。" },
  { id: "system-admin", label: "系统管理员", note: "管理本系统全部业务、设置和权限。" },
];
const SYSTEM_ADMIN_ROLE_ID = "system-admin";
const ROLE_IDS = new Set(ROLE_GROUPS.map((role) => role.id));

const activeRoleId = ref(ROLE_GROUPS[0].id);
const pickerOpen = ref(false);
const pickerKeyword = ref("");
const pickerInput = ref(null);
const pickerDialog = ref(null);
const pickerTrigger = ref(null);
let previousBodyOverflow = "";
let bodyScrollLocked = false;

function normalizeId(value) {
  return String(value ?? "").trim();
}

function normalizeDepartmentName(value) {
  if (typeof value === "string" || typeof value === "number") return normalizeId(value);
  return normalizeId(value?.name ?? value?.label ?? value?.departmentName);
}

function normalizeEmployee(item) {
  const id = normalizeId(item?.id ?? item?.userId ?? item?.user_id);
  const departments = (Array.isArray(item?.departments) ? item.departments : [])
    .map(normalizeDepartmentName)
    .filter(Boolean);
  return {
    id,
    name: normalizeId(item?.name ?? item?.rawName) || id,
    departments,
    departmentText: departments.join(" / ") || "未分配部门",
    avatarUrl: normalizeId(item?.avatarUrl ?? item?.avatar_url),
  };
}

const normalizedEmployees = computed(() => props.employees.map(normalizeEmployee).filter((employee) => employee.id));
const employeeById = computed(() => new Map(normalizedEmployees.value.map((employee) => [employee.id, employee])));
const activeRole = computed(() => ROLE_GROUPS.find((role) => role.id === activeRoleId.value) || ROLE_GROUPS[0]);
const activeAssignments = computed(() => (
  activeRoleId.value === SYSTEM_ADMIN_ROLE_ID
    ? props.systemAdministrators
    : props.assignments.filter((assignment) => assignment?.role === activeRoleId.value)
));
const assignedEmployeeIds = computed(() => new Set(activeAssignments.value.map((assignment) => normalizeId(assignment?.employeeId))));
const roleRows = computed(() => ROLE_GROUPS.map((role) => ({
  ...role,
  count: role.id === SYSTEM_ADMIN_ROLE_ID
    ? props.systemAdministrators.length
    : props.assignments.filter((assignment) => assignment?.role === role.id).length,
})));
const memberRows = computed(() => {
  const seen = new Set();
  return activeAssignments.value
    .map((assignment) => {
      const id = normalizeId(assignment?.employeeId);
      if (!id || seen.has(id)) return null;
      seen.add(id);
      const directoryEmployee = employeeById.value.get(id);
      const employee = directoryEmployee || {
        id,
        name: normalizeId(assignment?.employeeName) || id,
        departments: [],
        departmentText: "目录中不可用",
        avatarUrl: "",
      };
      return { employee, available: Boolean(directoryEmployee) };
    })
    .filter(Boolean)
    .sort((left, right) => left.employee.name.localeCompare(right.employee.name, "zh-Hans-CN"));
});
const pickerRows = computed(() => {
  const keyword = pickerKeyword.value.trim().toLowerCase();
  return normalizedEmployees.value
    .map((employee, index) => ({
      employee,
      selected: assignedEmployeeIds.value.has(employee.id),
      index,
    }))
    .filter((row) => {
      if (!keyword) return true;
      return `${row.employee.name} ${row.employee.departmentText}`.toLowerCase().includes(keyword);
    })
    .sort((left, right) => {
      if (left.selected !== right.selected) return left.selected ? -1 : 1;
      return left.employee.name.localeCompare(right.employee.name, "zh-Hans-CN") || left.index - right.index;
    });
});
const saveButtonText = computed(() => {
  if (props.busy) return "保存中";
  if (props.saved && !props.dirty) return "已保存";
  return "保存";
});

function employeeInitial(employee) {
  return Array.from(employee?.name || "?")[0] || "?";
}

function syncRoleToUrl(roleId, mode = "push") {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  if (roleId === ROLE_GROUPS[0].id) url.searchParams.delete("settings-role");
  else url.searchParams.set("settings-role", roleId);
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next === current) return;
  window.history[mode === "replace" ? "replaceState" : "pushState"](null, "", next);
}

function restoreRoleFromUrl() {
  if (typeof window === "undefined") return;
  const roleId = new URLSearchParams(window.location.search).get("settings-role") || ROLE_GROUPS[0].id;
  activeRoleId.value = ROLE_IDS.has(roleId) ? roleId : ROLE_GROUPS[0].id;
}

function selectRole(roleId, { syncUrl = true } = {}) {
  if (props.disabled || !ROLE_IDS.has(roleId) || activeRoleId.value === roleId) return;
  closePicker({ restoreFocus: false });
  activeRoleId.value = roleId;
  if (syncUrl) syncRoleToUrl(roleId);
}

function focusRole(roleId) {
  nextTick(() => document.getElementById(`business-role-tab-${roleId}`)?.focus());
}

function handleRoleKeydown(event, index) {
  const key = event.key;
  if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(key)) return;
  event.preventDefault();
  let targetIndex = index;
  if (["ArrowRight", "ArrowDown"].includes(key)) targetIndex = (index + 1) % ROLE_GROUPS.length;
  if (["ArrowLeft", "ArrowUp"].includes(key)) targetIndex = (index - 1 + ROLE_GROUPS.length) % ROLE_GROUPS.length;
  if (key === "Home") targetIndex = 0;
  if (key === "End") targetIndex = ROLE_GROUPS.length - 1;
  const roleId = ROLE_GROUPS[targetIndex].id;
  selectRole(roleId);
  focusRole(roleId);
}

function updateEmployeeAssignment(employee, selected) {
  if (props.disabled || !employee?.id) return;
  const systemAdministratorSelected = activeRoleId.value === SYSTEM_ADMIN_ROLE_ID;
  const source = systemAdministratorSelected ? props.systemAdministrators : props.assignments;
  const exists = source.some((assignment) => (
    normalizeId(assignment?.employeeId) === employee.id
    && (systemAdministratorSelected || assignment?.role === activeRoleId.value)
  ));
  if (exists === selected) return;
  const next = selected
    ? [...source, {
      employeeId: employee.id,
      employeeName: employee.name,
      ...(systemAdministratorSelected ? {} : { role: activeRoleId.value }),
    }]
    : source.filter((assignment) => !(
      normalizeId(assignment?.employeeId) === employee.id
      && (systemAdministratorSelected || assignment?.role === activeRoleId.value)
    ));
  emit(systemAdministratorSelected ? "update:system-administrators" : "update:assignments", next);
}

function togglePickerEmployee(row) {
  updateEmployeeAssignment(row.employee, !row.selected);
}

function removeMember(row) {
  updateEmployeeAssignment(row.employee, false);
}

function lockBodyScroll() {
  if (typeof document === "undefined" || bodyScrollLocked) return;
  previousBodyOverflow = document.body.style.overflow;
  document.body.style.overflow = "hidden";
  bodyScrollLocked = true;
}

function unlockBodyScroll() {
  if (typeof document === "undefined" || !bodyScrollLocked) return;
  document.body.style.overflow = previousBodyOverflow;
  previousBodyOverflow = "";
  bodyScrollLocked = false;
}

function openPicker(event) {
  if (props.disabled || !props.ready) return;
  pickerTrigger.value = event?.currentTarget || null;
  pickerKeyword.value = "";
  pickerOpen.value = true;
  lockBodyScroll();
  nextTick(() => pickerInput.value?.focus());
}

function closePicker({ restoreFocus = true } = {}) {
  if (!pickerOpen.value) return;
  pickerOpen.value = false;
  pickerKeyword.value = "";
  unlockBodyScroll();
  if (restoreFocus) nextTick(() => pickerTrigger.value?.focus?.());
}

function handleWindowKeydown(event) {
  if (event.key !== "Escape" || !pickerOpen.value) return;
  event.preventDefault();
  closePicker();
}

function handleDialogKeydown(event) {
  if (event.key !== "Tab") return;
  const focusable = Array.from(pickerDialog.value?.querySelectorAll(
    "button:not(:disabled), input:not(:disabled), [href], [tabindex]:not([tabindex='-1'])",
  ) || []).filter((element) => element.getClientRects().length > 0);
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

function handlePopstate() {
  restoreRoleFromUrl();
  closePicker({ restoreFocus: false });
}

watch(() => props.disabled, (disabled) => {
  if (disabled) closePicker({ restoreFocus: false });
});

onMounted(() => {
  restoreRoleFromUrl();
  window.addEventListener("keydown", handleWindowKeydown);
  window.addEventListener("popstate", handlePopstate);
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleWindowKeydown);
  window.removeEventListener("popstate", handlePopstate);
  unlockBodyScroll();
});
</script>

<template>
  <section class="business-role-setting border-b border-slate-200 bg-slate-50 p-4" :aria-busy="loading || busy">
    <div class="mx-auto flex w-full max-w-7xl flex-col gap-4">
      <div class="flex flex-wrap items-start justify-between gap-3">
        <h2 class="truncate text-xl font-semibold text-slate-950">权限分配</h2>
        <button
          type="button"
          class="inline-flex h-9 min-w-[82px] items-center justify-center gap-2 rounded-md bg-blue-600 px-4 text-sm font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300"
          data-ai-action="settings.business-roles.save"
          :disabled="disabled || !dirty || !ready"
          @click="emit('save')"
        >
          <LoaderCircle v-if="busy" class="h-4 w-4 animate-spin" />
          {{ saveButtonText }}
        </button>
        <span v-if="saved && !dirty" class="sr-only" role="status">业务角色权限已保存</span>
      </div>

      <p
        v-if="error"
        class="m-0 rounded-md border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700"
        role="alert"
        aria-live="assertive"
      >
        {{ error }}
      </p>

      <div
        v-if="loading"
        class="flex min-h-[112px] items-center justify-center gap-2 rounded-md border border-slate-200 bg-white p-6 text-sm text-slate-500 shadow-sm"
        role="status"
      >
        <LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />
        正在加载权限...
      </div>

      <div
        v-else-if="!ready"
        class="flex min-h-[112px] items-center justify-center rounded-md border border-slate-200 bg-white p-6 text-sm text-slate-500 shadow-sm"
        role="status"
      >
        权限数据暂不可用，请刷新后重试
      </div>

      <div v-else class="grid min-h-[620px] gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
        <section class="flex min-h-0 flex-col rounded-md border border-slate-200 bg-white shadow-sm">
          <div class="border-b border-slate-100 px-4 py-3">
            <div class="flex items-center gap-2">
              <ShieldCheck class="h-4 w-4 text-blue-600" />
              <h3 class="m-0 text-sm font-semibold text-slate-900">权限项</h3>
            </div>
          </div>
          <div class="min-h-0 flex-1 overflow-auto p-3" role="tablist" aria-label="业务角色权限项" aria-orientation="vertical">
            <button
              v-for="(role, index) in roleRows"
              :id="`business-role-tab-${role.id}`"
              :key="role.id"
              type="button"
              role="tab"
              class="mb-2 flex w-full items-start gap-3 rounded-md border px-3 py-3 text-left last:mb-0 disabled:cursor-not-allowed"
              :class="activeRoleId === role.id
                ? 'border-blue-200 bg-blue-50 shadow-sm'
                : 'border-transparent bg-white hover:border-slate-200 hover:bg-slate-50'"
              :aria-selected="activeRoleId === role.id"
              :aria-label="role.label"
              :aria-controls="`business-role-panel-${role.id}`"
              :tabindex="activeRoleId === role.id ? 0 : -1"
              :disabled="disabled"
              @click="selectRole(role.id)"
              @keydown="handleRoleKeydown($event, index)"
            >
              <span
                class="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md"
                :class="activeRoleId === role.id ? 'bg-blue-600 text-white' : 'bg-slate-100 text-slate-500'"
              >
                <UsersRound class="h-4 w-4" />
              </span>
              <span class="min-w-0 flex-1">
                <span class="block truncate text-sm font-semibold" :class="activeRoleId === role.id ? 'text-blue-900' : 'text-slate-800'">{{ role.label }}</span>
                <span class="mt-1 block text-xs leading-5 text-slate-500">{{ role.note }}</span>
                <span class="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-400">
                  <span>{{ role.count }} 人</span>
                  <span>{{ role.count }} 来源</span>
                </span>
              </span>
            </button>
          </div>
        </section>

        <section
          :id="`business-role-panel-${activeRole.id}`"
          class="flex min-h-0 flex-col overflow-hidden rounded-md border border-slate-200 bg-white shadow-sm"
          role="tabpanel"
          :aria-labelledby="`business-role-tab-${activeRole.id}`"
        >
          <div class="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 px-4 py-3">
            <div class="min-w-0">
              <div class="flex items-center gap-2">
                <UsersRound class="h-4 w-4 text-blue-600" />
                <h3 class="m-0 truncate text-sm font-semibold text-slate-900">{{ activeRole.label }}</h3>
              </div>
              <p class="mt-1 mb-0 text-xs text-slate-500">{{ memberRows.length }} 人有效</p>
            </div>
            <div class="flex items-center gap-2 rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-500">
              <ShieldCheck class="h-3.5 w-3.5" />
              <span>{{ activeAssignments.length }} 个来源</span>
            </div>
          </div>

          <div class="border-b border-slate-100 p-4">
            <div class="overflow-hidden rounded-md border border-slate-200 bg-white">
              <div class="flex items-center justify-between gap-3 border-b border-slate-100 bg-slate-50 px-3 py-2">
                <div class="flex min-w-0 items-center gap-2">
                  <UserRound class="h-4 w-4 shrink-0 text-slate-500" />
                  <span class="text-sm font-semibold text-slate-800">人员</span>
                </div>
                <button
                  type="button"
                  class="inline-flex h-7 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-medium text-white hover:bg-blue-700 disabled:bg-blue-300"
                  :disabled="disabled"
                  aria-haspopup="dialog"
                  @click="openPicker"
                >
                  <Plus class="h-3.5 w-3.5" />
                  添加人员
                </button>
              </div>
              <div class="min-h-[64px] p-3">
                <div v-if="memberRows.length" class="flex flex-wrap gap-2">
                  <span
                    v-for="row in memberRows"
                    :key="row.employee.id"
                    class="inline-flex h-8 max-w-full items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5 text-xs font-medium text-slate-700"
                  >
                    <span class="min-w-0 truncate">{{ row.employee.name }}</span>
                    <button
                      type="button"
                      class="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-sm text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                      :aria-label="`移除${row.employee.name}的${activeRole.label}`"
                      :disabled="disabled"
                      @click="removeMember(row)"
                    >
                      <X class="h-3 w-3" />
                    </button>
                  </span>
                </div>
                <div v-else class="flex h-10 items-center text-sm text-slate-400">未添加人员</div>
              </div>
            </div>
          </div>

          <div class="min-h-0 flex-1 overflow-auto">
            <table v-if="memberRows.length" class="w-full min-w-[720px] table-fixed border-collapse text-sm">
              <caption class="sr-only">{{ activeRole.label }}有效成员</caption>
              <colgroup>
                <col style="width: 24%" />
                <col style="width: 30%" />
                <col style="width: 26%" />
                <col style="width: 10%" />
                <col style="width: 10%" />
              </colgroup>
              <thead class="sticky top-0 z-20 bg-slate-50">
                <tr class="text-left text-xs text-slate-500">
                  <th scope="col" class="border-b border-slate-200 px-4 py-2 font-semibold">姓名</th>
                  <th scope="col" class="border-b border-slate-200 px-4 py-2 font-semibold">所在部门</th>
                  <th scope="col" class="border-b border-slate-200 px-4 py-2 font-semibold">权限来源</th>
                  <th scope="col" class="border-b border-slate-200 px-4 py-2 text-center font-semibold">状态</th>
                  <th scope="col" class="border-b border-slate-200 px-4 py-2 text-center font-semibold">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in memberRows" :key="row.employee.id" class="hover:bg-slate-50">
                  <td class="border-b border-slate-100 px-4 py-3">
                    <div class="flex min-w-0 items-center gap-3">
                      <div class="flex h-8 w-8 shrink-0 items-center justify-center overflow-hidden rounded-md bg-blue-50 text-xs font-semibold text-blue-700">
                        <img v-if="row.employee.avatarUrl" :src="row.employee.avatarUrl" :alt="row.employee.name" class="h-full w-full object-cover" referrerpolicy="no-referrer" />
                        <span v-else>{{ employeeInitial(row.employee) }}</span>
                      </div>
                      <span class="min-w-0 truncate font-medium text-slate-900">{{ row.employee.name }}</span>
                    </div>
                  </td>
                  <td class="border-b border-slate-100 px-4 py-3 text-slate-500">
                    <div class="truncate" :title="row.employee.departmentText">{{ row.employee.departmentText }}</div>
                  </td>
                  <td class="border-b border-slate-100 px-4 py-3 text-slate-500">人员直接添加</td>
                  <td class="border-b border-slate-100 px-4 py-3 text-center">
                    <span v-if="row.available" class="rounded-md bg-emerald-50 px-2 py-1 text-xs font-medium text-emerald-700">有效</span>
                    <span v-else class="rounded-md bg-rose-50 px-2 py-1 text-xs font-medium text-rose-700">不可用</span>
                  </td>
                  <td class="border-b border-slate-100 px-4 py-3 text-center">
                    <button
                      type="button"
                      class="inline-flex h-7 items-center gap-1 rounded-md px-2 text-xs font-medium text-slate-500 hover:bg-rose-50 hover:text-rose-600"
                      :aria-label="`移除${row.employee.name}的${activeRole.label}`"
                      :disabled="disabled"
                      @click="removeMember(row)"
                    >
                      <UserMinus class="h-3.5 w-3.5" />
                      移除
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>

            <div v-else class="flex h-full min-h-[220px] items-center justify-center text-sm text-slate-400">暂无权限成员</div>
          </div>
        </section>
      </div>
    </div>

    <Teleport to="body">
      <div
        v-if="pickerOpen"
        class="fixed inset-0 z-[1400] flex items-center justify-center bg-slate-950/40 p-4"
        v-backdrop-dismiss="($event) => { closePicker() }"
      >
        <div
          ref="pickerDialog"
          class="flex h-[560px] w-[560px] max-h-[calc(100dvh-32px)] max-w-[calc(100vw-32px)] flex-col overflow-hidden rounded-md bg-white shadow-xl"
          role="dialog"
          aria-modal="true"
          :aria-label="`添加人员到${activeRole.label}`"
          @keydown="handleDialogKeydown"
        >
          <div class="flex items-center justify-between gap-3 border-b border-slate-100 px-4 py-4">
            <h2 class="m-0 text-base font-semibold text-slate-900">添加人员到{{ activeRole.label }}</h2>
            <button
              type="button"
              class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              aria-label="关闭"
              @click="closePicker()"
            >
              <X class="h-5 w-5" />
            </button>
          </div>

          <div class="border-b border-slate-100 px-4 py-3">
            <label class="flex h-10 items-center gap-2 rounded-md border border-slate-200 bg-white px-3 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100">
              <Search class="h-4 w-4 text-slate-400" />
              <span class="sr-only">搜索人员</span>
              <input
                ref="pickerInput"
                v-model.trim="pickerKeyword"
                type="search"
                aria-label="搜索人员"
                class="min-w-0 flex-1 border-0 bg-transparent text-sm text-slate-900 shadow-none outline-none placeholder:text-slate-400"
                placeholder="搜索姓名或部门"
              />
            </label>
          </div>

          <div class="min-h-0 flex-1 p-3">
            <div class="flex min-h-full min-w-[420px] flex-col overflow-hidden rounded-md border border-slate-200">
              <div class="grid shrink-0 grid-cols-[minmax(0,1fr)_200px] border-b border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-500">
                <div>人员</div>
                <div class="text-right">部门</div>
              </div>
              <div class="min-h-0 flex-1 overflow-y-auto">
                <label
                  v-for="row in pickerRows"
                  :key="row.employee.id"
                  class="grid min-h-12 cursor-pointer grid-cols-[minmax(0,1fr)_200px] items-center gap-3 border-b border-slate-100 px-3 py-2.5 last:border-b-0 hover:bg-blue-50/50"
                  :class="row.selected ? 'bg-blue-50 text-blue-700' : 'text-slate-700'"
                >
                  <span class="flex min-w-0 items-center gap-3">
                    <input
                      type="checkbox"
                      class="h-4 w-4 shrink-0 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                      :aria-label="`${row.employee.name} · ${activeRole.label}`"
                      :checked="row.selected"
                      :disabled="disabled"
                      @change="togglePickerEmployee(row)"
                    />
                    <span class="min-w-0 truncate text-sm font-semibold">{{ row.employee.name }}</span>
                  </span>
                  <span class="truncate text-right text-xs text-slate-400" :title="row.employee.departmentText">{{ row.employee.departmentText }}</span>
                </label>
                <div v-if="!pickerRows.length" class="px-3 py-8 text-center text-sm text-slate-400">
                  {{ pickerKeyword ? "无匹配数据" : "暂无可分配人员" }}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </Teleport>
  </section>
</template>
