<script setup>
import { computed, ref } from "vue";
import { ChevronDown, ChevronLeft, ChevronRight } from "@lucide/vue";

const props = defineProps({
  activeItemId: { type: String, default: "" },
  collapsible: { type: Boolean, default: false },
  fixed: { type: Boolean, default: false },
  footerLabel: { type: String, default: "" },
  items: { type: Array, default: () => [] },
  moduleIcon: { type: [Object, Function], default: null },
  moduleSubtitle: { type: String, default: "" },
  moduleTitle: { type: String, required: true },
  sections: { type: Array, default: () => [] },
  sectionsCollapsible: { type: Boolean, default: false },
  sectionsAccordion: { type: Boolean, default: false },
});

const emit = defineEmits(["footer-click", "item-click", "link-click"]);
const collapsed = ref(false);
const collapsedSections = ref({});
const expandedSectionKey = ref(undefined);
const isCollapsed = computed(() => props.collapsible && collapsed.value);
const activeSectionKey = computed(() => {
  if (expandedSectionKey.value === null) return null;
  const section = props.sections.find((item) => sectionKey(item) === expandedSectionKey.value)
    || props.sections[0];
  return section ? sectionKey(section) : null;
});

function sectionKey(section) {
  return section.id || section.key || section.label;
}

function isSectionCollapsed(section) {
  if (!props.sectionsCollapsible || isCollapsed.value) return false;
  return props.sectionsAccordion
    ? activeSectionKey.value !== sectionKey(section)
    : Boolean(collapsedSections.value[sectionKey(section)]);
}

function toggleSection(section) {
  if (!props.sectionsCollapsible || isCollapsed.value) return;
  const key = sectionKey(section);
  if (props.sectionsAccordion) {
    expandedSectionKey.value = activeSectionKey.value === key ? null : key;
    return;
  }
  collapsedSections.value = { ...collapsedSections.value, [key]: !collapsedSections.value[key] };
}

function handleItemClick(item, event) {
  if (item.disabled) return;
  if (item.href) {
    emit("link-click", { item, event });
    return;
  }
  emit("item-click", item);
}
</script>

<template>
  <aside class="platform-sidebar" :class="{ 'is-fixed': fixed, 'is-collapsed': isCollapsed }">
    <div class="platform-sidebar-head">
      <div class="platform-sidebar-icon">
        <component v-if="moduleIcon" :is="moduleIcon" class="platform-sidebar-module-icon" />
      </div>
      <div v-if="!isCollapsed" class="platform-sidebar-title">
        <strong>{{ moduleTitle }}</strong>
        <span v-if="moduleSubtitle">{{ moduleSubtitle }}</span>
      </div>
      <button
        v-if="collapsible"
        type="button"
        class="platform-sidebar-toggle"
        :aria-label="isCollapsed ? '展开侧栏' : '收起侧栏'"
        :title="isCollapsed ? '展开侧栏' : '收起侧栏'"
        @click="collapsed = !collapsed"
      >
        <ChevronRight v-if="isCollapsed" :size="16" aria-hidden="true" />
        <ChevronLeft v-else :size="16" aria-hidden="true" />
      </button>
    </div>

    <nav class="platform-sidebar-nav" aria-label="主导航">
      <template v-if="sections.length">
        <section
          v-for="section in sections"
          :key="section.id || section.key || section.label"
          class="platform-sidebar-section"
          :class="{ 'is-section-collapsed': isSectionCollapsed(section) }"
        >
          <component
            :is="sectionsCollapsible && !isCollapsed ? 'button' : 'div'"
            :type="sectionsCollapsible && !isCollapsed ? 'button' : undefined"
            class="platform-sidebar-section-title"
            :class="{ 'platform-sidebar-section-toggle': sectionsCollapsible && !isCollapsed }"
            :aria-expanded="sectionsCollapsible && !isCollapsed ? !isSectionCollapsed(section) : undefined"
            @click="toggleSection(section)"
          >
            <span>{{ section.label }}</span>
            <component
              v-if="sectionsCollapsible && !isCollapsed"
              :is="isSectionCollapsed(section) ? ChevronRight : ChevronDown"
              class="platform-sidebar-section-chevron"
              aria-hidden="true"
            />
          </component>
          <component
            :is="item.href && !item.disabled ? 'a' : 'button'"
            v-for="item in section.items || section.tabs || []"
            v-show="!isSectionCollapsed(section)"
            :key="item.id || item.key || item.path || item.label"
            :type="item.href && !item.disabled ? undefined : 'button'"
            :href="item.href && !item.disabled ? item.href : undefined"
            :target="item.href && !item.disabled ? item.target : undefined"
            :rel="item.href && !item.disabled && item.target === '_blank' ? 'noopener noreferrer' : undefined"
            class="platform-sidebar-item platform-sidebar-grouped-item"
            :class="{ active: activeItemId === (item.id || item.key), disabled: item.disabled }"
            :title="isCollapsed ? item.label : undefined"
            :aria-label="isCollapsed ? item.label : undefined"
            :disabled="item.disabled"
            @click="handleItemClick(item, $event)"
          >
            <component v-if="item.icon" :is="item.icon" class="platform-sidebar-item-icon" />
            <span v-if="!isCollapsed" class="platform-sidebar-item-label">{{ item.label }}</span>
            <span v-if="item.badge && !isCollapsed" class="platform-sidebar-badge">{{ item.badge }}</span>
          </component>
        </section>
      </template>

      <template v-else>
        <component
          :is="item.href && !item.disabled ? 'a' : 'button'"
          v-for="item in items"
          :key="item.id || item.key || item.path || item.label"
          :type="item.href && !item.disabled ? undefined : 'button'"
          :href="item.href && !item.disabled ? item.href : undefined"
          :target="item.href && !item.disabled ? item.target : undefined"
          :rel="item.href && !item.disabled && item.target === '_blank' ? 'noopener noreferrer' : undefined"
          class="platform-sidebar-item"
          :class="{ active: item.active || activeItemId === (item.id || item.key), disabled: item.disabled }"
          :title="isCollapsed ? item.label : undefined"
          :aria-label="isCollapsed ? item.label : undefined"
          :disabled="item.disabled"
          @click="handleItemClick(item, $event)"
        >
          <component v-if="item.icon" :is="item.icon" class="platform-sidebar-item-icon" />
          <span v-if="!isCollapsed" class="platform-sidebar-item-label">{{ item.label }}</span>
          <span v-if="item.badge && !isCollapsed" class="platform-sidebar-badge">{{ item.badge }}</span>
        </component>
      </template>
    </nav>

    <div v-if="footerLabel" class="platform-sidebar-footer">
      <button
        type="button"
        class="platform-sidebar-footer-button"
        :aria-label="footerLabel"
        :title="isCollapsed ? footerLabel : undefined"
        @click="emit('footer-click')"
      >
        <ChevronLeft v-if="isCollapsed" :size="18" aria-hidden="true" />
        <span v-else>{{ footerLabel }}</span>
      </button>
    </div>
  </aside>
</template>

<style scoped>
.platform-sidebar {
  display: flex;
  width: 216px;
  min-width: 216px;
  min-height: 0;
  flex-direction: column;
  border-right: 1px solid #e2e8f0;
  background: #ffffff;
}

.platform-sidebar.is-fixed {
  position: fixed;
  bottom: 0;
  left: 0;
  top: var(--platform-shell-top-inset, 0px);
  z-index: 20;
}

.platform-sidebar-head {
  position: relative;
  display: flex;
  min-height: 64px;
  flex-shrink: 0;
  align-items: center;
  gap: 12px;
  border-bottom: 1px solid #f1f5f9;
  padding: 14px 16px;
}

.platform-sidebar-toggle {
  position: absolute;
  top: 50%;
  right: 8px;
  display: inline-flex;
  width: 28px;
  height: 28px;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 1px solid #dbe5ef;
  border-radius: 999px;
  color: #64748b;
  background: #fff;
  cursor: pointer;
  transform: translateY(-50%);
  transition: color .16s ease, border-color .16s ease, background .16s ease;
}

.platform-sidebar-toggle:hover,
.platform-sidebar-toggle:focus-visible {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #eff6ff;
  outline: 0;
}

.platform-sidebar-icon {
  display: flex;
  height: 36px;
  width: 36px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  background: #2563eb;
  color: #ffffff;
}

.platform-sidebar-module-icon {
  height: 20px;
  width: 20px;
}

.platform-sidebar-title {
  min-width: 0;
}

.platform-sidebar-title strong,
.platform-sidebar-title span {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.platform-sidebar-title strong {
  color: #0f172a;
  font-size: 14px;
  font-weight: 800;
  line-height: 18px;
}

.platform-sidebar-title span {
  margin-top: 2px;
  color: rgba(30, 58, 138, 0.6);
  font-size: 12px;
  line-height: 16px;
}

.platform-sidebar-nav {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  gap: 8px;
  overflow-y: auto;
  padding: 12px;
}

.platform-sidebar.is-collapsed {
  width: 72px;
  min-width: 72px;
}

.platform-sidebar.is-collapsed .platform-sidebar-head {
  min-height: 96px;
  align-items: center;
  flex-direction: column;
  gap: 8px;
  padding: 12px 8px;
}

.platform-sidebar.is-collapsed .platform-sidebar-toggle {
  position: static;
  transform: none;
}

.platform-sidebar.is-collapsed .platform-sidebar-nav {
  align-items: center;
  padding-inline: 8px;
}

.platform-sidebar.is-collapsed .platform-sidebar-item {
  width: 48px;
  justify-content: center;
  gap: 0;
  padding-inline: 0;
}

.platform-sidebar.is-collapsed .platform-sidebar-section {
  width: 100%;
  border: 0;
  background: transparent;
}

.platform-sidebar.is-collapsed .platform-sidebar-section-title {
  display: none;
}

.platform-sidebar-section {
  overflow: hidden;
  border: 1px solid #dbeafe;
  border-radius: 8px;
  background: #f8fbff;
}

.platform-sidebar-section-title {
  display: flex;
  min-height: 34px;
  align-items: center;
  border-bottom: 1px solid #e0efff;
  background: #f2f8ff;
  padding: 0 11px;
  color: #0f172a;
  font-size: 13px;
  font-weight: 800;
}

.platform-sidebar-section-toggle {
  width: 100%;
  justify-content: space-between;
  border: 0;
  border-bottom: 1px solid #e0efff;
  cursor: pointer;
  font-family: inherit;
  text-align: left;
}

.platform-sidebar-section-toggle:hover {
  background: #eff6ff;
}

.platform-sidebar-section-toggle:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: -2px;
}

.platform-sidebar-section.is-section-collapsed .platform-sidebar-section-title {
  border-bottom: 0;
}

.platform-sidebar-section-chevron {
  width: 14px;
  height: 14px;
  flex-shrink: 0;
  color: #64748b;
}

.platform-sidebar-item {
  display: flex;
  height: 40px;
  width: 100%;
  align-items: center;
  gap: 12px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  padding: 0 12px;
  color: #475569;
  cursor: pointer;
  text-decoration: none;
  text-align: left;
  transition: background 0.14s ease, color 0.14s ease;
}

.platform-sidebar-grouped-item {
  border-radius: 0;
  border-bottom: 1px solid #eef5fd;
  padding-left: 16px;
}

.platform-sidebar-grouped-item:last-child {
  border-bottom: 0;
}

.platform-sidebar-item:hover {
  background: #f8fafc;
  color: #0f172a;
}

.platform-sidebar-item.active {
  background: #eff6ff;
  color: #1d4ed8;
}

.platform-sidebar-grouped-item.active {
  box-shadow: inset 3px 0 0 #2563eb;
}

.platform-sidebar-item.disabled,
.platform-sidebar-item:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.platform-sidebar-item-icon {
  height: 16px;
  width: 16px;
  flex-shrink: 0;
}

.platform-sidebar-item-label {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  color: inherit;
  font-size: 14px;
  font-weight: 650;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.platform-sidebar-badge {
  min-width: 42px;
  border-radius: 999px;
  background: #f1f5f9;
  padding: 2px 8px;
  color: #64748b;
  font-size: 11px;
  font-weight: 800;
  line-height: 16px;
  text-align: center;
}

.platform-sidebar-item.active .platform-sidebar-badge {
  background: #dbeafe;
  color: #1d4ed8;
}

.platform-sidebar-footer {
  flex-shrink: 0;
  border-top: 1px solid #f1f5f9;
  padding: 12px;
}

.platform-sidebar-footer-button {
  display: flex;
  height: 40px;
  width: 100%;
  align-items: center;
  justify-content: center;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #ffffff;
  color: #475569;
  cursor: pointer;
  font-size: 14px;
  font-weight: 650;
}

.platform-sidebar-footer-button:hover {
  background: #f8fafc;
  color: #0f172a;
}

.platform-sidebar.is-collapsed .platform-sidebar-footer {
  padding: 12px 8px;
}

.platform-sidebar.is-collapsed .platform-sidebar-footer-button {
  width: 48px;
  margin: 0 auto;
}

@media (max-width: 767px) {
  html:not([data-platform-layout="desktop"]) .platform-sidebar {
    display: none;
  }
}
</style>
