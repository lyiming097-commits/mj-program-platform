<script>
import {
  Check,
  Copy,
  Edit3,
  GripVertical,
  Loader2,
  Package,
  Plus,
  Save,
  Search,
  ShieldCheck,
  Trash2,
  X,
} from "@lucide/vue";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";

export default {
  name: "ProductArchiveParametersPage",
  components: {
    Check,
    Copy,
    Edit3,
    GripVertical,
    Loader2,
    Package,
    Plus,
    Save,
    Search,
    ShieldCheck,
    Trash2,
    X,
  },
  setup() {
    return {
      ...useProductArchiveWorkspaceContext(),
      Check,
      Copy,
      Edit3,
      GripVertical,
      Loader2,
      Package,
      Plus,
      Save,
      Search,
      ShieldCheck,
      Trash2,
      X,
    };
  },
};
</script>

<template>
  <div class="min-h-0 flex flex-1 flex-col">
          <div v-if="recycleMode && (recycleLoading || recycleError)" class="shrink-0 border-b border-slate-100 px-3 py-2 text-xs font-semibold" :class="recycleError ? 'bg-red-50 text-red-600' : 'bg-blue-50 text-blue-600'">
            <span v-if="recycleLoading" class="inline-flex items-center gap-1.5"><Loader2 class="h-3.5 w-3.5 animate-spin" />正在加载{{ activeArchiveTargetMeta.recycleTitle }}</span>
            <span v-else>{{ recycleError }}</span>
          </div>
          <div
            class="crm-data-scroll product-table-drag-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing"
            @pointerdown="startTableLongDrag"
            @scroll="hideParameterListTooltip"
            @click.capture="captureTableLongDragClick"
          >
          <table class="visit-grid-table customer-list-table parameter-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm" style="min-width:97rem">
            <colgroup>
              <col style="width:48px" />
              <col style="width:300px" />
              <col style="width:300px" />
              <col style="width:300px" />
              <col style="width:50px" />
              <col style="width:50px" />
              <col style="width:50px" />
              <col style="width:220px" />
              <col style="width:230px" />
            </colgroup>
            <thead class="sticky top-0 z-30 bg-white">
              <tr>
                <th class="sticky left-0 z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-1 py-1.5 text-center font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]">序号</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">方案参数</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">招标参数</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">投标参数</th>
                <th colspan="3" class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 text-center font-semibold">参数类别</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">备注</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">关联产品</th>
              </tr>
              <tr>
                <th class="sticky left-0 z-40 border-b border-r border-gray-100 bg-white px-1 py-1 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]"></th>
                <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
                  <div class="product-table-search-filter" :class="{ 'is-active': parameterFilters.scheme }">
                    <input v-model.trim="parameterFilters.scheme" class="product-table-search-input" placeholder="搜索方案" @click.stop @mousedown.stop />
                    <button v-if="parameterFilters.scheme" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearParameterFilter('scheme')">×</button>
                  </div>
                </th>
                <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
                  <div class="product-table-search-filter" :class="{ 'is-active': parameterFilters.tender }">
                    <input v-model.trim="parameterFilters.tender" class="product-table-search-input" placeholder="搜索招标" @click.stop @mousedown.stop />
                    <button v-if="parameterFilters.tender" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearParameterFilter('tender')">×</button>
                  </div>
                </th>
                <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
                  <div class="product-table-search-filter" :class="{ 'is-active': parameterFilters.bid }">
                    <input v-model.trim="parameterFilters.bid" class="product-table-search-input" placeholder="搜索投标" @click.stop @mousedown.stop />
                    <button v-if="parameterFilters.bid" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearParameterFilter('bid')">×</button>
                  </div>
                </th>
                <th
                  v-for="tag in PARAMETER_TAG_OPTIONS"
                  :key="`${tag}-parameter-tag-filter`"
                  class="border-b border-r border-gray-100 bg-white px-1 py-1 text-center"
                >
                  <button
                    type="button"
                    class="inline-flex h-6 w-full items-center justify-center rounded border-2 text-xs font-semibold transition-colors"
                    :class="parameterCategoryFilterButtonClass(tag)"
                    :aria-pressed="parameterTagFilterActive(tag)"
                    @click.stop="toggleParameterTagFilter(tag)"
                  >
                    {{ parameterTagShortLabel(tag) }}
                  </button>
                </th>
                <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
                  <div class="product-table-search-filter" :class="{ 'is-active': parameterFilters.note }">
                    <input v-model.trim="parameterFilters.note" class="product-table-search-input" placeholder="搜索备注" @click.stop @mousedown.stop />
                    <button v-if="parameterFilters.note" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearParameterFilter('note')">×</button>
                  </div>
                </th>
                <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
                  <div class="product-table-search-filter" :class="{ 'is-active': parameterFilters.productId }">
                    <input v-model.trim="parameterFilters.productId" class="product-table-search-input" placeholder="搜索产品" @click.stop @mousedown.stop />
                    <button v-if="parameterFilters.productId" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearParameterFilter('productId')">×</button>
                  </div>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(parameter, index) in pagedParameters" :key="parameter.id" class="customer-list-row group cursor-pointer transition-colors" @click="hideParameterListTooltip(); openParameterDrawer('view', parameter)">
                <td class="sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-1.5 text-center text-[11px] font-semibold text-slate-400 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40">{{ (parameterListPage - 1) * PARAMETER_PAGE_SIZE + index + 1 }}</td>
                <td class="px-2.5 py-1.5 text-slate-600">
                  <div
                    class="parameter-table-two-line"
                    @mouseenter="showParameterListTextTooltip('方案参数', parameter.scheme, $event)"
                    @mousemove="moveParameterListTooltip($event)"
                    @mouseleave="hideParameterListTooltip"
                  >
                    <template v-if="parameter.scheme">
                      <span
                        v-for="(segment, segmentIndex) in parameterSensitiveTextSegments(parameter.scheme)"
                        :key="`${parameter.id}-scheme-${segmentIndex}`"
                        :class="productParameterDiffClass(segment)"
                      >{{ segment.text }}</span>
                    </template>
                    <template v-else>-</template>
                  </div>
                </td>
                <td class="px-2.5 py-1.5 text-slate-600">
                  <div
                    class="parameter-table-two-line"
                    @mouseenter="showParameterListTextTooltip('招标参数', parameter.tender, $event)"
                    @mousemove="moveParameterListTooltip($event)"
                    @mouseleave="hideParameterListTooltip"
                  >
                    <template v-if="parameter.tender">
                      <span
                        v-for="(segment, segmentIndex) in parameterSensitiveTextSegments(parameter.tender)"
                        :key="`${parameter.id}-tender-${segmentIndex}`"
                        :class="productParameterDiffClass(segment)"
                      >{{ segment.text }}</span>
                    </template>
                    <template v-else>-</template>
                  </div>
                </td>
                <td class="px-2.5 py-1.5 text-slate-600">
                  <div
                    class="parameter-table-two-line"
                    @mouseenter="showParameterListTextTooltip('投标参数', parameter.bid, $event)"
                    @mousemove="moveParameterListTooltip($event)"
                    @mouseleave="hideParameterListTooltip"
                  >
                    <template v-if="parameter.bid">
                      <span
                        v-for="(segment, segmentIndex) in parameterSensitiveTextSegments(parameter.bid)"
                        :key="`${parameter.id}-bid-${segmentIndex}`"
                        :class="productParameterDiffClass(segment)"
                      >{{ segment.text }}</span>
                    </template>
                    <template v-else>-</template>
                  </div>
                </td>
                <td
                  v-for="tag in PARAMETER_TAG_OPTIONS"
                  :key="`${parameter.id}-${tag}-tag`"
                  class="px-1 py-1.5 text-center"
                >
                  <span
                    class="inline-flex h-6 w-6 items-center justify-center rounded-full border text-[11px] font-bold leading-none"
                    :class="parameterTableTagSlotClass(parameter, tag)"
                    :title="parameterHasTag(parameter, tag) ? tag : ''"
                  >
                    {{ parameterHasTag(parameter, tag) ? parameterTagSymbol(tag) : '·' }}
                  </span>
                </td>
                <td class="px-2.5 py-1.5 text-slate-600">
                  <div
                    class="parameter-table-two-line"
                    @mouseenter="showParameterListTextTooltip('备注', parameter.note, $event)"
                    @mousemove="moveParameterListTooltip($event)"
                    @mouseleave="hideParameterListTooltip"
                  >{{ parameter.note || '-' }}</div>
                </td>
                <td class="px-2.5 py-1.5">
                  <div
                    class="parameter-linked-products-preview"
                    @mouseenter="showParameterListProductsTooltip(parameter, $event)"
                    @mousemove="moveParameterListTooltip($event)"
                    @mouseleave="hideParameterListTooltip"
                  >
                    <span v-for="productId in parameterLinkedProductIds(parameter)" :key="productId" class="parameter-linked-product-chip">{{ parameterProductSearchLabel(productId) }}</span>
                    <span v-if="!parameterLinkedProductIds(parameter).length" class="text-xs text-slate-300">-</span>
                  </div>
                </td>
              </tr>
              <tr v-if="!filteredParameters.length">
                <td colspan="9" class="px-4 py-16 text-center text-sm text-slate-400">{{ archiveLoading || archiveDataLoading.parameters || recycleLoading ? '正在加载参数数据...' : (recycleMode ? '参数回收站暂无记录' : '暂无参数数据') }}</td>
              </tr>
            </tbody>
          </table>
          </div>

          <div class="relative flex shrink-0 items-center justify-center rounded-b-lg border-t border-gray-100 bg-white px-4 py-2">
            <div class="absolute left-4 hidden text-xs text-gray-500 sm:block">
              共 <span class="font-medium text-gray-700">{{ parameterListTotal }}</span> 条 · 每页 {{ PARAMETER_PAGE_SIZE }} 条
            </div>
            <div class="flex items-center gap-1 rounded-md border border-gray-100 bg-gray-50 p-0.5">
              <button
                type="button"
                class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40"
                :disabled="parameterListPage <= 1"
                @click="parameterListPage = Math.max(1, parameterListPage - 1)"
              >
                上一页
              </button>
              <template v-for="(page, index) in pageNumbers(parameterListTotalPages, parameterListPage)" :key="`${page}-${index}-parameter`">
                <span v-if="page === '...'" class="px-1.5 py-1 text-xs text-gray-400">...</span>
                <button
                  v-else
                  type="button"
                  class="min-w-[28px] rounded-[4px] px-1.5 py-1 text-xs font-medium transition-all"
                  :class="page === parameterListPage ? 'bg-white text-blue-600 shadow-sm ring-1 ring-gray-200/50' : 'text-gray-600 hover:bg-white hover:text-blue-600'"
                  @click="parameterListPage = page"
                >
                  {{ page }}
                </button>
              </template>
              <button
                type="button"
                class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40"
                :disabled="parameterListPage >= parameterListTotalPages"
                @click="parameterListPage = Math.min(parameterListTotalPages, parameterListPage + 1)"
              >
                下一页
              </button>
            </div>
          </div>
          <div
            v-if="parameterListTooltip.visible"
            data-archive-list-tooltip
            class="pointer-events-none fixed z-[1200] max-h-[min(420px,calc(100vh-32px))] overflow-auto rounded-lg border border-slate-200 bg-white px-3 py-2 text-left text-xs text-slate-700 shadow-xl shadow-slate-900/15"
          >
            <div class="mb-2 border-b border-slate-100 pb-1.5 font-semibold text-slate-900">{{ parameterListTooltip.title }}</div>
            <div v-if="parameterListTooltip.type === 'products'" class="flex flex-wrap gap-1.5">
              <span
                v-for="product in parameterListTooltip.products"
                :key="product.id"
                class="max-w-full rounded border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-semibold text-slate-700"
              >{{ product.label }}</span>
            </div>
            <div v-else class="whitespace-pre-wrap break-words leading-5">
              <span
                v-for="(segment, segmentIndex) in parameterSensitiveTextSegments(parameterListTooltip.text)"
                :key="`parameter-list-tooltip-${segmentIndex}`"
                :class="productParameterDiffClass(segment)"
              >{{ segment.text }}</span>
            </div>
          </div>
  </div>
</template>
