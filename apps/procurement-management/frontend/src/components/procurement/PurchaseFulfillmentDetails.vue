<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { computed } from 'vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import ProcurementTimingFacts from './ProcurementTimingFacts.vue';
import OutsourcingDetailContent from './OutsourcingDetailContent.vue';
import WarehouseCollaborationFacts from './WarehouseCollaborationFacts.vue';
import { readOnlyReason } from '../../domain/disabled-reasons.js';
const props = defineProps({ purchase: Object, state: Object, writable: Boolean, editable: Boolean });
const emit = defineEmits(['action']);
const outsourcing = computed(() => props.purchase.contractKind === 'outsourcing');
const fields = computed(() => {
  const p = props.purchase;
  const quantity = key => formatDecimal(p?.warehouseExact?.[key] ?? p?.[key], '0');
  return p
    ? [
        ["已到货", `${quantity('received')} ${p.unit}`],
        ["剩余数量", `${quantity('remaining')} ${p.unit}`],
        ["待检", `${quantity('pendingInspection')} ${p.unit}`],
        ["实际入库（净额）", `${quantity('stored')} ${p.unit}`],
        ["下一步行动",p.nextAction],
        ["预计到货", p.expectedDate],
        ["下次跟进", p.nextFollowDate],
        ["延期原因", p.delayReason],
        ["仓库异常数量", `${quantity('abnormalQty')} ${p.unit}`],
        ["可申请退货", `${p.returnAvailable} ${p.unit}`],
        ["验货结果", p.inspection],
      ]
    : [];
});
function action(kind, extra = {}) { emit('action', kind, { purchaseId: props.purchase.id, ...extra }); }
</script>
<template>
<div class="pm-purchase-fulfillment">
        <WarehouseCollaborationFacts :purchase="purchase" />
        <OutsourcingDetailContent v-if="outsourcing" :purchase="purchase"/>
        <section v-else class="pm-info-section">
          <div class="pm-section-heading"><h3>到货跟进</h3><ProcurementDisabledHint v-if="purchase.status==='ordered'" :disabled="!editable||Boolean(purchase.warehouseDocument)" :reason="(!editable) ? (!writable ? readOnlyReason(state) : '当前账号没有采购办理权限，需要采购人或主管岗位。') : (Boolean(purchase.warehouseDocument)) ? ('该采购单已下推仓库，请查看同步状态和仓库回执。') : ''"><button type="button" class="pm-button" :disabled="!editable||Boolean(purchase.warehouseDocument)" :title="purchase.warehouseDocument?'本行已下推，请查看同步状态与仓库回执':''" @click="action('warehouseDispatch')">下推仓库</button></ProcurementDisabledHint></div>
          <dl class="pm-fields-grid">
            <div v-for="[label, value] in fields" :key="label">
              <dt>{{ label }}</dt>
              <dd>{{ value || "未注明" }}</dd>
            </div>
          </dl>
          <p v-if="purchase.note" class="pm-detail-note">跟进备注：{{ purchase.note || "暂无" }}</p>
        </section>
        <section v-if="purchase.warehouseDocument&&!purchase.collaboration" class="pm-info-section"><h3>仓库回执</h3><dl class="pm-fields-grid"><div v-for="[label,value] in [['下推单号',purchase.warehouseDocument.number],['下推版本',purchase.warehouseDocument.dispatchVersion],['仓库状态',purchase.warehouseDocument.feedback?'仓库已办结':'待仓库接收'],['入库单号',purchase.warehouseDocument.feedback?.warehouseNo],['仓库经办人',purchase.warehouseDocument.feedback?.handler],['回执时间',purchase.warehouseDocument.feedback?.reportedAt]]" :key="label"><dt>{{label}}</dt><dd>{{value||'待回传'}}</dd></div></dl></section><section v-if="!outsourcing&&!purchase.collaboration" class="pm-info-section"><h3>仓库验货反馈</h3><p>{{purchase.abnormalQty?`${purchase.inspection} ${purchase.abnormalQty} ${purchase.unit}`:purchase.pendingInspection?'已有到货，等待仓库完成验货':purchase.stored?'已检验合格入库':'尚无仓库验货反馈'}}</p><p class="pm-muted">{{purchase.warehouseNote||purchase.warehouseDoc?.feedback?.note||'采购端同步查看仓库验货结果；异常货物按退货或协商结果跟进。'}}</p><p v-if="purchase.warehouseDoc">仓库回执：{{purchase.warehouseDoc.number||purchase.warehouseDoc.id}}</p></section>
        <ProcurementTimingFacts :plans="purchase.server?.nodePlans || []"/>
</div>
</template>
