<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { RotateCcw } from "@lucide/vue";
import { PlatformRichTextEditor } from "@platform-ui";

import { apiGet } from "@/api";
import ExampleActionFeedback from "@/components/examples/ExampleActionFeedback.vue";
import ExampleAttachmentField from "@/components/examples/ExampleAttachmentField.vue";
import ExampleDateField from "@/components/examples/ExampleDateField.vue";
import ExampleDetailEditPicker from "@/components/examples/ExampleDetailEditPicker.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";

const emit = defineEmits(["dirty-change"]);
const resetConfirmOpen = ref(false);

const BUBBLE_OPTIONS = ["选项1", "选项2", "选项3"];
const DEFAULT_VALUES = {
  singleChoice: "",
  multiChoices: [],
  dateTimeField: "",
  dateField: "",
  monthField: "",
  attachments: [],
  dragAttachments: [],
  richText: "",
};

const employees = ref([]);
const employeeLoading = ref(false);
const employeeError = ref("");
const employeeOptions = computed(() => employees.value.map((employee) => ({
  value: employee.userId,
  label: employee.name,
})));
const fields = reactive(cloneDefaults());
const statusMessage = ref("");
const snapshot = ref(JSON.stringify(fields));
const dirty = computed(() => JSON.stringify(fields) !== snapshot.value);
watch(dirty, (value) => emit("dirty-change", value));
onBeforeUnmount(() => emit("dirty-change", false));
defineExpose({ discard: resetFields });

function cloneDefaults() {
  return {
    singleChoice: employeeOptions.value[0]?.value || DEFAULT_VALUES.singleChoice,
    multiChoices: employeeOptions.value.slice(0, 2).map((employee) => employee.value),
    bubbleSingleChoice: BUBBLE_OPTIONS[0],
    bubbleMultiChoices: BUBBLE_OPTIONS.slice(0, 2),
    dateTimeField: DEFAULT_VALUES.dateTimeField,
    dateField: DEFAULT_VALUES.dateField,
    monthField: DEFAULT_VALUES.monthField,
    attachments: [...DEFAULT_VALUES.attachments],
    dragAttachments: [...DEFAULT_VALUES.dragAttachments],
    richText: DEFAULT_VALUES.richText,
  };
}

function resetFields() {
  Object.assign(fields, cloneDefaults());
  snapshot.value = JSON.stringify(fields);
  resetConfirmOpen.value = false;
  statusMessage.value = "已恢复示例值";
}

function markChanged() {
  statusMessage.value = "字段值已更新";
}

function selectBubbleSingle(value) {
  fields.bubbleSingleChoice = value;
  markChanged();
}

function toggleBubbleMulti(value) {
  const next = new Set(fields.bubbleMultiChoices);
  if (next.has(value)) next.delete(value);
  else next.add(value);
  fields.bubbleMultiChoices = [...next];
  markChanged();
}

function normalizeEmployee(item) {
  const userId = String(item?.userId ?? item?.user_id ?? item?.id ?? "").trim();
  const name = String(item?.name ?? item?.rawName ?? userId).trim() || userId;
  return userId && name ? { userId, name } : null;
}

async function loadEmployees() {
  employeeLoading.value = true;
  employeeError.value = "";
  try {
    const data = await apiGet("/api/starter-app/directory/employees");
    employees.value = (Array.isArray(data?.items) ? data.items : [])
      .map(normalizeEmployee)
      .filter(Boolean);
    if (!dirty.value && !fields.singleChoice && employees.value.length) {
      Object.assign(fields, cloneDefaults());
      snapshot.value = JSON.stringify(fields);
    }
  } catch (error) {
    employees.value = [];
    employeeError.value = error instanceof Error ? error.message : "门户人员加载失败";
  } finally {
    employeeLoading.value = false;
  }
}

onMounted(loadEmployees);
</script>

<template>
  <section class="flex min-h-0 flex-1 flex-col overflow-auto bg-[#f8fafc] p-3 sm:p-4">
    <div class="mx-auto w-full max-w-[960px]">
      <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 class="text-base font-bold text-slate-900">示例字段</h2>
          <p class="mt-1 text-sm text-slate-500">基础字段类型示例；修改仅供体验，离开后不会保存。</p>
        </div>
        <button
          type="button"
          class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 text-xs font-semibold text-slate-600 transition-colors hover:border-slate-400 hover:bg-slate-50"
          data-ai-action="example-fields.reset"
          @click="dirty ? resetConfirmOpen = true : resetFields()"
        >
          <RotateCcw class="h-3.5 w-3.5" />
          重置
        </button>
      </div>

      <UnsavedChangesDialog :open="resetConfirmOpen" @cancel="resetConfirmOpen = false" @confirm="resetFields" />
      <form class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm" aria-label="示例字段示例" @submit.prevent>
        <div class="mb-5 flex items-center gap-2">
          <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
          <h3 class="text-[13px] font-semibold text-gray-900">基础字段</h3>
        </div>
        <div class="grid grid-cols-1 gap-x-8 gap-y-3 sm:grid-cols-2">
          <div class="border-b border-gray-50 py-2">
            <div class="mb-0.5">
              <p class="starter-detail-field-label">搜索单选</p>
            </div>
            <ExampleDetailEditPicker
              v-model="fields.singleChoice"
              :options="employeeOptions"
              class="max-w-[14rem]"
              aria-label="示例字段搜索单选"
              :placeholder="employeeLoading ? '正在加载人员...' : '请选择人员'"
              search-placeholder="搜索人员"
              empty-text="暂无门户人员"
              menu-width-class="w-40"
              @change="markChanged"
            />
            <div class="starter-detail-bubble-row mt-2" role="group" aria-label="气泡单选">
              <span class="starter-detail-field-label starter-detail-bubble-label">气泡单选</span>
              <div class="starter-detail-bubble-list">
                <button
                  v-for="option in BUBBLE_OPTIONS"
                  :key="`bubble-single:${option}`"
                  type="button"
                  class="starter-detail-bubble"
                  :class="{ 'is-selected': fields.bubbleSingleChoice === option }"
                  :aria-pressed="fields.bubbleSingleChoice === option"
                  @click="selectBubbleSingle(option)"
                >
                  {{ option }}
                </button>
              </div>
            </div>
          </div>

          <div class="border-b border-gray-50 py-2">
            <div class="mb-0.5">
              <p class="starter-detail-field-label">搜索多选</p>
            </div>
            <ExampleDetailEditPicker
              v-model="fields.multiChoices"
              :options="employeeOptions"
              multiple
              class="w-full"
              aria-label="示例字段搜索多选"
              :placeholder="employeeLoading ? '正在加载人员...' : '请选择人员'"
              search-placeholder="搜索人员"
              empty-text="暂无门户人员"
              menu-width-class="w-full"
              @change="markChanged"
            />
            <div class="starter-detail-bubble-row mt-2" role="group" aria-label="气泡多选">
              <span class="starter-detail-field-label starter-detail-bubble-label">气泡多选</span>
              <div class="starter-detail-bubble-list is-multiple">
                <button
                  v-for="option in BUBBLE_OPTIONS"
                  :key="`bubble-multi:${option}`"
                  type="button"
                  class="starter-detail-bubble"
                  :class="{ 'is-selected': fields.bubbleMultiChoices.includes(option) }"
                  :aria-pressed="fields.bubbleMultiChoices.includes(option)"
                  @click="toggleBubbleMulti(option)"
                >
                  {{ option }}
                </button>
              </div>
            </div>
          </div>

          <div class="grid grid-cols-1 gap-x-8 gap-y-3 border-b border-gray-50 py-2 sm:col-span-2 sm:grid-cols-3">
            <div>
              <label class="starter-detail-field-label mb-0.5 block" for="example-datetime-field">年月日时分</label>
              <ExampleDateField
                id="example-datetime-field"
                v-model="fields.dateTimeField"
                name="dateTimeField"
                type="datetime-local"
                @change="markChanged"
              />
            </div>
            <div>
              <label class="starter-detail-field-label mb-0.5 block" for="example-date-field">年月日</label>
              <ExampleDateField
                id="example-date-field"
                v-model="fields.dateField"
                name="dateField"
                type="date"
                @change="markChanged"
              />
            </div>
            <div>
              <label class="starter-detail-field-label mb-0.5 block" for="example-month-field">年月</label>
              <ExampleDateField
                id="example-month-field"
                v-model="fields.monthField"
                name="monthField"
                type="month"
                @change="markChanged"
              />
            </div>
          </div>

          <div class="border-b border-gray-50 py-2 sm:col-span-2">
            <label class="starter-detail-field-label mb-0.5 block" for="example-attachment-field">附件上传</label>
            <ExampleAttachmentField
              id="example-attachment-field"
              v-model="fields.attachments"
              name="attachments"
              @change="markChanged"
            />
          </div>

          <div class="border-b border-gray-50 py-2 sm:col-span-2">
            <label class="starter-detail-field-label mb-0.5 block" for="example-drag-attachment-field">附件拖拽上传</label>
            <ExampleAttachmentField
              id="example-drag-attachment-field"
              v-model="fields.dragAttachments"
              name="dragAttachments"
              dropzone
              @change="markChanged"
            />
          </div>

          <div class="hidden border-b border-gray-50 py-2 md:col-span-2 md:block">
            <label class="starter-detail-field-label mb-0.5 block" for="example-rich-text-field">富文本</label>
            <PlatformRichTextEditor
              class="example-rich-text-editor"
              editor-id="example-rich-text-field"
              v-model="fields.richText"
              :show-toolbar="false"
              aria-label="示例字段富文本"
              placeholder="输入内容，可粘贴文字或图片"
              @update:model-value="markChanged"
            />
          </div>

          <div class="py-2 sm:col-span-2">
            <p class="starter-detail-field-label mb-1.5">操作反馈</p>
            <ExampleActionFeedback />
          </div>
        </div>

        <p v-if="employeeLoading" class="mt-4 text-xs font-medium text-slate-500" role="status">
          正在加载门户人员...
        </p>
        <p v-else-if="employeeError" class="mt-4 text-xs font-medium text-red-600" role="alert">
          {{ employeeError }}
        </p>
        <p v-else-if="statusMessage" class="mt-4 text-xs font-medium text-slate-500" role="status">
          {{ statusMessage }}
        </p>
      </form>
    </div>
  </section>
</template>

<style scoped>
.example-rich-text-editor :deep(.platform-rich-editor-paste-tool) {
  margin-inline-start: auto;
}
</style>
