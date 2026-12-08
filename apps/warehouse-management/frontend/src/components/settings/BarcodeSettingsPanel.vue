<script setup>
import { disabledRegion as vDisabledRegion } from "@/utils/disabledRegion.js";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import { recordRow as vRecordRow } from "@/utils/recordRow.js";
import { CircleSlash, Inbox, Pencil, Power, Printer, ScanBarcode, Trash2 } from "@lucide/vue";

import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import WarehouseTableScroll from "@/components/common/WarehouseTableScroll.vue";

defineProps({
  disabledReason: { type: String, default: "" },
  loading: Boolean,
  error: String,
  busy: Boolean,
  rules: { type: Array, required: true },
  labels: { type: Array, required: true },
});

const emit = defineEmits(["edit", "toggle", "print-rule", "delete", "print-label"]);
</script>

<template>
  <div class="wm-settings-scroll">
    <div class="wm-settings-subsection-title"><strong>条码规则</strong></div>
    <div class="wm-settings-list">
      <article v-for="row in rules" :key="row.id || row.type" v-record-row="{ open: () => emit('edit', row), disabled: Boolean(disabledReason) || busy || loading , reason: (Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候')) }" class="wm-settings-row wm-settings-rule-row">
        <span class="wm-settings-row-icon"><ScanBarcode class="h-4 w-4" /></span>
        <span class="wm-settings-row-name">
          <strong>{{ row.type }}</strong>
          <small><span class="wm-settings-barcode">{{ row.prefix }}</span> {{ row.binding }}</small>
        </span>
        <span class="wm-settings-row-description">{{ row.format }} · {{ row.scene }} · {{ row.template }}</span>
        <WarehouseStatusBadge :status="row.status" />
        <div class="wm-table-actions">
          <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`编辑${row.type}`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button" type="button" title="编辑规则" :aria-label="`编辑${row.type}`" @click="emit('edit', row)"><Pencil class="h-4 w-4" /></button></WarehouseDisabledHint>
          <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`${row.status === '停用' ? '启用' : '停用'}${row.type}`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button" type="button" :title="row.status === '停用' ? '启用规则' : '停用规则'" :aria-label="`${row.status === '停用' ? '启用' : '停用'}${row.type}`" @click="emit('toggle', row)"><component :is="row.status === '停用' ? Power : CircleSlash" class="h-4 w-4" /></button></WarehouseDisabledHint>
          <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`打印${row.type}样张`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button" type="button" title="打印样张" :aria-label="`打印${row.type}样张`" @click="emit('print-rule', row)"><Printer class="h-4 w-4" /></button></WarehouseDisabledHint>
          <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`删除${row.type}`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button wm-icon-button-danger" type="button" title="删除规则" :aria-label="`删除${row.type}`" @click="emit('delete', row)"><Trash2 class="h-4 w-4" /></button></WarehouseDisabledHint>
        </div>
      </article>
      <div v-if="!loading && !error && !rules.length" class="wm-settings-empty"><Inbox class="h-5 w-5" />暂无条码规则</div>
    </div>

    <div class="wm-settings-subsection-title">
      <div><strong>条码打印记录</strong><small>记录现有物料、批次、库位和单据条码的最近打印状态。</small></div>
    </div>
    <WarehouseTableScroll label="条码打印记录" min-width="940px">
      <table v-disabled-region="{ disabled: loading, reason: '正在加载数据，请稍候' }" class="wm-data-table wm-settings-data-table">
        <thead><tr><th>条码编号</th><th>条码类型</th><th>绑定对象</th><th>使用环节</th><th>最近打印</th><th>状态</th><th>操作</th></tr></thead>
        <tbody :inert="loading ? true : undefined" :aria-busy="loading">
          <tr v-for="label in labels" :key="label.code">
            <td><strong>{{ label.code }}</strong></td><td>{{ label.type }}</td><td>{{ label.target }}</td><td>{{ label.scene }}</td><td><WarehouseTime :value="label.printed" /></td>
            <td><WarehouseStatusBadge :status="label.status" /></td>
            <td><WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))"><button :disabled="Boolean(disabledReason) || busy || loading" type="button" class="wm-link-button" @click="emit('print-label', label)">打印</button></WarehouseDisabledHint></td>
          </tr>
          <tr v-if="!loading && !error && !labels.length"><td colspan="7"><div class="wm-settings-empty"><Inbox class="h-5 w-5" />暂无条码打印记录</div></td></tr>
        </tbody>
      </table>
    </WarehouseTableScroll>
  </div>
</template>
