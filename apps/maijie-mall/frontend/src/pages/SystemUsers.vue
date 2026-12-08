<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { Search, UserPlus } from "lucide-vue-next";
import api from "../api";
import { matchesSearch } from "../utils/search";
import { confirmDiscardChanges, createUnsavedPromptBeforeClose } from "../utils/unsavedChanges";

const users = ref([]);
const roles = ref([]);
const departments = ref([]);
const employees = ref([]);
const selectedEmployees = ref([]);
const selectedRoleIds = ref([]);
const loading = shallowRef(false);
const directoryLoading = shallowRef(false);
const saving = shallowRef(false);
const dialogVisible = shallowRef(false);
const keyword = shallowRef("");
const directoryKeyword = shallowRef("");
const selectedDepartmentId = shallowRef("");
const page = shallowRef(1);
const total = shallowRef(0);
const orgRevision = shallowRef("");
let searchTimer = null;

const visibleEmployees = computed(() => {
  const query = directoryKeyword.value.trim().toLowerCase();
  return employees.value.filter((employee) => {
    const employeeDepartments = employee.departments || [];
    const inDepartment = !selectedDepartmentId.value || employeeDepartments.some((item) => String(item.deptId || item.id) === selectedDepartmentId.value);
    const text = [employee.name, employee.rawName, employee.userId, employee.pinyinInitials, ...employeeDepartments.flatMap((item) => [item.name, item.deptId, item.pinyinInitials])];
    return inDepartment && matchesSearch(query, text);
  });
});

async function loadUsers() {
  loading.value = true;
  try {
    const response = await api.get("/users", { params: { page: page.value, page_size: 20, keyword: keyword.value || undefined } });
    users.value = response.data.items || [];
    total.value = response.data.total || 0;
  } finally { loading.value = false; }
}
function scheduleUserSearch() {
  if (searchTimer) window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(() => {
    page.value = 1;
    loadUsers();
  }, 300);
}
async function loadRoles() {
  const response = await api.get("/roles");
  roles.value = response.data || [];
}
async function openAddMembers() {
  dialogVisible.value = true;
  directoryLoading.value = true;
  selectedEmployees.value = [];
  selectedRoleIds.value = [];
  try {
    const response = await api.get("/users/directory");
    departments.value = response.data.departments || [];
    employees.value = response.data.employees || [];
    orgRevision.value = String(response.data.orgRevision ?? "");
  } finally { directoryLoading.value = false; }
}
async function saveMembers() {
  if (!selectedEmployees.value.length || !selectedRoleIds.value.length) {
    ElMessage.warning("请选择员工和业务角色");
    return;
  }
  saving.value = true;
  try {
    await api.post("/users/bulk", {
      userIds: selectedEmployees.value.map((item) => item.userId),
      roleIds: selectedRoleIds.value,
      orgRevision: orgRevision.value,
    });
    ElMessage.success("成员角色已保存");
    dialogVisible.value = false;
    await loadUsers();
  } catch (error) {
    if (Number(error.response?.status) === 409) await openAddMembers();
  } finally { saving.value = false; }
}
async function editRoles(row) {
  const roleIds = row.role_ids || [];
  const initialValue = roleIds.join(",");
  try {
    const result = await ElMessageBox.prompt("输入角色 ID，多个角色用英文逗号分隔", `调整 ${row.name} 的业务角色`, {
      inputValue: initialValue, confirmButtonText: "保存", cancelButtonText: "取消",
      inputPattern: /^\d+(,\d+)*$/, inputErrorMessage: "请输入有效角色 ID",
      beforeClose: createUnsavedPromptBeforeClose({
        initialValue,
        message: "当前角色调整尚未保存，退出后将不会保留。",
      }),
    });
    await api.put(`/users/${row.id}`, { role_ids: result.value.split(",").map(Number) });
    ElMessage.success("角色已更新");
    await loadUsers();
  } catch { /* cancelled */ }
}
function employeeDepartment(employee) {
  return (employee.departments || []).map((item) => item.departmentPathText || item.name).filter(Boolean).join("、") || "未分配部门";
}
async function closeDialog(done) {
  if (!selectedEmployees.value.length && !selectedRoleIds.value.length) { done(); return; }
  if (await confirmDiscardChanges({
    message: "当前选择尚未保存，离开后不会保留。",
    title: "放弃未保存选择？",
  })) done();
}
function selectDepartment(node) { selectedDepartmentId.value = String(node?.deptId || ""); }

onMounted(() => Promise.all([loadUsers(), loadRoles()]));
onBeforeUnmount(() => {
  if (searchTimer) window.clearTimeout(searchTimer);
});
</script>

<template>
  <section class="users-page">
    <header class="page-heading">
      <div><h1>用户与角色</h1><p>从 Auth 组织目录分配商城业务角色，不创建独立账号或密码。</p></div>
      <el-button type="primary" @click="openAddMembers"><UserPlus :size="16" />添加成员</el-button>
    </header>
    <div class="table-panel">
      <el-table v-loading="loading" :data="users" stripe class="user-table">
        <el-table-column prop="name" label="姓名" min-width="220">
          <template #header>
            <span>姓名</span>
            <el-input v-model="keyword" clearable class="column-filter" placeholder="搜索姓名或 userId" @input="scheduleUserSearch"><template #prefix><Search :size="14" /></template></el-input>
          </template>
        </el-table-column>
        <el-table-column prop="user_id" label="userId" min-width="190" />
        <el-table-column prop="department_name" label="部门" min-width="150"><template #default="{ row }">{{ row.department_name || "以 Auth 目录为准" }}</template></el-table-column>
        <el-table-column label="业务角色" min-width="220"><template #default="{ row }"><el-tag v-for="role in row.roles" :key="role" size="small">{{ role }}</el-tag></template></el-table-column>
        <el-table-column label="状态" width="100"><template #default="{ row }"><el-tag :type="row.status === 'active' ? 'success' : 'danger'">{{ row.status === "active" ? "启用" : "停用" }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="100" fixed="right"><template #default="{ row }"><el-button link type="primary" @click="editRoles(row)">调整角色</el-button></template></el-table-column>
      </el-table>
      <el-pagination v-if="total > 20" v-model:current-page="page" :total="total" :page-size="20" layout="total, prev, pager, next" @current-change="loadUsers" />
    </div>

    <el-dialog v-model="dialogVisible" title="从组织目录添加成员" width="920px" append-to-body :before-close="closeDialog">
      <div v-loading="directoryLoading" class="directory-layout">
        <aside class="department-tree">
          <button class="all-departments" :class="{ active: !selectedDepartmentId }" @click="selectedDepartmentId = ''">全部部门</button>
          <el-tree :data="departments" node-key="deptId" :props="{ label: 'name', children: 'children' }" default-expand-all highlight-current @node-click="selectDepartment" />
        </aside>
        <div class="employee-picker">
          <el-table :data="visibleEmployees" height="360" class="directory-table" @selection-change="selectedEmployees = $event">
            <el-table-column type="selection" width="48" />
            <el-table-column prop="name" label="姓名" width="220">
              <template #header>
                <span>姓名</span>
                <el-input v-model="directoryKeyword" clearable class="column-filter" placeholder="搜索姓名、部门或拼音"><template #prefix><Search :size="14" /></template></el-input>
              </template>
            </el-table-column>
            <el-table-column prop="userId" label="userId" min-width="170" />
            <el-table-column label="所在部门" min-width="220"><template #default="{ row }">{{ employeeDepartment(row) }}</template></el-table-column>
          </el-table>
          <div class="role-picker"><span>分配角色</span><el-select v-model="selectedRoleIds" multiple placeholder="选择一个或多个角色"><el-option v-for="role in roles" :key="role.id" :label="`${role.name} (${role.id})`" :value="role.id" /></el-select></div>
        </div>
      </div>
      <template #footer><el-button @click="closeDialog(() => { dialogVisible = false })">取消</el-button><el-button type="primary" :loading="saving" @click="saveMembers">保存成员角色</el-button></template>
    </el-dialog>
  </section>
</template>

<style scoped>
.users-page { min-height: 100%; }
.page-heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 12px; }
.page-heading h1 { margin: 0; font-size: 18px; line-height: 28px; }
.page-heading p { margin: 2px 0 0; color: #64748b; font-size: 13px; }
.table-panel { overflow: hidden; border: 1px solid #e2e8f0; border-radius: 8px; background: #fff; }
.user-table :deep(.el-table__header th.el-table__cell),
.directory-table :deep(.el-table__header th.el-table__cell) { height: 72px; vertical-align: top; }
.user-table :deep(.el-table__header th.el-table__cell > .cell),
.directory-table :deep(.el-table__header th.el-table__cell > .cell) { position: relative; min-height: 56px; padding-top: 2px; }
.column-filter { position: absolute; right: 0; bottom: 0; left: 0; width: 100%; }
.column-filter :deep(.el-input__wrapper) { min-height: 27px; border-radius: 5px; background: #fff; box-shadow: 0 0 0 1px #d8e0e9 inset; }
.column-filter :deep(.el-input__inner) { font-size: 11px; font-weight: 500; }
.table-panel .el-pagination { padding: 12px; }
.directory-layout { display: grid; min-height: 420px; grid-template-columns: 230px minmax(0, 1fr); border: 1px solid #e2e8f0; border-radius: 8px; overflow: hidden; }
.department-tree { overflow-y: auto; border-right: 1px solid #e2e8f0; background: #f8fafc; padding: 10px; }
.all-departments { width: 100%; height: 36px; border: 0; border-radius: 8px; background: transparent; color: #475569; text-align: left; padding: 0 10px; }
.all-departments.active { background: #eff6ff; color: #1d4ed8; font-weight: 700; }
.employee-picker { min-width: 0; padding: 12px; }
.role-picker { display: grid; grid-template-columns: 80px minmax(0, 1fr); align-items: center; gap: 8px; padding-top: 12px; color: #475569; font-size: 13px; }
@media (max-width: 767px) { .page-heading { align-items: flex-start; } .page-heading p { display: none; } .directory-layout { grid-template-columns: 1fr; } .department-tree { max-height: 160px; border-right: 0; border-bottom: 1px solid #e2e8f0; } }
</style>
