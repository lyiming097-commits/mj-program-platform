<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { Search, X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { matchesDirectorySearchKeyword } from "@platform-ui/directory-search.js";
import DevManagementLayerTransition from "./DevManagementLayerTransition.vue";

const props = defineProps({
  open: Boolean, disabled: Boolean,
  employees: { type: Array, default: () => [] },
  selected: { type: Array, default: () => [] },
  label: { type: String, default: "添加人员" },
  zIndex: { type: [Number, String], default: 170 },
});
const emit = defineEmits(["toggle", "close"]);
const panel = ref(null);
const input = ref(null);
const keyword = ref("");
const titleId = useId();
let previousFocus = null;
const rows = computed(() => props.employees.map((employee, index) => {
  const id = String(employee.userId ?? employee.id);
  return { ...employee, id, index, selected: props.selected.includes(id),
    meta: (employee.departments || []).map(department => department.name).filter(Boolean).join(" / ") || "未分配部门" };
}).filter(employee => matchesDirectorySearchKeyword(keyword.value, {
  names: [employee.name, ...(employee.departments || []).map(item => item.name)],
  ids: [employee.id, ...(employee.departments || []).map(item => item.deptId ?? item.id)],
  pinyin: [employee.pinyin, ...(employee.departments || []).map(item => item.pinyin)],
  pinyinInitials: [employee.pinyinInitials, ...(employee.departments || []).map(item => item.pinyinInitials)],
})).sort((left, right) => Number(right.selected) - Number(left.selected)
  || left.name.localeCompare(right.name, "zh-Hans-CN") || left.index - right.index));
function close() { if (!props.disabled) emit("close"); }
function toggle(employee) { if (!props.disabled) emit("toggle", employee); }
function keydown(event) {
  if (!props.open) return;
  if (event.key === "Escape") { event.preventDefault(); event.stopImmediatePropagation(); close(); }
  if (event.key === "Enter" && event.target === input.value && rows.value.length) {
    event.preventDefault(); toggle(rows.value[0]);
  }
  if (event.key === "Tab") {
    const controls = [...(panel.value?.querySelectorAll("button:not([disabled]), input:not([disabled])") || [])];
    const first = controls[0] || panel.value;
    const last = controls.at(-1) || panel.value;
    if (event.shiftKey && (document.activeElement === first || !panel.value?.contains(document.activeElement))) {
      event.preventDefault(); last?.focus();
    } else if (!event.shiftKey && (document.activeElement === last || !panel.value?.contains(document.activeElement))) {
      event.preventDefault(); first?.focus();
    }
  }
}
watch(() => props.open, async open => {
  if (open) {
    previousFocus = document.activeElement;
    keyword.value = "";
    window.addEventListener("keydown", keydown, true);
    await nextTick(); input.value?.focus();
  } else window.removeEventListener("keydown", keydown, true);
}, { immediate: true });
function restoreFocus() {
  if (!document.querySelector('[role="alertdialog"][aria-modal="true"]')) {
    if (previousFocus?.isConnected && previousFocus.getClientRects().length) previousFocus.focus();
    else document.querySelector('.permission-page button[aria-pressed="true"]')?.focus();
  }
  previousFocus = null;
}
onBeforeUnmount(() => { window.removeEventListener("keydown", keydown, true); });
</script>

<template>
  <Teleport to="body">
    <DevManagementLayerTransition kind="dialog" @after-leave="restoreFocus">
      <div v-if="open" v-backdrop-dismiss="close" class="dev-management-modal-layer fixed inset-0 flex items-center justify-center bg-slate-950/40 p-4" :style="{ zIndex }">
        <div ref="panel" class="permission-picker flex h-[560px] w-[560px] max-h-[calc(100dvh-32px)] max-w-[calc(var(--platform-layout-width)-32px)] flex-col overflow-hidden rounded-md bg-white shadow-xl"
          role="dialog" aria-modal="true" :aria-labelledby="titleId" :aria-busy="disabled" tabindex="-1" data-dev-management-layer-panel @click.stop>
          <div class="flex items-center justify-between gap-3 border-b border-slate-100 px-4 py-4">
            <h2 :id="titleId" class="text-base font-semibold text-slate-900">{{ label }}</h2>
            <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="关闭人员选择" :disabled="disabled" @click="close"><X class="h-5 w-5" /></button>
          </div>
          <div class="border-b border-slate-100 px-4 py-3">
            <div class="flex h-10 items-center gap-2 rounded-md border border-slate-200 bg-white px-3 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100">
              <Search class="h-4 w-4 text-slate-400" />
              <input ref="input" v-model.trim="keyword" aria-label="搜索人员" placeholder="搜索姓名、工号或者拼音" :disabled="disabled" class="min-w-0 flex-1 border-0 bg-transparent text-sm text-slate-900 outline-none placeholder:text-slate-400" />
            </div>
          </div>
          <div class="min-h-0 flex-1 overflow-auto p-3">
            <div class="permission-employee-list flex min-h-full flex-col overflow-hidden rounded-md border border-slate-200">
              <div class="grid shrink-0 grid-cols-[minmax(0,1fr)_minmax(0,200px)] border-b border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-500"><div>人员</div><div class="text-right">部门</div></div>
              <div class="min-h-0 flex-1 overflow-y-auto">
                <label v-for="row in rows" :key="row.id" class="grid min-h-12 cursor-pointer grid-cols-[minmax(0,1fr)_minmax(0,200px)] items-center gap-3 border-b border-slate-100 px-3 py-2.5 last:border-b-0 hover:bg-blue-50/50" :class="row.selected ? 'bg-blue-50 text-blue-700' : 'text-slate-700'">
                  <span class="flex min-w-0 items-center gap-3"><input type="checkbox" class="h-4 w-4 shrink-0 rounded border-slate-300 text-blue-600 focus:ring-blue-500" :checked="row.selected" :disabled="disabled" :aria-label="`选择${row.name}（${row.id}）`" @change="toggle(row)" /><span class="min-w-0 break-words text-sm font-semibold">{{ row.name }}<small class="block font-normal text-slate-400">{{ row.id }}</small></span></span>
                  <span class="break-words text-right text-xs text-slate-400">{{ row.meta }}</span>
                </label>
                <p v-if="!rows.length" class="px-3 py-8 text-center text-sm text-slate-400">无匹配数据</p>
              </div>
            </div>
          </div>
        </div>
      </div>
    </DevManagementLayerTransition>
  </Teleport>
</template>
