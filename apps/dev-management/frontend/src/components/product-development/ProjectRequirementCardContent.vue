<script setup>
import { computed } from "vue";

import {
  requirementCardDescription,
  requirementCardProduct,
  requirementCardProductLabel,
} from "./requirement-card-content";
import { requirementStageToneClass } from "./requirement-stage";

const props = defineProps({
  requirement: { type: Object, required: true },
  catalogProducts: { type: Array, default: () => [] },
  relationLabels: { type: Array, default: () => [] },
  stateLabel: { type: String, default: "" },
  stateTone: { type: String, default: "" },
  showDescription: { type: Boolean, default: false },
  compact: { type: Boolean, default: false },
  kind: { type: String, default: "hardware" },
});

const kindLabel = computed(() => props.kind === "software" ? "软件" : "硬件");
const typeLabel = computed(() => props.kind === "software" ? "软件需求类型" : "硬件需求类型");
const title = computed(() => String(props.requirement?.title || "").trim()
  || (props.kind === "software" ? "未命名软件需求" : "未命名硬件需求"));
const priority = computed(() => String(props.requirement?.priority || "").trim() || "未指定优先级");
const priorityClass = computed(() => {
  const value = String(props.requirement?.priority || "").trim().toLowerCase();
  return ["p0", "p1", "p2", "p3"].includes(value) ? `is-${value}` : "is-unset";
});
const stage = computed(() => String(props.requirement?.stage || "").trim() || "未指定阶段");
const requirementType = computed(() => (
  String(props.requirement?.requirementType || props.requirement?.defectType || "").trim() || "未指定类型"
));
const owner = computed(() => String(props.requirement?.owner || "").trim() || "未指定负责人");
const product = computed(() => requirementCardProduct(props.requirement, props.catalogProducts));
const productLabel = computed(() => requirementCardProductLabel(props.requirement, props.catalogProducts));
const description = computed(() => requirementCardDescription(props.requirement) || "暂无详情");
</script>

<template>
  <span class="pd-project-requirement-card-content" :class="{ 'pd-project-requirement-card-content--compact': compact }">
    <span class="pd-project-requirement-card-head">
      <strong :title="title">{{ title }}</strong>
      <span class="pd-project-requirement-card-tags" :aria-label="`${kindLabel}需求优先级和阶段`">
        <span class="pd-project-requirement-priority" :class="priorityClass" :data-requirement-priority="priority" :title="`优先级：${priority}`">{{ priority }}</span>
        <span class="pd-project-requirement-stage" :class="requirementStageToneClass(stage)" :data-requirement-stage="stage" :title="`${kindLabel}需求阶段：${stage}`">{{ stage }}</span>
      </span>
    </span>
    <span class="pd-project-requirement-card-meta">
      <span><b>{{ typeLabel }}</b><span>{{ requirementType }}</span></span>
      <span class="pd-project-requirement-owner"><b>负责人</b><span>{{ owner }}</span></span>
    </span>
    <span class="pd-project-requirement-card-product">
      <b>{{ productLabel }}</b>
      <span :title="product">{{ product }}</span>
    </span>
    <span v-if="showDescription" class="pd-project-requirement-card-description" :class="{ 'pd-project-requirement-card-description--with-actions': $slots.actions }">
      <b>详情</b>
      <span>{{ description }}</span>
      <slot name="actions" />
    </span>
    <span v-if="$slots.footer || relationLabels.length || stateLabel" class="pd-project-requirement-card-footer">
      <slot name="footer">
        <span v-for="label in relationLabels" :key="label" class="pd-project-requirement-relation">{{ label }}</span>
        <span v-if="stateLabel" class="pd-project-requirement-state" :class="stateTone ? `is-${stateTone}` : ''">{{ stateLabel }}</span>
      </slot>
    </span>
  </span>
</template>

<style scoped>
.pd-project-requirement-card-content {
  display: grid;
  width: 100%;
  min-width: 0;
  gap: 8px;
  letter-spacing: 0;
}

.pd-project-requirement-card-head {
  display: flex;
  min-width: 0;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.pd-project-requirement-card-head > strong {
  min-width: 0;
  flex: 1 1 auto;
  overflow-wrap: anywhere;
  color: #334155;
  font-size: 13px;
  font-weight: 750;
  line-height: 19px;
}

.pd-project-requirement-card-tags,
.pd-project-requirement-card-footer {
  display: flex;
  min-width: 0;
  flex: 0 0 auto;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 5px;
}

.pd-project-requirement-stage,
.pd-project-requirement-relation,
.pd-project-requirement-state {
  display: inline-flex;
  min-height: 20px;
  align-items: center;
  border: 1px solid transparent;
  border-radius: 999px;
  padding: 0 7px;
  font-size: 10px;
  font-weight: 750;
  line-height: 1;
  white-space: nowrap;
}

.pd-project-requirement-priority {
  display: inline-flex;
  width: 30px;
  height: 22px;
  flex: 0 0 30px;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  font-size: 10px;
  font-weight: 850;
  line-height: 1;
  white-space: nowrap;
}

.pd-project-requirement-priority.is-p0 { background: var(--pd-requirement-priority-background, #fef2f2); color: var(--pd-requirement-priority-text, #dc2626); }
.pd-project-requirement-priority.is-p1 { background: var(--pd-requirement-priority-background, #fff7ed); color: var(--pd-requirement-priority-text, #ea580c); }
.pd-project-requirement-priority.is-p2 { background: var(--pd-requirement-priority-background, #e9f0ff); color: var(--pd-requirement-priority-text, #1f57c9); }
.pd-project-requirement-priority.is-p3,
.pd-project-requirement-priority.is-unset { background: var(--pd-requirement-priority-background, #f1f5f9); color: var(--pd-requirement-priority-text, #64748b); }
.pd-project-requirement-stage.is-review { border-color: var(--pd-requirement-stage-border, #fde68a); background: var(--pd-requirement-stage-background, #fffbeb); color: var(--pd-requirement-stage-text, #b45309); }
.pd-project-requirement-stage.is-scheduled { border-color: var(--pd-requirement-stage-border, #bfdbfe); background: var(--pd-requirement-stage-background, #eff6ff); color: var(--pd-requirement-stage-text, #2563eb); }
.pd-project-requirement-stage.is-progress,
.pd-project-requirement-stage.is-done { border-color: var(--pd-requirement-stage-border, #bbf7d0); background: var(--pd-requirement-stage-background, #f0fdf4); color: var(--pd-requirement-stage-text, #15803d); }
.pd-project-requirement-stage.is-paused { border-color: var(--pd-requirement-stage-border, #fecaca); background: var(--pd-requirement-stage-background, #fef2f2); color: var(--pd-requirement-stage-text, #b91c1c); }
.pd-project-requirement-stage.is-cleared { border-color: var(--pd-requirement-stage-border, #cbd5e1); background: var(--pd-requirement-stage-background, #f8fafc); color: var(--pd-requirement-stage-text, #64748b); }

.pd-project-requirement-card-meta {
  display: grid;
  min-width: 0;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 7px 16px;
}

.pd-project-requirement-card-meta > span,
.pd-project-requirement-card-product,
.pd-project-requirement-card-description {
  display: grid;
  min-width: 0;
  grid-template-columns: max-content minmax(0, 1fr);
  align-items: baseline;
  gap: 6px;
}

.pd-project-requirement-card-meta b,
.pd-project-requirement-card-product b,
.pd-project-requirement-card-description b {
  color: #7c8797;
  font-size: 11px;
  font-weight: 650;
  line-height: 17px;
}

.pd-project-requirement-card-meta span span,
.pd-project-requirement-card-product > span,
.pd-project-requirement-card-description > span {
  min-width: 0;
  overflow-wrap: anywhere;
  color: #475569;
  font-size: 11px;
  font-weight: 650;
  line-height: 17px;
}

.pd-project-requirement-card-description > span {
  font-size: 12px;
  font-weight: 400;
  line-height: 18px;
  white-space: pre-wrap;
}

.pd-project-requirement-card-footer { justify-content: flex-start; }
.pd-project-requirement-relation { background: #e9f0ff; color: #1f57c9; }
.pd-project-requirement-state { background: #eef2f6; color: #64748b; }
.pd-project-requirement-state.is-selected { background: #eff6ff; color: #1d4ed8; }
.pd-project-requirement-state.is-historical { background: #fff7ed; color: #a16207; }

.pd-project-requirement-card-meta { grid-template-columns: minmax(0, 1fr); }

.pd-project-requirement-card-meta > .pd-project-requirement-owner { display: none; }

.pd-project-requirement-card-description--with-actions { grid-template-columns: max-content minmax(0, 1fr) max-content; }

.pd-project-requirement-card-content--compact {
    grid-template-columns: var(--pd-project-requirement-columns, minmax(0, 1.5fr) fit-content(12rem) minmax(0, 1fr) max-content max-content);
    grid-template-areas:
      "title meta product tags footer"
      "description description description description description";
    align-items: baseline;
    gap: 6px 16px;
  }

.pd-project-requirement-card-content--compact .pd-project-requirement-card-head { display: contents; }

.pd-project-requirement-card-content--compact .pd-project-requirement-card-head > strong { grid-area: title; }

.pd-project-requirement-card-content--compact .pd-project-requirement-card-tags { grid-area: tags; }

.pd-project-requirement-card-content--compact .pd-project-requirement-card-meta { grid-area: meta; }

.pd-project-requirement-card-content--compact .pd-project-requirement-card-product { grid-area: product; }

.pd-project-requirement-card-content--compact .pd-project-requirement-card-description { grid-area: description; }

.pd-project-requirement-card-content--compact .pd-project-requirement-card-footer { grid-area: footer; align-self: start; }

.pd-project-requirement-card-content--compact .pd-project-requirement-priority.is-unset { width: auto; flex-basis: auto; padding-inline: 6px; }

/* Use the actual card width, not the viewport: the details sidebar also takes space. */

@container project-linked-requirement (max-width: 680px) {
    .pd-project-requirement-card-content--compact {
      grid-template-columns: fit-content(8rem) minmax(0, 1fr) minmax(0, 1fr) max-content;
      column-gap: 12px;
      grid-template-areas:
        "title title tags tags"
        "meta product product footer"
        "description description description description";
    }
  }
</style>
