<script setup lang="ts">
import type { Proposal } from "./contracts";
import { computed, ref, watch } from "vue";
import { Search } from "@lucide/vue";

import { kinds, statuses, time } from "./contracts";
const props = defineProps<{ proposals: Proposal[]; suspended?: boolean }>();
const emit = defineEmits<{ open: [Proposal] }>();
const filter = ref("all"),
  search = ref(""),
  sort = ref("updated"),
  page = ref(1),
  pageSize = 10;
const filters = computed(() => [
  { value: "all", label: "全部" },
  { value: "active", label: "进行中" },
  ...Object.entries(statuses).map(([value, label]) => ({ value, label })),
]);
const rows = computed(() =>
  props.proposals
    .filter(
      (p) =>
        (filter.value === "all" ||
          (filter.value === "active" &&
            !["accepted", "archived"].includes(p.status)) ||
          p.status === filter.value ||
          (filter.value === "compare" &&
            p.status === "editing" &&
            p.latestPreview?.status === "ready")) &&
        `${p.name} ${p.ownerName} ${p.scope}`
          .toLocaleLowerCase()
          .includes(search.value.trim().toLocaleLowerCase()),
    )
    .sort((a, b) =>
      sort.value === "name"
        ? a.name.localeCompare(b.name)
        : b.updatedAt.localeCompare(a.updatedAt),
    ),
);
const pages = computed(() =>
  Math.max(1, Math.ceil(rows.value.length / pageSize)),
);
const shown = computed(() =>
  rows.value.slice((page.value - 1) * pageSize, page.value * pageSize),
);
watch([filter, search, sort], () => (page.value = 1));
watch(pages, (p) => (page.value = Math.min(page.value, p)));
defineExpose({
  setFilter: (value: string) => {
    filter.value = value;
  },
});
</script>
<template>
  <section class="iw-card iw-proposals">
    <header class="iw-card-heading">
      <div>
        <h3>修改方案</h3>
        <p>共 {{ rows.length }} 个方案</p>
      </div>
      <div class="iw-list-tools">
        <label class="iw-search"
          ><Search :size="15" /><input
            v-model="search"
            type="search"
            aria-label="搜索修改方案"
            placeholder="搜索方案、负责人、范围"
            :disabled="suspended" /></label
        ><select v-model="sort" aria-label="修改方案排序" :disabled="suspended">
          <option value="updated">最近更新</option>
          <option value="name">名称排序</option>
        </select>
      </div>
    </header>
    <div class="iw-filters" aria-label="方案状态筛选">
      <button
        v-for="item in [
          ...filters.slice(0, 2),
          { value: 'compare', label: '待比较' },
          ...filters.slice(2),
        ]"
        :key="item.value"
        type="button"
        :aria-pressed="filter === item.value"
        :disabled="suspended"
        @click="filter = item.value"
      >
        {{ item.label }}
      </button>
    </div>
    <div
      class="iw-table-scroll"
      tabindex="0"
      role="region"
      aria-label="修改方案表格，可横向滚动"
    >
      <table>
        <caption class="iw-sr">
          项目修改方案
        </caption>
        <thead>
          <tr>
            <th scope="col">方案名称</th>
            <th scope="col">类型</th>
            <th scope="col">负责人</th>
            <th scope="col">基于版本</th>
            <th scope="col">修改范围</th>
            <th scope="col">预览状态</th>
            <th scope="col">方案状态</th>
            <th scope="col">更新时间</th>
            <th scope="col">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="!shown.length">
            <td colspan="9" class="iw-empty">暂无符合条件的修改方案</td>
          </tr>
          <tr v-for="p in shown" :key="p.id">
            <td>
              <button
                class="iw-name"
                type="button"
                :disabled="suspended"
                @click="emit('open', p)"
              >
                {{ p.name }}
              </button>
            </td>
            <td>
              <span :class="['iw-type', p.kind]">{{ kinds[p.kind] }}</span>
            </td>
            <td>{{ p.ownerName }}</td>
            <td>{{ p.baseVersionLabel }}</td>
            <td class="iw-truncate" :title="p.scope">{{ p.scope || "—" }}</td>
            <td>
              <span :class="['iw-preview-status', p.latestPreview?.status]">{{
                p.latestPreview
                  ? {
                      queued: "排队中",
                      building: "生成中",
                      ready: "已就绪",
                      failed: "失败",
                      cancelled: "已取消",
                    }[p.latestPreview.status]
                  : "未生成"
              }}</span>
            </td>
            <td>
              <span :class="['iw-status', p.status]">{{
                statuses[p.status]
              }}</span>
            </td>
            <td class="iw-nowrap">{{ time(p.updatedAt) }}</td>
            <td>
              <button
                type="button"
                class="iw-link"
                :disabled="suspended"
                @click="emit('open', p)"
              >
                查看详情
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <footer class="iw-pagination">
      <span>{{ rows.length }} 个方案 · 第 {{ page }} / {{ pages }} 页</span
      ><button
        type="button"
        class="iw-button"
        :disabled="page <= 1 || suspended"
        @click="page--"
      >
        上一页</button
      ><button
        type="button"
        class="iw-button"
        :disabled="page >= pages || suspended"
        @click="page++"
      >
        下一页
      </button>
    </footer>
  </section>
</template>
<style scoped>
.iw-list-tools {
  display: flex;
  gap: 8px;
  align-items: center;
}
.iw-search {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 8px;
  border: 1px solid var(--mj-border, #e2e8f0);
  border-radius: 6px;
  color: #94a3b8;
}
.iw-search input {
  width: 180px;
  border: 0;
  outline: none;
  background: transparent;
  color: inherit;
  font: inherit;
}
.iw-list-tools select {
  font: inherit;
  padding: 6px;
  border: 1px solid var(--mj-border, #e2e8f0);
  border-radius: 6px;
  background: #fff;
  color: #64748b;
}
.iw-filters {
  display: flex;
  gap: 4px;
  padding: 10px 14px;
  overflow: auto;
  border-bottom: 1px solid var(--mj-border, #e2e8f0);
}
.iw-filters button {
  padding: 5px 10px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  font: inherit;
  color: #64748b;
  cursor: pointer;
  white-space: nowrap;
}
.iw-filters [aria-pressed="true"] {
  background: #eff6ff;
  color: #2563eb;
  font-weight: 600;
}
.iw-table-scroll {
  overflow: auto;
}
.iw-table-scroll table {
  width: 100%;
  min-width: 960px;
  border-collapse: collapse;
}
.iw-table-scroll th,
.iw-table-scroll td {
  padding: 12px;
  text-align: left;
  border-bottom: 1px solid #edf1f5;
}
.iw-table-scroll th {
  font-size: 12px;
  font-weight: 500;
  background: #f8fafc;
  color: #64748b;
  white-space: nowrap;
}
.iw-table-scroll tbody tr:hover {
  background: #f8fbff;
}
.iw-table-scroll th:last-child,
.iw-table-scroll td:last-child {
  position: sticky;
  right: 0;
  background: #fff;
  box-shadow: -4px 0 5px #0f172a05;
}
.iw-name {
  display: block;
  max-width: 200px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  border: 0;
  padding: 0;
  font: inherit;
  font-weight: 600;
  background: none;
  color: #334155;
  cursor: pointer;
}
.iw-truncate {
  max-width: 130px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.iw-nowrap {
  white-space: nowrap;
  font-size: 12px;
  color: #64748b;
}
.iw-pagination {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  padding: 12px 16px;
  color: #64748b;
  font-size: 12px;
}
.iw-pagination > span {
  margin-right: auto;
}
.iw-preview-status.ready {
  color: #268653;
}
.iw-preview-status.failed {
  color: #dc2626;
}
</style>
