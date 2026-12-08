<script setup>
import { disabledRegion as vDisabledRegion } from "@/utils/disabledRegion.js";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import WarehouseLoadingState from "@/components/common/WarehouseLoadingState.vue";
import { recordRow as vRecordRow } from "@/utils/recordRow.js";
import { computed, reactive, ref, watch } from "vue";
import { usePagedWarehouseList } from '@/composables/usePagedWarehouseList.js';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
import WarehouseTableScroll from "@/components/common/WarehouseTableScroll.vue";
import WarehouseDatePicker from "@/components/common/WarehouseDatePicker.vue";
import { useWarehouseStore } from "@/data/warehouseStore.js";
import {
  ledgerExport,
  ledgerSource,
  ledgerMovementLabel,
} from "@/data/inventoryTrace.js";
import { downloadCsv } from "@/utils/warehouseFiles.js";
import { formatNumber } from "@/utils/formatters.js";

const props = defineProps({ record: { type: Object, required: true } });
const emit = defineEmits(["open-record"]);
const { state, queries } = useWarehouseStore();
const draft = reactive({ dateStart: "", dateEnd: "" });
const error=ref(''),resolvingId=ref('');
const list=usePagedWarehouseList(()=>`inventory:ledger:${props.record.id}`,'inventory/ledger',()=>({
  materialId:props.record.materialId,lotId:props.record.lotId,
  warehouseId:props.record.warehouseId,locationId:props.record.locationId,...draft,
}));
const rows=list.rows;
const loading=computed(()=>list.result.value.loading);
const load=()=>list.reload();

function hasLedgerSource(entry) {
  return Boolean(
    entry.inboundOrderLineId ||
      entry.outboundOrderLineId ||
      entry.transferOrderLineId ||
      entry.countLineId,
  );
}

async function openSource(entry, event) {
  const returnFocusTarget = event.currentTarget;
  const direct = ledgerSource(state, entry);
  if (direct) {
    emit("open-record", direct, returnFocusTarget);
    return;
  }
  if (resolvingId.value) return;
  resolvingId.value = entry.id;
  error.value = "";
  try {
    const source = await queries.inventoryLedgerSource(entry);
    if (!source) {
      error.value = "关联单据不存在或不在当前公司范围，请重新加载";
      return;
    }
    emit("open-record", source, returnFocusTarget);
  } catch (failure) {
    error.value = failure.message || "关联单据加载失败";
  } finally {
    resolvingId.value = "";
  }
}

function reset() {
  draft.dateStart = "";
  draft.dateEnd = "";
}
function updateDate(key, value) {
  draft[key] = value;
}
async function exportRows() {
  error.value='';
  const exportRecord = props.record;
  try {
  const data = ledgerExport(exportRecord, await list.exportRows());
  downloadCsv(
    `库存流水_${exportRecord.code}_${state.meta.businessDate}.csv`,
    data.headers,
    data.rows,
  );
  }catch(failure){error.value=failure.message || '库存流水导出失败';}
}
watch(
  [
    () => props.record.last,
    () => props.record.onHand,
    () => props.record.locked,
  ],
  load,
);
</script>

<template>
  <section class="wm-drawer-section" aria-label="库存流水追溯">
    <h3>库存流水</h3>
    <div class="wm-movement-flow-search">
      <button
        type="button"
        class="wm-secondary-button"
        @click="reset"
      >
        清空筛选</button
      ><WarehouseDisabledHint  :disabled="loading || list.exporting.value || Boolean(list.result.value.error) || !list.result.value.pagination.total" :reason="(loading || list.exporting.value || Boolean(list.result.value.error) ? ((loading || list.exporting.value ? ((loading ? ('正在加载数据，请稍候') : ('正在导出，请等待本次下载完成'))) : ('流水加载失败，请先重试后再导出'))) : ('当前查询没有可导出的流水'))"><button
        type="button"
        class="wm-secondary-button"
        :aria-busy="list.exporting.value"
        :disabled="loading || list.exporting.value || Boolean(list.result.value.error) || !list.result.value.pagination.total"
        @click="exportRows"
      >
        <WarehouseLoadingState v-if="list.exporting.value" variant="button" label="正在导出…" /><template v-else>导出当前流水</template>
      </button></WarehouseDisabledHint>
    </div>

    <WarehouseLoadingState :active="Boolean(resolvingId)" variant="inline" label="正在读取关联单据…" :request-key="resolvingId" />
    <p v-if="error" class="wm-form-error" role="alert">
      {{ error
      }}<button type="button" class="wm-link-button" @click="load">
        重新加载流水
      </button>
    </p>
    <WarehouseTableScroll label="库存流水明细" min-width="1100px">
      <table v-disabled-region="{ disabled: loading, reason: '正在加载数据，请稍候' }" class="wm-data-table wm-product-style-table">
        <thead>
          <tr>
            <th>时间</th>
            <th>业务类型</th>
            <th>来源单据</th>
            <th>数量变动</th>
            <th>锁定变动</th>
            <th>结存</th>
            <th>经办人</th>
            <th>说明</th>
          </tr>
          <tr class="wm-table-filter-row">
            <th>
              <div class="wm-table-date-range">
                <WarehouseDatePicker
                  :model-value="draft.dateStart"
                  control-height="28px"
                  placeholder="开始日期"
                  aria-label="流水开始日期"
                  @update:model-value="updateDate('dateStart', $event)"
                /><WarehouseDatePicker
                  :model-value="draft.dateEnd"
                  control-height="28px"
                  placeholder="结束日期"
                  aria-label="流水结束日期"
                  @update:model-value="updateDate('dateEnd', $event)"
                />
              </div>
            </th>
            <th></th><th></th><th></th><th></th><th></th><th></th><th></th>
          </tr>
        </thead>
        <tbody :inert="loading ? true : undefined" :aria-busy="loading">
          <tr v-for="entry in rows" :key="entry.id"
            v-record-row="{ open: event => openSource(entry, event), disabled: !hasLedgerSource(entry) || Boolean(resolvingId) , reason: (!hasLedgerSource(entry) ? ('该流水没有可打开的来源单据') : ('正在定位来源单据，请稍候')) }">
            <td><WarehouseTime :value="entry.occurredAt" precision="second" /></td>
            <td>{{ ledgerMovementLabel(entry) }}</td>
            <td>
              <WarehouseDisabledHint v-if="hasLedgerSource(entry)" :disabled="resolvingId === entry.id" :reason="'正在定位该流水的来源单据，请稍候'"><button

                type="button"
                class="wm-link-button"
                :disabled="resolvingId === entry.id"
                @click="openSource(entry, $event)"
              >
                {{ entry.sourceDocumentNo }}</button
              ></WarehouseDisabledHint><span v-else>{{ entry.sourceDocumentNo || "—" }}</span>
            </td>
            <td>{{ formatNumber(entry.quantityDelta) }} {{ record.unit }}</td>
            <td>{{ formatNumber(entry.lockedQuantityDelta) }}</td>
            <td>{{ formatNumber(entry.onHandAfter) }}</td>
            <td>{{ entry.effectiveUserName || entry.actorName }}</td>
            <td>{{ entry.reason || "—" }}</td>
          </tr>
          <tr v-if="!loading && !error && !list.result.value.error && !rows.length">
            <td colspan="8" class="wm-table-empty">所选期间暂无库存流水</td>
          </tr>
        </tbody>
      </table>
    </WarehouseTableScroll>
    <WarehousePagination :request-key="list.result.value.ticket" :loaded="list.result.value.hasResult" v-model:page="list.page.value" v-model:page-size="list.pageSize.value" :total="list.result.value.pagination.total" :loading="loading" :error="list.result.value.error" @retry="load" />
  </section>
</template>
