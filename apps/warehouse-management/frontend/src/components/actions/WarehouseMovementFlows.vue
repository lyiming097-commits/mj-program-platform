<script setup>
import { computed, ref } from "vue";
import { lazyView } from "@/components/common/lazyView.js";

const WarehouseActionDialog = lazyView(() => import("./WarehouseActionDialog.vue"));
const OtherMovementDialog = lazyView(() => import("@/components/movements/other/OtherMovementDialog.vue"));
const PurchaseReceiptDialog = lazyView(() => import("@/components/movements/PurchaseReceiptDialog.vue"));
const ProductionReceiptDialog = lazyView(() => import("@/components/movements/ProductionReceiptDialog.vue"));
const ProductionIssueDialog = lazyView(() => import("@/components/movements/ProductionIssueDialog.vue"));
const SalesShipmentDialog = lazyView(() => import("@/components/movements/SalesShipmentDialog.vue"));
const ProductionReturnDialog = lazyView(() => import("@/components/movements/ProductionReturnDialog.vue"));

const props = defineProps({ action: { type: String, default: "" }, record: { type: Object, default: null }, preset: { type: Object, default: null }, suspended: Boolean });
const emit = defineEmits(["close", "dirty-change", "busy-change", "saved", "open-record", "scan-result"]);
const activeDialog = ref(null);
const specialized = { purchase: PurchaseReceiptDialog, "outsourced-inbound": PurchaseReceiptDialog, "return-inbound":ProductionReturnDialog, "production-inbound": ProductionReceiptDialog, "production-outbound": ProductionIssueDialog, "sales-outbound": SalesShipmentDialog };
const specializedComponent = computed(() => specialized[props.action]);
const isOtherMovement = computed(() => ["other-inbound", "other-outbound"].includes(props.action));
function saved(result) {
  const kind = ["purchase", "production-inbound", "outsourced-inbound", "return-inbound", "other-inbound", "inbound"].includes(props.action) ? "inbound"
    : ["sales-outbound", "other-outbound", "transfer-outbound", "outbound"].includes(props.action) ? "outbound" : "";
  emit("saved", { ...result, recordKind: kind });
}
function openRecord(record) {
  emit("open-record", { kind: ["purchase", "production-inbound", "outsourced-inbound"].includes(props.action) ? "inbound" : "outbound", record });
}
defineExpose({ discardPendingChanges: () => activeDialog.value?.discardPendingChanges?.() });
</script>

<template>
  <OtherMovementDialog v-if="isOtherMovement" ref="activeDialog" :open="true" :action="action" :record="record" :preset="preset" :suspended="suspended"
    @close="emit('close')" @dirty-change="emit('dirty-change', $event)" @busy-change="emit('busy-change', $event)" @saved="saved" @scan-result="emit('scan-result', $event)" />
  <component :is="specializedComponent" v-else-if="specializedComponent" ref="activeDialog" :open="true" :record="record" :source-kind="action==='outsourced-inbound'?'outsourced':'purchase'" :suspended="suspended"
    @close="emit('close')" @dirty-change="emit('dirty-change', $event)" @busy-change="emit('busy-change', $event)" @saved="saved" @open-record="openRecord" />
  <WarehouseActionDialog v-else-if="action" :key="action" ref="activeDialog" :open="true" :action="action" :record="record" :preset="preset" :suspended="suspended"
    @close="emit('close')" @dirty-change="emit('dirty-change', $event)" @busy-change="emit('busy-change', $event)" @saved="saved" @scan-result="emit('scan-result', $event)" />
</template>
