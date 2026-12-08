<script setup>
import { computed, onMounted, ref } from 'vue';
import { Loader2, RefreshCw } from '@lucide/vue';
import { loadCrmRegions, loadCrmSalespersonInfo, loadProcurementProcessingReport } from './crm-api_web.js';
import { createDepartmentOrderMap, sortDepartmentsByOrder } from './department-order_web.js';
import { provincesFromSalespersonInfo } from './procurement-territory-provinces_web.js';

const CRM_ORG_MEMBER_LEVEL_ORDER = {
  组长: 0,
  副组长: 1,
  组员: 2,
};

const loading = ref(false);
const error = ref('');
const departments = ref([]);
const employees = ref([]);
const stats = ref([]);
const processRows = ref([]);
const plannedProvincesByUser = ref(new Map());

function normalizeCrmOrgMemberLevel(value) {
  const normalized = String(value || '').trim();
  return normalized in CRM_ORG_MEMBER_LEVEL_ORDER ? normalized : '组员';
}

function normalizeDepartment(item) {
  const id = String(item?.deptId ?? item?.id ?? '').trim();
  const name = String(item?.name || id).trim();
  const sortOrder = Number(item?.sortOrder);
  const memberLevel = normalizeCrmOrgMemberLevel(item?.memberLevel || item?.member_level || '');
  const memberLevelOrder = Number(item?.memberLevelOrder ?? item?.member_level_order);
  const memberOrder = Number(item?.memberOrder ?? item?.member_order);
  return id || name ? {
    id,
    name,
    sortOrder: Number.isFinite(sortOrder) ? sortOrder : 0,
    memberLevel,
    memberLevelOrder: Number.isFinite(memberLevelOrder) ? memberLevelOrder : (CRM_ORG_MEMBER_LEVEL_ORDER[memberLevel] ?? 99),
    memberOrder: Number.isFinite(memberOrder) ? memberOrder : 0,
  } : null;
}

function normalizeEmployee(item) {
  const userId = String(item?.userId || '').trim();
  const rawDepartments = Array.isArray(item?.departments) ? item.departments : [];
  return {
    userId,
    name: String(item?.rawName || item?.name || userId).trim(),
    displayName: String(item?.name || item?.rawName || userId).trim(),
    departments: rawDepartments.map(normalizeDepartment).filter(Boolean),
  };
}

function normalizeStat(item) {
  return {
    departmentId: String(item?.departmentId || '').trim(),
    ownerUserId: String(item?.ownerUserId || '').trim(),
    total: Number(item?.total || 0),
  };
}

function normalizeProcessRow(item) {
  return {
    userId: String(item?.userId || '').trim(),
    assignedCount: Number(item?.assignedCount || 0),
    processedCount: Number(item?.processedCount || 0),
    pendingCount: Number(item?.pendingCount || 0),
  };
}

function employeeLabel(employee) {
  return employee?.name || employee?.displayName || employee?.userId || '';
}

function employeeDepartmentMeta(employee, departmentId = '') {
  const normalizedDepartmentId = String(departmentId || '').trim();
  const rows = Array.isArray(employee?.departments) ? employee.departments : [];
  return rows.find(department => String(department?.id || '').trim() === normalizedDepartmentId) || rows[0] || null;
}

function compareEmployeesInDepartment(left, right, departmentId = '') {
  const leftDepartment = employeeDepartmentMeta(left, departmentId);
  const rightDepartment = employeeDepartmentMeta(right, departmentId);
  const leftLevelOrder = Number(leftDepartment?.memberLevelOrder);
  const rightLevelOrder = Number(rightDepartment?.memberLevelOrder);
  const leftOrder = Number.isFinite(leftLevelOrder) ? leftLevelOrder : 99;
  const rightOrder = Number.isFinite(rightLevelOrder) ? rightLevelOrder : 99;
  if (leftOrder !== rightOrder) return leftOrder - rightOrder;
  const leftMemberOrder = Number(leftDepartment?.memberOrder);
  const rightMemberOrder = Number(rightDepartment?.memberOrder);
  const leftRowOrder = Number.isFinite(leftMemberOrder) ? leftMemberOrder : 0;
  const rightRowOrder = Number.isFinite(rightMemberOrder) ? rightMemberOrder : 0;
  if (leftRowOrder !== rightRowOrder) return leftRowOrder - rightRowOrder;
  return employeeLabel(left).localeCompare(employeeLabel(right), 'zh-Hans-CN');
}

const departmentOrderMap = computed(() => createDepartmentOrderMap(departments.value));

const employeesByDepartmentId = computed(() => {
  const map = new Map();
  employees.value.forEach(employee => {
    employee.departments.forEach(department => {
      if (!department.id) return;
      if (!map.has(department.id)) map.set(department.id, []);
      map.get(department.id).push(employee);
    });
  });
  map.forEach((list, departmentId) => {
    list.sort((left, right) => compareEmployeesInDepartment(left, right, departmentId));
  });
  return map;
});

const statByDepartmentUser = computed(() => {
  const map = new Map();
  stats.value.forEach(item => {
    if (item.departmentId && item.ownerUserId) {
      map.set(`${item.departmentId}:${item.ownerUserId}`, item);
    }
  });
  return map;
});

const processByUserId = computed(() => {
  const map = new Map();
  processRows.value.forEach(item => {
    if (item.userId) map.set(item.userId, item);
  });
  return map;
});

const tableGroups = computed(() => sortDepartmentsByOrder(departments.value, departmentOrderMap.value).map(department => ({
  key: `department:${department.id || department.name}`,
  department,
  employees: [...(employeesByDepartmentId.value.get(department.id) || [])],
})));

const summary = computed(() => {
  const userIds = new Set();
  tableGroups.value.forEach(group => group.employees.forEach(employee => userIds.add(employee.userId)));
  return [...userIds].reduce((acc, userId) => {
    const row = processByUserId.value.get(userId) || {};
    acc.processed += Number(row.processedCount || 0);
    acc.pending += Number(row.pendingCount || 0);
    return acc;
  }, {
    people: userIds.size,
    processed: 0,
    pending: 0,
  });
});

function statFor(group, employee) {
  return statByDepartmentUser.value.get(`${group?.department?.id || ''}:${employee?.userId || ''}`) || {
    total: 0,
  };
}

function plannedRegionsFor(employee) {
  return plannedProvincesByUser.value.get(String(employee?.userId || '').trim()) || [];
}

function processStatFor(employee) {
  return processByUserId.value.get(employee?.userId || '') || {
    processedCount: 0,
    pendingCount: 0,
  };
}

async function loadData() {
  if (loading.value) return;
  loading.value = true;
  error.value = '';
  try {
    const [salespersonData, processData, regionData] = await Promise.all([
      loadCrmSalespersonInfo(),
      loadProcurementProcessingReport(),
      loadCrmRegions(),
    ]);
    departments.value = (Array.isArray(salespersonData.departments) ? salespersonData.departments : [])
      .map(normalizeDepartment)
      .filter(Boolean);
    employees.value = (Array.isArray(salespersonData.employees) ? salespersonData.employees : [])
      .map(normalizeEmployee)
      .filter(employee => employee.userId && employee.name);
    stats.value = (Array.isArray(salespersonData.stats) ? salespersonData.stats : [])
      .map(normalizeStat)
      .filter(item => item.departmentId && item.ownerUserId);
    plannedProvincesByUser.value = new Map(employees.value.map(employee => [
      employee.userId,
      provincesFromSalespersonInfo(salespersonData, employee.userId, regionData.items),
    ]));
    processRows.value = (Array.isArray(processData) ? processData : [])
      .map(normalizeProcessRow)
      .filter(item => item.userId);
  } catch (err) {
    error.value = err?.message || '处理情况加载失败';
  } finally {
    loading.value = false;
  }
}

onMounted(loadData);
</script>

<template>
  <div class="flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white text-slate-900 shadow-sm">
    <div class="flex shrink-0 items-center justify-between border-b border-slate-200 px-4 py-3">
      <div>
        <div class="text-sm font-bold text-slate-900">招采情报处理情况</div>
        <div class="mt-0.5 text-xs text-slate-400">按 CRM 业务员统计招采情报已处理与未处理条数</div>
      </div>
      <div class="flex items-center gap-3">
        <div class="text-xs font-medium text-slate-500">
          业务员 {{ summary.people }} · 已处理 {{ summary.processed }} · 未处理 {{ summary.pending }}
        </div>
        <button
          type="button"
          class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
          :disabled="loading"
          @click="loadData"
        >
          <RefreshCw class="h-3.5 w-3.5" :class="loading ? 'animate-spin' : ''" />
          刷新
        </button>
      </div>
    </div>

    <div v-if="loading" class="flex min-h-0 flex-1 items-center justify-center text-sm text-slate-400">
      <Loader2 class="mr-2 h-4 w-4 animate-spin" />
      正在加载处理情况...
    </div>
    <div v-else-if="error" class="flex min-h-0 flex-1 items-center justify-center text-sm text-red-500">
      {{ error }}
    </div>
    <div v-else class="min-h-0 flex-1 overflow-auto">
      <table class="w-full table-fixed border-collapse text-sm">
        <colgroup>
          <col style="width:210px" />
          <col style="width:190px" />
          <col style="width:150px" />
          <col style="width:150px" />
          <col />
        </colgroup>
        <thead class="sticky top-0 z-20 bg-slate-50">
          <tr class="text-center text-base font-semibold text-red-700">
            <th class="border border-slate-200 px-4 py-3">部门</th>
            <th class="border border-slate-200 px-4 py-3">姓名</th>
            <th class="border border-slate-200 px-4 py-3">未处理条数</th>
            <th class="border border-slate-200 px-4 py-3">已处理条数</th>
            <th class="border border-slate-200 px-4 py-3">规划省份</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="group in tableGroups" :key="group.key">
            <tr v-if="!group.employees.length">
              <td class="border border-slate-200 bg-white px-4 py-6 text-center text-slate-700">
                <div class="font-medium">{{ group.department.name }}</div>
                <div class="mt-1 text-xs text-slate-400">0人</div>
              </td>
              <td colspan="4" class="border border-slate-200 px-4 py-6 text-slate-400">该部门暂无可用业务员</td>
            </tr>
            <tr
              v-for="(employee, employeeIndex) in group.employees"
              :key="`${group.department.id}-${employee.userId}`"
              class="bg-white text-slate-700 transition-colors hover:bg-blue-50/30"
            >
              <td
                v-if="employeeIndex === 0"
                class="border border-slate-200 bg-white px-4 py-4 text-center align-middle text-slate-700"
                :rowspan="group.employees.length"
              >
                <div class="font-medium">{{ group.department.name }}</div>
                <div class="mt-1 text-xs text-slate-500">({{ group.employees.length }}人)</div>
              </td>
              <td class="border border-slate-200 px-4 py-3 text-center align-middle">
                <div class="font-medium text-slate-800">{{ employeeLabel(employee) }}</div>
                <div class="mt-1 text-xs text-slate-400">客户 {{ statFor(group, employee).total }}</div>
              </td>
              <td
                class="border border-slate-200 px-4 py-3 text-center align-middle font-mono font-normal"
                :class="processStatFor(employee).pendingCount ? 'text-[17px] text-red-600' : 'text-[15px] text-slate-900'"
              >
                {{ processStatFor(employee).pendingCount }}
              </td>
              <td class="border border-slate-200 px-4 py-3 text-center align-middle font-mono text-[15px] font-normal text-slate-900">
                {{ processStatFor(employee).processedCount }}
              </td>
              <td class="border border-slate-200 px-3 py-3 align-middle">
                <div class="flex min-w-0 flex-wrap items-center gap-2">
                  <span
                    v-for="province in plannedRegionsFor(employee)"
                    :key="province"
                    class="inline-flex min-h-7 max-w-full items-center rounded-sm border border-blue-600 bg-blue-600 px-2 py-1 text-xs font-medium text-white"
                  >
                    <span class="break-words">{{ province }}</span>
                  </span>
                  <span v-if="!plannedRegionsFor(employee).length" class="text-xs text-slate-400">暂无规划省份</span>
                </div>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>
  </div>
</template>
