<script setup>
import { shallowRef, watch } from 'vue'
import { X } from 'lucide-vue-next'

const props = defineProps({
  title: { type: String, default: '详情' },
  closing: { type: Boolean, default: false },
  size: { type: String, default: '86%' },
  level: { type: Number, default: 1 },
})

const emit = defineEmits(['close', 'closed'])
const open = shallowRef(true)

function requestClose() {
  emit('close')
}

watch(
  () => props.closing,
  (closing) => {
    if (closing) open.value = false
  },
)
</script>

<template>
  <el-drawer
    v-model="open"
    direction="rtl"
    :size="size"
    resizable
    :z-index="level > 2 ? 2500 : level > 1 ? 2300 : 2100"
    append-to-body
    destroy-on-close
    class="module-route-drawer"
    :class="{
      'is-nested-drawer': level > 1,
      'is-third-level-drawer': level > 2,
    }"
    modal-class="module-route-drawer-mask"
    :show-close="false"
    :lock-scroll="true"
    :close-on-click-modal="true"
    :close-on-press-escape="false"
    :before-close="requestClose"
    @closed="emit('closed')"
  >
    <template #header>
      <div class="drawer-heading">
        <div class="drawer-title">
          <span class="drawer-mark" aria-hidden="true"></span>
          <strong>{{ title }}</strong>
        </div>
        <button type="button" class="drawer-close" aria-label="关闭" title="关闭" @click="requestClose">
          <X :size="18" />
        </button>
      </div>
    </template>
    <div class="drawer-body">
      <slot />
    </div>
  </el-drawer>
</template>

<style scoped>
.drawer-heading {
  display: flex;
  min-width: 0;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.drawer-title {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 10px;
  color: #0f172a;
}

.drawer-title strong {
  overflow: hidden;
  font-size: 15px;
  font-weight: 750;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.drawer-mark {
  width: 4px;
  height: 18px;
  flex-shrink: 0;
  border-radius: 999px;
  background: #2563eb;
}

.drawer-close {
  display: inline-flex;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  color: #64748b;
  cursor: pointer;
  transition: border-color 0.18s ease, background 0.18s ease, color 0.18s ease, transform 0.18s ease;
}

.drawer-close:hover {
  border-color: #cbd5e1;
  background: #f8fafc;
  color: #0f172a;
}

.drawer-close:active {
  transform: translateY(1px);
}

.drawer-close:focus-visible {
  outline: 2px solid #93c5fd;
  outline-offset: 2px;
}

.drawer-body {
  min-height: 100%;
  padding: 12px 16px 18px;
  background: #f1f5f9;
}

:global(.module-route-drawer.el-drawer) {
  isolation: isolate;
  overflow: visible;
  min-width: min(520px, 100vw);
  /* Keep the drawer responsive on wide monitors; the RouteDrawer size prop
     remains the source of the initial width instead of a fixed pixel cap. */
  max-width: 96vw;
  background: #f1f5f9;
  box-shadow: -18px 0 48px rgba(15, 23, 42, 0.18);
}

:global(.el-drawer-fade-enter-active .module-route-drawer.el-drawer),
:global(.el-drawer-fade-leave-active .module-route-drawer.el-drawer) {
  backface-visibility: hidden;
  will-change: transform;
}

:global(.module-route-drawer.is-nested-drawer.el-drawer) {
  max-width: 92vw;
  box-shadow: -24px 0 58px rgba(15, 23, 42, 0.24);
}

:global(.module-route-drawer.is-third-level-drawer.el-drawer) {
  max-width: 88vw;
  box-shadow: -28px 0 64px rgba(15, 23, 42, 0.28);
}

:global(.module-route-drawer > .el-drawer__dragger) {
  z-index: 4 !important;
}

:global(.module-route-drawer > .el-drawer__dragger::before) {
  width: 4px;
  background: rgba(37, 99, 235, 0.12);
}

:global(.module-route-drawer > .el-drawer__dragger:hover::before) {
  background: #2563eb;
}

:global(.module-route-drawer .el-drawer__header) {
  position: relative;
  z-index: 2;
  min-height: 54px;
  margin: 0;
  padding: 10px 14px;
  border-bottom: 1px solid #e2e8f0;
  background: #fff;
}

:global(.module-route-drawer .el-drawer__body) {
  position: relative;
  z-index: 2;
  overflow: auto;
  padding: 0;
  overscroll-behavior: contain;
}

:global(.module-route-drawer-mask) {
  --el-transition-duration: 0.18s;
  background: rgba(15, 23, 42, 0.3);
}

@media (max-width: 767px) {
  :global(.module-route-drawer.el-drawer) {
    width: 100% !important;
    min-width: 100%;
    max-width: none;
  }

  :global(.module-route-drawer > .el-drawer__dragger) {
    display: none;
  }

  .drawer-body {
    padding: 10px;
  }
}
</style>
