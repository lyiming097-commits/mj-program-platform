<script setup>
import { computed } from 'vue';
import { screenshotValue, rawScreenshotValue } from '@/data/finance/screenshotFields.js';
import { snapshotDetailFields } from '@/data/finance/detailFields.js';
import WarehouseTableScroll from '@/components/common/WarehouseTableScroll.vue';
import WarehouseTime from '@/components/common/WarehouseTime.vue';
import {useWarehouseStore} from '@/data/warehouseStore.js';
const props = defineProps({ record: { type: Object, required: true }, kind: { type: String, default: 'inbound' }, actual:{type:Boolean,default:true},
  displayedHeaderKeys: { type: Array, default: () => [] }, displayedLineKeys: { type: Array, default: () => [] } });
const {state}=useWarehouseStore();
const fields = computed(() => snapshotDetailFields(props.record, { kind:props.kind, actual:props.actual, configuration:state.settings.movementListFields,
  displayedHeaderKeys:props.displayedHeaderKeys, displayedLineKeys:props.displayedLineKeys }));
const headers = computed(() => fields.value.headers);
const columns = computed(() => fields.value.columns);
const items = computed(() => props.record.items || (props.kind === 'outbound' && props.record.feedingLines) || props.record.lines || []);
</script>
<template>
  <section v-if="headers.length || columns.length && items.length" class="wm-drawer-section" aria-label="来源与财务字段快照">
    <h3>来源与业务字段快照</h3>
    <p class="wm-snapshot-explanation">仅补充当前单据适用且尚未展示的信息。辅助计量和计划价格不参与库存换算或成本计算；空值显示“未提供”。</p>
    <dl v-if="headers.length" class="wm-snapshot-grid">
      <div v-for="field in headers" :key="field.key" :data-snapshot-field="field.key"><dt>{{ field.label }}</dt><dd><WarehouseTime v-if="field.type === 'date' && rawScreenshotValue(record,null,field.key)" :value="rawScreenshotValue(record,null,field.key)" :precision="field.key.endsWith('At') ? 'second' : 'date'" empty="未提供" /><template v-else>{{ screenshotValue(record,null,field.key) }}</template></dd></div>
    </dl>
    <WarehouseTableScroll v-if="columns.length && items.length" label="财务业务明细快照" :min-width="`${200 + columns.length * 140}px`">
      <table class="wm-data-table"><thead><tr><th>物料代码</th><th v-for="field in columns" :key="field.key" :data-snapshot-field="field.key">{{ field.label }}</th></tr></thead><tbody><tr v-for="(line,index) in items" :key="line.id || index"><td>{{ line.code || line.materialCode || '未提供' }}</td><td v-for="field in columns" :key="field.key">{{ screenshotValue(record,line,field.key) }}</td></tr></tbody></table>
    </WarehouseTableScroll>
  </section>
</template>
<style scoped>
.wm-snapshot-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:7px}.wm-snapshot-grid>div{min-width:0}.wm-snapshot-grid dt,.wm-snapshot-explanation{font-size:12px;color:#64748b}.wm-snapshot-grid dd{font-size:14px;overflow-wrap:anywhere;margin:3px 0 0}.wm-snapshot-explanation{margin-bottom:7px}
</style>
