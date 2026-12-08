<script setup>
import { computed, nextTick, onBeforeUnmount, onBeforeUpdate, onMounted, ref, useId, useSlots, watch } from "vue";
import { ChevronDown, ChevronRight } from "@lucide/vue";
import { useVirtualTable } from "../../composables/useVirtualTable.js";
import { useTablePlaceholder } from "../../composables/useTablePlaceholder.js";
import { useListRangeSelection } from "../../composables/useListRangeSelection.js";
import ProcurementTableFilter from "./ProcurementTableFilter.vue";
import { filterPlaceholder } from "../../domain/table-filter-presentation.js";
const props = defineProps({
  columns: { type: Array, default: () => [] },
  rows: { type: Array, default: () => [] },
  groups: { type: Array, default: null },
  collapsedGroups: { type: Array, default: null },
  rowSpans: { type: Object, default: () => ({}) },
  rowClasses: { type: Object, default: () => ({}) },
  label: { type: String, default: "采购数据表" },
  virtualRows: Boolean,
  virtualEstimate: { type: Number, default: 112 },
  loading: Boolean,
  loadingVariant: { type: String, default: "text" },
  selectable: Boolean,
  selectAllLabel: { type: String, default: "选择当前筛选全部记录" },
  rowSelectionLabel: { type: Function, default: row => `选择 ${row.product || row.name || row.id}` },
  selectionShortcuts: { type: Object, default: null },
  rowClickable: Boolean,
  selected: { type: Array, default: () => [] },
  freeze: { type: Number, default: 0 },
  freezeRight: { type: Number, default: 0 },
  freezeAction: { type: Boolean, default: false },
  resizable: Boolean,
  fitWidth: Boolean,
  simpleEmpty: Boolean,
  emptyText: { type: String, default: "暂无匹配记录" },
  actionLabel: { type: String, default: "" },
  actionWidth: { type: Number, default: 100 },
  headerMenu: Boolean,
  filteredFields: {type:Array,default:()=>[]},
  filterable: Boolean,
  filters: { type: Object, default: () => ({}) },
  filterDefinitions: { type: Object, default: () => ({}) },
});
const emit = defineEmits(["open", "update:selected", "update:collapsedGroups", "resize", "header-menu", "filter", "filter-change", "filter-retry", "filter-blocked"]);
const region = ref(null),
  internalCollapsed = ref(new Set());
const slots = useSlots();
const customBody = ref(Boolean(slots.body));
onBeforeUpdate(() => { customBody.value = Boolean(slots.body); });
const stateKind = computed(() => props.loading ? 'loading' : !props.rows.length && !customBody.value ? 'empty' : '');
const showSkeleton = computed(() => props.loading && props.loadingVariant === "skeleton");
const skeletonRows = ref(6);
let skeletonResizeObserver = null;
function measureSkeletonRows() {
  if (!showSkeleton.value || !region.value) return;
  const header = region.value.querySelector('.pm-table-head');
  const bodyHeight = region.value.clientHeight - (header?.getBoundingClientRect().height || 0);
  const rowHeight = 42;
  skeletonRows.value = Math.max(1, Math.ceil(bodyHeight / rowHeight));
}
const placeholderActive = computed(() => Boolean(stateKind.value) && !showSkeleton.value);
const placeholderAnchor = ref(null);
const placeholderStyle = useTablePlaceholder(region, placeholderAnchor, placeholderActive);
const collapsed = computed(() => props.collapsedGroups === null ? internalCollapsed.value : new Set(props.collapsedGroups));
function setCollapsed(next) {
  if (props.collapsedGroups === null) internalCollapsed.value = next;
  else emit('update:collapsedGroups', [...next]);
}
const virtual = useVirtualTable(props, region);
const tableId = useId();
const renderedRows = group => virtual.enabled ? virtual.entries : group.rows.map((row, index) => ({ row, index, key: row.id }));
const displayGroups = computed(
  () => (props.groups || [{ key: "", label: "", rows: props.rows }]).filter(g => !(g.ancestors || []).some(key => collapsed.value.has(key))),
);
const allRows = computed(() => props.rows);
const selectedIds = computed(() => new Set(props.selected));
const allSelected = computed(
  () =>
    allRows.value.length > 0 &&
    allRows.value.every((r) => selectedIds.value.has(r.id)),
);
const someSelected = computed(
  () =>
    !allSelected.value &&
    allRows.value.some((r) => selectedIds.value.has(r.id)),
);
const span = computed(
  () =>
    props.columns.length +
    Number(props.selectable) +
    Number(Boolean(props.actionLabel)),
);
let stopResize = null,
  drag = null,
  didDrag = false;
function width(column) {
  return Math.max(80, Math.min(600, Number(column.width) || 150));
}
const actionColumnWidth = computed(() => width({ width: props.actionWidth }));
const tableWidth = computed(() => props.columns.reduce((sum, column) => sum + width(column), 0)
  + (props.selectable ? 42 : 0) + (props.actionLabel ? actionColumnWidth.value : 0));
function columnWidth(value) {
  return props.fitWidth ? `${value / tableWidth.value * 100}%` : `${value}px`;
}
function frozen(index, header = false) {
  if (index >= Math.max(0, props.columns.length - props.freezeRight)) {
    return {
      position: "sticky",
      right: `${props.columns.slice(index + 1).reduce((n, c) => n + width(c), 0)
        + (props.actionLabel ? actionColumnWidth.value : 0)}px`,
      zIndex: header ? 13 : 3,
    };
  }
  if (index >= props.freeze) return {};
  return {
    position: "sticky",
    left: `${(props.selectable ? 42 : 0) + props.columns.slice(0, index).reduce((n, c) => n + width(c), 0)}px`,
    zIndex: header ? 12 : 2,
  };
}
function definition(column) {
  return props.filterDefinitions[column.key] || column.filter || (props.filterable ? {
    type: "text",
  } : null);
}
function filterValue(column) {
  return props.filters[column.key] ?? (definition(column)?.multiple ? [] : "");
}
function filterActive(column) {
  const value = filterValue(column);
  if (Array.isArray(value)) return value.some((item) => item !== "" && item !== null && item !== undefined);
  if (value && typeof value === "object") return Object.values(value).some((item) => item !== "" && item !== null && item !== undefined);
  return value !== "" && value !== null && value !== undefined && value !== false;
}
function updateFilter(column, value) {
  if (props.selectable) emit("update:selected", []);
  emit("filter", { key: column.key, value });
}
const selection = useListRangeSelection(
  () => props.selectable && !props.loading
    ? displayGroups.value.filter(group => !collapsed.value.has(group.key)).flatMap(group => group.rows)
    : [],
  {
    selected: row => selectedIds.value.has(row.id),
    apply: changes => {
      const next = new Set(props.selected);
      for (const { row, checked } of changes) checked ? next.add(row.id) : next.delete(row.id);
      emit("update:selected", [...next]);
    },
    reveal: row => virtual.revealRow(row.id),
    scope: () => props.filters,
  },
);
function selectAll(value) {
  selection.reset();
  const next = new Set(props.selected);
  allRows.value.forEach((r) => (value ? next.add(r.id) : next.delete(r.id)));
  emit("update:selected", [...next]);
}
function toggleGroup(key) {
  const next = new Set(collapsed.value);
  if (next.has(key)) next.delete(key);
  else next.add(key);
  setCollapsed(next);
}
async function revealRow(id) {
  const next = new Set(collapsed.value);
  for (const group of props.groups || []) if (group.rows.some(row => row.id === id)) {
    next.delete(group.key);
    (group.ancestors || []).forEach(key => next.delete(key));
  }
  setCollapsed(next);
  await virtual.revealRow(id);
}
defineExpose({ revealRow });
function resize(event, column) {
  if (event.button !== 0) return;
  event.preventDefault();
  stopResize?.();
  const x = event.clientX,
    original = width(column);
  const move = (e) =>
    emit(
      "resize",
      column.key,
      Math.round(Math.max(80, Math.min(600, original + e.clientX - x))),
    );
  const stop = () => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", stop);
    window.removeEventListener("pointercancel", stop);
    stopResize = null;
  };
  stopResize = stop;
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", stop);
  window.addEventListener("pointercancel", stop);
}
function pointerDown(event) {
  didDrag = false;
  if (
    event.pointerType !== "mouse" ||
    event.button !== 0 ||
    event.target.closest(
      "button,a,input,select,textarea,[contenteditable],.pm-resize",
    )
  )
    return;
  drag = {
    x: event.clientX,
    scroll: region.value.scrollLeft,
    id: event.pointerId,
  };
}
function pointerMove(event) {
  if (!drag) return;
  const delta = event.clientX - drag.x;
  if (Math.abs(delta) > 5) {
    didDrag = true;
    region.value.scrollLeft = drag.scroll - delta;
  }
}
function keydown(event) {
  if (
    event.target !== region.value ||
    !["ArrowLeft", "ArrowRight"].includes(event.key)
  )
    return;
  event.preventDefault();
  region.value.scrollLeft += event.key === "ArrowLeft" ? -100 : 100;
}
function intercept(event) {
  if (didDrag) {
    event.preventDefault();
    event.stopPropagation();
    didDrag = false;
  }
}
const rowControl = 'button,a,input,select,textarea,label,summary,[contenteditable],[role="button"],[role="link"],[role="checkbox"],[role="combobox"]';
function openRow(event, row) {
  if (event.defaultPrevented || event.target.closest(rowControl)) return;
  const shortcuts = props.selectionShortcuts || (props.selectable ? selection : null);
  if (shortcuts && (event.shiftKey || event.ctrlKey || event.metaKey)
    && window.matchMedia('(min-width: 768px)').matches) shortcuts.click(row, event, true);
  else if (props.rowClickable) emit('open', row);
}
function rowKeydown(event, row) {
  if (props.selectable && event.target === event.currentTarget) selection.move(row, event);
  if (!props.rowClickable || event.target !== event.currentTarget || event.repeat
    || !['Enter', ' '].includes(event.key)) return;
  event.preventDefault();
  emit('open', row);
}
onBeforeUnmount(() => stopResize?.());
onMounted(() => {
  skeletonResizeObserver = new ResizeObserver(measureSkeletonRows);
  if (region.value) skeletonResizeObserver.observe(region.value);
  watch(showSkeleton, async active => {
    if (active) {
      await nextTick();
      measureSkeletonRows();
    }
  }, { immediate: true });
});
onBeforeUnmount(() => skeletonResizeObserver?.disconnect());
</script>
<template>
  <div
    ref="region"
    class="pm-table-region"
    role="region"
    :aria-label="label"
    tabindex="0"
    @keydown="keydown($event); virtual.keydown($event)"
    @scroll.passive="virtual.measureViewport"
    @focusin="virtual.focus"
    @pointerdown="pointerDown"
    @pointermove="pointerMove"
    @pointerup="drag = null"
    @pointerleave="drag = null"
    @pointercancel="drag = null"
    @click.capture="intercept"
  >
    <div v-if="loadingVariant === 'skeleton'" :id="showSkeleton ? `${tableId}-state` : undefined" class="pm-sr-only" role="status">
      {{ showSkeleton ? '正在加载当前列表…' : '' }}
    </div>
    <div class="pm-sr-only">
      <template v-for="column in columns" :key="column.key">
        <span
          v-if="filterable && definition(column) && definition(column).type !== 'none'"
          :id="`${tableId}-${column.key}-filter-description`"
        >筛选列：{{ column.label }}</span>
      </template>
    </div>
    <table
      class="pm-table"
      :aria-label="label"
      :aria-busy="showSkeleton || undefined"
      :aria-describedby="stateKind ? `${tableId}-state` : undefined"
      :aria-rowcount="virtual.enabled ? rows.length + 1 + Number(filterable) : undefined"
      :style="{
        width: fitWidth ? '100%' : `${tableWidth}px`,
      }"
    >
      <colgroup>
        <col v-if="selectable" :style="{ width: columnWidth(42) }" />
        <col
          v-for="column in columns"
          :key="column.key"
          :style="{ width: columnWidth(width(column)) }"
        />
        <col v-if="actionLabel" :style="{ width: columnWidth(actionColumnWidth) }" />
      </colgroup>
      <thead class="pm-table-head">
        <tr>
          <th v-if="selectable" class="pm-selection-cell pm-selection-sticky" :rowspan="filterable ? 2 : 1" scope="col">
            <input v-if="!loading"
              type="checkbox"
              :aria-label="selectAllLabel"
              :checked="allSelected"
              :indeterminate.prop="someSelected"
              @change="selectAll($event.target.checked)"
            />
          </th>
          <th
            v-for="(column, index) in columns"
            :key="column.key"
            :style="frozen(index, true)"
            :class="{'pm-frozen-boundary': index === freeze - 1,'pm-frozen-right-boundary': freezeRight > 0 && index === Math.max(0, columns.length - freezeRight),'pm-column-filtered':filteredFields.includes(column.key) || filterActive(column)}"
            scope="col"
          >
            <slot name="header" :column="column"><span>{{ column.label }}</span></slot
            ><button
              v-if="headerMenu"
              type="button"
              class="pm-column-menu-button"
              :aria-label="`${column.label}列操作`"
              @click.stop="emit('header-menu', column, $event.currentTarget)"
            >⋯</button
            ><span
              v-if="resizable"
              class="pm-resize"
              role="separator"
              aria-orientation="vertical"
              :aria-label="`调整${column.label}列宽`"
              tabindex="0"
              @pointerdown.stop="resize($event, column)"
              @keydown.left.prevent="
                emit('resize', column.key, width(column) - 10)
              "
              @keydown.right.prevent="
                emit('resize', column.key, width(column) + 10)
              "
            />
          </th>
          <th v-if="actionLabel" :class="{'pm-action-frozen': freezeAction}">{{actionLabel==='查看'?'查看':'操作'}}</th>
        </tr>
        <tr v-if="filterable" class="pm-table-filter-row">
          <th
            v-for="(column, index) in columns"
            :key="column.key"
            :style="frozen(index, true)"
            :class="{'pm-frozen-boundary': index === freeze - 1,'pm-frozen-right-boundary': freezeRight > 0 && index === Math.max(0, columns.length - freezeRight), 'pm-column-filtered': filterActive(column)}"
            scope="col"
          >
            <slot name="filter" :column="column" :definition="definition(column)" :value="filterValue(column)" :active="filterActive(column)">
              <slot :name="`filter-${column.key}`" :column="column" :definition="definition(column)" :value="filterValue(column)" :active="filterActive(column)">
                <ProcurementTableFilter
                  v-if="definition(column) && definition(column).type !== 'none'"
                  :model-value="filterValue(column)"
                  :type="definition(column).type || 'text'"
                  :options="definition(column).options || []"
                  :selected-label="definition(column).selectedLabel"
                  :placeholder="filterPlaceholder(column, definition(column))"
                  :aria-label="definition(column).ariaLabel || '表格列筛选'"
                  :aria-describedby="definition(column).ariaDescribedby || `${tableId}-${column.key}-filter-description`"
                  :multiple="definition(column).multiple"
                  :free-value="definition(column).freeValue"
                  :searchable="definition(column).searchable"
                  :clearable="definition(column).clearable !== false"
                  :disabled="definition(column).disabled"
                  :disabled-reason="definition(column).disabledReason"
                  :loading="definition(column).loading"
                  :error="definition(column).error"
                  :fetch-options="definition(column).fetchOptions"
                  :fetch-key="definition(column).fetchKey"
                  :option-disabled="definition(column).optionDisabled"
                  :option-disabled-reason="definition(column).optionDisabledReason"
                  @update:model-value="updateFilter(column, $event)"
                  @change="emit('filter-change', { key: column.key, value: $event })"
                  @retry="emit('filter-retry', { key: column.key })"
                  @blocked="emit('filter-blocked', { key: column.key, ...$event })"
                />
              </slot>
            </slot>
          </th>
          <th v-if="actionLabel" :class="{'pm-action-frozen': freezeAction}" :aria-hidden="$slots['filter-action'] ? undefined : 'true'">
            <slot name="filter-action" />
          </th>
        </tr>
      </thead>
      <tbody v-if="showSkeleton" class="pm-table-skeleton" aria-busy="true" aria-hidden="true">
        <tr v-for="row in skeletonRows" :key="row">
          <td v-if="selectable" class="pm-selection-cell pm-selection-sticky"><span /></td>
          <td v-for="(column, index) in columns" :key="column.key" :style="frozen(index)"><span /></td>
          <td v-if="actionLabel" :class="{ 'pm-action-frozen': freezeAction }"><span /></td>
        </tr>
      </tbody>
      <tbody v-else-if="loading" aria-busy="true">
        <tr aria-hidden="true"><td :colspan="span" class="pm-table-placeholder-cell"><div class="pm-table-state-space"></div></td></tr>
      </tbody>
      <slot v-else name="body"><tbody>
        <template v-for="group in displayGroups" :key="`${group.label ? 'heading' : 'rows'}:${group.key}`">
          <tr v-if="group.label" class="pm-group-row">
            <td :colspan="span">
              <slot name="group" :group="group" :expanded="!collapsed.has(group.key)" :toggle="() => toggleGroup(group.key)">
              <button
                type="button"
                :aria-expanded="!collapsed.has(group.key)"
                :style="{ paddingLeft: `${12 + (group.depth || 0) * 20}px` }"
                @click="toggleGroup(group.key)"
              >
                <ChevronRight
                  v-if="collapsed.has(group.key)"
                  :size="14"
                /><ChevronDown v-else :size="14" />{{ group.label
                }}<span>{{ group.count ?? group.rows.length }} 条记录</span><span v-if="group.completion!=null">{{group.completion}}% 已完成</span>
              </button>
              </slot>
            </td>
          </tr>
          <template v-if="!collapsed.has(group.key)">
            <template v-for="entry in renderedRows(group)" :key="entry.key">
            <tr v-if="entry.spacer" aria-hidden="true"><td :colspan="span" :style="{ height: `${entry.spacer}px`, padding: 0, border: 0 }"></td></tr>
            <tr v-else v-for="row in [entry.row]" :key="row.id"
              :ref="el => virtual.rowRef(el, row.id)"
              :data-virtual-row-index="virtual.enabled ? entry.index : undefined"
              :aria-rowindex="virtual.enabled ? entry.index + 2 + Number(filterable) : undefined"
              :class="[rowClasses[row.id], { 'pm-row-selected': selectedIds.has(row.id), 'pm-row-clickable': rowClickable }]"
              :tabindex="rowClickable ? 0 : undefined"
              @click="openRow($event, row)"
              @keydown="rowKeydown($event, row)"
            >
              <td
                v-if="selectable"
                class="pm-selection-cell pm-selection-sticky"
              >
                <input
                  v-bind="selection.bind(row)"
                  type="checkbox"
                  :aria-label="rowSelectionLabel(row)"
                  :checked="selectedIds.has(row.id)"
                />
              </td>
              <template v-for="(column, index) in columns" :key="column.key"><td
                v-if="(rowSpans[row.id]?.[column.key] ?? 1) > 0"
                :rowspan="rowSpans[row.id]?.[column.key] || 1"
                :style="frozen(index)"
                :class="{'pm-frozen-boundary': index === freeze - 1,'pm-frozen-right-boundary': freezeRight > 0 && index === Math.max(0, columns.length - freezeRight),'pm-column-filtered':filteredFields.includes(column.key)}"
              >
                <slot
                  name="cell"
                  :row="row"
                  :column="column"
                  :value="row[column.key]"
                  ><span>{{ row.warehouseExact?.[column.key] ?? row[column.key] ?? "—" }}</span></slot
                >
              </td></template>
              <td v-if="actionLabel" :class="{'pm-action-frozen': freezeAction}">
                <slot name="action" :row="row" :label="actionLabel">
                  <button
                    type="button"
                    class="pm-link"
                    :aria-label="`${actionLabel} ${row.product || row.name || row.id}`"
                    @click="emit('open', row)"
                  >
                    {{ actionLabel }}
                  </button>
                </slot>
              </td>
            </tr></template></template>
        </template>
        <tr v-if="!allRows.length" aria-hidden="true">
          <td :colspan="span" class="pm-table-placeholder-cell"><div class="pm-table-state-space"></div></td>
        </tr>
      </tbody></slot>
    </table>
    <div v-if="placeholderActive" ref="placeholderAnchor" class="pm-table-placeholder-anchor">
      <div
        :id="`${tableId}-state`"
        class="pm-table-placeholder"
        :style="placeholderStyle"
        :data-table-state="stateKind"
        role="status"
        aria-atomic="true"
      >
        <div class="pm-table-empty">
          <template v-if="loading">正在加载当前列表…</template>
          <slot v-else name="empty">
            <span v-if="!simpleEmpty" class="pm-empty-symbol" aria-hidden="true">—</span>
            <strong>{{ emptyText }}</strong>
            <span v-if="!simpleEmpty">调整筛选条件后再试</span>
          </slot>
        </div>
      </div>
    </div>
  </div>
</template>
