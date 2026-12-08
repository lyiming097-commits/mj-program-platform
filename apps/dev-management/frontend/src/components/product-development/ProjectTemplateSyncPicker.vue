<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { listProjectTemplateSummaries, toErrorMessage } from "@/api/dev-management";
import CustomProductFormDialog from "./CustomProductFormDialog.vue";
import ProductFilterSelect from "./ProductFilterSelect.vue";
import ProjectTemplateSyncDialog from "./ProjectTemplateSyncDialog.vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  project: { type: Object, default: null },
  canManage: { type: Boolean, default: false },
  identity: { type: String, default: "" },
});
const emit = defineEmits(["close", "synced"]);
const templates = ref([]);
const selectedId = ref("");
const previewOpen = ref(false);
const loading = ref(false);
const error = ref("");
const syncRef = ref(null);
const busy = ref(false);
const options = computed(() => templates.value.map(template => ({
  value: String(template.id), label: `${template.type} · 第 ${template.revision} 版`,
})));
let generation = 0;
let trigger = null;

async function load() {
  const revision = ++generation;
  loading.value = true;
  error.value = "";
  try {
    const items = await listProjectTemplateSummaries({ projectId: props.project.id, active: true });
    if (revision !== generation || !props.open) return;
    templates.value = items;
  } catch (cause) {
    if (revision === generation && props.open) error.value = toErrorMessage(cause, "模板加载失败，请重试");
  } finally {
    if (revision === generation) loading.value = false;
  }
}

function openPreview() {
  if (!props.canManage || !selectedId.value || loading.value) return;
  previewOpen.value = true;
}

async function close() {
  if (busy.value) return;
  emit("close");
  await nextTick();
  if (trigger?.isConnected) trigger.focus({ preventScroll: true });
}

function requestLeave(action) {
  if (previewOpen.value) return syncRef.value?.requestLeave(action) ?? busy.value;
  if (busy.value) return true;
  if (props.open) void close();
  return false;
}

watch([() => props.open, () => props.project?.id, () => props.identity], ([open]) => {
  ++generation;
  templates.value = []; selectedId.value = ""; previewOpen.value = false; busy.value = false;
  if (open && props.project) {
    trigger = document.activeElement;
    void load();
  }
}, { immediate: true });
onBeforeUnmount(() => { ++generation; });
defineExpose({ requestLeave, hasPendingChanges: () => busy.value || Boolean(syncRef.value?.hasPendingChanges()) });
</script>

<template>
  <CustomProductFormDialog :open="open && !previewOpen" title="选择项目同步模板" context-label="目标项目" :context="project?.name || ''"
    :error="error" submit-label="预览同步" :submit-disabled="loading || !selectedId || !canManage" @submit="openPreview" @close="close">
    <p v-if="loading" role="status">正在加载同类型模板...</p>
    <p v-else-if="error"><button type="button" class="pd-quiet-button" @click="load">重新加载</button></p>
    <p v-else-if="!templates.length">当前没有启用的同类型模板。</p>
    <ProductFilterSelect v-else v-model="selectedId" :options="options" :clearable="false" label="来源模板" aria-label="选择项目同步模板" placeholder="请选择模板" teleport-menu />
  </CustomProductFormDialog>
  <ProjectTemplateSyncDialog ref="syncRef" :open="open && previewOpen" :template-id="selectedId" :target-project="project" :can-manage="canManage"
    @close="close" @saving-change="busy = $event.saving" @synced="(project, outcome) => emit('synced', project, outcome)" />
</template>
