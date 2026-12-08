<script setup>
import AppSelect from "@/shared/AppSelect.vue";
import { ChevronDown, Layers3, LoaderCircle } from "lucide-vue-next";

defineProps({
  modelValue: { type: String, default: "" },
  versions: { type: Array, default: () => [] },
  disabled: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  mobile: { type: Boolean, default: false },
});
const emit = defineEmits(["update:modelValue"]);
</script>

<template>
  <div class="version-select" :class="{ mobile, loading }">
    <Layers3 :size="15" aria-hidden="true" />
    <span class="visually-hidden">竞品资料版本</span>
    <AppSelect
      :model-value="modelValue"
      :disabled="disabled || loading || versions.length < 2"
      aria-label="竞品资料版本"
      @update:model-value="emit('update:modelValue', $event)"
    >
      <option v-for="item in versions" :key="item.id" :value="item.id">
        {{ item.version }}{{ (item.isDefault ?? item.isCurrent) ? ' · 默认' : '' }} · {{ item.sourceCount }} 条来源
      </option>
    </AppSelect>
    <LoaderCircle v-if="loading" class="spin" :size="14" aria-hidden="true" />
    <ChevronDown v-else :size="14" aria-hidden="true" />
  </div>
</template>

<style scoped>
.version-select{display:grid;width:190px;height:34px;grid-template-columns:18px minmax(0,1fr) 16px;align-items:center;gap:5px;border:1px solid #cfdbea;border-radius:6px;background:#fff;padding:0 8px;color:#31547e}.version-select:focus-within{border-color:#2563eb;box-shadow:0 0 0 2px #dbeafe}.version-select :deep(.searchable-select-trigger){min-width:0;height:32px;border:0;background:transparent;padding:0;color:#17345e;font-size:11px;font-weight:700;box-shadow:none}.version-select :deep(.searchable-select-trigger:disabled){color:#64748b}.version-select :deep(.searchable-select-trigger svg){display:none}.version-select>svg:last-child{pointer-events:none;color:#7b8da5}.version-select.mobile{width:min(196px,62vw);height:44px}.version-select.mobile :deep(.searchable-select-trigger){height:42px;font-size:11px}.spin{animation:version-spin .8s linear infinite}.visually-hidden{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0, 0, 0, 0);clip-path:inset(50%);white-space:nowrap}@keyframes version-spin{to{transform:rotate(360deg)}}
</style>
