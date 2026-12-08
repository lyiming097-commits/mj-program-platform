<script setup>
import { computed } from "vue";
import ProjectCardProductGallery from "@/components/product-development/ProjectCardProductGallery.vue";
import { projectProductDescription, projectProducts } from "./project-products.js";

const props = defineProps({
  project: { type: Object, required: true },
  selectedProjectId: { type: [String, Number], default: "" },
  radioName: { type: String, required: true },
  disabled: { type: Boolean, default: false },
});
const emit = defineEmits(["select"]);
const hasProductGallery = computed(() => projectProducts(props.project).length > 0);

function selectProject() {
  if (props.disabled || !props.project?.id) return;
  emit("select", props.project);
}
</script>

<template>
  <div
    class="product-project-choice"
    :class="{
      'is-selected': String(selectedProjectId) === String(project.id),
      'is-disabled': disabled,
      'has-product-gallery': hasProductGallery,
    }"
    @click="selectProject"
  >
    <label class="product-project-choice-radio" @click.stop>
      <input
        type="radio"
        :name="radioName"
        :value="String(project.id)"
        :checked="String(selectedProjectId) === String(project.id)"
        :disabled="disabled"
        :aria-label="`选择项目：${project.name || '未命名项目'}`"
        @change="selectProject"
      />
    </label>
    <div v-if="hasProductGallery" class="product-project-choice-gallery">
      <ProjectCardProductGallery :project="project" />
    </div>
    <strong class="product-project-choice-title">{{ project.name || "未命名项目" }}</strong>
    <div class="product-project-choice-copy">
      <small>{{ project.projectNo || project.id }} · {{ project.type || project.projectType || "未指定类型" }} · {{ project.status || "未指定状态" }} · {{ project.owner || "未指定负责人" }}</small>
      <small>{{ project.customer || "未指定客户" }} · {{ projectProductDescription(project) }}</small>
    </div>
  </div>
</template>

<style scoped>
.product-project-choice {
  display: grid;
  min-width: 0;
  grid-template-columns: 16px minmax(0, 1fr);
  grid-template-areas:
    "radio title"
    "radio details";
  column-gap: 12px;
  row-gap: 8px;
  align-items: center;
  border: 1px solid #dbe5ef;
  border-radius: 6px;
  background: #ffffff;
  padding: 11px 12px;
  cursor: pointer;
}
.product-project-choice.has-product-gallery {
  grid-template-columns: 16px max-content minmax(0, 1fr);
  grid-template-areas:
    "radio gallery title"
    "radio gallery details";
}
.product-project-choice:hover { border-color: #93afff; background: #f8fbff; }
.product-project-choice.is-selected { border-color: #7da3ff; background: #eef4ff; box-shadow: inset 3px 0 0 #246bfe; }
.product-project-choice.is-disabled { cursor: not-allowed; }
.product-project-choice-radio { grid-area: radio; display: flex; align-self: start; margin-top: 2px; cursor: inherit; }
.product-project-choice-radio input { width: 14px; height: 14px; margin: 0; accent-color: #246bfe; }
.product-project-choice-gallery { grid-area: gallery; display: flex; width: max-content; max-width: 220px; min-width: 0; align-self: start; align-items: center; }
.product-project-choice-gallery :deep(.pd-project-product-gallery) { max-width: 100%; }
.product-project-choice-title { grid-area: title; min-width: 0; margin: 0; color: #334155; font-size: 12px; font-weight: 750; line-height: 18px; overflow-wrap: anywhere; white-space: normal; }
.product-project-choice-copy { grid-area: details; display: grid; min-width: 0; align-self: start; gap: 4px; }
.product-project-choice-copy small { min-width: 0; color: #64748b; font-size: 11px; line-height: 16px; overflow-wrap: anywhere; white-space: normal; }
</style>
