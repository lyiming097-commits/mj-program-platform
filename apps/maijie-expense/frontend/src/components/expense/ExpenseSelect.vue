<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, shallowRef, useId, useTemplateRef, watch } from "vue";
import { Check, ChevronDown, Search } from "lucide-vue-next";

const props = defineProps({
  options: { type: Array, default: () => [] },
  multiple: { type: Boolean, default: false },
  placeholder: { type: String, default: "请选择" },
  ariaLabel: { type: String, default: "" },
  invalid: { type: Boolean, default: false },
  describedBy: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
  teleportDisabled: { type: Boolean, default: false },
  wrapLabel: { type: Boolean, default: false },
  variant: { type: String, default: "field", validator: (value) => ["field", "table"].includes(value) },
  minMenuWidth: { type: Number, default: 180 },
  maxMenuHeight: { type: Number, default: 240 },
  anchorOffset: { type: Number, default: 0 },
  optionValue: { type: String, default: "value" },
  optionLabel: { type: String, default: "label" },
  groups: { type: Array, default: () => [] },
  activeGroupOnly: { type: Boolean, default: false },
  groupedLabel: { type: String, default: "费用类型" },
  clearLabel: { type: String, default: "" },
  commonValues: { type: Array, default: () => [] },
  searchPlaceholder: { type: String, default: '输入名称搜索' },
});

const emit = defineEmits(["change"]);
const model = defineModel({ default: "" });
const root = useTemplateRef("root");
const trigger = useTemplateRef("trigger");
const menu = useTemplateRef("menu");
const searchInput = useTemplateRef("searchInput");
const groupContent = useTemplateRef("groupContent");
const query = shallowRef("");
const activeGroup = shallowRef("");
const open = shallowRef(false);
const activeIndex = shallowRef(-1);
const menuStyle = shallowRef({});
const listboxId = `expense-select-${useId().replaceAll(":", "")}`;

const allOptions = computed(() => props.options.map((option, index) => {
  if (option && typeof option === "object" && !Array.isArray(option)) {
    const value = option[props.optionValue];
    return {
      ...option,
      value,
      label: String(option[props.optionLabel] ?? value ?? ""),
      disabled: Boolean(option.disabled),
      key: option.key ?? `${typeof value}-${String(value)}-${index}`,
    };
  }
  return { value: option, label: String(option ?? ""), disabled: false, key: `${typeof option}-${String(option)}-${index}` };
}));
const grouped = computed(() => props.groups.length > 0 || Boolean(props.clearLabel) || props.multiple);
const matchingOptions = computed(() => allOptions.value.filter(option => !grouped.value || !query.value.trim()
  || [option.label, option.searchText, props.groups.find(group => group.values.includes(option.value))?.label].join(' ').toLowerCase().includes(query.value.trim().toLowerCase())));
const matchingGroups = computed(() => props.groups.map((group, index) => ({ ...group, id: `${listboxId}-group-${index}` }))
  .filter(group => matchingOptions.value.some(option => group.values.includes(option.value))));
const currentGroup = computed(() => matchingGroups.value.find(group => group.id === activeGroup.value) || matchingGroups.value[0]);
// Keyboard navigation and selection must use the same options that are rendered.
const normalizedOptions = computed(() => props.activeGroupOnly && props.groups.length
  ? matchingOptions.value.filter(option => currentGroup.value?.values.includes(option.value))
  : matchingOptions.value);
const visibleGroups = computed(() => matchingGroups.value.filter(group => !props.activeGroupOnly || group.id === currentGroup.value?.id).map(group => {
  const options = normalizedOptions.value.map((option, index) => ({ ...option, index })).filter(option => group.values.includes(option.value));
  return { ...group, options,
    subgroups: group.subgroups?.map(subgroup => ({ ...subgroup,
      options: options.filter(option => subgroup.values.includes(option.value)),
    })).filter(subgroup => subgroup.options.length) };
}).filter(group => group.options.length));
const commonOptions = computed(() => allOptions.value.filter(option => props.commonValues.includes(option.value) && !option.disabled));
const isSelected = value => props.multiple ? Array.isArray(model.value) && model.value.includes(value) : Object.is(value, model.value);
const selectedIndex = computed(() => normalizedOptions.value.findIndex(option => isSelected(option.value)));
const selectedOption = computed(() => allOptions.value.find(option => Object.is(option.value, model.value)) || null);
const selectedLabel = computed(() => props.multiple ? allOptions.value.filter(option => isSelected(option.value)).map(option => option.label).join('、') : selectedOption.value?.label || '');
const activeDescendant = computed(() => open.value && activeIndex.value >= 0 ? `${listboxId}-option-${activeIndex.value}` : undefined);

function enabledIndex(start, step) {
  const count = normalizedOptions.value.length;
  if (!count) return -1;
  let index = start;
  for (let attempt = 0; attempt < count; attempt += 1) {
    index = (index + step + count) % count;
    if (!normalizedOptions.value[index]?.disabled) return index;
  }
  return -1;
}

function setActiveIndex(index) {
  activeIndex.value = index;
  nextTick(() => document.getElementById(`${listboxId}-option-${index}`)?.scrollIntoView({ block: "nearest" }));
}

function updatePosition() {
  if (!open.value || !trigger.value) return;
  const rect = trigger.value.getBoundingClientRect();
  const viewportPadding = 8;
  const width = Math.min(Math.max(rect.width, props.minMenuWidth), window.innerWidth - viewportPadding * 2);
  const left = Math.min(Math.max(viewportPadding, rect.left), window.innerWidth - width - viewportPadding);
  const estimatedHeight = grouped.value ? props.maxMenuHeight : Math.min(normalizedOptions.value.length * 38 + 10, props.maxMenuHeight);
  const actualHeight = menu.value?.offsetHeight || estimatedHeight;
  const roomBelow = window.innerHeight - rect.bottom - viewportPadding;
  const roomAbove = rect.top - viewportPadding;
  const preferredHeight = grouped.value ? props.maxMenuHeight : Math.min(actualHeight, 150);
  const placeAbove = roomBelow < preferredHeight && roomAbove > roomBelow;
  const availableHeight = Math.max(96, Math.min(props.maxMenuHeight, (placeAbove ? roomAbove : roomBelow) - 6));
  const top = placeAbove ? Math.max(viewportPadding, rect.top - Math.min(actualHeight, availableHeight) - 6) : rect.bottom + 6;
  menuStyle.value = { left: `${left}px`, top: `${top}px`, width: `${width}px`, maxHeight: `${availableHeight}px` };
}

async function openMenu() {
  if (props.disabled || open.value) return;
  open.value = true;
  query.value = "";
  activeGroup.value = props.activeGroupOnly
    ? (matchingGroups.value.find(group => group.values.some(isSelected)) || matchingGroups.value[0])?.id || ""
    : "";
  activeIndex.value = selectedIndex.value >= 0 ? selectedIndex.value : enabledIndex(-1, 1);
  await nextTick();
  updatePosition();
  if (grouped.value) searchInput.value?.focus();
}

function closeMenu({ focus = false } = {}) {
  if (!open.value) return;
  open.value = false;
  activeIndex.value = -1;
  if (focus) nextTick(() => trigger.value?.focus());
}

function toggleMenu() {
  if (open.value) closeMenu();
  else openMenu();
}

function selectOption(option) {
  if (option.disabled) return;
  if (props.multiple) {
    const values = Array.isArray(model.value) ? model.value : [];
    model.value = isSelected(option.value) ? values.filter(value => value !== option.value) : [...values, option.value];
    emit("change", model.value);
    nextTick(updatePosition);
  } else {
    model.value = option.value;
    emit("change", option.value);
    closeMenu({ focus: true });
  }
}

function clearSelection() {
  if (props.multiple) { model.value = []; emit('change', []); nextTick(updatePosition); }
  else selectOption({ value: '' });
}

function handleKeydown(event) {
  if (props.disabled) return;
  if (event.key === "Escape") {
    if (open.value) { event.preventDefault(); event.stopPropagation(); }
    closeMenu({ focus: true });
    return;
  }
  if (event.key === "Tab" && !grouped.value) {
    closeMenu();
    return;
  }
  if (event.target === searchInput.value && event.key === " ") return;
  if (["ArrowDown", "ArrowUp", "Home", "End", "Enter", " "].includes(event.key)) event.preventDefault();
  if (event.key === "ArrowDown") {
    if (!open.value) openMenu();
    else setActiveIndex(enabledIndex(activeIndex.value, 1));
  } else if (event.key === "ArrowUp") {
    if (!open.value) openMenu();
    else setActiveIndex(enabledIndex(activeIndex.value, -1));
  } else if (event.key === "Home" && open.value) {
    setActiveIndex(enabledIndex(-1, 1));
  } else if (event.key === "End" && open.value) {
    setActiveIndex(enabledIndex(0, -1));
  } else if (["Enter", " "].includes(event.key)) {
    if (!open.value) openMenu();
    else if (activeIndex.value >= 0) selectOption(normalizedOptions.value[activeIndex.value]);
  }
}

function showGroup(group) {
  activeGroup.value = group.id;
  if (props.activeGroupOnly) return;
  const section = document.getElementById(group.id);
  const container = groupContent.value;
  if (section && container) container.scrollTop += section.getBoundingClientRect().top - container.getBoundingClientRect().top;
}
watch(query, () => {
  if (props.activeGroupOnly) return;
  activeIndex.value = enabledIndex(-1, 1);
  if (!props.groups.length && groupContent.value) groupContent.value.scrollTop = 0;
  nextTick(updatePosition);
});
watch(normalizedOptions, () => {
  if (!props.activeGroupOnly || !open.value) return;
  activeIndex.value = selectedIndex.value >= 0 ? selectedIndex.value : enabledIndex(-1, 1);
  if (groupContent.value) groupContent.value.scrollTop = 0;
  nextTick(updatePosition);
});

function handleDocumentPointer(event) {
  if (!open.value || root.value?.contains(event.target) || menu.value?.contains(event.target)) return;
  closeMenu();
}

function handleFocusOut(event) {
  if (!grouped.value) return;
  const nextFocus = event.relatedTarget;
  if (nextFocus) {
    if (!root.value?.contains(nextFocus) && !menu.value?.contains(nextFocus)) closeMenu();
    return;
  }
  nextTick(() => {
    // Pointer scrolling can temporarily leave focus on body. Outside clicks
    // are handled by pointerdown; close here only for a real focus destination.
    const active = document.activeElement;
    if (active && active !== document.body && !root.value?.contains(active) && !menu.value?.contains(active)) closeMenu();
  });
}

function handleViewportChange(event) {
  if (menu.value?.contains(event?.target)) return;
  if (open.value) updatePosition();
}

// A pinned table header can move its trigger without changing its dimensions.
watch(() => props.anchorOffset, () => open.value && nextTick(updatePosition));
watch(() => props.disabled, (disabled) => disabled && closeMenu());
watch(() => props.options, () => open.value && nextTick(updatePosition), { deep: true });
watch(() => model.value, () => {
  if (open.value && !props.multiple) {
    if (props.activeGroupOnly) {
      const selectedGroup = matchingGroups.value.find(group => group.values.some(isSelected));
      if (selectedGroup) activeGroup.value = selectedGroup.id;
    }
    activeIndex.value = selectedIndex.value;
  }
});

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointer, true);
  window.addEventListener("resize", handleViewportChange);
  window.addEventListener("scroll", handleViewportChange, true);
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointer, true);
  window.removeEventListener("resize", handleViewportChange);
  window.removeEventListener("scroll", handleViewportChange, true);
});
</script>

<template>
  <div ref="root" class="expense-select" :class="[`expense-select-${variant}`, { 'expense-select-open': open, 'expense-select-disabled': disabled, 'expense-select-wrap': wrapLabel }]" @focusout="handleFocusOut">
    <button
      ref="trigger"
      type="button"
      class="expense-select-trigger"
      :disabled="disabled"
      :aria-label="ariaLabel || placeholder"
      :aria-invalid="invalid || undefined"
      :aria-describedby="describedBy || undefined"
      :aria-haspopup="grouped ? 'dialog' : 'listbox'"
      :aria-expanded="open"
      :aria-controls="listboxId"
      :aria-activedescendant="activeDescendant"
      @click="toggleMenu"
      @keydown="handleKeydown"
    >
      <span class="expense-select-value" :class="{ 'expense-select-placeholder': !selectedLabel }" :title="selectedLabel || placeholder"><slot name="selected" :option="selectedOption">{{ selectedLabel || placeholder }}</slot></span>
      <ChevronDown class="expense-select-chevron" aria-hidden="true" />
    </button>

    <Teleport to="body" :disabled="teleportDisabled">
      <Transition name="expense-select-menu">
        <div v-if="open" :id="grouped ? undefined : listboxId" ref="menu" class="expense-select-menu" :class="{ 'expense-grouped-menu': grouped }" :style="menuStyle" :role="grouped ? 'dialog' : 'listbox'" :aria-label="grouped ? `${ariaLabel || placeholder}选择` : ariaLabel || placeholder" @keydown.esc.stop.prevent="closeMenu({ focus: true })" @focusout="handleFocusOut">
          <template v-if="grouped">
            <label class="expense-grouped-search"><Search class="h-4 w-4 shrink-0 text-slate-400" /><input ref="searchInput" v-model="query" type="search" role="combobox" :aria-label="`搜索${ariaLabel || '费用类型'}`" :aria-controls="listboxId" :aria-activedescendant="activeDescendant" aria-expanded="true" aria-autocomplete="list" :placeholder="searchPlaceholder" @keydown="handleKeydown" /></label>
            <div class="expense-grouped-body">
              <nav v-if="groups.length" class="expense-grouped-nav" :aria-label="groupedLabel + '分组'">
                <button v-for="group in matchingGroups" :id="`${group.id}-nav`" :key="group.id" type="button"
                  :aria-current="(activeGroupOnly ? currentGroup?.id : activeGroup) === group.id ? 'true' : undefined"
                  :aria-controls="activeGroupOnly ? listboxId : undefined" @click="showGroup(group)">{{ group.label }}</button>
              </nav>
              <div ref="groupContent" class="expense-grouped-content">
                <div v-if="!query && commonOptions.length" class="expense-grouped-common"><h3>常用</h3><button v-for="option in commonOptions" :key="option.key" type="button" :aria-label="`快捷选择${option.label}`" @click="selectOption(option)"><slot name="option" :option="option">{{ option.label }}</slot></button></div>
                <div :id="listboxId" role="listbox" :aria-multiselectable="multiple || undefined" :aria-label="ariaLabel || placeholder">
                  <template v-if="!groups.length">
                    <button v-for="(option, index) in normalizedOptions" :id="`${listboxId}-option-${index}`" :key="option.key" type="button" role="option" tabindex="-1"
                      class="expense-select-option" :class="{ 'expense-select-option-active': index === activeIndex, 'expense-select-option-selected': isSelected(option.value) }"
                      :aria-selected="isSelected(option.value)" :disabled="option.disabled"
                      @mouseenter="activeIndex = index" @focus="activeIndex = index" @keydown="handleKeydown" @click="selectOption(option)">
                      <span><slot name="option" :option="option">{{ option.label }}</slot></span>
                      <Check v-if="isSelected(option.value)" class="expense-select-check" aria-hidden="true" />
                    </button>
                  </template>
                  <section v-for="group in visibleGroups" :id="group.id" :key="group.id" role="group" :aria-labelledby="`${group.id}-${activeGroupOnly ? 'nav' : 'heading'}`">
                    <h3 v-if="!activeGroupOnly" :id="`${group.id}-heading`">{{ group.label }}</h3>
                    <div v-if="group.subgroups" class="expense-classification-groups">
                      <div v-for="subgroup in group.subgroups" :key="subgroup.label" class="expense-classification-subgroup"
                        :class="{ 'expense-classification-subgroup-full': subgroup.values.length >= 3 }" role="group" :aria-label="subgroup.label">
                        <div class="expense-classification-content">
                          <h4>{{ subgroup.label }}</h4>
                          <div v-if="subgroup.options.length" class="expense-grouped-options">
                            <button v-for="option in subgroup.options" :id="`${listboxId}-option-${option.index}`" :key="option.key" type="button" role="option"
                              :aria-selected="isSelected(option.value)" :disabled="option.disabled" :class="{ 'is-active': option.index === activeIndex }"
                              @mouseenter="activeIndex = option.index" @focus="activeIndex = option.index" @keydown="handleKeydown" @click="selectOption(option)">
                              <slot name="option" :option="option">{{ option.label }}</slot><Check v-if="isSelected(option.value)" class="h-3.5 w-3.5 shrink-0 text-blue-600" />
                            </button>
                          </div>
                        </div>
                      </div>
                    </div>
                    <div v-else class="expense-grouped-options">
                      <button v-for="option in group.options" :id="`${listboxId}-option-${option.index}`" :key="option.key" type="button" role="option" :aria-selected="isSelected(option.value)" :disabled="option.disabled" :class="{ 'is-active': option.index === activeIndex }" @mouseenter="activeIndex = option.index" @focus="activeIndex = option.index" @keydown="handleKeydown" @click="selectOption(option)"><slot name="option" :option="option">{{ option.label }}</slot><Check v-if="isSelected(option.value)" class="h-3.5 w-3.5 shrink-0 text-blue-600" /></button>
                    </div>
                  </section>
                </div>
                <p v-if="!normalizedOptions.length" class="expense-select-empty" role="status">没有匹配的{{ groupedLabel }}</p>
              </div>
            </div>
            <div v-if="clearLabel || multiple" class="expense-grouped-actions">
              <button v-if="clearLabel" type="button" @click="clearSelection">{{ clearLabel }}</button>
              <button v-if="multiple" type="button" @click="closeMenu({ focus: true })">完成选择</button>
            </div>
          </template>
          <template v-else>
          <button
            v-for="(option, index) in normalizedOptions"
            :id="`${listboxId}-option-${index}`"
            :key="option.key"
            type="button"
            class="expense-select-option"
            :class="{ 'expense-select-option-active': index === activeIndex, 'expense-select-option-selected': isSelected(option.value) }"
            role="option"
            :aria-selected="isSelected(option.value)"
            :disabled="option.disabled"
            @mouseenter="activeIndex = index"
            @click="selectOption(option)"
          >
            <span><slot name="option" :option="option">{{ option.label }}</slot></span><Check v-if="isSelected(option.value)" class="expense-select-check" aria-hidden="true" />
          </button>
          <p v-if="!normalizedOptions.length" class="expense-select-empty">暂无可选项</p>
          </template>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

<style scoped>
.expense-select { position: relative; width: 100%; min-width: 0; }
.expense-select-trigger { display: flex; width: 100%; min-width: 0; align-items: center; justify-content: space-between; gap: 8px; border: 1px solid #cbd5e1; border-radius: 8px; padding: 0 10px 0 11px; color: #334155; background: #fff; outline: none; box-shadow: inset 0 1px 0 rgb(255 255 255 / 85%); font-size: 13px; font-weight: 500; letter-spacing: 0; text-align: left; transition: border-color 140ms ease, box-shadow 140ms ease, background-color 140ms ease; }
.expense-select-field .expense-select-trigger { height: 40px; }
.expense-select-table .expense-select-trigger { height: 30px; border-color: #d8e2ee; padding-right: 7px; padding-left: 8px; background: linear-gradient(180deg, #fff, #f8fafc); font-size: 12px; font-weight: 600; }
.expense-select-trigger:hover:not(:disabled) { border-color: #93b4df; background-color: #fbfdff; }
.expense-select-trigger:focus-visible,
.expense-select-open .expense-select-trigger { border-color: #3b82f6; box-shadow: 0 0 0 3px rgb(59 130 246 / 13%); }
.expense-select-value { min-width: 0; flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.expense-select-wrap .expense-select-trigger { height: auto; min-height: 40px; padding-block: 8px; }
.expense-select-table.expense-select-wrap .expense-select-trigger { min-height: 30px; padding-block: 5px; gap: 4px; }
.expense-select-wrap .expense-select-value { overflow: visible; text-overflow: clip; white-space: normal; overflow-wrap: anywhere; line-height: 1.5; }
.expense-select-placeholder { color: #94a3b8; font-weight: 400; }
.expense-select-chevron { width: 15px; height: 15px; flex: none; color: #64748b; transition: transform 150ms ease; }
.expense-select-open .expense-select-chevron { transform: rotate(180deg); }
.expense-select-disabled { opacity: .62; }
.expense-select-disabled .expense-select-trigger { cursor: not-allowed; background: #f1f5f9; }
.expense-select-menu { position: fixed; z-index: 280; overflow-x: hidden; overflow-y: auto; border: 1px solid #d7e0ea; border-radius: 8px; padding: 5px; background: #fff; box-shadow: 0 14px 34px rgb(15 23 42 / 16%), 0 3px 8px rgb(15 23 42 / 8%); }
.expense-select-option { display: flex; width: 100%; min-height: 36px; align-items: center; justify-content: space-between; gap: 12px; border: 0; border-radius: 6px; padding: 7px 9px; color: #475569; background: transparent; font-size: 13px; font-weight: 500; letter-spacing: 0; line-height: 1.35; text-align: left; }
.expense-select-option > span { min-width: 0; overflow-wrap: anywhere; }
.expense-select-option-active { background: #f1f5f9; color: #1e293b; }
.expense-select-option-selected { color: #1d4ed8; background: #eff6ff; font-weight: 650; }
.expense-select-option-active.expense-select-option-selected { background: #dbeafe; }
.expense-select-option:focus-visible { outline: 2px solid #60a5fa; outline-offset: -2px; }
.expense-select-option:disabled { cursor: not-allowed; opacity: .45; }
.expense-select-check { width: 15px; height: 15px; flex: none; color: #2563eb; stroke-width: 2.4; }
.expense-select-empty { margin: 0; padding: 14px 10px; color: #94a3b8; font-size: 12px; text-align: center; }
.expense-grouped-menu { display: flex; flex-direction: column; padding: 0; overflow: hidden; }
.expense-grouped-search { display: flex; align-items: center; gap: 8px; margin: 10px; padding: 8px 10px; border: 1px solid #e2e8f0; border-radius: 6px; background: #f8fafc; }
.expense-grouped-search input { width: 100%; min-width: 0; outline: none; background: transparent; font-size: 13px; }
.expense-grouped-body { display: flex; min-height: 0; flex: 1; overflow: hidden; border-top: 1px solid #e2e8f0; }
.expense-grouped-nav { flex: 0 0 140px; overflow-y: auto; background: #f8fafc; border-right: 1px solid #e2e8f0; padding: 6px; }
.expense-grouped-nav button { display: block; width: 100%; padding: 10px 8px; border-radius: 5px; text-align: left; color: #475569; font-size: 12px; overflow-wrap: anywhere; }
.expense-grouped-nav button:hover, .expense-grouped-nav button[aria-current] { background: #eff6ff; color: #1d4ed8; }
.expense-grouped-content { flex: 1; min-width: 0; overflow-y: auto; padding: 10px 12px; overscroll-behavior: contain; }
.expense-grouped-content section { scroll-margin-top: 8px; margin-bottom: 14px; }
.expense-grouped-content h3 { margin: 0 0 7px; font-size: 13px; font-weight: 600; color: #334155; }
.expense-grouped-options { display: flex; flex-wrap: wrap; gap: 7px; }
.expense-grouped-options button, .expense-grouped-common button { display: inline-flex; align-items: center; gap: 5px; max-width: 100%; padding: 5px 8px; border: 1px solid #e2e8f0; border-radius: 5px; font-size: 12px; text-align: left; white-space: normal; overflow-wrap: anywhere; background: white; }
.expense-grouped-options button:hover, .expense-grouped-options button.is-active, .expense-grouped-options button[aria-selected=true], .expense-grouped-common button:hover { border-color: #93c5fd; background: #eff6ff; }
.expense-grouped-options button:focus-visible, .expense-grouped-nav button:focus-visible, .expense-grouped-common button:focus-visible { outline: 2px solid #60a5fa; outline-offset: 1px; }
.expense-classification-subgroup { margin-top: 10px; padding-left: 10px; border-left: 2px solid #e2e8f0; }
.expense-classification-subgroup h4 { margin: 0 0 7px; font-size: 12px; font-weight: 600; color: #475569; }
.expense-classification-subgroup .expense-grouped-options { padding-left: 10px; }
.expense-grouped-common { margin-bottom: 14px; }
.expense-grouped-actions { display: flex; flex-shrink: 0; justify-content: flex-end; border-top: 1px solid #e2e8f0; padding: 6px 10px; }
.expense-grouped-actions button { padding: 5px 8px; border-radius: 5px; color: #1d4ed8; font-size: 12px; }
.expense-grouped-actions button:hover { background: #eff6ff; }
.expense-select-menu-enter-active,
.expense-select-menu-leave-active { transition: opacity 110ms ease, transform 110ms ease; transform-origin: top center; }
.expense-select-menu-enter-from,
.expense-select-menu-leave-to { opacity: 0; transform: translateY(-3px) scale(.985); }
@media (min-width: 768px) {
  .expense-classification-groups { --classification-column-gap: 24px; display: flex; flex-wrap: wrap; align-items: flex-start; gap: 12px var(--classification-column-gap); }
  /* Small subjects share a row; subjects with at least three categories occupy a full row. */
  .expense-classification-groups > .expense-classification-subgroup { flex: 1 1 auto; width: max-content; min-width: min(100%, calc((100% - var(--classification-column-gap) * 2) / 3)); max-width: 100%; margin-top: 0; padding-left: 0; border-left: 0; }
  .expense-classification-groups > .expense-classification-subgroup-full { flex-basis: 100%; width: 100%; }
  .expense-classification-content { width: max-content; max-width: 100%; }
  .expense-classification-content h4 { text-align: left; }
  .expense-classification-subgroup .expense-grouped-options { padding-left: 0; justify-content: flex-start; }
  /* Fill the available label space while reserving room for the selected check. */
  .expense-select-option > span { flex: 1; }
}
@media (max-width: 767px) {
  .expense-select-menu { scrollbar-width: thin; scrollbar-color: #cbd5e1 transparent; }
}
</style>
