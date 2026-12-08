<script setup>
import { ChevronDown, ChevronRight } from "@lucide/vue";

defineOptions({ name: "DepartmentTreeBranch" });

const props = defineProps({
  department: { type: Object, required: true },
  expandedIds: { type: Object, required: true },
  selectedDepartmentId: { type: String, default: "" },
  ruleById: { type: Object, required: true },
  coveredById: { type: Object, required: true },
  blocked: { type: Boolean, default: false },
  forceExpanded: { type: Boolean, default: false },
});

const emit = defineEmits(["toggle", "select", "set-expanded", "update-rule"]);

function isExpanded() {
  return props.forceExpanded || props.expandedIds.has(props.department.id);
}

function updateRule(field, event) {
  emit("update-rule", props.department, field, event.target.checked);
}
</script>

<template>
  <div
    class="system-department-tree-branch"
    :class="{
      'is-selected-branch': selectedDepartmentId === department.id,
      'is-expandable': department.children.length > 0,
      'is-leaf': department.children.length === 0,
    }"
    :style="{ '--department-depth': department.depth }"
  >
    <div
      class="system-department-tree-row"
      :class="{ 'is-active': selectedDepartmentId === department.id }"
      role="treeitem"
      tabindex="0"
      :aria-level="department.depth + 1"
      :aria-selected="selectedDepartmentId === department.id"
      :aria-expanded="department.children.length ? isExpanded() : undefined"
      :data-ai-action="`task.system-departments.select.${department.id}`"
      @click="emit('select', department)"
      @keydown.right.prevent="emit('set-expanded', department, true)"
      @keydown.left.prevent="emit('set-expanded', department, false)"
      @keydown.enter.self.prevent="emit('select', department)"
    >
      <button
        v-if="department.children.length"
        type="button"
        class="system-department-tree-toggle"
        :aria-label="`${isExpanded() ? '收起' : '展开'}${department.name}`"
        @click.stop="emit('toggle', department)"
      >
        <ChevronDown v-if="isExpanded()" :size="14" aria-hidden="true" />
        <ChevronRight v-else :size="14" aria-hidden="true" />
      </button>
      <span v-else class="system-department-tree-toggle-space" aria-hidden="true" />
      <span class="system-department-tree-copy">
        <span class="system-department-tree-name">
          <strong :title="department.pathText">{{ department.name }}</strong>
          <small v-if="!ruleById.has(department.authDepartmentId) && coveredById.has(department.authDepartmentId)"
            :title="`并入 ${coveredById.get(department.authDepartmentId).name}`">并入 {{ coveredById.get(department.authDepartmentId).name }}</small>
          <small v-else-if="department.children.length">{{ department.children.length }} 个下级</small>
        </span>
      </span>
      <span class="system-department-tree-controls">
        <label class="system-department-check is-enabled" @click.stop>
          <input
            type="checkbox"
            :checked="ruleById.has(department.authDepartmentId)"
            :disabled="blocked"
            :aria-label="`${department.name}：启用该系统部门`"
            @change="updateRule('enabled', $event)"
          />启用
        </label>
        <label class="system-department-check is-descendants" @click.stop>
          <input
            type="checkbox"
            :checked="ruleById.get(department.authDepartmentId)?.includeDescendants || false"
            :disabled="blocked || !ruleById.has(department.authDepartmentId)"
            :aria-label="`${department.name}：包含下级系统部门`"
            @change="updateRule('includeDescendants', $event)"
          />含下级
        </label>
      </span>
    </div>
    <div v-if="department.children.length && isExpanded()" class="system-department-tree-children" role="group">
      <DepartmentTreeBranch
        v-for="child in department.children"
        :key="child.id"
        :department="child"
        :expanded-ids="expandedIds"
        :selected-department-id="selectedDepartmentId"
        :rule-by-id="ruleById"
        :covered-by-id="coveredById"
        :blocked="blocked"
        :force-expanded="forceExpanded"
        @toggle="emit('toggle', $event)"
        @select="emit('select', $event)"
        @set-expanded="(department, expanded) => emit('set-expanded', department, expanded)"
        @update-rule="(department, field, checked) => emit('update-rule', department, field, checked)"
      />
    </div>
  </div>
</template>

<style scoped>
.system-department-tree-branch {
  --branch-right-inset: 0px;
  min-width: 0;
  margin: 3px 0;
}
.system-department-tree-branch.is-expandable {
  --branch-right-inset: var(--department-frame-inset);
  border: var(--department-frame-border) solid var(--department-border);
  border-radius: 9px;
  padding: var(--department-frame-padding);
  background: #fff;
}
.system-department-tree-row {
  display: flex;
  width: 100%;
  min-height: 42px;
  align-items: center;
  gap: 4px;
  border: 1px solid transparent;
  border-radius: 6px;
  padding: 5px 7px;
  /* Every ancestor contributes the same frame and child inset. Reserve one
     common gutter so both control columns share the tree's right edge. */
  padding-right: calc(var(--department-control-gutter) - var(--department-depth) * var(--department-level-inset) - var(--branch-right-inset));
  color: #334155;
  text-align: left;
}
.is-expandable > .system-department-tree-row { background: var(--department-soft); }
.is-leaf > .system-department-tree-row { min-height: 38px; }
.system-department-tree-row:hover { border-color: var(--department-border); background: var(--department-soft); }
.system-department-tree-row.is-active { border-color: #bfdbfe; background: #eff6ff; color: #1d4ed8; box-shadow: inset 3px 0 0 #2563eb; }
.system-department-tree-toggle,
.system-department-tree-toggle-space { width: 18px; flex: 0 0 18px; }
.system-department-tree-toggle { display: inline-flex; height: 28px; align-items: center; justify-content: center; border: 0; background: transparent; color: inherit; }
.system-department-tree-copy { display: flex; min-width: 0; flex: 1; }
.system-department-tree-name { display: grid; min-width: 0; gap: 2px; }
.system-department-tree-copy strong { overflow: hidden; font-size: 13px; text-overflow: ellipsis; white-space: nowrap; }
.system-department-tree-copy small { overflow: hidden; color: #94a3b8; font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.system-department-tree-controls { display: grid; flex: 0 0 128px; grid-template-columns: 58px 66px; gap: 4px; align-items: center; }
.system-department-check { display: inline-flex; height: 26px; align-items: center; justify-content: center; gap: 3px; border: 1px solid var(--department-border); border-radius: 5px; background: #fff; color: var(--department-muted); white-space: nowrap; font-size: 11px; }
.system-department-check.is-enabled { background: var(--department-soft); }
.system-department-check.is-descendants { border-color: #fde68a; background: #fffbeb; color: #92400e; }
.system-department-check:has(input:checked) { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; font-weight: 600; }
.system-department-check.is-descendants:has(input:checked) { border-color: #fcd34d; background: #fef3c7; color: #92400e; }
.system-department-check input { width: 13px; height: 13px; margin: 0; accent-color: #2563eb; }
.system-department-tree-children { margin: 4px var(--department-children-right-inset) 1px 14px; border-left: 1px solid #edf1f6; padding-left: 8px; }
</style>
