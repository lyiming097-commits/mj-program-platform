<script setup>
import { computed, onBeforeUnmount, ref, useId } from "vue";
import { PlatformEmployeePicker } from "@platform-ui";
import { taskApi } from "@/taskApi";

const props = defineProps({ busy: Boolean, initialTarget: Object });
const emit = defineEmits(["change"]);
const employees = ref([]), selected = ref(props.initialTarget?.employee || null);
const orgRevision = ref(props.initialTarget?.orgRevision || "");
const loading = ref(false), error = ref("");
const inputId = `task-intervention-person-${useId().replace(/:/g, "")}`;
const userId = computed(() => selected.value?.userId || "");
let generation = 0, timer, disposed = false;

function notify() {
  emit("change", { userId: userId.value, employee: selected.value, orgRevision: orgRevision.value,
    ready: Boolean(userId.value && orgRevision.value && !loading.value && !error.value) });
}
function select(value) {
  if (props.busy || loading.value) return;
  selected.value = employees.value.find(employee => employee.userId === value) || null;
  notify();
}
async function load(keyword, sequence) {
  try {
    const response = await taskApi.searchEmployees(keyword);
    if (disposed || sequence !== generation) return;
    const data = response?.data || response || {};
    const revision = String(data.orgRevision || "");
    if (orgRevision.value && orgRevision.value !== revision) selected.value = null;
    employees.value = (data.items || []).map(employee => ({ ...employee,
      userId: String(employee.userId ?? employee.id ?? ""),
      name: String(employee.name ?? employee.userName ?? ""),
    })).filter(employee => employee.userId);
    orgRevision.value = revision;
    if (!revision) error.value = "人员目录版本不可用，请重新加载";
  } catch (reason) {
    if (disposed || sequence !== generation) return;
    employees.value = [];
    error.value = reason?.message || "人员目录读取失败";
  } finally {
    if (!disposed && sequence === generation) { loading.value = false; notify(); }
  }
}
function search(keyword = "", immediate = false) {
  if (props.busy) return;
  clearTimeout(timer);
  const sequence = ++generation;
  loading.value = true; error.value = ""; notify();
  if (immediate) void load(keyword, sequence);
  else timer = setTimeout(() => load(keyword, sequence), 180);
}
function requireReselection() {
  clearTimeout(timer); ++generation;
  selected.value = null; employees.value = []; orgRevision.value = ""; loading.value = false;
  error.value = "人员目录已变化，请重新加载并选择介入人员";
  notify();
}
search("", true);
defineExpose({ requireReselection });
onBeforeUnmount(() => { disposed = true; ++generation; clearTimeout(timer); });
</script>

<template>
  <div class="task-intervention-target" role="group" :aria-labelledby="`${inputId}-label`" data-ai-field="task.intervention.target">
    <label :id="`${inputId}-label`" :for="inputId">介入人员<span class="task-intervention-required" aria-hidden="true">*</span></label>
    <PlatformEmployeePicker :input-id="inputId" :model-value="userId" :employees="employees"
      :selected-employee="selected" :loading="loading" :disabled="busy" :invalid="Boolean(error)"
      @update:model-value="select" @search="(keyword, options) => search(keyword, options?.immediate === true)" />
    <div v-if="error" class="task-intervention-target-error" role="alert">
      <span>{{ error }}</span><button type="button" :disabled="busy || loading" @click="search('', true)">重新加载</button>
    </div>
  </div>
</template>

<style scoped>
.task-intervention-target { margin-bottom: 16px; }
.task-intervention-target > label { display: block; margin-bottom: 8px; color: var(--task-body); font-size: 13px; font-weight: 600; }
.task-intervention-required { margin-left: 4px; color: var(--task-danger); }
.task-intervention-target-error { display: flex; align-items: center; gap: 8px; margin-top: 8px; color: var(--task-danger); font-size: 12px; }
.task-intervention-target-error button { flex: none; border: 1px solid var(--task-border); border-radius: 6px; background: var(--task-surface); color: inherit; padding: 4px 8px; }
</style>
