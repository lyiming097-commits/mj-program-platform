<script setup>
import { computed } from 'vue';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import { Truck, X } from '@lucide/vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import PurchaseFulfillmentDetails from './PurchaseFulfillmentDetails.vue';
import PurchaseReturnDetails from './PurchaseReturnDetails.vue';
import StatusBadge from './StatusBadge.vue';
import { canPurchase, canUseBusiness } from '../../domain/access.js';
import { readOnlyReason } from '../../domain/disabled-reasons.js';
import { outsourcingAccess, outsourcingStatus } from '../../domain/outsourcing.js';

const props = defineProps({ purchase: Object, state: Object, suspended: Boolean, writable: Boolean });
const emit = defineEmits(['close', 'action']);
const outsourcing = computed(() => props.purchase?.contractKind === 'outsourcing');
const editable = computed(() => props.writable && (canPurchase(props.state) || !props.state.server && canUseBusiness(props.state)));
const editReason = computed(() => !props.writable ? readOnlyReason(props.state) : '当前账号没有采购办理权限，需要采购人或主管岗位。');
function action(kind) { emit('action', kind, { purchaseId: props.purchase.id }); }
</script>

<template>
  <PlatformDetailDrawer :open="Boolean(purchase)" :suspended="suspended" labelled-by="pm-purchase-execution-title" @close="emit('close')">
    <template v-if="purchase">
      <header class="pm-drawer-header">
        <span class="pm-drawer-icon"><Truck :size="21" /></span>
        <div><h2 id="pm-purchase-execution-title">{{ outsourcing ? '委外执行跟进' : '采购到货与退货' }}</h2><p>{{ purchase.number || purchase.id }} · {{ purchase.name }} <StatusBadge :value="outsourcing ? outsourcingStatus(purchase) : purchase.statusLabel" /></p></div>
        <button type="button" class="pm-icon-button" aria-label="关闭采购执行详情" @click="emit('close')"><X :size="19" /></button>
      </header>
      <div class="pm-drawer-body pm-task-drawer-body pm-purchase-execution-body">
        <PurchaseFulfillmentDetails :purchase="purchase" :state="state" :writable="writable" :editable="editable" @action="(kind, payload) => emit('action', kind, payload)" />
        <PurchaseReturnDetails v-if="!outsourcing" :purchase="purchase" :state="state" :writable="writable" :editable="editable" @action="(kind, payload) => emit('action', kind, payload)" />
      </div>
      <footer class="pm-drawer-footer">
        <button type="button" class="pm-button" @click="emit('close')">关闭</button>
        <ProcurementDisabledHint v-if="outsourcing && !state.server && purchase.status === 'ordered'" :disabled="!writable || !outsourcingAccess(state, purchase)" :reason="!writable ? readOnlyReason(state) : '当前账号没有该委外采购单的办理权限。'"><button type="button" class="pm-button pm-primary" :disabled="!writable || !outsourcingAccess(state, purchase)" @click="action('outsourcingStatus')">确认加工完成</button></ProcurementDisabledHint>
        <template v-if="!outsourcing && purchase.status === 'ordered'">
          <ProcurementDisabledHint :disabled="!editable || purchase.returnAvailable <= 0" :reason="!editable ? editReason : '当前没有可申请退货的数量。'"><button type="button" class="pm-button" :disabled="!editable || purchase.returnAvailable <= 0" @click="action('return')">申请退货</button></ProcurementDisabledHint>
          <ProcurementDisabledHint :disabled="!editable" :reason="editReason"><button type="button" class="pm-button pm-primary" :disabled="!editable" @click="action('follow')">到货跟进</button></ProcurementDisabledHint>
        </template>
      </footer>
    </template>
  </PlatformDetailDrawer>
</template>

<style>
  .platform-detail-drawer-root[aria-labelledby="pm-purchase-execution-title"] { z-index: var(--mj-layer-dialog); }
</style>
