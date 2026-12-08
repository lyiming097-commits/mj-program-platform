<script setup>
import { computed, nextTick, ref, useId, watch } from "vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import ExampleDetailEditPicker from "./examples/ExampleDetailEditPicker.vue";
import ExampleDateField from "./examples/ExampleDateField.vue";
import UnsavedChangesDialog from "./UnsavedChangesDialog.vue";

const props = defineProps({
  open: Boolean,
  mode: { type: String, default: "group" },
  displayType: { type: String, default: "label" },
  count: { type: Number, default: 0 },
  skippedCount: { type: Number, default: 0 },
  options: { type: Array, default: () => [] },
  departmentAssignment: Boolean,
  canEditRequiredCompletionDate: { type: Boolean, default: true },
  assignmentHint: { type: String, default: "" },
  busy: Boolean,
  error: { type: String, default: "" },
  blocked: Boolean,
  returnFocus: { type: Object, default: null },
});
const emit = defineEmits(["cancel", "submit", "dirty-change"]);
const id = useId();
const dialog = ref(null);
const name = ref("");
const assignee = ref("");
const clearAssignee = ref(false);
const startEnabled = ref(false);
const endEnabled = ref(false);
const startDate = ref("");
const endDate = ref("");
const discardOpen = ref(false);
const parentKind = computed(() => props.displayType === "task" ? "任务" : "标签");
const title = computed(() => ({ group: `新建父${parentKind.value}`, assignee: "批量设置负责人", dates: "批量设置日期" }[props.mode]));
const dirty = computed(() => props.open && Boolean(name.value || assignee.value || clearAssignee.value
  || startEnabled.value || endEnabled.value || startDate.value || endDate.value));
const valid = computed(() => props.mode === "group" ? Boolean(name.value.trim())
  : props.mode === "assignee" ? clearAssignee.value || Boolean(assignee.value)
    : startEnabled.value || (endEnabled.value && props.canEditRequiredCompletionDate));
watch(dirty, (value) => emit("dirty-change", value));

function requestClose() {
  if (props.busy) return;
  if (dirty.value) discardOpen.value = true;
  else emit("cancel");
}
function submit() {
  if (!valid.value || props.busy || props.blocked) return;
  if (props.mode === "group") emit("submit", { name: name.value.trim() });
  else if (props.mode === "assignee") emit("submit", {
    assigneeUserIds: clearAssignee.value || assignee.value.startsWith("department:")
      ? [] : [assignee.value.replace(/^employee:/, "")],
    ...(props.departmentAssignment || assignee.value.startsWith("department:") ? {
      assigneeDepartmentId: !clearAssignee.value && assignee.value.startsWith("department:")
        ? assignee.value.slice("department:".length) : null,
    } : {}),
  });
  else emit("submit", {
    ...(startEnabled.value ? { startDate: startDate.value || null } : {}),
    ...(endEnabled.value && props.canEditRequiredCompletionDate ? { estimatedCompletionDate: endDate.value || null } : {}),
  });
}
function keydown(event) {
  if (!props.open || discardOpen.value || event.defaultPrevented) return;
  // Search and date menus own their keys until they close.
  if (!dialog.value?.contains(event.target)) return;
  if (event.key === "Escape") {
    if (event.target.closest?.('[role="combobox"][aria-expanded="true"]')) return;
    event.preventDefault();
    event.stopPropagation();
    requestClose();
  } else if (event.key === "Tab") {
    const items = [...dialog.value.querySelectorAll('button:not(:disabled), input:not(:disabled), [tabindex="0"]')]
      .filter((element) => element.getClientRects().length);
    const first = items[0], last = items.at(-1);
    if (event.shiftKey && (document.activeElement === first || !items.includes(document.activeElement))) {
      event.preventDefault(); last?.focus();
    } else if (!event.shiftKey && (document.activeElement === last || !items.includes(document.activeElement))) {
      event.preventDefault(); first?.focus();
    }
  }
}
watch(() => props.open, async (open) => {
  if (open) {
    name.value = ""; assignee.value = ""; clearAssignee.value = false;
    startEnabled.value = false; endEnabled.value = false; startDate.value = ""; endDate.value = "";
    discardOpen.value = false;
    await nextTick();
    dialog.value?.querySelector('input:not(:disabled), button:not(:disabled)')?.focus();
  } else {
    discardOpen.value = false;
    await nextTick();
    if (props.returnFocus?.isConnected) props.returnFocus.focus?.({ preventScroll: true });
  }
}, { immediate: true });
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-[170] flex items-center justify-center bg-slate-950/40 p-4"
      v-backdrop-dismiss="requestClose" data-ai-surface="task.selection.dialog">
      <section ref="dialog" role="dialog" aria-modal="true" :aria-labelledby="`${id}-title`"
        @keydown.capture="keydown"
        :aria-describedby="`${id}-description`" :aria-busy="busy || undefined" tabindex="-1"
        class="flex max-h-[calc(100dvh-32px)] w-[440px] max-w-full flex-col rounded-lg border border-slate-200 bg-white shadow-xl">
        <header class="border-b border-slate-100 px-4 py-3">
          <h2 :id="`${id}-title`" class="text-base font-semibold text-slate-900">{{ title }}</h2>
          <p :id="`${id}-description`" class="mt-1 text-xs leading-5 text-slate-500">
            <template v-if="mode === 'group'">将选中的 {{ count }} 个同级节点归入新{{ parentKind }}，保留顺序及下级。</template>
            <template v-else>修改选中的 {{ count }} 个任务，所有引用同步更新。<span v-if="skippedCount">{{ skippedCount }} 个非任务节点不参与。</span>未选中的下级不变。</template>
          </p>
        </header>
        <form class="flex min-h-0 flex-col" @submit.prevent="submit">
          <div class="space-y-4 overflow-y-auto px-4 py-4">
            <label v-if="mode === 'group'" class="flex flex-col gap-2 text-sm text-slate-600" :for="`${id}-name`">
              <span>{{ displayType === 'task' ? '任务标题' : '标签名称' }}</span>
              <input :id="`${id}-name`" v-model="name" :disabled="busy" autocomplete="off" required data-ai-field="task.selection.group-name"
                class="h-8 w-full rounded-md border border-slate-200 px-2 text-sm text-slate-900 focus:border-blue-400 focus:outline-none focus:ring-2 focus:ring-blue-100" />
            </label>
            <template v-else-if="mode === 'assignee'">
              <p v-if="assignmentHint" class="text-xs leading-5 text-slate-500">{{ assignmentHint }}</p>
              <div class="flex flex-col gap-2 text-sm text-slate-600">
                <label :for="`${id}-assignee`">负责人</label>
                <ExampleDetailEditPicker v-model="assignee" :input-id="`${id}-assignee`" :options="options"
                  :disabled="busy || clearAssignee" aria-label="批量设置负责人" placeholder="请选择分配对象"
                  search-placeholder="搜索名称、ID或拼音" menu-width-class="w-full" :menu-layer="180" />
              </div>
              <label class="flex items-center gap-2 text-sm text-slate-600">
                <input v-model="clearAssignee" type="checkbox" :disabled="busy" />清空负责人
              </label>
            </template>
            <template v-else>
              <div class="space-y-2">
                <label class="flex items-center gap-2 text-sm text-slate-600"><input v-model="startEnabled" type="checkbox" :disabled="busy" />修改开始日期</label>
                <label class="sr-only" :for="`${id}-start`">开始日期</label>
                <ExampleDateField :id="`${id}-start`" v-model="startDate" name="batchStartDate" type="date" :disabled="busy || !startEnabled" />
              </div>
              <div class="space-y-2">
                <label class="flex items-center gap-2 text-sm text-slate-600"><input v-model="endEnabled" type="checkbox" :disabled="busy || !canEditRequiredCompletionDate" />修改要求完成日期</label>
                <label class="sr-only" :for="`${id}-end`">要求完成日期</label>
                <ExampleDateField :id="`${id}-end`" v-model="endDate" name="batchEndDate" type="date" :disabled="busy || !endEnabled || !canEditRequiredCompletionDate" />
                <p v-if="!canEditRequiredCompletionDate" class="text-xs text-slate-500">部分任务的要求完成日期仅发起方可修改，负责人可在详情中申请延期。</p>
              </div>
              <p class="text-xs leading-5 text-slate-500">未勾选的日期保持不变；勾选后留空会清除该日期。</p>
            </template>
            <p v-if="error" class="text-sm text-red-600" role="alert">{{ error }}</p>
          </div>
          <footer class="flex justify-end gap-2 border-t border-slate-100 px-4 py-3">
            <button type="button" class="inline-flex h-8 items-center rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-600 hover:bg-slate-50 focus-visible:outline-blue-500 disabled:opacity-50" :disabled="busy" @click="requestClose">取消</button>
            <button type="submit" class="inline-flex h-8 items-center rounded-md bg-blue-600 px-3 text-sm text-white hover:bg-blue-700 focus-visible:outline-blue-500 disabled:bg-slate-300" :disabled="busy || blocked || !valid" data-ai-action="task.selection.submit">{{ busy ? '保存中' : '保存' }}</button>
          </footer>
        </form>
      </section>
    </div>
  </Teleport>
  <UnsavedChangesDialog :open="discardOpen" @cancel="discardOpen = false" @confirm="discardOpen = false; emit('cancel')" />
</template>
