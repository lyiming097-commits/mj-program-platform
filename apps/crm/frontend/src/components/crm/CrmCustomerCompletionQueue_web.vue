<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { loadCrmEmployeeDirectory, loadCustomerCompletionQueue } from './crm-api_web.js';
import { completionDueLabel } from './customer-completion_web.js';
import { employeeSearchFields, matchesEmployeeSearch } from './employee-search.js';
import { createDepartmentOrderMap, sortDepartmentNamesByOrder } from './department-order_web.js';
import CrmInlineSearchFilter from './CrmInlineSearchFilter_web.vue';
import CrmWorkLogCustomerProfile from './CrmWorkLogCustomerProfile_web.vue';

const props = defineProps({ currentUserId: String, initialCustomerName: { type: String, default: '' } });
const query = ref(props.initialCustomerName), status = ref(''), owner = ref(''), department = ref(''), page = ref(1), pageSize = 20;
const items = ref([]), employees = ref([]), departments = ref([]), loading = ref(false), error = ref(''), unavailable = ref(false);
const profileRefs = new Map();
const detailOpen = ref(false);
let serial = 0;
const directory = computed(() => new Map(employees.value.map(person => [String(person.userId), person])));
const ownerId = row => String(row.ownerUserId || 'unassigned');
const ownerDepartments = row => (directory.value.get(ownerId(row))?.departments || []).map(item => item.name || item.deptName).filter(Boolean);
const ownerOptions = computed(() => {
  const options = new Map(items.value.map(row => {
    const person = directory.value.get(ownerId(row)) || {};
    return [ownerId(row), { ...person, ...employeeSearchFields(person), value: ownerId(row), userId: row.ownerUserId, name: row.ownerName || '待分配', label: row.ownerName || '待分配' }];
  }));
  if (props.currentUserId && !options.has(props.currentUserId)) {
    const person = directory.value.get(props.currentUserId) || {};
    options.set(props.currentUserId, { ...person, ...employeeSearchFields(person), value: props.currentUserId, label: person.name || '我', name: person.name || '我' });
  }
  return [{ value: '', label: '全部业务员' }, ...options.values()];
});
const departmentOptions = computed(() => [{ value: '', label: '全部部门' }, ...sortDepartmentNamesByOrder(
  [...new Set(items.value.flatMap(ownerDepartments))], createDepartmentOrderMap(departments.value)
).map(name => ({ value: name, label: name }))]);
const filteredRows = computed(() => items.value.filter(row => (!query.value.trim() || row.customerName.includes(query.value.trim()))
  && (!owner.value || ownerId(row) === owner.value) && (!department.value || ownerDepartments(row).includes(department.value))
  && (!status.value || row.status === status.value)));
const total = computed(() => filteredRows.value.length);
const pages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)));
const rows = computed(() => filteredRows.value.slice((page.value - 1) * pageSize, page.value * pageSize));
const hasPendingChanges = () => [...profileRefs.values()].some(instance => instance?.dirty);
const isBusy = () => detailOpen.value || [...profileRefs.values()].some(instance => instance?.busy);
function setProfileRef(id, instance) { if (instance) profileRefs.set(id, instance); else profileRefs.delete(id); }
async function refresh() {
  const request = ++serial;
  loading.value = true; error.value = ''; unavailable.value = false;
  if (!props.currentUserId) { items.value = []; loading.value = false; return; }
  try {
    // The API applies customer ACLs. Directory data only describes returned owners;
    // it never adds customers to the visible set. Filter the complete set, not one page.
    const [data, people] = await Promise.all([loadCustomerCompletionQueue({ page: 1, pageSize: 100 }), loadCrmEmployeeDirectory()]);
    if (request !== serial) return;
    if (!Array.isArray(data?.items) || !Number.isFinite(Number(data.total))) throw new Error('待完善清单返回格式错误，请重试');
    const collected = [...data.items], count = Math.ceil(Number(data.total) / 100);
    for (let start = 2; start <= count; start += 3) {
      const batch = await Promise.all(Array.from({ length: Math.min(3, count - start + 1) }, (_, offset) => loadCustomerCompletionQueue({ page: start + offset, pageSize: 100 })));
      if (request !== serial) return;
      for (const result of batch) {
        if (!Array.isArray(result?.items)) throw new Error('待完善清单返回格式错误，请重试');
        collected.push(...result.items);
      }
    }
    employees.value = people.items || []; departments.value = people.enabledCrmDepartments || [];
    items.value = [...new Map(collected.map(row => [row.customerId, row])).values()];
    if (page.value > pages.value) page.value = pages.value;
  } catch (cause) {
    if (request !== serial) return;
    items.value = [];
    if (cause?.status === 404) unavailable.value = true;
    else error.value = cause?.message || '客户待完善清单读取失败';
  } finally { if (request === serial) loading.value = false; }
}
watch([query, status, owner, department], () => { page.value = 1; });
watch(() => props.initialCustomerName, value => { query.value = value; owner.value = value ? '' : props.currentUserId || ''; });
watch(() => props.currentUserId, value => {
  items.value = []; employees.value = []; department.value = ''; status.value = ''; page.value = 1;
  owner.value = props.initialCustomerName ? '' : value || ''; void refresh();
}, { immediate: true });
onBeforeUnmount(() => { serial++; });
defineExpose({ hasPendingChanges, isBusy, refresh });
</script>

<template>
  <section class="completion-queue" aria-label="待完善客户">
    <div class="completion-tools">
      <input v-model="query" type="search" aria-label="搜索待完善客户" placeholder="搜索客户名称" :disabled="detailOpen" />
      <button type="button" class="completion-button" :disabled="loading || detailOpen" @click="refresh">刷新</button>
    </div>
    <p class="completion-rule">第 1～4 次拜访分别达到 20%、40%、60%、80%，每阶段限 48 小时；同日打卡合并计次，后续拜访不延长之前的期限。</p>
    <p v-if="unavailable" class="completion-message" role="status">客户待完善清单待后端统一发布后启用。目前可在日志的客户卡片预览补全要求，尚未启用自动通知。</p>
    <p v-else-if="error" class="completion-message is-error" role="alert">{{ error }} <button type="button" @click="refresh">重试</button></p>
    <p v-else-if="loading" class="completion-message" role="status">正在读取客户待完善清单…</p>
    <div v-else class="completion-scroll" tabindex="0" aria-label="客户待完善表格，可横向滚动">
      <table aria-label="客户待完善清单">
        <thead>
          <tr><th scope="col">客户名称</th><th scope="col">业务员</th><th scope="col">部门</th><th scope="col">当前完善度</th><th scope="col">要求完善度</th><th scope="col">截止时间</th><th scope="col">状态</th></tr>
          <tr class="completion-filters" aria-label="待完善客户筛选">
            <td></td><td><CrmInlineSearchFilter v-model="owner" :options="ownerOptions" :disabled="detailOpen" label="待完善客户业务员" :match-option="(value, option) => matchesEmployeeSearch(value, option)" /></td>
            <td><CrmInlineSearchFilter v-model="department" :options="departmentOptions" :disabled="detailOpen" label="待完善客户部门" /></td>
            <td></td><td></td><td></td><td><CrmInlineSearchFilter v-model="status" :disabled="detailOpen" :options="[{ value: '', label: '全部待完善' }, { value: 'overdue', label: '仅逾期' }]" label="补全状态" /></td>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.customerId">
            <td class="completion-customer"><button type="button" @click="profileRefs.get(row.customerId)?.openDetail($event, row.canEdit === true)">{{ row.customerName }}</button></td>
            <td>{{ row.ownerName || '待分配' }}</td>
            <td>{{ ownerDepartments(row).join('、') || '—' }}</td>
            <td><CrmWorkLogCustomerProfile compact :ref="instance => setProfileRef(row.customerId, instance)" :customer-id="row.customerId" :customer-name="row.customerName" :compact-value="row.completeness" :read-only="!row.canEdit" @detail-open-change="detailOpen = $event" @saved="refresh" /></td>
            <td :title="`第 ${row.stage} 次拜访，当前要求 ${row.targetPercent}%`">{{ row.targetPercent }}%</td>
            <td>{{ completionDueLabel(row.dueAt) }} 前 · {{ row.dueTargetPercent }}%</td>
            <td><span class="completion-status" :class="{ overdue: row.status === 'overdue' }">{{ row.status === 'overdue' ? '已逾期' : '待完善' }}</span></td>
          </tr>
          <tr v-if="!rows.length"><td colspan="7" class="completion-empty">当前筛选范围内暂无待完善客户</td></tr>
        </tbody>
      </table>
    </div>
    <footer v-if="!unavailable && !error" class="completion-pagination"><span>共 {{ total }} 家</span><button type="button" class="completion-button" :disabled="loading || page <= 1" @click="page--">上一页</button><span>{{ page }} / {{ pages }}</span><button type="button" class="completion-button" :disabled="loading || page >= pages" @click="page++">下一页</button></footer>
  </section>
</template>

<style scoped>
.completion-queue { display:flex; height:100%; flex:1; min-width:0; min-height:0; flex-direction:column; overflow:hidden; background:white; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; color:var(--mj-text,#0f172a); font-size:13px; }
.completion-tools { display:flex; gap:8px; align-items:center; padding:12px; }
.completion-tools input { width:240px; height:32px; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; padding:0 10px; }
.completion-tools .completion-button { margin-left:auto; }
.completion-button { min-height:32px; padding:0 10px; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; background:white; white-space:nowrap; }
.completion-button:hover:not(:disabled) { background:var(--mj-primary-soft,#eff6ff); }
.completion-button:disabled { opacity:.45; cursor:not-allowed; }
.completion-rule { margin:0; padding:0 12px 12px; color:var(--mj-muted,#64748b); font-size:12px; }
.completion-scroll { overflow:auto; flex:1; min-height:0; }
table { width:100%; border-collapse:collapse; white-space:nowrap; }
th, td { height:44px; padding:8px 12px; border:1px solid var(--mj-border,#e2e8f0); text-align:center; }
thead { position:sticky; top:0; z-index:1; background:var(--mj-surface-subtle,#f8fafc); }
th { font-weight:500; }
.completion-filters td { height:38px; padding:3px 8px; }
.completion-filters :deep(.inline-search-filter) { min-width:110px; }
tbody tr:hover { background:var(--mj-primary-soft,#eff6ff); }
.completion-customer { min-width:180px; max-width:340px; white-space:normal; }
.completion-customer button { color:var(--mj-primary,#2563eb); text-align:left; }
.completion-status { padding:3px 8px; border-radius:6px; background:var(--mj-primary-soft,#eff6ff); color:var(--mj-primary,#2563eb); }
.completion-status.overdue { color:var(--mj-warning,#b45309); background:#fffbeb; }
.completion-message, .completion-empty { padding:24px 12px; text-align:center; color:var(--mj-muted,#64748b); }
.completion-message.is-error { color:var(--mj-danger,#dc2626); }
.completion-message button { text-decoration:underline; }
.completion-pagination { display:flex; align-items:center; justify-content:flex-end; gap:12px; padding:10px 12px; }
</style>
