<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Building2, ChevronDown, ChevronRight, RefreshCw, Search } from "@lucide/vue";
import { matchesDirectorySearchKeyword } from "@platform-ui/directory-search.js";
import { apiGet } from "@/api";

const endpoint = "/api/hr-administration/organization/directory";
const params = new URLSearchParams(window.location.search);
const directory = ref(null);
const selectedId = ref(params.get("dept") || "");
const expandedIds = ref(new Set());
const departmentQuery = ref(params.get("departmentQ") || "");
const employeeQuery = ref(params.get("q") || "");
const includeChildren = ref(params.get("children") !== "0");
const loading = ref(false);
const error = ref("");
let directoryRequest;

function matchesDirectoryItem(query, item, id) {
  return matchesDirectorySearchKeyword(query, {
    names: item.name,
    ids: id,
    pinyin: item.pinyin,
    pinyinInitials: item.pinyin_initials,
  });
}

function groupRelations(rows) {
  const byId = new Map();
  for (const [key, value] of rows) {
    if (!byId.has(key)) byId.set(key, []);
    byId.get(key).push(value);
  }
  return byId;
}

const departmentIndex = computed(() => {
  const rows = directory.value?.departments || [];
  const children = groupRelations(rows.map((department) => [department.parent_id, department]));
  const byId = new Map();
  function visit(nodes, ancestors = []) {
    return nodes.map((department) => {
      const path = [...ancestors, department];
      const subdepartments = visit(children.get(department.code) || [], path);
      const node = {
        ...department,
        path,
        children: subdepartments,
        subtree: [department.code, ...subdepartments.flatMap((child) => child.subtree)],
      };
      byId.set(department.code, node);
      return node;
    });
  }
  const roots = visit(children.get(null) || []);
  return { roots, byId };
});

function enabledTree(nodes) {
  return nodes.flatMap((node) => {
    const children = enabledTree(node.children);
    return node.enabled ? [{ ...node, children }] : children;
  });
}

function filterTree(nodes, query) {
  return nodes.flatMap((department) => {
    if (matchesDirectoryItem(query, department, department.code)) return [department];
    const children = filterTree(department.children, query);
    return children.length ? [{ ...department, children }] : [];
  });
}

function flattenTree(nodes, expanded, level = 0) {
  return nodes.flatMap((department) => [
    { ...department, level },
    ...(expanded.has(department.code) ? flattenTree(department.children, expanded, level + 1) : []),
  ]);
}

const enabledDepartments = computed(() => enabledTree(departmentIndex.value.roots));
const selectedDepartment = computed(() => departmentIndex.value.byId.get(selectedId.value));
const visibleDepartments = computed(() => {
  const query = departmentQuery.value.trim();
  const tree = query ? filterTree(enabledDepartments.value, query) : enabledDepartments.value;
  const expanded = query ? new Set(departmentIndex.value.byId.keys()) : expandedIds.value;
  return flattenTree(tree, expanded);
});
const membersByDepartment = computed(() => groupRelations(directory.value?.memberships || []));
const departmentsByMember = computed(() => groupRelations(
  (directory.value?.memberships || []).map(([department, employee]) => [employee, department]),
));
const directMembers = computed(() => membersByDepartment.value.get(selectedId.value) || []);
const subtreeMembers = computed(() => new Set(
  (selectedDepartment.value?.subtree || []).flatMap((code) => membersByDepartment.value.get(code) || []),
));
const managerIds = computed(() => new Set(
  (directory.value?.managers || []).filter(([department]) => department === selectedId.value)
    .map(([, employee]) => employee),
));
const managers = computed(() => {
  const names = new Map((directory.value?.employees || []).map((employee) => [employee.staff_id, employee.name]));
  return [...managerIds.value].map((id) => names.get(id)).filter(Boolean);
});
const visibleMembers = computed(() => {
  const memberIds = includeChildren.value ? subtreeMembers.value : new Set(directMembers.value);
  return (directory.value?.employees || []).filter((employee) =>
    memberIds.has(employee.staff_id) && matchesDirectoryItem(employeeQuery.value, employee, employee.staff_id)
  );
});

function departmentNames(staffId) {
  const ids = departmentsByMember.value.get(staffId) || [];
  return ids.map((id) => departmentIndex.value.byId.get(id)?.name).filter(Boolean).join("、");
}

function toggleDepartment(code) {
  const expanded = new Set(expandedIds.value);
  if (expanded.has(code)) expanded.delete(code);
  else expanded.add(code);
  expandedIds.value = expanded;
}

function chooseDepartment(department) {
  selectedId.value = department.code;
  expandedIds.value = new Set([...expandedIds.value, ...department.path.slice(0, -1).map((item) => item.code)]);
}

async function loadDepartments() {
  directoryRequest?.abort();
  const request = new AbortController();
  directoryRequest = request;
  loading.value = true;
  error.value = "";
  directory.value = null;
  try {
    const data = await apiGet(endpoint, null, { signal: request.signal });
    if (![data.departments, data.employees, data.memberships, data.managers].every(Array.isArray)) {
      throw new Error("人事组织目录响应不完整，请重试。");
    }
    if (request.signal.aborted) return;
    directory.value = data;
    const selected = selectedDepartment.value?.enabled ? selectedDepartment.value : enabledDepartments.value[0];
    selectedId.value = selected?.code || "";
    expandedIds.value = new Set(selected?.path.map((item) => item.code));
  } catch (reason) {
    if (!request.signal.aborted) error.value = reason.message || "人事组织目录加载失败";
  } finally {
    if (!request.signal.aborted) loading.value = false;
  }
}

watch([selectedId, departmentQuery, employeeQuery, includeChildren], ([id, departmentQ, q, children]) => {
  const url = new URL(window.location.href);
  for (const [key, value] of Object.entries({ dept: id, departmentQ: departmentQ.trim(), q: q.trim(), children: children ? "" : "0" })) {
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  }
  if (url.href !== window.location.href) window.history.replaceState(window.history.state, "", url);
});

onMounted(loadDepartments);
onBeforeUnmount(() => directoryRequest?.abort());
</script>

<template>
  <section class="hr-directory" aria-labelledby="organization-title">
    <header class="hr-directory-heading">
      <h1 id="organization-title">组织架构</h1>
      <button type="button" class="hr-button" :disabled="loading" @click="loadDepartments">
        <RefreshCw :size="15" aria-hidden="true" /> 重新加载
      </button>
    </header>

    <div class="hr-directory-layout">
      <section class="hr-panel hr-departments" aria-labelledby="departments-title" :aria-busy="loading">
        <header class="hr-panel-heading">
          <h2 id="departments-title">部门目录</h2>
          <label class="hr-search">
            <Search :size="15" aria-hidden="true" />
            <input v-model="departmentQuery" type="search" aria-label="搜索部门" placeholder="部门名称、ID 或拼音" />
          </label>
        </header>
        <p v-if="loading" class="hr-empty" role="status">正在加载部门…</p>
        <p v-else-if="error" class="hr-empty hr-error" role="alert">{{ error }}</p>
        <p v-else-if="!visibleDepartments.length" class="hr-empty" role="status">
          {{ departmentQuery.trim() ? "未找到匹配的部门" : "暂无启用的部门" }}
        </p>
        <ul v-else class="hr-department-list">
          <li
            v-for="department in visibleDepartments"
            :key="department.code"
            class="hr-department-row"
            :class="{ 'is-selected': selectedId === department.code }"
            :style="{ '--department-level': department.level }"
          >
            <button
              v-if="department.children.length && !departmentQuery.trim()"
              type="button"
              class="hr-expand"
              :aria-label="`${expandedIds.has(department.code) ? '收起' : '展开'}${department.name}`"
              :aria-expanded="expandedIds.has(department.code)"
              @click="toggleDepartment(department.code)"
            >
              <ChevronDown v-if="expandedIds.has(department.code)" :size="14" aria-hidden="true" />
              <ChevronRight v-else :size="14" aria-hidden="true" />
            </button>
            <span v-else class="hr-expand-spacer" aria-hidden="true"></span>
            <button
              type="button"
              class="hr-department-button"
              :aria-current="selectedId === department.code ? 'true' : undefined"
              @click="chooseDepartment(department)"
            >
              <Building2 :size="15" aria-hidden="true" />
              <span>{{ department.name }}</span>
            </button>
          </li>
        </ul>
      </section>

      <section class="hr-panel hr-members" aria-labelledby="members-title" :aria-busy="loading">
        <header class="hr-panel-heading hr-members-heading">
          <div>
            <h2 id="members-title">{{ selectedDepartment?.name || "部门成员" }}</h2>
            <p v-if="selectedDepartment?.path.length > 1" class="hr-department-path">
              {{ selectedDepartment.path.map((item) => item.name).join(" / ") }}
            </p>
            <p v-if="selectedDepartment && !loading" class="hr-member-summary">
              本部门 {{ directMembers.length }} 人 · 含下级 {{ subtreeMembers.size }} 人
              <span v-if="managers.length"> · 主管 {{ managers.join("、") }}</span>
            </p>
          </div>
          <div v-if="selectedDepartment" class="hr-member-filters">
            <label class="hr-scope">
              <input v-model="includeChildren" type="checkbox" />
              包含下级部门
            </label>
            <label class="hr-search">
              <Search :size="15" aria-hidden="true" />
              <input v-model="employeeQuery" type="search" aria-label="搜索成员" placeholder="姓名、ID 或拼音" />
            </label>
          </div>
        </header>

        <p v-if="loading" class="hr-empty" role="status">正在加载成员…</p>
        <p v-else-if="error" class="hr-empty">成员目录暂不可用。</p>
        <p v-else-if="!selectedDepartment" class="hr-empty">选择部门后查看成员。</p>
        <p v-else-if="!visibleMembers.length" class="hr-empty" role="status">
          {{ employeeQuery.trim() ? "未找到匹配的成员" : "此范围内暂无在职成员" }}
        </p>
        <div v-else class="hr-table-scroll" tabindex="0" role="region" aria-label="部门成员表">
          <table aria-label="部门成员">
            <thead>
              <tr>
                <th scope="col">姓名 / ID</th>
                <th scope="col">人员状态</th>
                <th scope="col">所属部门</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="member in visibleMembers" :key="member.staff_id">
                <th scope="row">
                  <strong>{{ member.name }}</strong>
                  <span v-if="managerIds.has(String(member.staff_id))" class="hr-manager">主管</span>
                  <small>{{ member.staff_id }}</small>
                </th>
                <td>{{ member.status }}</td>
                <td>{{ departmentNames(member.staff_id) || "—" }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
  </section>
</template>
