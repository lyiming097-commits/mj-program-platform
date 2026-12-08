<script setup>
import { formatDevelopmentPeriod } from "./requirement-development-period";
import { projectCycleBadgeStyle } from "./project-cycle.js";

defineProps({
  item: { type: Object, required: true },
  kind: { type: String, default: "requirement" },
  workItemType: { type: String, default: "hardware" },
  requirementLabel: { type: String, default: "硬件需求" },
  productKey: { type: String, default: "" },
  productPath: { type: String, default: "" },
  selected: Boolean,
  manageable: Boolean,
  selectionDisabled: Boolean,
  insertionDisabled: Boolean,
  statusClass: { type: String, default: "" },
});
const emit = defineEmits(["open", "select", "insert"]);
const formatDate = (value) => String(value || "").replace(/-/g, ".");
const linkedCount = (item, type) => (type === "software" ? item.softwareDefectIds : item.requirementIds)?.length || 0;
</script>

<template>
  <article
    :class="kind === 'project' ? ['pd-project-card', { selected }] : ['pd-schedule-requirement', { active: selected }]"
    :data-schedule-record-id="item.id"
    :data-schedule-record-type="kind === 'project' ? 'project' : workItemType === 'software' ? 'softwareDefect' : 'requirement'"
    :data-schedule-work-item-type="workItemType"
    :data-schedule-product-key="productKey"
    tabindex="0"
    @click="emit('open', $event)"
    @keydown.enter.self="emit('open', $event)"
  >
    <template v-if="kind === 'requirement'">
      <label v-if="manageable" class="pd-schedule-checkbox" @click.stop>
        <input type="checkbox" :checked="selected" :disabled="selectionDisabled" :aria-label="`选择${requirementLabel}：${item.title}`" @change="emit('select')" />
      </label>
      <div class="pd-schedule-requirement-main">
        <div class="pd-schedule-requirement-title"><strong>{{ item.title }}</strong></div>
        <p>{{ productPath }} · {{ requirementLabel }}类型：{{ item.requirementType || "未指定类型" }}</p>
        <div class="pd-schedule-tags"><span class="pd-priority" :class="`pd-priority--${String(item.priority || '').toLowerCase()}`" :data-requirement-priority="item.priority || ''">{{ item.priority }}</span><span class="pd-schedule-tag pd-schedule-tag--blue">{{ formatDevelopmentPeriod(item.targetMonth) }}</span><span class="pd-schedule-tag pd-schedule-tag--blue">{{ item.stage }}</span></div>
      </div>
    </template>
    <template v-else>
      <div class="pd-project-card-main">
        <div class="pd-project-card-top"><div class="pd-project-title"><strong>{{ item.name }}</strong><span v-if="item.cycle" class="pd-schedule-tag pd-project-cycle" :style="projectCycleBadgeStyle(item.cycle)" :aria-label="`项目周期：${item.cycle}`">{{ item.cycle }}</span><span class="pd-stage-tag" :class="statusClass">{{ item.status }}</span></div></div>
        <p>{{ item.owner }} · {{ formatDate(item.start) }} 至 {{ formatDate(item.due) || "未定" }} · 已关联 {{ linkedCount(item, workItemType) }} 条{{ requirementLabel }}</p>
        <div class="pd-progress-line"><span :style="{ width: `${item.progress || 0}%` }" /></div>
      </div>
      <div v-if="manageable" class="pd-project-actions" @click.stop><button type="button" class="pd-primary-button" :disabled="insertionDisabled" @click="emit('insert')">插入此项目</button></div>
    </template>
  </article>
</template>

<style scoped>
.pd-schedule-requirement { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 8px; width: 100%; min-height: 94px; padding: 12px; border: 1px solid #d8e0ea; border-radius: 8px; background: #fff; color: inherit; text-align: left; cursor: pointer; }
.pd-schedule-requirement:hover, .pd-schedule-requirement.active { border-color: #a9c2ff; background: #f6f9ff; }
.pd-schedule-checkbox { display: inline-flex; width: 30px; height: 30px; align-items: center; justify-content: center; margin: -3px 0 0 -4px; cursor: pointer; }
.pd-schedule-checkbox > input { width: 18px; height: 18px; margin: 0; accent-color: #246bfe; cursor: pointer; }
.pd-schedule-requirement-main { min-width: 0; flex: 1; }
.pd-schedule-requirement-title { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.pd-schedule-requirement-main strong { display: block; overflow: hidden; color: #1e293b; font-size: 14px; font-weight: 750; line-height: 20px; text-overflow: ellipsis; white-space: nowrap; }
.pd-schedule-requirement-main p { overflow: hidden; margin: 3px 0 0; color: #687386; font-size: 12px; line-height: 19px; text-overflow: ellipsis; white-space: nowrap; }
.pd-schedule-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 7px; }
.pd-priority { display: inline-flex; min-width: 24px; height: 18px; align-items: center; justify-content: center; border-radius: 3px; font-size: 9px; font-weight: 850; }
.pd-priority--p0 { background: var(--pd-requirement-priority-background, #fef2f2); color: var(--pd-requirement-priority-text, #dc2626); }
.pd-priority--p1 { background: var(--pd-requirement-priority-background, #fff7ed); color: var(--pd-requirement-priority-text, #ea580c); }
.pd-priority--p2 { background: var(--pd-requirement-priority-background, #e9f0ff); color: var(--pd-requirement-priority-text, #1f57c9); }
.pd-priority--p3 { background: var(--pd-requirement-priority-background, #f1f5f9); color: var(--pd-requirement-priority-text, #64748b); }
.pd-schedule-tag, .pd-stage-tag { display: inline-flex; min-height: 22px; align-items: center; border-radius: 999px; padding: 0 8px; font-size: 11px; font-weight: 700; }
.pd-schedule-tag--blue, .pd-stage-tag--blue { background: #e9f0ff; color: #1f57c9; }
.pd-project-cycle { display: none; background: #eef2f6; color: #687386; }
.pd-project-card { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 8px; width: 100%; padding: 12px; border: 1px solid #d8e0ea; border-radius: 8px; background: #fff; color: inherit; text-align: left; cursor: pointer; }
.pd-project-card:hover, .pd-project-card.selected { border-color: #a9c2ff; background: #f7f9ff; }
.pd-project-card-main { display: grid; min-width: 0; gap: 6px; }
.pd-project-title { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.pd-project-card-top strong { display: block; color: #1e293b; font-size: 14px; font-weight: 800; line-height: 20px; overflow-wrap: anywhere; }
.pd-stage-tag--warn { background: #fff3d8; color: #a95f0c; }
.pd-stage-tag--danger { background: #fef2f2; color: #b91c1c; }
.pd-project-card-main > p { margin: 0; color: #687386; font-size: 12px; line-height: 19px; }
.pd-progress-line { height: 6px; margin-top: 2px; border-radius: 999px; background: #e7edf5; }
.pd-progress-line > span { display: block; height: 100%; border-radius: inherit; background: #246bfe; }
.pd-project-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.pd-primary-button { display: inline-flex; min-height: 34px; align-items: center; justify-content: center; gap: 6px; border: 1px solid #2563eb; border-radius: 6px; background: #2563eb; padding: 0 12px; color: #fff; box-shadow: 0 3px 8px rgb(37 99 235 / 18%); cursor: pointer; font-size: 12px; font-weight: 750; white-space: nowrap; }
.pd-primary-button:hover { border-color: #1d4ed8; background: #1d4ed8; }
.pd-primary-button:disabled { border-color: #a9c2ff; background: #9dbbff; box-shadow: none; cursor: not-allowed; }
.pd-schedule-requirement:focus-visible, .pd-project-card:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
@container pd-schedule-column (max-width: 590px) {
  .pd-project-card { grid-template-columns: minmax(0, 1fr); }
  .pd-project-actions { justify-content: flex-start; }
}
.pd-project-cycle { display: inline-flex; }
.pd-project-card { grid-template-columns: minmax(0, 1fr) auto; row-gap: 6px; }
.pd-project-card-main { display: contents; }
.pd-project-card-top { grid-column: 1; grid-row: 1; min-width: 0; }
.pd-project-card-main > p { grid-column: 1; grid-row: 2; min-width: 0; overflow-wrap: anywhere; }
.pd-project-actions { grid-column: 2; grid-row: 1 / span 2; justify-content: flex-end; }
.pd-progress-line { grid-column: 1 / -1; grid-row: 3; }
</style>
