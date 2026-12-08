<script setup>
import { BarChart3, Building2, ClipboardCheck, FolderKanban } from "@lucide/vue";
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useAuthStore } from "../stores/auth";

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();

const isMallAdmin = computed(() => authStore.roles.includes("admin"));
const tabs = computed(() => [
  { id: "my-projects", label: "我的项目", icon: FolderKanban, to: { path: "/projects", query: { scope: "mine" } } },
  { id: "all-projects", label: "全部项目", icon: Building2, to: { path: "/projects", query: { scope: "all" } } },
  ...(["solution.anomaly.review", "solution.anomaly.review.edit", "solution.anomaly.review.revoke", "solution.anomaly.note.sales_manager", "solution.anomaly.note.sales_supervisor", "solution.anomaly.note.business", "solution.anomaly.note.finance"].some(code => authStore.hasPermission(code))
    ? [{ id: "anomaly-reviews", label: "异常审核", icon: ClipboardCheck, to: { path: "/projects/anomaly-reviews" } }]
    : []),
  ...(isMallAdmin.value
    ? [{ id: "statistics", label: "统计视图", icon: BarChart3, to: { path: "/projects", query: { scope: "statistics" } } }]
    : []),
]);

function isActive(tab) {
  if (tab.id === "anomaly-reviews") return route.path === "/projects/anomaly-reviews";
  if (route.path !== "/projects") return false;
  const scope = route.query.scope === "statistics" && !isMallAdmin.value
    ? "mine"
    : (["all", "statistics"].includes(route.query.scope) ? route.query.scope : "mine");
  if (scope === "statistics") return tab.id === "statistics";
  return tab.id === (scope === "all" ? "all-projects" : "my-projects");
}
</script>

<template>
  <nav class="project-workspace-tabs" aria-label="项目管理导航">
    <button
      v-for="tab in tabs"
      :key="tab.id"
      type="button"
      class="workspace-tab"
      :class="{ active: isActive(tab) }"
      :data-project-tab="tab.id"
      :aria-current="isActive(tab) ? 'page' : undefined"
      @click="router.push(tab.to)"
    >
      <component :is="tab.icon" :size="15" />
      <span>{{ tab.label }}</span>
    </button>
  </nav>
</template>

<style scoped>
.project-workspace-tabs {
  display: flex;
  min-height: 44px;
  align-items: center;
  gap: 6px;
  overflow-x: auto;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  padding: 6px;
}

.workspace-tab {
  display: inline-flex;
  height: 32px;
  flex-shrink: 0;
  align-items: center;
  gap: 7px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  padding: 0 12px;
  color: #64748b;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
  transition: background .16s ease, color .16s ease, transform .16s ease;
}

.workspace-tab:hover { background: #f1f5f9; color: #334155; }
.workspace-tab:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.workspace-tab:active { transform: translateY(1px); }
.workspace-tab.active { background: #0f172a; color: #fff; }
@media (max-width: 767px) { [data-project-tab="anomaly-reviews"] { display: none; } }
</style>
