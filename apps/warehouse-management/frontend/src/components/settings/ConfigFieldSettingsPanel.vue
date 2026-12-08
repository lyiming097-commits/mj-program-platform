<script setup>
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import { recordRow as vRecordRow } from "@/utils/recordRow.js";
import { ChevronDown, ChevronUp, Inbox, Pencil, Trash2 } from "@lucide/vue";

import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";

defineProps({
  disabledReason: { type: String, default: "" },
  loading: Boolean,
  error: String,
  busy: Boolean,
  rows: { type: Array, required: true },
});

const emit = defineEmits(["toggle", "edit", "move", "delete"]);

</script>

<template>
  <div class="wm-settings-field-panel">
    <div class="wm-settings-list">
      <article v-for="(row, index) in rows" :key="row.key" v-record-row="{ open: () => emit('edit', row), disabled: Boolean(disabledReason) || busy || loading , reason: (Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候')) }" class="wm-settings-row wm-settings-config-row wm-settings-config-row--movement" :class="{ disabled: !row.enabled }">
        <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`${row.enabled ? '隐藏' : '显示'}${row.label}`"><input :disabled="Boolean(disabledReason) || busy || loading" type="checkbox" :checked="row.enabled" :aria-label="`${row.enabled ? '隐藏' : '显示'}${row.label}`" @change="emit('toggle', row)" /></WarehouseDisabledHint>
        <span class="wm-settings-row-name"><strong>{{ row.label }}</strong><small>{{ row.enabled ? "当前显示" : "当前隐藏" }} · {{ row.builtIn ? "系统字段" : "自定义字段" }}</small></span>
        <WarehouseStatusBadge :status="row.enabled ? '启用' : '停用'" />
        <div class="wm-table-actions">
          <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`编辑${row.label}`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button" type="button" title="编辑字段" :aria-label="`编辑${row.label}`" @click="emit('edit', row)"><Pencil class="h-4 w-4" /></button></WarehouseDisabledHint>
          <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || index === 0" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('该字段已经排在第一位'))" :label="`上移${row.label}`"><button class="wm-icon-button" type="button" title="上移" :aria-label="`上移${row.label}`" :disabled="Boolean(disabledReason) || busy || index === 0" @click="emit('move', row, -1)"><ChevronUp class="h-4 w-4" /></button></WarehouseDisabledHint>
          <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || index === rows.length - 1" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('该字段已经排在最后一位'))" :label="`下移${row.label}`"><button class="wm-icon-button" type="button" title="下移" :aria-label="`下移${row.label}`" :disabled="Boolean(disabledReason) || busy || index === rows.length - 1" @click="emit('move', row, 1)"><ChevronDown class="h-4 w-4" /></button></WarehouseDisabledHint>
          <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`${row.builtIn ? '隐藏' : '删除'}${row.label}`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button wm-icon-button-danger" type="button" :title="row.builtIn ? '系统字段只能隐藏' : '删除字段'" :aria-label="`${row.builtIn ? '隐藏' : '删除'}${row.label}`" @click="emit('delete', row)"><Trash2 class="h-4 w-4" /></button></WarehouseDisabledHint>
        </div>
      </article>
      <div v-if="!loading && !error && !rows.length" class="wm-settings-empty"><Inbox class="h-5 w-5" />暂无可配置字段</div>
    </div>
  </div>
</template>
