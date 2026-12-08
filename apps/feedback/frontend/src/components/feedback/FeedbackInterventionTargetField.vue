<script setup>
import { computed, onBeforeUnmount, ref } from "vue";
import { PlatformEmployeePicker } from "@platform-ui";
import { apiGet } from "@/api";
import { normalizeEmployee } from "@/lib/feedback";

const props = defineProps({ busy: { type: Boolean, default: false } });
const emit = defineEmits(["change"]);
const employees = ref([]);
const selected = ref(null);
const orgRevision = ref("");
const loading = ref(false);
const error = ref("");
const userId = computed(() => selected.value?.userId || "");
let sequence = 0;
let timer;
let disposed = false;
function notify() {
  emit("change", { userId: userId.value, orgRevision: orgRevision.value, ready: Boolean(userId.value && orgRevision.value && !loading.value && !error.value) });
}
function select(value) {
  selected.value = employees.value.find((employee) => employee.userId === value) || null;
  notify();
}
async function load(keyword, requestSequence) {
  try {
    const data = await apiGet("/api/feedback/directory/employees", { keyword, limit: 20, offset: 0 });
    if (disposed || requestSequence !== sequence) return;
    const revision = String(data?.orgRevision ?? "").trim();
    if (orgRevision.value && revision !== orgRevision.value) selected.value = null;
    employees.value = (data?.items || []).map(normalizeEmployee).filter((employee) => employee.userId);
    orgRevision.value = revision;
    if (!revision) error.value = "人员目录版本不可用，请重新加载";
  } catch (cause) {
    if (disposed || requestSequence !== sequence) return;
    employees.value = [];
    error.value = cause instanceof Error ? cause.message : "人员目录加载失败";
  } finally {
    if (!disposed && requestSequence === sequence) {
      loading.value = false;
      notify();
    }
  }
}
function search(keyword = "", immediate = false) {
  window.clearTimeout(timer);
  const requestSequence = ++sequence;
  loading.value = true;
  error.value = "";
  notify();
  if (immediate) load(keyword, requestSequence);
  else timer = window.setTimeout(() => load(keyword, requestSequence), 180);
}
function requireReselection() {
  window.clearTimeout(timer);
  sequence += 1;
  loading.value = false;
  selected.value = null;
  employees.value = [];
  orgRevision.value = "";
  error.value = "人员目录已更新，请重新加载并选择介入人员";
  notify();
}
defineExpose({ requireReselection });
search("", true);
onBeforeUnmount(() => { disposed = true; sequence += 1; window.clearTimeout(timer); });
</script>

<template>
  <div class="mb-5" role="group" aria-labelledby="feedback-intervention-user-label">
    <label id="feedback-intervention-user-label" for="feedback-intervention-user" class="mb-2 block text-sm font-semibold text-slate-800">介入人员 <span class="text-red-500" aria-hidden="true">*</span></label>
    <PlatformEmployeePicker
      input-id="feedback-intervention-user"
      :model-value="userId"
      :employees="employees"
      :selected-employee="selected"
      :loading="loading"
      :disabled="busy"
      :invalid="Boolean(error)"
      @update:model-value="select"
      @search="(keyword, options) => search(keyword, options?.immediate === true)"
    />
    <p class="mt-2 text-xs text-slate-500">可选择任意可用人员。对方提交评价后，任务回到正常处理流程。</p>
    <div v-if="error" class="mt-2 flex items-center gap-3 text-sm text-red-600" role="alert">
      <span>{{ error }}</span>
      <button type="button" class="shrink-0 rounded border border-red-200 px-2 py-1" :disabled="busy || loading" @click="search('', true)">重新加载</button>
    </div>
  </div>
</template>
