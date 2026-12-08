<script setup>
import { ElOption, ElSelect } from "element-plus/es/components/select/index.mjs";
import "element-plus/es/components/select/style/css";
import PresalesProjectFees from "@/components/PresalesProjectFees.vue";
import DateField from "@/components/DateField.vue";
import PresalesRequirementDocuments from "@/components/PresalesRequirementDocuments.vue";
import { PRESALES_PROJECT_URGENCIES, PROJECT_LEVEL_FIELDS } from "@/presalesProjectInfo";
import PresalesProjectLevelFields from '@/components/PresalesProjectLevelFields.vue';

defineProps({
  values: { type: Object, required: true },
  editable: Boolean,
  errors: { type: Object, required: true },
  projectId: { type: [String, Number], default: "" },
  sourceCrmId: { type: [String, Number], default: "" },
  identityKey: { type: String, default: "" },
  platformView: Boolean,
  supportedFields: { type: Array, default: () => [] },
});
defineEmits(["change", "documents-busy-change"]);
const fields = { totalArea: "项目总面积", designArea: "设计面积" };
// Match the existing .as-searchable-select-popper layer in the legacy drawer.
const legacyMetadataMenuLayer = 4000;
</script>

<template>
  <section class="as-presales-project-info" role="tabpanel" aria-label="项目信息">
    <PresalesProjectFees :source-crm-id="sourceCrmId" :identity-key="identityKey" embedded />
    <section class="as-panel as-project-info-metadata" aria-label="项目资料">
      <header class="as-panel-head"><h3>项目资料</h3></header>
      <div class="as-project-info-fields" :class="{'as-platform-info-fields':platformView}">
        <template v-if="platformView">
          <label class="as-field"><span>教学楼</span><input :value="supportedFields.includes('buildingName') ? values.buildingName : ''" aria-label="教学楼" maxlength="255" :disabled="!editable || !supportedFields.includes('buildingName')" :placeholder="supportedFields.includes('buildingName') ? '未填写' : '未接入'" :aria-invalid="Boolean(errors.buildingName)" aria-describedby="as-building-error" @input="$emit('change','buildingName',$event.target.value)"><small v-if="errors.buildingName" id="as-building-error" class="as-area-error" role="alert">{{ errors.buildingName }}</small></label>
          <label class="as-field"><span>教室数量（间）</span><input :value="supportedFields.includes('classroomCount') ? values.classroomCount : ''" aria-label="教室数量" inputmode="numeric" :disabled="!editable || !supportedFields.includes('classroomCount')" :placeholder="supportedFields.includes('classroomCount') ? '未填写' : '未接入'" :aria-invalid="Boolean(errors.classroomCount)" aria-describedby="as-classroom-error" @input="$emit('change','classroomCount',$event.target.value)"><small v-if="errors.classroomCount" id="as-classroom-error" class="as-area-error" role="alert">{{ errors.classroomCount }}</small></label>
        </template>
        <label v-if="platformView" class="as-field"><span>空间数量（个）</span><input :value="supportedFields.includes('spaceCount') ? values.spaceCount : ''" aria-label="空间数量" inputmode="numeric" :disabled="!editable || !supportedFields.includes('spaceCount')" :placeholder="supportedFields.includes('spaceCount') ? '未填写' : '未接入'" :aria-invalid="Boolean(errors.spaceCount)" aria-describedby="as-space-count-error" @input="$emit('change','spaceCount',$event.target.value)"><small v-if="errors.spaceCount" id="as-space-count-error" class="as-area-error" role="alert">{{ errors.spaceCount }}</small></label>
        <label v-for="(label, key) in fields" :key="key" class="as-field as-project-info-area">
          <span>{{ label }}</span>
          <div class="as-area-input"><input :value="values[key]" type="text" inputmode="decimal" :aria-label="label" :aria-invalid="Boolean(errors[key])" :aria-describedby="errors[key] ? `as-area-error-${key}` : undefined" :readonly="!editable" placeholder="未填写" @input="$emit('change', key, $event.target.value)"><span aria-hidden="true">㎡</span></div>
          <small v-if="errors[key]" :id="`as-area-error-${key}`" class="as-area-error" role="alert">{{ errors[key] }}</small>
        </label>
        <PresalesProjectLevelFields class="as-field" :values="values" :disabled="!editable" :menu-z-index="legacyMetadataMenuLayer" :supported="PROJECT_LEVEL_FIELDS.every(key=>supportedFields.includes(key))" @change="(key,value)=>$emit('change',key,value)" />
        <label class="as-field">
          <span>紧急程度</span>
          <ElSelect :model-value="values.urgency" class="as-searchable-select" popper-class="as-searchable-select-popper as-project-level-popper" clearable value-on-clear="" placeholder="请选择紧急程度" aria-label="紧急程度" :disabled="!editable" :aria-invalid="Boolean(errors.urgency)" :aria-describedby="errors.urgency ? 'as-project-urgency-error' : undefined" @update:model-value="$emit('change', 'urgency', $event)">
            <ElOption v-for="urgency in PRESALES_PROJECT_URGENCIES" :key="urgency" :label="urgency" :value="urgency" />
          </ElSelect>
          <small v-if="errors.urgency" id="as-project-urgency-error" class="as-area-error" role="alert">{{ errors.urgency }}</small>
        </label>
        <label class="as-field">
          <span>预计招标时间</span>
          <DateField :model-value="values.expectedBidAt" aria-label="预计招标时间" :disabled="!editable" :aria-invalid="Boolean(errors.expectedBidAt)" :aria-describedby="errors.expectedBidAt ? 'as-project-expected-bid-error' : undefined" @update:model-value="$emit('change', 'expectedBidAt', $event)" />
          <small v-if="errors.expectedBidAt" id="as-project-expected-bid-error" class="as-area-error" role="alert">{{ errors.expectedBidAt }}</small>
        </label>
      </div>
    </section>
    <PresalesRequirementDocuments v-if="projectId" :key="projectId" :project-id="projectId" :editable="editable" @busy-change="$emit('documents-busy-change', $event)" />
  </section>
</template>

<style scoped>
.as-presales-project-info { display: grid; min-width: 0; gap: var(--as-section-gap, 16px); }
.as-project-info-metadata { container-type: inline-size; }
.as-project-info-fields { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); align-items: start; gap: var(--as-section-gap, 16px); padding: var(--as-section-gap, 16px); }
.as-project-info-fields > .as-field { grid-column: span 2; }
.as-project-info-fields > .as-project-info-area { grid-column: span 3; }
@container (min-width: 1040px) {
  .as-project-info-fields { grid-template-columns: repeat(5, minmax(0, 1fr)); }
  .as-project-info-fields > .as-field { grid-column: auto; }
}
@container (max-width: 639px) {
  .as-project-info-fields { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .as-project-info-fields > .as-field { grid-column: auto; }
  .as-project-info-fields > .as-field:last-child { grid-column: 1 / -1; }
}
@container (max-width: 399px) {
  .as-project-info-fields { grid-template-columns: minmax(0, 1fr); }
}
.as-area-input { position: relative; }
.as-area-input input { padding-right: 42px; font-variant-numeric: tabular-nums; }
.as-area-input > span { position: absolute; right: 12px; top: 50%; transform: translateY(-50%); color: var(--as-muted); font-size: 12px; pointer-events: none; }
.as-area-input input[readonly] { background: var(--as-soft); color: var(--as-muted); }
.as-field .as-area-error { color: var(--as-danger, #d92d20); font-size: 12px; }
:global(.as-project-level-popper .el-select-dropdown__item) { font-size: var(--el-font-size-base, 14px); }
</style>
