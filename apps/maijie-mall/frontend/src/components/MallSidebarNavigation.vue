<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { ShoppingCart } from "lucide-vue-next";
import { PlatformSidebar } from "@platform-ui";

defineProps({
  activeItemId: { type: String, required: true },
  items: { type: Array, required: true },
  mobileOpen: { type: Boolean, default: false },
});

const emit = defineEmits(["close-mobile", "navigate"]);
</script>

<template>
  <PlatformSidebar
    module-title="迈杰商城"
    module-subtitle="商品 · 项目 · 方案"
    :module-icon="ShoppingCart"
    :collapsible="true"
    :items="items"
    :active-item-id="activeItemId"
    @item-click="emit('navigate', $event)"
  />

  <button
    v-if="mobileOpen"
    type="button"
    class="mobile-nav-mask"
    aria-label="关闭导航菜单"
    v-backdrop-dismiss="() => emit('close-mobile')"
  />
  <aside v-if="mobileOpen" class="mobile-nav-panel" aria-label="商城导航">
    <div class="mobile-nav-title">迈杰商城</div>
    <nav class="mobile-nav-list">
      <template v-for="item in items.filter(entry => entry.id !== 'suggestions' && !entry.desktopOnly)" :key="item.id">
        <button
          type="button"
          class="mobile-nav-item"
          :class="{ active: activeItemId === item.id, disabled: item.disabled }"
          :disabled="item.disabled"
          @click="emit('navigate', item)"
        >
          <component :is="item.icon" :size="17" />
          <span>{{ item.label }}</span>
        </button>
        <div v-if="item.id === 'settings' && activeItemId === 'settings'" class="mobile-subnav">
          <button
            v-for="child in item.children"
            :key="child.id"
            type="button"
            class="mobile-subnav-item"
            :class="{ active: child.active }"
            @click="emit('navigate', child)"
          >
            {{ child.label }}
          </button>
        </div>
      </template>
    </nav>
  </aside>
</template>

<style scoped>
@media (min-width: 768px) {
  :global(.platform-app-shell .platform-sidebar) {
    position: relative;
  }

  :global(.platform-app-shell .platform-sidebar-head) {
    position: static;
  }

  :global(.platform-app-shell .platform-sidebar .platform-sidebar-toggle),
  :global(.platform-app-shell .platform-sidebar.is-collapsed .platform-sidebar-toggle) {
    position: absolute;
    top: auto;
    right: auto;
    bottom: 16px;
    left: 50%;
    transform: translateX(-50%);
  }

  :global(.platform-app-shell .platform-sidebar.is-collapsed .platform-sidebar-head) {
    min-height: 64px;
    justify-content: center;
  }

  :global(.platform-app-shell .platform-sidebar-nav) {
    padding-bottom: 64px;
  }
}

.mobile-nav-mask {
  position: fixed;
  inset: 0;
  z-index: 80;
  border: 0;
  background: rgba(15, 23, 42, .45);
}

.mobile-nav-panel {
  position: fixed;
  inset: 0 auto 0 0;
  z-index: 90;
  width: min(320px, 86vw);
  overflow-y: auto;
  border-right: 1px solid #e2e8f0;
  background: #fff;
  padding: 12px;
  box-shadow: 16px 0 32px rgba(15, 23, 42, .16);
}

.mobile-nav-title {
  padding: 8px 10px 14px;
  color: #0f172a;
  font-size: 16px;
  font-weight: 800;
}

.mobile-nav-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.mobile-nav-item {
  display: flex;
  width: 100%;
  height: 42px;
  align-items: center;
  gap: 10px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  padding: 0 10px;
  color: #475569;
  font-size: 14px;
  text-align: left;
}

.mobile-nav-item.active {
  background: #eff6ff;
  color: #1d4ed8;
  font-weight: 700;
}

.mobile-nav-item.disabled {
  cursor: not-allowed;
  opacity: .5;
}

.mobile-subnav {
  display: grid;
  gap: 2px;
  margin: 0 0 4px 27px;
  border-left: 1px solid #dbeafe;
  padding: 3px 0 3px 10px;
}

.mobile-subnav-item {
  min-height: 34px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  padding: 6px 10px;
  color: #64748b;
  font-size: 13px;
  text-align: left;
}

.mobile-subnav-item.active {
  background: #f1f5f9;
  color: #0f172a;
  font-weight: 700;
}

@media (min-width: 768px) {
  .mobile-nav-mask,
  .mobile-nav-panel {
    display: none;
  }
}
</style>
