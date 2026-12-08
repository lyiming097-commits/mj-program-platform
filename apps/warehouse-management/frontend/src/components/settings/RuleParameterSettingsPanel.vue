<script setup>
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import { recordRow as vRecordRow } from "@/utils/recordRow.js";
import {
  Activity,
  ArchiveRestore,
  ArrowDownToLine,
  ArrowUpFromLine,
  BadgeAlert,
  Calculator,
  CalendarCheck2,
  CircleSlash,
  ClipboardCheck,
  Coins,
  Inbox,
  ListChecks,
  Lock,
  MousePointerClick,
  Pencil,
  Power,
  Route,
  ScanBarcode,
  ScanLine,
  Settings2,
  Timer,
  Trash2,
  TriangleAlert,
  Truck,
  Warehouse,
} from "@lucide/vue";

import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";

defineProps({
  disabledReason: { type: String, default: "" },
  loading: Boolean,
  error: String,
  busy: Boolean,
  rows: { type: Array, required: true },
});

const emit = defineEmits(["edit", "toggle", "delete"]);
const icons = {
  activity: Activity,
  "archive-restore": ArchiveRestore,
  "arrow-down-to-line": ArrowDownToLine,
  "arrow-up-from-line": ArrowUpFromLine,
  "badge-alert": BadgeAlert,
  calculator: Calculator,
  "calendar-check-2": CalendarCheck2,
  "clipboard-check": ClipboardCheck,
  coins: Coins,
  "list-checks": ListChecks,
  lock: Lock,
  "mouse-pointer-click": MousePointerClick,
  route: Route,
  "scan-barcode": ScanBarcode,
  "scan-line": ScanLine,
  timer: Timer,
  "triangle-alert": TriangleAlert,
  truck: Truck,
  warehouse: Warehouse,
};

function iconFor(name) {
  return icons[name] || Settings2;
}
</script>

<template>
  <div class="wm-settings-field-panel">
    <div class="wm-settings-list">
      <article v-for="row in rows" :key="row.name" v-record-row="{ open: () => emit('edit', row), disabled: Boolean(disabledReason) || busy || loading , reason: (Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候')) }" class="wm-settings-row wm-settings-rule-row" :class="{ disabled: row.status === '停用' }">
        <span class="wm-settings-row-icon"><component :is="iconFor(row.icon)" class="h-4 w-4" /></span>
        <span class="wm-settings-row-name"><strong>{{ row.name }}</strong><small>{{ row.scope }} · {{ row.builtIn ? "系统参数" : "自定义参数" }}</small></span>
        <span class="wm-settings-row-description">{{ row.value }}</span>
        <WarehouseStatusBadge :status="row.status" />
        <div class="wm-table-actions">
          <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`编辑${row.name}`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button" type="button" title="编辑参数" :aria-label="`编辑${row.name}`" @click="emit('edit', row)"><Pencil class="h-4 w-4" /></button></WarehouseDisabledHint>
          <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`${row.status === '停用' ? '启用' : '停用'}${row.name}`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button" type="button" :title="row.status === '停用' ? '启用参数' : '停用参数'" :aria-label="`${row.status === '停用' ? '启用' : '停用'}${row.name}`" @click="emit('toggle', row)"><component :is="row.status === '停用' ? Power : CircleSlash" class="h-4 w-4" /></button></WarehouseDisabledHint>
          <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`删除${row.name}`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button wm-icon-button-danger" type="button" title="删除参数" :aria-label="`删除${row.name}`" @click="emit('delete', row)"><Trash2 class="h-4 w-4" /></button></WarehouseDisabledHint>
        </div>
      </article>
      <div v-if="!loading && !error && !rows.length" class="wm-settings-empty"><Inbox class="h-5 w-5" />当前公司暂无库龄阈值配置</div>
    </div>
  </div>
</template>
