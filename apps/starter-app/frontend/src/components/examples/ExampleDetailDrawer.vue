<script setup>
import { computed } from "vue";
import {
  CalendarDays,
  Clock3,
  FileText,
  Hash,
  History,
  ListChecks,
  Pencil,
  RotateCcw,
  Save,
  Tags,
  Trash2,
  X,
  XCircle,
} from "@lucide/vue";
import { PlatformDetailDrawer } from "@platform-ui";

import ExampleDetailEditPicker from "@/components/examples/ExampleDetailEditPicker.vue";

const props = defineProps({
  suspended: { type: Boolean, default: false },
  row: { type: Object, default: null },
  rowNumber: { type: Number, default: 0 },
  recycleMode: { type: Boolean, default: false },
  editing: { type: Boolean, default: false },
  creating: { type: Boolean, default: false },
  saving: { type: Boolean, default: false },
  deleting: { type: Boolean, default: false },
  restoring: { type: Boolean, default: false },
  operationError: { type: String, default: "" },
  editDraft: { type: Object, default: () => ({}) },
  fieldErrors: { type: Object, default: () => ({}) },
  searchableChoices: { type: Array, default: () => [] },
  singleChoices: { type: Array, default: () => [] },
  multiChoices: { type: Array, default: () => [] },
});

const emit = defineEmits([
  "cancel-edit",
  "close",
  "delete",
  "edit",
  "history",
  "restore",
  "save",
  "set-draft",
]);

const title = computed(() => (
  props.creating
    ? "新增示例记录"
    : props.editing
    ? "编辑示例记录"
    : "示例详情"
));

const searchableDraft = computed({
  get: () => String(props.editDraft.searchableChoice || ""),
  set: (value) => setDraft("searchableChoice", value),
});

const singleDraft = computed({
  get: () => String(props.editDraft.singleChoice || ""),
  set: (value) => setDraft("singleChoice", value),
});

const multiDraft = computed({
  get: () => normalizedStrings(props.editDraft.multiChoices),
  set: (value) => setDraft("multiChoices", normalizedStrings(value)),
});

const dateDraft = computed({
  get: () => String(props.editDraft.dateField || ""),
  set: (value) => setDraft("dateField", value),
});

const recordFields = computed(() => [
  { label: "记录编号", value: props.creating ? "待保存" : props.row?.id ? `#${props.row.id}` : "-" },
  { label: "当前序号", value: props.creating ? "新增" : props.rowNumber ? String(props.rowNumber) : "-" },
  { label: "创建时间", value: formatDateTime(props.row?.createdAt) },
  { label: "更新时间", value: formatDateTime(props.row?.updatedAt) },
]);

function normalizedStrings(value) {
  return [...new Set((Array.isArray(value) ? value : [])
    .map((item) => String(item || "").trim())
    .filter(Boolean))];
}

function formatDateTime(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "-";
  const pad = (number) => String(number).padStart(2, "0");
  return [
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`,
    `${pad(date.getHours())}:${pad(date.getMinutes())}`,
  ].join(" ");
}

function singleChoiceClass(value) {
  if (value === "启用") return "bg-emerald-50 text-emerald-700 border-emerald-100";
  if (value === "停用") return "bg-slate-100 text-slate-600 border-slate-200";
  return "bg-amber-50 text-amber-700 border-amber-100";
}

function multiChoiceClass(value) {
  if (value === "重点") return "bg-rose-50 text-rose-700 border-rose-100";
  if (value === "已完成") return "bg-emerald-50 text-emerald-700 border-emerald-100";
  if (value === "进行中") return "bg-blue-50 text-blue-700 border-blue-100";
  return "bg-slate-100 text-slate-600 border-slate-200";
}

function setDraft(key, value) {
  emit("set-draft", { key, value });
}

function close() {
  emit("close");
}

</script>

<template>
  <PlatformDetailDrawer
    :open="Boolean(row)"
    :suspended="suspended"
    labelled-by="starter-example-detail-title"
    @close="close"
  >
        <div class="z-10 flex shrink-0 items-start justify-between gap-4 border-b border-gray-100 bg-white px-6 py-5 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
          <div class="flex min-w-0 items-center gap-3">
            <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-blue-100/50 bg-blue-50 shadow-sm">
              <FileText class="h-5 w-5 text-blue-600" />
            </div>
            <div class="min-w-0">
              <h2 id="starter-example-detail-title" class="line-clamp-1 text-[16px] font-bold leading-tight text-gray-900" :title="title">{{ title }}</h2>
              <div class="mt-1 flex flex-wrap items-center gap-1.5">
                <span v-if="editing" class="rounded-md border border-blue-100 bg-blue-50 px-2 py-0.5 text-[11px] font-bold text-blue-600">
                  {{ editDraft.singleChoice || "-" }}
                </span>
                <span class="rounded-md border border-gray-200 bg-gray-50 px-2 py-0.5 text-[11px] font-semibold text-gray-500">
                  {{ creating ? "待保存" : `记录 #${row.id}` }}
                </span>
                <span v-if="creating" class="rounded-md border border-emerald-100 bg-emerald-50 px-2 py-0.5 text-[11px] font-bold text-emerald-600">
                  新增
                </span>
                <span v-else-if="recycleMode" class="rounded-md border border-red-100 bg-red-50 px-2 py-0.5 text-[11px] font-bold text-red-600">
                  回收站
                </span>
              </div>
            </div>
          </div>
          <div class="flex shrink-0 items-center gap-1">
            <button
              v-if="!editing"
              type="button"
              class="inline-flex h-8 items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-3 text-xs font-bold text-gray-600 transition-colors hover:bg-gray-50 hover:text-blue-600"
              @click="emit('history')"
            >
              <History class="h-3.5 w-3.5" />
              历史记录
            </button>
            <button type="button" class="-mr-2 rounded-full p-2 text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-700" aria-label="关闭详情" @click="close">
              <X class="h-5 w-5" />
            </button>
          </div>
        </div>

        <div class="flex-1 space-y-5 overflow-y-auto p-6" style="scrollbar-width:none" :inert="saving ? true : undefined">
          <section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
            <div class="mb-5 flex items-center gap-2">
              <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
              <h4 class="text-[13px] font-semibold text-gray-900">记录信息</h4>
            </div>
            <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div v-for="field in recordFields" :key="field.label" class="rounded-md border border-gray-100 bg-gray-50 px-3 py-2">
                <p class="mb-1 text-xs font-medium text-gray-400">{{ field.label }}</p>
                <p class="truncate text-sm font-semibold text-gray-800" :title="field.value">{{ field.value }}</p>
              </div>
            </div>
          </section>

          <section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
            <div class="mb-5 flex items-center gap-2">
              <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
              <h4 class="text-[13px] font-semibold text-gray-900">表格字段</h4>
            </div>
            <div class="grid grid-cols-1 gap-x-8 gap-y-3 sm:grid-cols-2">
              <div class="border-b border-gray-50 py-2">
                <div class="mb-0.5 flex items-center gap-2 text-gray-400">
                  <Hash class="h-3.5 w-3.5" />
                  <p class="text-xs">搜索单选框 <span v-if="editing" class="text-red-500" aria-hidden="true">*</span></p>
                </div>
                <ExampleDetailEditPicker
                  v-if="editing"
                  v-model="searchableDraft"
                  class="max-w-[14rem]"
                  :options="searchableChoices"
                  searchable
                  aria-label="编辑搜索单选框"
                  placeholder="请选择区域"
                  search-placeholder="搜索区域"
                  empty-text="无匹配区域"
                  menu-width-class="w-48"
                  required
                  :invalid="Boolean(fieldErrors.searchableChoice)"
                  :described-by="fieldErrors.searchableChoice ? 'starter-searchable-choice-error' : ''"
                />
                <p v-if="editing && fieldErrors.searchableChoice" id="starter-searchable-choice-error" class="mt-1 text-xs font-medium text-red-500" role="alert">{{ fieldErrors.searchableChoice }}</p>
                <p v-if="!editing" class="min-w-0 truncate text-[15px] font-semibold text-blue-600" :title="row.searchableChoice || '-'">{{ row.searchableChoice || "-" }}</p>
              </div>

              <div class="border-b border-gray-50 py-2">
                <div class="mb-0.5 flex items-center gap-2 text-gray-400">
                  <ListChecks class="h-3.5 w-3.5" />
                  <p class="text-xs">单选框 <span v-if="editing" class="text-red-500" aria-hidden="true">*</span></p>
                </div>
                <ExampleDetailEditPicker
                  v-if="editing"
                  v-model="singleDraft"
                  class="max-w-[12rem]"
                  :options="singleChoices"
                  aria-label="编辑单选框"
                  placeholder="请选择状态"
                  search-placeholder="搜索状态"
                  empty-text="无匹配状态"
                  menu-width-class="w-40"
                  required
                  :invalid="Boolean(fieldErrors.singleChoice)"
                  :described-by="fieldErrors.singleChoice ? 'starter-single-choice-error' : ''"
                />
                <p v-if="editing && fieldErrors.singleChoice" id="starter-single-choice-error" class="mt-1 text-xs font-medium text-red-500" role="alert">{{ fieldErrors.singleChoice }}</p>
                <span v-if="!editing" class="inline-flex min-h-6 items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold leading-4" :class="singleChoiceClass(row.singleChoice)">
                  {{ row.singleChoice || "-" }}
                </span>
              </div>

              <div class="border-b border-gray-50 py-2 sm:col-span-2">
                <div class="mb-0.5 flex items-center gap-2 text-gray-400">
                  <FileText class="h-3.5 w-3.5" />
                  <p class="text-xs">搜索框 <span v-if="editing" class="text-red-500" aria-hidden="true">*</span></p>
                </div>
                <input
                  v-if="editing"
                  :value="editDraft.searchText"
                  class="h-8 w-full rounded-md border bg-white px-2 py-1 text-sm font-semibold text-gray-800 outline-none focus:ring-2"
                  :class="fieldErrors.searchText ? 'border-red-400 focus:border-red-500 focus:ring-red-100' : 'border-gray-200 focus:border-blue-400 focus:ring-blue-100'"
                  aria-label="编辑搜索框"
                  required
                  :aria-invalid="Boolean(fieldErrors.searchText)"
                  :aria-describedby="fieldErrors.searchText ? 'starter-search-text-error' : undefined"
                  placeholder=" "
                  @input="setDraft('searchText', $event.target.value)"
                />
                <p v-if="editing && fieldErrors.searchText" id="starter-search-text-error" class="mt-1 text-xs font-medium text-red-500" role="alert">{{ fieldErrors.searchText }}</p>
                <p v-if="!editing" class="whitespace-pre-wrap break-words text-sm font-medium leading-6 text-gray-700">{{ row.searchText || "-" }}</p>
              </div>

              <div class="border-b border-gray-50 py-2 sm:col-span-2">
                <div class="mb-1.5 flex items-center gap-2 text-gray-400">
                  <Tags class="h-3.5 w-3.5" />
                  <p class="text-xs">多选框 <span v-if="editing" class="text-red-500" aria-hidden="true">*</span></p>
                </div>
                <ExampleDetailEditPicker
                  v-if="editing"
                  v-model="multiDraft"
                  class="w-full"
                  :options="multiChoices"
                  multiple
                  aria-label="编辑多选框"
                  placeholder="请选择标签"
                  search-placeholder="搜索标签"
                  empty-text="无匹配标签"
                  menu-width-class="w-full"
                  required
                  :invalid="Boolean(fieldErrors.multiChoices)"
                  :described-by="fieldErrors.multiChoices ? 'starter-multi-choices-error' : ''"
                />
                <p v-if="editing && fieldErrors.multiChoices" id="starter-multi-choices-error" class="mt-1 text-xs font-medium text-red-500" role="alert">{{ fieldErrors.multiChoices }}</p>
                <div v-if="!editing" class="flex min-h-7 flex-wrap items-center gap-1.5">
                  <span
                    v-for="choice in row.multiChoices"
                    :key="choice"
                    class="inline-flex min-h-6 items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold leading-4"
                    :class="multiChoiceClass(choice)"
                  >
                    {{ choice }}
                  </span>
                  <span v-if="!row.multiChoices?.length" class="text-sm text-gray-400">-</span>
                </div>
              </div>

              <div class="border-b border-gray-50 py-2 sm:col-span-2">
                <div class="mb-0.5 flex items-center gap-2 text-gray-400">
                  <CalendarDays class="h-3.5 w-3.5" />
                  <p class="text-xs">日期字段 <span v-if="editing" class="text-red-500" aria-hidden="true">*</span></p>
                </div>
                <input
                  v-if="editing"
                  v-model="dateDraft"
                  type="date"
                  class="h-8 w-full max-w-[14rem] rounded-md border bg-white px-2 py-1 text-sm font-semibold text-gray-800 outline-none focus:ring-2"
                  :class="fieldErrors.dateField ? 'border-red-400 focus:border-red-500 focus:ring-red-100' : 'border-gray-200 focus:border-blue-400 focus:ring-blue-100'"
                  aria-label="编辑日期字段"
                  required
                  :aria-invalid="Boolean(fieldErrors.dateField)"
                  :aria-describedby="fieldErrors.dateField ? 'starter-date-field-error' : undefined"
                />
                <p v-if="editing && fieldErrors.dateField" id="starter-date-field-error" class="mt-1 text-xs font-medium text-red-500" role="alert">{{ fieldErrors.dateField }}</p>
                <p v-if="!editing" class="font-mono text-[15px] font-semibold text-gray-800">{{ row.dateField || "-" }}</p>
              </div>

              <div class="border-b border-gray-50 py-2 sm:col-span-2">
                <div class="mb-0.5 flex items-center gap-2 text-gray-400">
                  <Clock3 class="h-3.5 w-3.5" />
                  <p class="text-xs">最后更新</p>
                </div>
                <p class="text-[15px] font-semibold text-gray-800">{{ formatDateTime(row.updatedAt) }}</p>
              </div>
            </div>
          </section>
        </div>

        <div v-if="operationError" class="shrink-0 border-t border-red-100 bg-red-50 px-5 py-2 text-center text-xs font-medium text-red-600">
          {{ operationError }}
        </div>
        <div class="flex shrink-0 justify-center border-t border-gray-100 bg-white px-6 py-4">
          <div v-if="recycleMode" class="flex items-center justify-center gap-3">
            <button
              type="button"
              class="flex items-center gap-1.5 rounded-lg bg-blue-600 px-8 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300 disabled:shadow-none"
              :disabled="restoring"
              @click="emit('restore')"
            >
              <RotateCcw class="h-4 w-4" />
              {{ restoring ? "恢复中..." : "恢复" }}
            </button>
          </div>
          <div v-else-if="!editing" class="flex items-center justify-center gap-3">
            <button
              type="button"
              class="flex items-center gap-1.5 rounded-lg border border-red-100 bg-white px-5 py-1.5 text-[13px] font-bold text-red-500 transition-all hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60"
              :disabled="deleting"
              @click="emit('delete')"
            >
              <Trash2 class="h-3.5 w-3.5" />
              {{ deleting ? "删除中..." : "删除" }}
            </button>
            <button
              type="button"
              class="flex items-center gap-1.5 rounded-lg bg-blue-600 px-7 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700"
              @click="emit('edit')"
            >
              <Pencil class="h-3.5 w-3.5" />
              编辑
            </button>
          </div>
          <div v-else class="flex justify-center gap-3">
            <button
              type="button"
              class="flex items-center gap-1.5 rounded-lg bg-blue-600 px-8 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300 disabled:shadow-none"
              :disabled="saving"
              @click="emit('save')"
            >
              <Save class="h-4 w-4" />
              {{ saving ? (creating ? "新增中..." : "保存中...") : (creating ? "新增" : "保存") }}
            </button>
            <button
              type="button"
              class="flex items-center gap-1.5 rounded-lg bg-gray-100 px-7 py-1.5 text-[13px] font-bold text-gray-600 transition-all hover:bg-gray-200 disabled:cursor-not-allowed disabled:opacity-60"
              :disabled="saving"
              @click="emit('cancel-edit')"
            >
              <XCircle class="h-4 w-4" />
              取消
            </button>
          </div>
        </div>
  </PlatformDetailDrawer>
</template>
