<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { Code2, Folder, X } from "@lucide/vue";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import { formatDevelopmentPeriod } from "./requirement-development-period.js";
import { requirementStageToneClass } from "./requirement-stage.js";
import { softwareRequirementKey, isLinkedHardwareRequirement } from "./software-product-archive.js";

const props = defineProps({
  open: Boolean,
  entry: Object,
  batchMode: Boolean,
  selectedIds: { type: Array, default: () => [] },
  disabledIds: { type: Array, default: () => [] },
  busy: Boolean,
  locked: Boolean,
});
const emit = defineEmits(["close", "open-detail", "toggle-selection", "after-leave"]);
const panel = ref(null);
const scroller = ref(null);
const headingId = `${useId()}-title`;
const pathId = `${headingId}-path`;
let scrollTop = 0;
let rowId = null;
let focusVersion = 0;

function requestClose() { if (!props.busy && !props.locked) emit("close"); }
function chooseRow(item, event) {
  if (props.busy || props.locked) return;
  if (props.batchMode && !isLinkedHardwareRequirement(item)) {
    if (!props.disabledIds.includes(Number(item.id))) emit("toggle-selection", item, !props.selectedIds.includes(Number(item.id)));
  } else {
    scrollTop = scroller.value?.scrollTop || 0;
    rowId = item.viewKey || item.id;
    emit("open-detail", item, event);
  }
}
function handleKeydown(event) {
  if (!props.open || props.locked) return;
  if (event.key === "Escape") {
    if (event.target?.closest?.('[role="combobox"][aria-expanded="true"]')) return;
    event.preventDefault();
    event.stopPropagation();
    requestClose();
  }
  if (event.key !== "Tab") return;
  const controls = [...(panel.value?.querySelectorAll('button:not([disabled]), input:not([disabled]), [tabindex="0"]') || [])]
    .filter((element) => element.getClientRects().length && !element.closest('[inert], [aria-hidden="true"]'));
  const first = controls[0] || panel.value;
  const last = controls.at(-1) || panel.value;
  if (event.shiftKey && (document.activeElement === first || !panel.value?.contains(document.activeElement))) {
    event.preventDefault(); last?.focus();
  } else if (!event.shiftKey && (document.activeElement === last || !panel.value?.contains(document.activeElement))) {
    event.preventDefault(); first?.focus();
  }
}
function resetPosition() { scrollTop = 0; rowId = null; }
function focusPanel() { (panel.value?.querySelector('button:not([disabled])') || panel.value)?.focus({ preventScroll: true }); }
watch(() => props.open, async (open) => {
  const version = ++focusVersion;
  if (!open) {
    window.removeEventListener("keydown", handleKeydown);
    return;
  }
  window.addEventListener("keydown", handleKeydown);
  await nextTick();
  if (version !== focusVersion || !props.open) return;
  if (scroller.value) scroller.value.scrollTop = scrollTop;
  const row = [...(panel.value?.querySelectorAll('[data-partition-requirement-id]') || [])]
    .find((element) => String(element.dataset.partitionRequirementId) === String(rowId));
  (row?.querySelector('button:not([disabled]), input:not([disabled])') || panel.value?.querySelector('button:not([disabled])') || panel.value)?.focus({ preventScroll: true });
});
onBeforeUnmount(() => {
  focusVersion += 1;
  window.removeEventListener("keydown", handleKeydown);
});
defineExpose({ resetPosition, focusPanel });
</script>

<template>
  <Teleport to="body">
    <DevManagementLayerTransition kind="dialog" @after-leave="emit('after-leave')">
      <div v-if="open" class="partition-list-layer" v-backdrop-dismiss="requestClose" :inert="locked || undefined">
        <section id="software-defect-partition-dialog" ref="panel" class="partition-list-dialog" role="dialog" aria-modal="true"
          :aria-labelledby="headingId" :aria-describedby="pathId" :aria-busy="busy" tabindex="-1"
          data-dev-management-layer-panel @click.stop>
          <header class="partition-list-header">
            <span class="partition-list-icon"><component :is="entry?.kind === 'directory' ? Folder : Code2" :size="22" aria-hidden="true" /></span>
            <div class="partition-list-heading">
              <h2 :id="headingId">{{ entry?.name }}<span v-if="entry?.kind === 'directory'"> · 目录关联需求</span></h2>
              <span v-if="entry?.kind === 'product' && entry?.model" class="partition-list-model">{{ entry.model }}</span>
              <p :id="pathId">{{ entry?.path }}</p>
            </div>
            <button type="button" class="partition-list-close" aria-label="关闭软件需求列表" :disabled="busy || locked" @click="requestClose"><X :size="18" aria-hidden="true" /></button>
          </header>
          <slot name="toolbar" />
          <div ref="scroller" class="partition-list-body">
            <div class="partition-list-total"><h3>{{ entry?.archiveRequirementCount ? '软件需求与关联产品档案需求' : '关联软件需求' }}</h3><span>{{ entry?.items.length || 0 }} 条</span></div>
            <table v-if="entry?.items.length" class="partition-requirements-table" :aria-label="entry?.archiveRequirementCount ? '软件与关联产品档案需求列表' : '关联软件需求列表'">
              <colgroup><col v-if="batchMode" class="selection-column"><col><col class="stage-column"><col class="priority-column"><col class="owner-column"><col class="month-column"></colgroup>
              <thead><tr><th v-if="batchMode" scope="col">选择</th><th scope="col">{{ entry?.archiveRequirementCount ? '需求名称' : '软件需求名称' }}</th><th scope="col">阶段</th><th scope="col">优先级</th><th scope="col" class="owner-column">负责人</th><th scope="col">执行月份</th></tr></thead>
              <tbody>
                <tr v-for="item in entry.items" :key="softwareRequirementKey(item)" :data-partition-requirement-id="item.viewKey || item.id" :class="{ 'is-selected': !isLinkedHardwareRequirement(item) && batchMode && selectedIds.includes(Number(item.id)) }" @click="chooseRow(item, $event)">
                  <td v-if="batchMode">
                    <label v-if="!isLinkedHardwareRequirement(item)" class="partition-list-selection" @click.stop>
                      <input type="checkbox" :checked="selectedIds.includes(Number(item.id))" :disabled="busy || locked || disabledIds.includes(Number(item.id))"
                        :aria-label="`选择软件需求：${item.title}`" @change="emit('toggle-selection', item, $event.target.checked)">
                    </label>
                  </td>
                  <th scope="row"><button type="button" class="partition-requirement-title" :disabled="busy || locked || (!isLinkedHardwareRequirement(item) && batchMode && disabledIds.includes(Number(item.id)))"
                    :aria-label="`${item.isLinkedArchiveRequirement ? '查看关联产品档案需求' : batchMode ? '选择软件需求' : '查看软件需求'}：${item.title}`" @click.stop="chooseRow(item, $event)">{{ item.title }}</button>
                    <small v-if="item.isLinkedArchiveRequirement" class="partition-archive-source">关联产品档案需求 · {{ item.archivePath }}</small></th>
                  <td><span class="partition-stage" :class="requirementStageToneClass(item.stage)" :data-requirement-stage="item.stage || ''">{{ item.stage || '未指定' }}</span></td>
                  <td>{{ item.priority || '未指定' }}</td><td class="owner-column">{{ item.owner || '未指定' }}</td><td>{{ formatDevelopmentPeriod(item.targetMonth) || '未排期' }}</td>
                </tr>
              </tbody>
            </table>
            <p v-else class="partition-list-empty">暂无关联软件需求</p>
          </div>
          <footer class="partition-list-footer"><span>{{ batchMode ? '点击软件需求可切换选择，关闭列表后保留跨产品勾选。' : '点击软件需求名称查看详情。' }}</span><button type="button" :disabled="busy || locked" @click="requestClose">关闭</button></footer>
        </section>
      </div>
    </DevManagementLayerTransition>
  </Teleport>
</template>

<style scoped>
.partition-archive-source { display: block; margin-top: 4px; color: var(--mj-text-muted, #64748b); font-size: 12px; font-weight: 400; line-height: 18px; overflow-wrap: anywhere; }
.partition-list-layer { --list-border: #e2e8f0; --list-muted: #64748b; position: fixed; inset: 0; z-index: 1200; display: flex; align-items: center; justify-content: center; padding: 32px; background: rgb(15 23 42 / 28%); }
.partition-list-dialog { display: flex; flex-direction: column; width: min(820px, calc(var(--platform-layout-width, 100vw) - 32px)); max-height: calc(100dvh - 64px); min-height: 0; overflow: hidden; border: 1px solid var(--list-border); border-radius: 12px; background: #fff; color: #0f172a; box-shadow: 0 24px 80px rgb(15 23 42 / 20%); }
.partition-list-dialog:focus { outline: 0; }
.partition-list-header { display: flex; align-items: flex-start; gap: 12px; flex-shrink: 0; padding: 18px 20px; border-bottom: 1px solid var(--list-border); }
.partition-list-icon { display: grid; place-items: center; flex-shrink: 0; width: 40px; height: 40px; border-radius: 8px; background: #eff6ff; color: #2563eb; }
.partition-list-heading { min-width: 0; }
.partition-list-heading h2 { margin: 0; font-size: 17px; font-weight: 650; line-height: 24px; overflow-wrap: anywhere; }
.partition-list-heading p { margin: 4px 0 0; color: var(--list-muted); font-size: 12px; line-height: 18px; overflow-wrap: anywhere; }
.partition-list-model { color: var(--list-muted); font-size: 12px; line-height: 20px; }
.partition-list-close { display: grid; place-items: center; flex-shrink: 0; width: 32px; height: 32px; margin-left: auto; border: 0; border-radius: 6px; background: transparent; color: var(--list-muted); cursor: pointer; }
.partition-list-close:hover:not(:disabled) { background: #f8fafc; color: #0f172a; }
.partition-list-body { min-height: 0; overflow: auto; overscroll-behavior: contain; padding: 18px 20px 20px; }
.partition-list-total { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; }
.partition-list-total h3 { margin: 0; font-size: 13px; font-weight: 600; }
.partition-list-total span { color: var(--list-muted); font-size: 12px; }
.partition-requirements-table { width: 100%; table-layout: fixed; border-collapse: collapse; text-align: left; }
.partition-requirements-table th, .partition-requirements-table td { padding: 10px 12px; border-bottom: 1px solid #e5edf6; vertical-align: middle; font-size: 13px; line-height: 20px; overflow-wrap: anywhere; }
.partition-requirements-table thead th { background: #f8fafc; color: var(--list-muted); font-size: 12px; font-weight: 500; }
.partition-requirements-table tbody tr:hover { background: #f8fafc; }
.partition-requirements-table tbody tr.is-selected { background: #eff6ff; }
.stage-column { width: 86px; }.priority-column { width: 70px; }.owner-column { width: 92px; }.month-column { width: 108px; }.selection-column { width: 48px; }
.partition-requirement-title { border: 0; padding: 0; background: transparent; color: #2563eb; font: inherit; font-weight: 500; text-align: left; overflow-wrap: anywhere; cursor: pointer; }
.partition-stage { display: inline-block; border-radius: 4px; border-color: var(--pd-requirement-stage-border, transparent); padding: 0 6px; background: var(--pd-requirement-stage-background, #f1f5f9); color: var(--pd-requirement-stage-text, #475569); font-size: 12px; line-height: 22px; white-space: nowrap; }
.partition-stage.is-scheduled { color: var(--pd-requirement-stage-text, #2563eb); background: var(--pd-requirement-stage-background, #eff6ff); }
.partition-stage.is-progress, .partition-stage.is-done { color: var(--pd-requirement-stage-text, #047857); background: var(--pd-requirement-stage-background, #ecfdf5); }
.partition-stage.is-review, .partition-stage.is-paused { color: var(--pd-requirement-stage-text, #b45309); background: var(--pd-requirement-stage-background, #fffbeb); }
.partition-list-selection { display: inline-flex; width: 30px; height: 30px; align-items: center; justify-content: center; background: transparent; cursor: pointer; }
.partition-list-selection input { width: 18px; height: 18px; margin: 0; accent-color: #246bfe; }
.partition-list-empty { padding: 30px 0; text-align: center; color: var(--list-muted); font-size: 14px; }
.partition-list-footer { display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-shrink: 0; border-top: 1px solid var(--list-border); padding: 12px 20px; }
.partition-list-footer span { color: var(--list-muted); font-size: 12px; line-height: 18px; }
.partition-list-footer button { min-height: 36px; min-width: 76px; border: 1px solid var(--list-border); border-radius: 8px; padding: 0 18px; background: #fff; color: #475569; cursor: pointer; }
button:disabled, input:disabled { cursor: not-allowed; opacity: .55; }
button:focus-visible, input:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.partition-requirements-table .owner-column { display: none; }
</style>
