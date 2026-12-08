<script setup>
import { disabledRegion as vDisabledRegion } from "@/utils/disabledRegion.js";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseLoadingState from "@/components/common/WarehouseLoadingState.vue";
import { computed } from "vue";
import { recordRow as vRecordRow } from "@/utils/recordRow.js";
import { CircleSlash, Inbox, Pencil, Power, Printer, Trash2 } from "@lucide/vue";

import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import WarehouseTableScroll from "@/components/common/WarehouseTableScroll.vue";
import { locationBarcode, materialBarcode, warehouseBarcode } from "@/data/warehouseSelectors.js";

const props = defineProps({
  disabledReason: { type: String, default: "" },
  loading: Boolean,
  error: String,
  busy: Boolean,
  kind: { type: String, required: true },
  state: { type: Object, required: true },
  emptyMessage: { type: String, default: "暂无数据" },
});

const emit = defineEmits(["edit", "toggle", "delete", "print", "default-warehouse", "retry"]);
const companyRequired = computed(() => !props.state.meta.companyId || props.state.meta.companyId === 'all');
const rows = computed(() => {
  if (props.kind === "materials") return props.state.materials;
  if (props.kind === "warehouses") return props.state.warehouses;
  return props.state.locations;
});

function statusAction(row) {
  return row.status === "停用" ? "启用" : "停用";
}
</script>

<template>
  <WarehouseTableScroll v-if="kind === 'materials'" label="物料档案" min-width="1180px">
    <div class="wm-settings-table-shell" :class="{ 'is-loading': loading }">
      <table v-disabled-region="{ disabled: loading, reason: '正在加载数据，请稍候' }" class="wm-data-table wm-settings-data-table wm-materials-data-table">
        <thead><tr><th>物料编码</th><th>默认条码</th><th>物料名称</th><th>分类</th><th>规格</th><th>单位</th><th>默认仓库</th><th>状态</th><th>操作</th></tr></thead>
        <tbody :inert="loading ? true : undefined" :aria-busy="loading">
          <template v-if="loading && !rows.length">
            <tr v-for="slot in 5" :key="`material-skeleton-${slot}`" class="wm-settings-skeleton-row" aria-hidden="true">
              <td v-for="column in 9" :key="column"><span class="wm-settings-skeleton-cell" /></td>
            </tr>
          </template>
          <tr v-for="row in rows" :key="row.id">
            <td><span class="wm-settings-primary-cell"><strong>{{ row.code }}</strong><small>{{ row.sourceMaterialId ? '产品档案' : '尚未切换来源' }}</small></span></td>
            <td><span class="wm-settings-barcode">{{ materialBarcode(row) }}</span></td>
            <td>{{ row.name }}</td><td class="wm-settings-wrap-cell" :title="row.categoryPath"><span v-if="row.categoryId">{{ row.categoryPath }}</span><span v-else>待归类<small v-if="row.category"> · {{ row.category }}</small></span></td><td class="wm-settings-wrap-cell">{{ row.spec }}</td><td>{{ row.unit || '未填写' }}</td>
            <td><span>{{ companyRequired ? '请先选择具体公司' : row.defaultWarehouse || '未配置' }}</span><WarehouseDisabledHint :disabled="Boolean(disabledReason) || companyRequired || busy || loading" :reason="disabledReason || (companyRequired ? '请选择具体公司后配置默认仓库' : '正在加载或保存，请稍候')"><button type="button" class="wm-link-button" :disabled="Boolean(disabledReason) || companyRequired || busy || loading" :aria-label="`配置${row.code}默认仓库`" @click="emit('default-warehouse',row)">配置</button></WarehouseDisabledHint></td>
            <td><WarehouseStatusBadge :status="row.status" /><small v-if="row.blockedReason" class="block text-slate-500">{{ row.blockedReason }}</small></td>
            <td><div class="wm-table-actions">
              <WarehouseDisabledHint :disabled="companyRequired || busy || loading" :reason="companyRequired ? '打印登记需要选择具体公司' : '正在加载或保存，请稍候'" :label="`打印物料${row.code}条码`"><button :disabled="companyRequired || busy || loading" class="wm-icon-button" type="button" title="打印条码" :aria-label="`打印物料${row.code}条码`" @click="emit('print', row)"><Printer class="h-4 w-4" /></button></WarehouseDisabledHint>
            </div></td>
          </tr>
          <tr v-if="!loading && error && !rows.length"><td colspan="9"><div class="wm-settings-empty wm-settings-empty-error" role="alert"><span>{{ error }}</span><button type="button" class="wm-link-button" @click="emit('retry')">重试</button></div></td></tr>
          <tr v-else-if="!loading && !error && !rows.length"><td colspan="9"><div class="wm-settings-empty"><Inbox class="h-5 w-5" /><span>{{ emptyMessage }}</span></div></td></tr>
        </tbody>
      </table>
      <WarehouseLoadingState v-if="loading && rows.length" active instant variant="panel" label="正在刷新物料档案…" />
      <div v-if="!loading && error && rows.length" class="wm-settings-table-error" role="alert"><span>刷新失败，当前内容尚未更新：{{ error }}</span><button type="button" class="wm-link-button" @click="emit('retry')">重试</button></div>
    </div>
  </WarehouseTableScroll>

  <WarehouseTableScroll v-else-if="kind === 'warehouses'" label="仓库设置" min-width="1180px">
    <table v-disabled-region="{ disabled: loading, reason: '正在加载数据，请稍候' }" class="wm-data-table wm-settings-data-table">
      <thead><tr><th>仓库编码</th><th>仓库条码</th><th>仓库名称</th><th>类型</th><th>位置</th><th>库容使用</th><th>负责人</th><th>状态</th><th>操作</th></tr></thead>
      <tbody :inert="loading ? true : undefined" :aria-busy="loading">
        <tr v-for="row in rows" :key="row.id" v-record-row="{ open: () => emit('edit', row), disabled: Boolean(disabledReason) || busy || loading , reason: (Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候')) }">
          <td><strong>{{ row.code }}</strong></td><td><span class="wm-settings-barcode">{{ warehouseBarcode(row) }}</span></td>
          <td>{{ row.name }}<small class="block text-slate-500">{{ row.companyName }}</small></td><td>{{ row.type }}</td><td>{{ row.location }}</td>
          <td><div class="wm-settings-capacity"><strong>{{ row.capacity }}%</strong><div class="wm-progress"><span :class="{ warn: row.capacity > 75 }" :style="{ width: `${row.capacity}%` }" /></div></div></td>
          <td>{{ row.manager }}</td><td><WarehouseStatusBadge :status="row.status" /></td>
          <td><div class="wm-table-actions">
            <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`编辑仓库${row.name}`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button" type="button" title="编辑" :aria-label="`编辑仓库${row.name}`" @click="emit('edit', row)"><Pencil class="h-4 w-4" /></button></WarehouseDisabledHint>
            <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`${statusAction(row)}仓库${row.name}`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button" type="button" :title="statusAction(row)" :aria-label="`${statusAction(row)}仓库${row.name}`" @click="emit('toggle', row)"><component :is="row.status === '停用' ? Power : CircleSlash" class="h-4 w-4" /></button></WarehouseDisabledHint>
            <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`打印仓库${row.name}条码`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button" type="button" title="打印条码" :aria-label="`打印仓库${row.name}条码`" @click="emit('print', row)"><Printer class="h-4 w-4" /></button></WarehouseDisabledHint>
            <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`删除仓库${row.name}`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button wm-icon-button-danger" type="button" title="删除" :aria-label="`删除仓库${row.name}`" @click="emit('delete', row)"><Trash2 class="h-4 w-4" /></button></WarehouseDisabledHint>
          </div></td>
        </tr>
        <tr v-if="!loading && !error && !rows.length"><td colspan="9"><div class="wm-settings-empty"><Inbox class="h-5 w-5" />没有仓库资料</div></td></tr>
      </tbody>
    </table>
  </WarehouseTableScroll>

  <WarehouseTableScroll v-else label="库位设置" min-width="1540px">
    <table v-disabled-region="{ disabled: loading, reason: '正在加载数据，请稍候' }" class="wm-data-table wm-settings-data-table">
      <thead><tr><th>库位编码</th><th>库位条码</th><th>仓库 / 库区</th><th>库位分类</th><th>载具类型</th><th>周转策略</th><th>智能能力</th><th>路径标签</th><th>设计容量</th><th>库容占用</th><th>状态</th><th>操作</th></tr></thead>
      <tbody :inert="loading ? true : undefined" :aria-busy="loading">
        <tr v-for="row in rows" :key="row.id" v-record-row="{ open: () => emit('edit', row), disabled: Boolean(disabledReason) || busy || loading , reason: (Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候')) }" :class="{ 'wm-settings-risk-row': row.occupied >= 90 || row.status === '预警' }">
          <td><strong>{{ row.code }}</strong></td><td><span class="wm-settings-barcode">{{ locationBarcode(state, row.warehouseId, row.code) }}</span></td>
          <td><span class="wm-settings-primary-cell"><strong>{{ row.warehouse }}</strong><small>{{ row.companyName }} · {{ row.zone }}</small></span></td>
          <td>{{ row.category }}</td><td>{{ row.carrier }}</td><td>{{ row.strategy }}</td><td>{{ row.smart }}</td><td>{{ row.route }}</td><td>{{ row.capacity }}</td>
          <td><div class="wm-settings-capacity"><strong>{{ row.occupied }}%</strong><div class="wm-progress"><span :class="{ warn: row.occupied >= 90 }" :style="{ width: `${row.occupied}%` }" /></div></div></td>
          <td><WarehouseStatusBadge :status="row.status" /></td>
          <td><div class="wm-table-actions">
            <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`编辑库位${row.code}`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button" type="button" title="编辑" :aria-label="`编辑库位${row.code}`" @click="emit('edit', row)"><Pencil class="h-4 w-4" /></button></WarehouseDisabledHint>
            <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`${statusAction(row)}库位${row.code}`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button" type="button" :title="statusAction(row)" :aria-label="`${statusAction(row)}库位${row.code}`" @click="emit('toggle', row)"><component :is="row.status === '停用' ? Power : CircleSlash" class="h-4 w-4" /></button></WarehouseDisabledHint>
            <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`打印库位${row.code}条码`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button" type="button" title="打印条码" :aria-label="`打印库位${row.code}条码`" @click="emit('print', row)"><Printer class="h-4 w-4" /></button></WarehouseDisabledHint>
            <WarehouseDisabledHint  :disabled="Boolean(disabledReason) || busy || loading" :reason="(Boolean(disabledReason) || busy ? ((Boolean(disabledReason) ? (disabledReason) : ('正在处理当前操作，请稍候'))) : ('正在加载数据，请稍候'))" :label="`删除库位${row.code}`"><button :disabled="Boolean(disabledReason) || busy || loading" class="wm-icon-button wm-icon-button-danger" type="button" title="删除" :aria-label="`删除库位${row.code}`" @click="emit('delete', row)"><Trash2 class="h-4 w-4" /></button></WarehouseDisabledHint>
          </div></td>
        </tr>
        <tr v-if="!loading && !error && !rows.length"><td colspan="12"><div class="wm-settings-empty"><Inbox class="h-5 w-5" />没有库位资料</div></td></tr>
      </tbody>
    </table>
  </WarehouseTableScroll>
</template>
