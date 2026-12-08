<script setup>
import { Check, LoaderCircle, Plus, RefreshCcw, Search, Trash2 } from "@lucide/vue";
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import ModalDialog from "@/components/ui/ModalDialog.vue";

const props = defineProps({ orderNo: { type: String, required: true }, product: { type: Object, required: true }, busy: Boolean, mutate: { type: Function, required: true } });
const emit = defineEmits(["close"]);
const error = ref("");
const submitting = ref(false);
const mode = ref(props.product.splitMode === "none" ? "no_split" : props.product.splitMode);
const items = reactive((props.product.splitItems || []).map((item) => ({
  splitNo: item.splitNo,
  category: item.category,
  subCategory: item.subCategory,
  code: item.code,
  name: item.name,
  brand: item.brand,
  source: item.source,
  owner: item.owner,
  quantity: item.quantity,
  unit: item.unit,
  drawingsText: (item.drawings || []).join("\n"),
  sheetHours: item.processHours?.sheet || 0,
  woodHours: item.processHours?.wood || 0,
  assemblyHours: item.processHours?.assembly || 0,
})));

// The prototype exposes a split-catalog picker alongside manual split rows.
// Keep catalog data remote and bounded so the dialog remains useful with a
// large product archive while preserving a manual-entry fallback.
const catalogOpen = ref(false);
const catalogQuery = ref("");
const catalogCategory = ref("");
const catalogRows = ref([]);
const catalogSelected = ref(new Set());
const catalogLoading = ref(false);
const catalogAdding = ref(false);
const catalogError = ref("");
const catalogPage = ref(1);
const catalogTotal = ref(0);
const catalogHasNext = ref(false);
let catalogRequestSequence = 0;
let catalogSearchTimer = 0;

function catalogId(item) {
  return String(item?.id || item?.productId || item?.itemId || item?.kingdeeCode || item?.productCode || "").trim();
}
function catalogCode(item) {
  return String(item?.kingdeeCode || item?.productCode || item?.code || item?.itemCode || "").trim();
}
function catalogName(item) {
  return String(item?.name || item?.productName || item?.label || item?.abbr || catalogCode(item) || "未命名产品").trim();
}
function catalogSpec(item) {
  return String(item?.model || item?.specification || item?.product_model || item?.spec_text || "").trim();
}
function catalogBrand(item) {
  return String(item?.brand || item?.product_brand || item?.brandModel || "").trim();
}
function catalogUnit(item) {
  return String(item?.unit || item?.quantityUnit || item?.quantity_unit || "件").trim() || "件";
}
function catalogCategoryValue(item) {
  const raw = item?.category;
  if (raw && typeof raw === "object") return String(raw.id || raw.code || raw.name || raw.label || "").trim();
  return String(raw || item?.categoryId || item?.categoryName || item?.category_level1 || "").trim();
}
function catalogCategoryLabel(value) {
  const labels = { finished: "成品", module: "部件", part: "零件", external: "临时外采" };
  return labels[value] || value || "未分类";
}
const catalogCategories = computed(() => {
  const values = new Map([["finished", "成品"], ["module", "部件"], ["part", "零件"], ["external", "临时外采"]]);
  for (const item of catalogRows.value) {
    const value = catalogCategoryValue(item);
    if (value) values.set(value, catalogCategoryLabel(value));
  }
  return [...values.entries()].map(([value, label]) => ({ value, label }));
});
const visibleCatalogRows = computed(() => {
  const category = catalogCategory.value.trim().toLowerCase();
  if (!category) return catalogRows.value;
  return catalogRows.value.filter((item) => catalogCategoryValue(item).toLowerCase() === category);
});
function isCatalogSelected(item) { return catalogSelected.value.has(catalogId(item)); }
function toggleCatalogItem(item) {
  const id = catalogId(item);
  if (!id) return;
  const next = new Set(catalogSelected.value);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  catalogSelected.value = next;
}
function selectVisibleCatalog() {
  const next = new Set(catalogSelected.value);
  const allSelected = visibleCatalogRows.value.length > 0 && visibleCatalogRows.value.every((item) => next.has(catalogId(item)));
  visibleCatalogRows.value.forEach((item) => {
    const id = catalogId(item);
    if (allSelected) next.delete(id);
    else if (id) next.add(id);
  });
  catalogSelected.value = next;
}
function catalogItemById(id) { return catalogRows.value.find((item) => catalogId(item) === id); }
function itemProcessHours(item, bom) {
  const direct = item?.processHours || item?.process_hours;
  if (direct && typeof direct === "object") return {
    sheet: Number(direct.sheet || direct.sheetHours || 0),
    wood: Number(direct.wood || direct.woodHours || 0),
    assembly: Number(direct.assembly || direct.assemblyHours || 0),
  };
  const source = bom?.processHours || bom?.process_hours || bom?.detail?.processHours;
  if (source && typeof source === "object") return {
    sheet: Number(source.sheet || source.sheetHours || 0),
    wood: Number(source.wood || source.woodHours || 0),
    assembly: Number(source.assembly || source.assemblyHours || 0),
  };
  return { sheet: 0, wood: 0, assembly: 0 };
}
function itemDrawings(item, bom) {
  const values = [
    ...(Array.isArray(item?.drawings) ? item.drawings : []),
    ...(Array.isArray(item?.attachments) ? item.attachments : []),
    ...(Array.isArray(bom?.drawings) ? bom.drawings : []),
    ...(Array.isArray(bom?.attachments) ? bom.attachments : []),
    item?.drawingPdf,
    item?.sourceFile,
    item?.cadFile,
    item?.pdf,
    bom?.drawingPdf,
    bom?.sourceFile,
    bom?.cadFile,
    bom?.pdf,
  ];
  return [...new Set(values.map((value) => String(value || "").trim()).filter(Boolean))];
}
function normalizedCatalogItem(item, bom) {
  const categoryRaw = catalogCategoryValue(item).toLowerCase();
  const category = ["finished", "module", "part", "external"].includes(categoryRaw)
    ? categoryRaw
    : categoryRaw.includes("成品") ? "finished" : categoryRaw.includes("部件") ? "module" : "part";
  const processHours = itemProcessHours(item, bom);
  const snapshot = { ...item, bom: bom || null };
  return {
    category,
    subCategory: String(item?.subCategory || item?.sub_category || "").trim(),
    code: catalogCode(item),
    name: catalogName(item),
    brand: catalogBrand(item),
    source: "内部产品库",
    owner: "",
    quantity: Number(item?.quantity || item?.defaultQuantity || props.product.quantity || 1),
    unit: catalogUnit(item),
    drawingsText: itemDrawings(item, bom).join("\n"),
    sheetHours: processHours.sheet,
    woodHours: processHours.wood,
    assemblyHours: processHours.assembly,
    catalogSnapshot: snapshot,
  };
}
async function loadCatalog({ reset = false, page = 1 } = {}) {
  if (catalogLoading.value && !reset) return;
  const sequence = ++catalogRequestSequence;
  const nextPage = reset ? 1 : page;
  catalogLoading.value = true;
  catalogError.value = "";
  try {
    const response = await productionOrderApi.productCatalog({ q: catalogQuery.value.trim(), page: nextPage, pageSize: 30 });
    if (sequence !== catalogRequestSequence) return;
    const incoming = Array.isArray(response?.items) ? response.items : [];
    if (reset) catalogRows.value = incoming;
    else {
      const existing = new Set(catalogRows.value.map(catalogId));
      catalogRows.value = [...catalogRows.value, ...incoming.filter((item) => !existing.has(catalogId(item)))];
    }
    catalogPage.value = Number(response?.page || nextPage);
    catalogTotal.value = Number(response?.total || catalogRows.value.length);
    catalogHasNext.value = catalogPage.value * Number(response?.pageSize || 30) < catalogTotal.value;
    nextTick();
  } catch (reason) {
    if (sequence === catalogRequestSequence) {
      catalogError.value = reason instanceof Error ? reason.message : "产品库读取失败，可继续手工添加拆单项";
      if (reset) catalogRows.value = [];
    }
  } finally {
    if (sequence === catalogRequestSequence) catalogLoading.value = false;
  }
}
function openCatalog() {
  catalogOpen.value = true;
  if (!catalogRows.value.length && !catalogLoading.value) loadCatalog({ reset: true });
}
function closeCatalog() { catalogOpen.value = false; }
function scheduleCatalogSearch() {
  window.clearTimeout(catalogSearchTimer);
  catalogSearchTimer = window.setTimeout(() => loadCatalog({ reset: true }), 220);
}
async function addSelectedCatalogItems() {
  if (catalogAdding.value) return;
  catalogAdding.value = true;
  try {
    const selected = [...catalogSelected.value].map(catalogItemById).filter(Boolean);
    if (!selected.length) return;
    let bomByKey = new Map();
    try {
      const ids = selected.map((item) => item?.id || item?.productId || item?.itemId).filter(Boolean);
      const codes = selected.map(catalogCode).filter(Boolean);
      const response = await productionOrderApi.productBoms({ productIds: ids.join(","), kingdeeCodes: codes.join(",") });
      for (const entry of response?.items || []) {
        const product = entry?.product || {};
        const key = String(product.id || product.productId || product.kingdeeCode || "").trim();
        if (key) bomByKey.set(key, entry.bom || entry);
        if (product.kingdeeCode) bomByKey.set(String(product.kingdeeCode).trim(), entry.bom || entry);
      }
    } catch (reason) {
      // BOM is an enrichment. Product selection remains usable when the archive
      // has no BOM or is temporarily unavailable.
      catalogError.value = reason instanceof Error ? `${reason.message}（已按产品资料加入）` : "BOM读取失败，已按产品资料加入";
    }
    const existingKeys = new Set(items.map((item) => `${item.code}|${item.name}`.toLowerCase()));
    selected.forEach((item) => {
      const idKey = String(item.id || item.productId || item.itemId || catalogCode(item) || "").trim();
      const bom = bomByKey.get(idKey) || bomByKey.get(catalogCode(item));
      const row = normalizedCatalogItem(item, bom);
      const duplicateKey = `${row.code}|${row.name}`.toLowerCase();
      if (!row.name || existingKeys.has(duplicateKey)) return;
      existingKeys.add(duplicateKey);
      items.push(row);
    });
    catalogSelected.value = new Set();
    catalogOpen.value = false;
  } finally {
    catalogAdding.value = false;
  }
}

watch(catalogCategory, () => { catalogSelected.value = new Set(); });
onBeforeUnmount(() => {
  window.clearTimeout(catalogSearchTimer);
  catalogRequestSequence += 1;
});

function addItem() {
  items.push({ category: "part", subCategory: "", code: "", name: "", brand: "", source: "内部产品库", owner: "", quantity: props.product.quantity, unit: props.product.unit, drawingsText: "", sheetHours: 0, woodHours: 0, assemblyHours: 0 });
}
function removeItem(index) { items.splice(index, 1); }
function appendDrawingFiles(event, item) {
  const names = [...(event?.target?.files || [])].map((file) => file.name).filter(Boolean);
  if (!names.length) return;
  const current = String(item.drawingsText || "").split("\n").map((value) => value.trim()).filter(Boolean);
  item.drawingsText = [...new Set([...current, ...names])].join("\n");
  if (event?.target) event.target.value = "";
}
function payloadItems() {
  return items.map((item) => ({
    ...item,
    drawings: item.drawingsText.split("\n").map((value) => value.trim()).filter(Boolean),
    processHours: { sheet: Number(item.sheetHours || 0), wood: Number(item.woodHours || 0), assembly: Number(item.assemblyHours || 0) },
  }));
}
const operationBusy = computed(() => props.busy || submitting.value || catalogAdding.value);
function requestClose() {
  if (operationBusy.value) return;
  emit("close");
}
async function save() {
  if (operationBusy.value) return;
  error.value = "";
  if (mode.value === "split" && !items.length) { error.value = "选择拆单时至少添加一个拆单项"; return; }
  if (mode.value === "split" && items.some((item) => !item.name || !item.quantity)) { error.value = "请补全每个拆单项的名称和数量"; return; }
  submitting.value = true;
  try {
    await props.mutate(async () => {
      if (mode.value === "split") return productionOrderApi.replaceSplits(props.orderNo, props.product.productNo, payloadItems());
      if (props.product.splitItems?.length) await productionOrderApi.replaceSplits(props.orderNo, props.product.productNo, []);
      return productionOrderApi.setSplitMode(props.orderNo, props.product.productNo, "no_split");
    });
    emit("close");
  } catch (reason) { error.value = reason instanceof Error ? reason.message : "拆单保存失败"; }
  finally { submitting.value = false; }
}
</script>

<template>
  <ModalDialog :title="`${product.name} · 拆单决策`" wide :busy="operationBusy" @close="requestClose">
    <div class="form-stack">
      <p v-if="error" class="inline-alert is-error" role="alert">{{ error }}</p>
      <div class="segmented-control" role="group" aria-label="拆单方式">
        <button type="button" :class="{ active: mode === 'no_split' }" @click="mode = 'no_split'">不拆单，整件推进</button>
        <button type="button" :class="{ active: mode === 'split' }" @click="mode = 'split'">拆单，各明细独立推进</button>
      </div>
      <section v-if="mode === 'split'" class="form-section">
        <div class="section-title-row"><div><h3>拆单明细</h3><p>来源、责任人、数量、图纸和工时将随明细进入采购及车间任务。</p></div><div class="row-actions"><button class="secondary-button" type="button" @click="openCatalog"><Search /> 从产品库添加</button><button class="secondary-button" type="button" @click="addItem"><Plus /> 手工添加</button></div></div>
        <section v-if="catalogOpen" class="split-catalog-panel" aria-label="拆单产品库">
          <div class="split-catalog-toolbar">
            <label class="search-box"><Search /><span class="sr-only">搜索产品库</span><input v-model.trim="catalogQuery" aria-label="搜索产品库" placeholder="搜索产品编码、名称或规格" @input="scheduleCatalogSearch" /></label>
            <select v-model="catalogCategory" aria-label="产品分类"><option value="">全部分类</option><option v-for="category in catalogCategories" :key="category.value" :value="category.value">{{ category.label }}</option></select>
            <button class="icon-button" type="button" title="刷新产品库" aria-label="刷新产品库" :disabled="catalogLoading" @click="loadCatalog({ reset: true })"><RefreshCcw :class="{ spinning: catalogLoading }" /></button>
            <button class="secondary-button" type="button" @click="closeCatalog">收起</button>
          </div>
          <p v-if="catalogError" class="inline-alert is-warning" role="alert"><span>{{ catalogError }}</span></p>
          <div class="split-catalog-selection-bar"><label><input type="checkbox" :checked="visibleCatalogRows.length > 0 && visibleCatalogRows.every(isCatalogSelected)" :indeterminate="visibleCatalogRows.length > 0 && visibleCatalogRows.some(isCatalogSelected) && !visibleCatalogRows.every(isCatalogSelected)" @change="selectVisibleCatalog" /> 全选当前结果</label><span>已选 {{ catalogSelected.size }} 项<span v-if="catalogTotal"> · 共 {{ catalogTotal }} 项</span></span><button class="primary-button compact-button" type="button" :disabled="catalogAdding || !catalogSelected.size" @click="addSelectedCatalogItems"><Check /> {{ catalogAdding ? "加入中" : "加入拆单" }}</button></div>
          <div class="table-scroll split-catalog-table-wrap"><table class="data-table split-catalog-table"><thead><tr><th aria-label="选择" /><th>编码</th><th>产品名称</th><th>规格 / 品牌</th><th>单位</th><th>分类</th></tr></thead><tbody><tr v-if="catalogLoading && !catalogRows.length"><td colspan="6" class="empty-table"><LoaderCircle class="spinning" /> 正在读取产品库</td></tr><tr v-else-if="!visibleCatalogRows.length"><td colspan="6" class="empty-table">{{ catalogError ? '产品库暂不可用，可手工添加' : '没有匹配的产品' }}</td></tr><tr v-for="item in visibleCatalogRows" :key="catalogId(item)" class="split-catalog-row" :class="{ selected: isCatalogSelected(item) }" @click="toggleCatalogItem(item)"><td><input type="checkbox" :checked="isCatalogSelected(item)" aria-label="选择产品" @click.stop @change="toggleCatalogItem(item)" /></td><td class="font-mono">{{ catalogCode(item) || '-' }}</td><td><strong>{{ catalogName(item) }}</strong></td><td>{{ catalogSpec(item) || '-' }}<small v-if="catalogBrand(item)">{{ catalogBrand(item) }}</small></td><td>{{ catalogUnit(item) }}</td><td>{{ catalogCategoryLabel(catalogCategoryValue(item)) }}</td></tr></tbody></table></div>
          <button v-if="catalogHasNext" class="text-button split-catalog-more" type="button" :disabled="catalogLoading" @click="loadCatalog({ page: catalogPage + 1 })">{{ catalogLoading ? '正在加载…' : '加载更多产品' }}</button>
        </section>
        <div v-for="(item, index) in items" :key="index" class="line-editor split-line-editor">
          <div class="line-editor-head"><strong>拆单项 {{ index + 1 }}</strong><button class="icon-button danger" type="button" title="删除拆单项" @click="removeItem(index)"><Trash2 /></button></div>
          <div class="form-grid columns-4">
            <label><span>类别</span><select v-model="item.category"><option value="finished">成品</option><option value="module">部件</option><option value="part">零件</option><option value="external">临时外采</option></select></label>
            <label><span>编码</span><input v-model.trim="item.code" /></label>
            <label class="span-2"><span>名称</span><input v-model.trim="item.name" required /></label>
            <label><span>来源</span><select v-model="item.source"><option>内部产品库</option><option>BOM 清单</option><option>临时外采</option><option>库存</option></select></label>
            <label><span>品牌</span><input v-model.trim="item.brand" /></label>
            <label><span>责任人</span><input v-model.trim="item.owner" /></label>
            <label><span>数量 / 单位</span><span class="joined-inputs"><input v-model.number="item.quantity" type="number" min="0.001" step="0.001" /><input v-model.trim="item.unit" /></span></label>
            <label><span>钣金工时</span><input v-model.number="item.sheetHours" type="number" min="0" step="0.01" /></label>
            <label><span>木工工时</span><input v-model.number="item.woodHours" type="number" min="0" step="0.01" /></label>
            <label><span>装配工时</span><input v-model.number="item.assemblyHours" type="number" min="0" step="0.01" /></label>
            <label><span>子类别</span><input v-model.trim="item.subCategory" /></label>
            <label class="span-4"><span>图纸或附件引用（每行一项）</span><textarea v-model="item.drawingsText" rows="2" /><span class="attachment-picker"><input type="file" multiple accept=".pdf,.dwg,.dxf,.step,.stp,.iges,.igs,.zip,.rar,.7z,image/*" @change="appendDrawingFiles($event, item)" />选择本地图纸文件</span></label>
          </div>
        </div>
      </section>
    </div>
    <template #footer><button class="secondary-button" type="button" :disabled="operationBusy" @click="requestClose">取消</button><button class="primary-button" type="button" :disabled="operationBusy" @click="save">{{ operationBusy ? "保存中" : "保存拆单决策" }}</button></template>
  </ModalDialog>
</template>

<style scoped>
.split-catalog-panel { display: grid; gap: 8px; margin: 10px 0 14px; border: 1px solid #dbe3ee; border-radius: 7px; background: #f8fafc; padding: 10px; }
.split-catalog-toolbar { display: flex; min-width: 0; align-items: center; gap: 8px; }
.split-catalog-toolbar .search-box { flex: 1 1 280px; min-width: 180px; }
.split-catalog-toolbar select { min-width: 120px; }
.split-catalog-selection-bar { display: flex; min-width: 0; align-items: center; gap: 12px; color: #64748b; font-size: 11px; }
.split-catalog-selection-bar label { display: inline-flex; align-items: center; gap: 6px; color: #475569; font-weight: 700; }
.split-catalog-selection-bar > span { margin-right: auto; }
.split-catalog-table-wrap { max-height: 260px; border: 1px solid #e2e8f0; background: #fff; }
.split-catalog-table { min-width: 720px; }
.split-catalog-table th, .split-catalog-table td { padding: 7px 8px; }
.split-catalog-row { cursor: pointer; }
.split-catalog-row:hover td, .split-catalog-row.selected td { background: #eff6ff; }
.split-catalog-row td small { display: block; margin-top: 2px; color: #94a3b8; font-size: 10px; }
.split-catalog-more { justify-self: center; }
.attachment-picker {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 5px;
  color: #2563eb;
  font-size: 11px;
  cursor: pointer;
}
.attachment-picker input { max-width: 180px; color: #64748b; font-size: 11px; }
@media (max-width: 640px) {
  .split-catalog-toolbar { align-items: stretch; flex-wrap: wrap; }
  .split-catalog-toolbar .search-box { flex-basis: 100%; }
  .split-catalog-selection-bar { align-items: flex-start; flex-wrap: wrap; }
  .split-catalog-selection-bar > span { margin-right: 0; }
}
</style>
