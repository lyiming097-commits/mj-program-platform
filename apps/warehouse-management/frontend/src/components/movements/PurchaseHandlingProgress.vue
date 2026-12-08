<script setup>
import {computed} from 'vue';
import {formatQuantity,describeQuantities} from '@/utils/quantities.js';
const props=defineProps({record:Object});
defineEmits(['open-return']);
const summary=computed(()=>props.record.purchaseHandling);
const lineSummary=id=>summary.value?.lines?.find(row=>row.lineId===id)||{};
const quantities=key=>describeQuantities((summary.value?.lines||[]).map(line=>({unit:line.unit,quantity:line[key]})));
</script>
<template>
  <section v-if="record.purchaseOrderId" class="wm-drawer-section"><h3>采购处理进度</h3><p v-if="summary?.legacy" class="wm-detail-note">历史流程：保留原入库事实，没有可追溯的质检与退货过程。</p><template v-else><dl class="wm-detail-grid"><div><dt>合格品已入库</dt><dd>{{ quantities('acceptedPosted') }}</dd></div><div><dt>不合格品已下推采购</dt><dd>{{ quantities('rejectedHandedOff') }}</dd></div><div><dt>实际已退回供应商</dt><dd>{{ quantities('rejectedReturned') }}</dd></div><div><dt>仓库已处理</dt><dd>{{ summary?.warehouseHandled?'已处理':'待处理' }}</dd></div></dl><div class="wm-movement-detail-table-wrap"><table class="wm-data-table"><thead><tr><th>物料</th><th>单位</th><th>合格 / 不合格</th><th>合格品已入库</th><th>已下推采购</th><th>实际已退回</th><th>退货依据</th></tr></thead><tbody><tr v-for="line in record.items" :key="line.id"><td>{{ line.code }} · {{ line.name }}</td><td>{{ line.unit||'未标注单位' }}</td><td>{{ record.qualityChecked?formatQuantity(line.acceptedQuantity):'待质检' }} / {{ record.qualityChecked?formatQuantity(line.rejectedQuantity):'待质检' }}</td><td>{{ formatQuantity(lineSummary(line.id).acceptedPosted) }}</td><td>{{ formatQuantity(lineSummary(line.id).rejectedHandedOff) }}</td><td>{{ formatQuantity(lineSummary(line.id).rejectedReturned) }}</td><td><button v-for="id in lineSummary(line.id).returnIds||[]" :key="id" class="wm-link-button" type="button" @click="$emit('open-return',id)">查看退货 {{ id }}</button></td></tr></tbody></table></div><p class="wm-detail-note">质检完成、合格品入库且全部不合格品已下推或实际退回，才表示仓库已处理。下推不代表供应商签收，不释放补货额度。</p></template></section>
</template>
