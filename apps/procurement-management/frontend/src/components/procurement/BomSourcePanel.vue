<script setup>
import { computed, ref, useId } from "vue";
import { ChevronRight } from "@lucide/vue";

const props = defineProps({ sources: Array });
const emit = defineEmits(["retry"]);
const expanded = ref(false);
const contentId = useId();
const statuses = computed(() => {
  const counts = new Map();
  for (const source of props.sources) {
    counts.set(source.statusLabel, (counts.get(source.statusLabel) || 0) + 1);
  }
  return [...counts].map(([label, count]) => `${label} ${count} 项`).join(" · ");
});
const warnings = computed(() => props.sources.filter(source =>
  source.error || source.blockingIssues.length || source.cacheStatus === "stale",
));
const hasErrors = computed(() => props.sources.some(source => source.error));
</script>

<template>
  <div class="pm-inline-info pm-bom-source-info" aria-label="产品档案 BOM 来源">
    <button
      
      type="button"
      class="pm-bom-disclosure"
      :aria-expanded="expanded"
      :aria-controls="contentId"
      @click="expanded = !expanded"
    >
      <ChevronRight :size="14" aria-hidden="true" />
      <strong>产品档案 BOM 来源</strong>
      <span>{{ sources.length }} 个产品</span>
      <span class="pm-muted">{{ statuses }}</span>
    </button>
    
    <div :id="contentId" v-show="(expanded)" class="pm-bom-source-details">
      <ul>
        <li v-for="source in sources" :key="source.id">
          {{ source.productCode }} · {{ source.productName }} · revision {{ source.revision }} ·
          {{ source.statusLabel }}
          
        </li>
      </ul>
      <slot  />
    </div>
    <ul v-if="(warnings.length)" class="pm-bom-source-warnings" aria-label="BOM 来源问题">
      <li v-for="source in warnings" :key="source.id">
        <strong>{{ source.productCode }}</strong> · {{ source.statusLabel }}
        <span v-if="source.error"> · {{ source.error }}</span>
        <span v-if="source.blockingIssues.length"> · {{ source.blockingIssues.map(issue => issue.message).join("；") }}</span>
      </li>
    </ul>
    <div v-if="hasErrors" class="pm-toolbar pm-bom-source-error">
      <p class="pm-text-danger" role="alert">部分 BOM 预览读取失败，确认拆料已暂停。</p>
      <button type="button" class="pm-button" @click="emit('retry')">重试读取</button>
    </div>
  </div>
</template>
