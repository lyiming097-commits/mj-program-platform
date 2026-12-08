<script setup>
import { computed, ref } from "vue";
import { ChevronDown, ChevronUp } from "lucide-vue-next";

import { parameterItems } from "@/features/productArchiveFields";

const props = defineProps({ value: { type: String, default: "" }, empty: { type: String, default: "-" } });
const items = computed(() => parameterItems(props.value));
const collapsed = ref(false);
</script>

<template>
  <div v-if="items.length" class="numbered-parameter-value">
    <div class="parameter-toolbar">
      <span>{{ items.length }} 项参数</span>
      <button
        type="button"
        class="parameter-toggle"
        :aria-expanded="!collapsed"
        :title="collapsed ? '展开参数' : '折叠参数'"
        @click="collapsed = !collapsed"
      >
        <ChevronDown v-if="collapsed" :size="14" aria-hidden="true" />
        <ChevronUp v-else :size="14" aria-hidden="true" />
      </button>
    </div>
    <div v-if="!collapsed" class="parameter-items">
      <div v-for="(item,index) in items" :key="index"><b>{{ index+1 }}</b><span>{{ item }}</span></div>
    </div>
  </div>
  <span v-else>{{ empty }}</span>
</template>

<style scoped>
.numbered-parameter-value{display:grid;gap:7px;text-align:left}.parameter-toolbar{display:flex;min-height:26px;align-items:center;justify-content:space-between;border:1px solid #e8edf4;border-radius:6px;background:#f7f9fc;padding:0 6px 0 9px;color:#64748b;font-size:9px}.parameter-toggle{display:grid;width:24px;height:24px;place-items:center;border:0;border-radius:4px;background:transparent;color:#245a9e;cursor:pointer}.parameter-toggle:hover{background:#e3edf9}.parameter-items{display:grid;gap:7px}.parameter-items>div{display:grid;grid-template-columns:22px minmax(0,1fr);align-items:start;gap:8px;border:1px solid #e8edf4;border-radius:6px;background:#f7f9fc;padding:8px}.numbered-parameter-value b{display:grid;width:22px;height:22px;place-items:center;border-radius:50%;background:#e3edf9;color:#245a9e;font-size:9px;line-height:1}.parameter-items span{overflow-wrap:anywhere;color:#2f4665;font-size:10px;font-weight:500;line-height:1.7;white-space:pre-wrap}
</style>
