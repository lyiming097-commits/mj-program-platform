<script setup>
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import { Barcode, Box, CalendarDays, MapPin, PackageCheck, Ruler, Wallet, X } from "@lucide/vue";
import { computed, useId } from "vue";
import WarehouseDetailDrawer from "@/components/common/WarehouseDetailDrawer.vue";

import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import InventoryTrace from "./InventoryTrace.vue";
import { agingDays, availableQuantity, batchBarcode, findRecord, locationBarcode, materialBarcode, stockValue } from "@/data/warehouseSelectors.js";
import { useWarehouseStore } from "@/data/warehouseStore.js";
import { formatCurrency, formatNumber } from "@/utils/formatters.js";

const props = defineProps({
  id: { type: String, default: "" },
  busy: Boolean,
  suspended: Boolean,
  embedded: { type: Boolean, default: false },
  titleId: { type: String, default: "" },
});
const emit = defineEmits(["close", "adjust", "lock", "print", "open-record"]);
const { state } = useWarehouseStore();
const ownTitleId = `inventory-detail-title-${useId()}`;
const record = computed(() => findRecord(state, "stock", props.id));
const resolvedTitleId = computed(() => props.titleId || ownTitleId);
const detailContainerProps = computed(() => props.embedded ? {} : {
  open: Boolean(record.value),
  suspended: props.busy || props.suspended,
  labelledBy: resolvedTitleId.value,
});
const available = computed(() => availableQuantity(record.value));
function openRecord(source, returnFocusTarget) {
  emit("open-record", source, returnFocusTarget);
}
</script>

<template>
  <component
    :is="embedded ? 'div' : WarehouseDetailDrawer"
    :class="{ 'wm-embedded-detail-shell': embedded }"
    v-bind="detailContainerProps"
    @close="emit('close')"
  >
    <header v-if="!embedded" class="wm-drawer-header">
      <span class="wm-drawer-icon"><Box class="h-5 w-5" /></span>
      <div><h2 :id="resolvedTitleId">库存详情</h2><p>{{ record?.code }} · {{ record?.name }}</p></div>
      <WarehouseStatusBadge v-if="record?.status" :status="record.status" />
      <WarehouseDisabledHint  :disabled="busy || suspended" :reason="(busy ? ('正在处理当前操作，请稍候') : ('请先完成或关闭上层窗口'))" label="关闭详情"><button type="button" class="wm-icon-button" aria-label="关闭详情" :disabled="busy || suspended" @click="emit('close')"><X class="h-4 w-4" /></button></WarehouseDisabledHint>
    </header>
    <div v-if="record" class="wm-drawer-body">
      <section class="wm-drawer-section">
        <h3><PackageCheck class="h-4 w-4" />物料信息</h3>
        <dl class="wm-detail-grid"><div><dt>所属公司</dt><dd>{{ record.companyName }}</dd></div><div><dt>物料编码</dt><dd>{{ record.code }}</dd></div><div><dt>物料名称</dt><dd>{{ record.name }}</dd></div><div><dt>物料分类</dt><dd>{{ record.category }}</dd></div><div><dt>规格型号</dt><dd>{{ record.spec }}</dd></div><div><dt>计量单位</dt><dd>{{ record.unit }}</dd></div></dl>
      </section>
      <section class="wm-drawer-section">
        <h3><Barcode class="h-4 w-4" />条码与位置</h3>
        <dl class="wm-detail-grid"><div><dt>物料条码</dt><dd>{{ materialBarcode(record) }}</dd></div><div><dt>批次条码</dt><dd>{{ batchBarcode(record) }}</dd></div><div><dt>仓库</dt><dd>{{ record.warehouse }}</dd></div><div><dt>库位</dt><dd>{{ record.location }}</dd></div><div><dt>库位条码</dt><dd>{{ locationBarcode(state, record.warehouseId, record.location) }}</dd></div><div><dt>批次</dt><dd>{{ record.batch || '未分批' }}</dd></div></dl>
      </section>
      <section class="wm-drawer-section">
        <h3><Wallet class="h-4 w-4" />库存与价值</h3>
        <dl class="wm-detail-grid"><div><dt>现有库存</dt><dd>{{ formatNumber(record.onHand) }} {{ record.unit }}</dd></div><div><dt>锁定库存</dt><dd>{{ formatNumber(record.locked) }} {{ record.unit }}</dd></div><div><dt>业务预留</dt><dd>{{ formatNumber(record.businessReservedQuantity || 0) }} {{ record.unit }}</dd></div><div><dt>可分配库存</dt><dd>{{ formatNumber(available) }} {{ record.unit }}</dd></div><div><dt>采购成本</dt><dd>{{ formatCurrency(record.unitCost) }} / {{ record.unit }}</dd></div><div><dt>库存金额</dt><dd>{{ formatCurrency(stockValue(record)) }}</dd></div></dl>
      </section>
      <section class="wm-drawer-section">
        <h3><CalendarDays class="h-4 w-4" />批次与库龄</h3>
        <dl class="wm-detail-grid"><div><dt>入库日期</dt><dd><WarehouseTime :value="record.receivedDate" precision="date" /></dd></div><div><dt>当前库龄</dt><dd>{{ agingDays(state, record) }} 天</dd></div><div><dt>近 30 天出入库</dt><dd>{{ record.movement30d || 0 }} 次</dd></div><div><dt>最近变动</dt><dd><WarehouseTime :value="record.last" precision="second" /></dd></div></dl>
      </section>
      <section class="wm-drawer-section">
        <h3><Ruler class="h-4 w-4" />库存水位</h3>
      </section>
      <InventoryTrace :record="record" @open-record="openRecord" />
    </div>
    <footer v-if="record" class="wm-drawer-footer">
      <WarehouseDisabledHint  :disabled="busy || state.meta.companyId==='all'" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button type="button" class="wm-secondary-button" :disabled="busy || state.meta.companyId==='all'" @click="emit('print', record)">打印条码</button></WarehouseDisabledHint>
      <WarehouseDisabledHint  :disabled="busy || state.meta.companyId==='all'" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button type="button" class="wm-secondary-button" :disabled="busy || state.meta.companyId==='all'" @click="emit('adjust', record)">库存调整</button></WarehouseDisabledHint>
      <WarehouseDisabledHint  :disabled="busy || state.meta.companyId==='all'" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button type="button" class="wm-secondary-button" :disabled="busy || state.meta.companyId==='all'" @click="emit('lock', record)">{{ record.status === '已锁定' ? '解除锁定' : '锁定库存' }}</button></WarehouseDisabledHint>
    </footer>
  </component>
</template>
