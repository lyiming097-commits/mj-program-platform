<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, useId, watch } from "vue";

import { apiPatch } from "@/api";
import RichTextEditor from "@/components/feedback/RichTextEditor.vue";
import {
  normalizeFeedbackItem,
  richTextToPlainText,
  sanitizeRichHtml,
} from "@/lib/feedback";

const props = defineProps({
  itemId: { type: [Number, String], required: true },
  item: { type: Object, required: true },
});

const emit = defineEmits(["dirty-change", "ready-change", "saved", "saving-change"]);
const draft = reactive({
  isProcessed: false,
  processingResultHtml: "",
});
const initialized = ref(false);
const saving = ref(false);
const errorMessage = ref("");
const resultError = ref("");
const initialSnapshot = ref("");
const processedInputRef = ref(null);
const resultEditorRef = ref(null);
const instanceId = useId();
const resultErrorId = `${instanceId}-processing-result-error`;
let saveSequence = 0;
let disposed = false;

const dirty = computed(() => initialized.value && formSnapshot() !== initialSnapshot.value);
const ready = computed(() => initialized.value && !saving.value);

function formSnapshot() {
  return JSON.stringify({
    isProcessed: Boolean(draft.isProcessed),
    processingResultHtml: sanitizeRichHtml(draft.processingResultHtml),
  });
}

function initialize(rawItem = props.item) {
  const item = normalizeFeedbackItem(rawItem || {});
  draft.isProcessed = item.isProcessed;
  draft.processingResultHtml = item.processingResultHtml;
  errorMessage.value = "";
  resultError.value = "";
  initialSnapshot.value = formSnapshot();
  initialized.value = true;
}

function validate() {
  resultError.value = draft.isProcessed && !richTextToPlainText(draft.processingResultHtml)
    ? "请填写处理结果"
    : "";
  if (resultError.value) nextTick(() => resultEditorRef.value?.focus?.());
  return !resultError.value;
}

async function save() {
  if (saving.value || !validate()) return;
  const sequence = ++saveSequence;
  const payload = {
    isProcessed: Boolean(draft.isProcessed),
    processingResultHtml: sanitizeRichHtml(draft.processingResultHtml),
  };
  saving.value = true;
  errorMessage.value = "";
  emit("saving-change", true);
  try {
    const data = await apiPatch(`/api/feedback/items/${props.itemId}`, payload);
    if (disposed || sequence !== saveSequence) return;
    const savedItem = normalizeFeedbackItem(data?.item || {});
    if (!savedItem.id) throw new Error("保存结果格式错误");
    draft.isProcessed = savedItem.isProcessed;
    draft.processingResultHtml = savedItem.processingResultHtml;
    initialSnapshot.value = formSnapshot();
    emit("dirty-change", false);
    emit("saved", savedItem);
  } catch (error) {
    if (disposed || sequence !== saveSequence) return;
    if (Number(error?.status || 0) === 404) {
      errorMessage.value = "这条提议不存在或已被删除";
    } else if (error?.code === "ITEM_PROCESS_FORBIDDEN") {
      errorMessage.value = "当前账号没有处理这条提议的权限";
    } else if (error?.code === "CROSS_ORIGIN_WRITE_BLOCKED") {
      errorMessage.value = "请求未通过安全校验，请重试；如仍失败请刷新页面。";
    } else {
      errorMessage.value = error instanceof Error ? error.message : "处理结果保存失败";
    }
  } finally {
    if (!disposed && sequence === saveSequence) {
      saving.value = false;
      emit("saving-change", false);
    }
  }
}

watch(dirty, (value) => emit("dirty-change", value), { immediate: true });
watch(ready, (value) => emit("ready-change", value), { immediate: true });
watch(() => draft.processingResultHtml, () => {
  if (!draft.isProcessed || richTextToPlainText(draft.processingResultHtml)) resultError.value = "";
});
watch(() => draft.isProcessed, (value) => {
  if (!value) resultError.value = "";
});

onMounted(async () => {
  initialize();
  await nextTick();
  processedInputRef.value?.focus?.();
});

onBeforeUnmount(() => {
  disposed = true;
  saveSequence += 1;
  emit("dirty-change", false);
  emit("ready-change", false);
  emit("saving-change", false);
});

defineExpose({ save });
</script>

<template>
  <div class="space-y-5">
    <div v-if="errorMessage" class="rounded-md border border-red-100 bg-red-50 px-4 py-3 text-sm text-red-700" role="alert">{{ errorMessage }}</div>

    <label class="flex min-h-11 cursor-pointer items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm font-semibold text-slate-800 transition hover:border-blue-200 hover:bg-blue-50/50">
      <input
        ref="processedInputRef"
        v-model="draft.isProcessed"
        type="checkbox"
        class="h-4 w-4 shrink-0 accent-blue-600"
        :disabled="saving"
      />
      <span>是否处理</span>
    </label>

    <div>
      <label class="mb-2 block text-sm font-semibold text-slate-800">
        处理结果 <span v-if="draft.isProcessed" class="text-red-500">*</span>
      </label>
      <RichTextEditor
        ref="resultEditorRef"
        v-model="draft.processingResultHtml"
        aria-label="处理结果"
        :aria-describedby="resultError ? resultErrorId : ''"
        compact
        :invalid="Boolean(resultError)"
        :disabled="saving"
        placeholder="请输入处理结果"
      />
      <p v-if="resultError" :id="resultErrorId" class="mt-1.5 text-xs text-red-600">{{ resultError }}</p>
    </div>
  </div>
</template>
