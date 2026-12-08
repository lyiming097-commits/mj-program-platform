<script setup>
import { computed, useId } from "vue";
import { FileText, PackageCheck, Workflow } from "@lucide/vue";
import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import { movementSourceDetail, sourceDetailCell } from "@/data/movementSourceDetail.js";
import MovementSourceLines from './MovementSourceLines.vue';
import ProcurementSyncStatus from '@/components/common/ProcurementSyncStatus.vue';

const props = defineProps({
  source: { type: Object, required: true },
  kind: { type: String, required: true },
  fields: { type: Array, default: () => [] },
  readOnly: Boolean,
});
const uid = useId();
const detail = computed(() => movementSourceDetail(props.source, props.kind, props.fields));
const feeding = computed(() => props.kind === 'inbound' && ['production','outsourced'].includes(props.source.sourceType) && props.source.feedingLines?.length
  ? movementSourceDetail({...props.source,items:props.source.feedingLines,lines:props.source.feedingLines},'outbound',props.fields) : null);
</script>

<template>
  <div class="wm-source-detail">
    <ProcurementSyncStatus :value="source.procurementIntegration" />
    <section class="wm-drawer-section" :aria-labelledby="`${uid}-information`">
      <h3 :id="`${uid}-information`"><FileText class="h-4 w-4" />基本信息</h3>
      <dl class="wm-detail-grid wm-source-detail-grid">
        <div v-for="field in detail.information" :key="field.key" :class="{ 'wm-source-detail-wide': field.wide }">
          <dt>{{ field.label }}</dt>
          <dd :class="{ 'wm-mono-value': field.key === 'number' }">{{ sourceDetailCell(field.value) }}</dd>
        </div>
      </dl>
    </section>
    <section class="wm-drawer-section" :aria-labelledby="`${uid}-progress`">
      <h3 :id="`${uid}-progress`"><Workflow class="h-4 w-4" />办理进度</h3>
      <div class="wm-source-detail-stage"><span>当前环节</span><WarehouseStatusBadge :status="detail.stage || '—'" /></div>
      <p v-if="readOnly || source.disabledReason" class="wm-source-detail-restriction" role="status">
        {{ readOnly ? "全部公司仅供查看，请选择具体公司办理。" : source.disabledReason }}
      </p>
      <dl class="wm-detail-grid wm-source-detail-grid wm-source-detail-metrics">
        <div v-for="metric in detail.metrics" :key="metric.key">
          <dt>{{ metric.label }}</dt><dd>{{ sourceDetailCell(metric.value) }}</dd>
        </div>
      </dl>
    </section>
    <section class="wm-drawer-section" :aria-labelledby="`${uid}-lines`">
      <h3 :id="`${uid}-lines`"><PackageCheck class="h-4 w-4" />物料明细</h3>
      <MovementSourceLines :detail="detail" scroll-label="来源单详情物料明细" />
    </section>
    <section v-if="feeding" class="wm-drawer-section" :aria-labelledby="`${uid}-feeding`">
      <h3 :id="`${uid}-feeding`"><PackageCheck class="h-4 w-4" />投料明细</h3>
      <MovementSourceLines :detail="feeding" label="来源单投料明细" feeding />
    </section>
  </div>
</template>
