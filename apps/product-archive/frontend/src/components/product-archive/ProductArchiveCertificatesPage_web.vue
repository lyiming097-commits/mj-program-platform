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
  name: "ProductArchiveCertificatesPage",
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
          <table class="visit-grid-table customer-list-table certificate-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm" style="min-width:82rem">
            <colgroup>
              <col style="width:48px" />
              <col style="width:260px" />
              <col style="width:180px" />
              <col style="width:150px" />
              <col style="width:120px" />
              <col style="width:220px" />
              <col style="width:230px" />
            </colgroup>
            <thead class="sticky top-0 z-30 bg-white">
              <tr>
                <th class="sticky left-0 z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-1 py-1.5 text-center font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]">序号</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">证书名称</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">证书编号</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">证书类型</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">过期时间</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">附件</th>
                <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">关联产品</th>
              </tr>
              <tr>
                <th class="sticky left-0 z-40 border-b border-r border-gray-100 bg-white px-1 py-1 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]"></th>
                <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
                  <div class="product-table-search-filter" :class="{ 'is-active': certificateFilters.name }">
                    <input v-model.trim="certificateFilters.name" class="product-table-search-input" placeholder="搜索名称" @click.stop @mousedown.stop />
                    <button v-if="certificateFilters.name" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearCertificateFilter('name')">×</button>
                  </div>
                </th>
                <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
                  <div class="product-table-search-filter" :class="{ 'is-active': certificateFilters.id }">
                    <input v-model.trim="certificateFilters.id" class="product-table-search-input" placeholder="搜索编号" @click.stop @mousedown.stop />
                    <button v-if="certificateFilters.id" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearCertificateFilter('id')">×</button>
                  </div>
                </th>
                <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
                  <select v-model="certificateFilters.type" class="crm-filter-select h-6 w-full text-xs" :class="{ 'is-active': certificateFilters.type }" @click.stop @mousedown.stop>
                    <option value="">证书类型</option>
                    <option v-for="type in certificateListTypeOptions" :key="type" :value="type">{{ type }}</option>
                  </select>
                </th>
                <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
                  <div class="product-table-search-filter" :class="{ 'is-active': certificateFilters.expireDate }">
                    <input v-model.trim="certificateFilters.expireDate" class="product-table-search-input" placeholder="搜索日期" @click.stop @mousedown.stop />
                    <button v-if="certificateFilters.expireDate" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearCertificateFilter('expireDate')">×</button>
                  </div>
                </th>
                <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
                  <div class="product-table-search-filter" :class="{ 'is-active': certificateFilters.attachment }">
                    <input v-model.trim="certificateFilters.attachment" class="product-table-search-input" placeholder="搜索附件" @click.stop @mousedown.stop />
                    <button v-if="certificateFilters.attachment" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearCertificateFilter('attachment')">×</button>
                  </div>
                </th>
                <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
                  <div class="product-table-search-filter" :class="{ 'is-active': certificateFilters.productId }">
                    <input v-model.trim="certificateFilters.productId" class="product-table-search-input" placeholder="搜索产品" @click.stop @mousedown.stop />
                    <button v-if="certificateFilters.productId" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearCertificateFilter('productId')">×</button>
                  </div>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(certificate, index) in filteredCertificates" :key="certificate.id" class="customer-list-row group cursor-pointer transition-colors" @click="hideParameterListTooltip(); openCertificateDrawer('view', certificate)">
                <td class="sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-1.5 text-center text-[11px] font-semibold text-slate-400 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40">{{ index + 1 }}</td>
                <td class="px-2.5 py-1.5">
                  <div
                    class="certificate-table-two-line font-semibold text-slate-800"
                    @mouseenter="showParameterListTextTooltip('证书名称', certificate.name, $event)"
                    @mousemove="moveParameterListTooltip($event)"
                    @mouseleave="hideParameterListTooltip"
                  >{{ certificate.name || '-' }}</div>
                </td>
                <td class="px-2.5 py-1.5 text-center font-mono text-xs text-slate-700"><div class="certificate-table-one-line">{{ certificate.id }}</div></td>
                <td class="px-2.5 py-1.5 text-center text-slate-600"><div class="certificate-table-one-line">{{ certificate.type }}</div></td>
                <td class="px-2.5 py-1.5 text-center text-slate-600"><div class="certificate-table-one-line">{{ certificateExpireDateDisplay(certificate.expireDate) }}</div></td>
                <td class="px-2.5 py-1.5 text-center">
                  <button
                    v-if="certificatePreviewKind(certificate)"
                    type="button"
                    class="certificate-table-one-line max-w-full font-semibold text-blue-600 hover:text-blue-700"
                    @mouseenter="showParameterListTextTooltip('附件', certificateAttachmentFullName(certificate), $event)"
                    @mousemove="moveParameterListTooltip($event)"
                    @mouseleave="hideParameterListTooltip"
                    @click.stop="openCertificateAttachmentPreview(certificate)"
                  >
                    {{ certificateAttachmentDisplayName(certificate) }}
                  </button>
	                  <span v-else class="text-slate-300">-</span>
	                </td>
                <td class="px-2.5 py-1.5">
                  <div
                    class="certificate-linked-products-preview"
                    @mouseenter="showCertificateListProductsTooltip(certificate, $event)"
                    @mousemove="moveParameterListTooltip($event)"
                    @mouseleave="hideParameterListTooltip"
                  >
                    <span v-for="productId in certificateProductIds(certificate)" :key="productId" class="certificate-linked-product-chip">{{ parameterProductSearchLabel(productId) }}</span>
                    <span v-if="!certificateProductIds(certificate).length" class="text-xs text-slate-300">-</span>
                  </div>
                </td>
              </tr>
              <tr v-if="!filteredCertificates.length">
                <td colspan="7" class="px-4 py-16 text-center text-sm text-slate-400">{{ archiveLoading || archiveDataLoading.certificates || recycleLoading ? '正在加载证书数据...' : (recycleMode ? '证书回收站暂无记录' : '暂无证书材料') }}</td>
              </tr>
            </tbody>
          </table>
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
            <div v-else class="whitespace-pre-wrap break-words leading-5">{{ parameterListTooltip.text }}</div>
          </div>
  </div>
</template>
