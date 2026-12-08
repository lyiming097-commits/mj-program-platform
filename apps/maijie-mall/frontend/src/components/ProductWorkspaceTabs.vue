<script setup>
import { BadgePercent, ClipboardCheck, PackagePlus } from "lucide-vue-next";
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useAuthStore } from "../stores/auth";

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();

const tabs = computed(() => {
  const items = [
    { id: "discount-products", label: "折扣商品管理", icon: BadgePercent, path: "/admin/discount-products" },
    { id: "custom-products", label: "定制商品管理", icon: PackagePlus, path: "/admin/custom-products" },
  ];
  if (authStore.hasPermission("temp_product.review")) {
    items.push({ id: "temp-review", label: "商品审核", icon: ClipboardCheck, path: "/temp-products/review" });
  }
  return items;
});

function active(tab) {
  if (tab.id === "temp-review") return route.path === tab.path;
  return route.path.startsWith(`/admin/${tab.id}`);
}
</script>

<template>
  <nav class="product-workspace-tabs" aria-label="商品管理导航">
    <button
      v-for="tab in tabs"
      :key="tab.id"
      type="button"
      class="workspace-tab"
      :class="{ active: active(tab) }"
      @click="router.push(tab.path)"
    >
      <component :is="tab.icon" :size="15" />
      <span>{{ tab.label }}</span>
    </button>
  </nav>
</template>

<style scoped>
.product-workspace-tabs {
  display: flex;
  min-height: 44px;
  align-items: center;
  gap: 6px;
  overflow-x: auto;
  margin-bottom: 12px;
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
.workspace-tab:active { transform: translateY(1px); }
.workspace-tab.active { background: #0f172a; color: #fff; }
</style>
