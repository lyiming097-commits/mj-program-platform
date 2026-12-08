<script setup>
import { isNamedCategory, displayCategoryPath, useDesktopCategoryControls } from '../utils/categoryDesktop'
import { computed, onMounted, shallowRef } from "vue";
import { Check, ClipboardCheck, PackageOpen, Search, X } from "lucide-vue-next";
import { ElMessage, ElMessageBox } from "element-plus";
import api from "../api";
import ProductWorkspaceTabs from "../components/ProductWorkspaceTabs.vue";
import { matchesSearch } from "../utils/search";
import { createUnsavedPromptBeforeClose } from "../utils/unsavedChanges";
import {
  formatTempProductGrossWeight,
  formatTempProductPackageSize,
  optionalProductDisplayRows,
} from "../utils/tempProductArchiveFields";

const desktopCategories = useDesktopCategoryControls()

const loading = shallowRef(false);
const reviewing = shallowRef(false);
const keyword = shallowRef("");
const status = shallowRef("pending");
const products = shallowRef([]);
const selectedId = shallowRef(null);

const statusOptions = [
  { label: "待审核", value: "pending" },
  { label: "已驳回", value: "rejected" },
  { label: "已转正式", value: "converted" },
];

const rows = computed(() => {
  return products.value.filter((item) => {
    const matchesStatus = status.value === "converted"
      ? item.converted
      : !item.converted && item.conversion_status === status.value;
    if (!matchesStatus) return false;
    return matchesSearch(keyword.value, [item.name, item.full_name, item.brand, item.model, item.creator_name, item.conversion_requester_name]);
  });
});

const selected = computed(() => rows.value.find((item) => item.id === selectedId.value) || rows.value[0] || null);
const pendingCount = computed(() => products.value.filter((item) => !item.converted && item.conversion_status === "pending").length);

async function loadData() {
  loading.value = true;
  try {
    const response = await api.get("/temp-products");
    products.value = response.data || [];
    if (!rows.value.some((item) => item.id === selectedId.value)) selectedId.value = rows.value[0]?.id || null;
  } finally {
    loading.value = false;
  }
}

function selectStatus(value) {
  status.value = value;
  selectedId.value = rows.value[0]?.id || null;
}

function statusLabel(item) {
  if (item.converted) return "已转正式";
  if (item.conversion_status === "rejected") return "已驳回";
  return "待审核";
}

function formatPrice(value) {
  if (value == null) return "--";
  return `¥${Number(value).toLocaleString("zh-CN", { minimumFractionDigits: 2 })}`;
}

function formatDate(value) {
  if (!value) return "--";
  return String(value).replace("T", " ").substring(0, 16);
}

function imageUrl(item) {
  return imageUrls(item)[0] || "";
}

function imageUrls(item) {
  if (Array.isArray(item?.image_urls)) return item.image_urls.filter(Boolean);
  if (!item?.image_url) return [];
  if (!String(item.image_url).startsWith("[")) return [item.image_url];
  try {
    const parsed = JSON.parse(item.image_url);
    return Array.isArray(parsed) ? parsed.filter(Boolean) : [];
  } catch { return []; }
}

function displayValue(value) {
  if (value == null || String(value).trim() === "") return "未填写";
  return String(value);
}

function pathValue(value, fallback = "未选择") {
  if (Array.isArray(value) && value.length) return value.join(" / ");
  return fallback;
}

function categoryValue(item, index) {
  const value = Array.isArray(item?.category_path) ? item.category_path[index] : "";
  if (!value && index === 2 && !item?.category_path?.length) return displayValue(item?.category);
  return displayValue(value);
}

function optionalProductSummary(item) {
  const rows = optionalProductDisplayRows(item);
  return rows.length ? rows.map(row => row.label).join("\n") : "未选择";
}

async function approve() {
  if (!selected.value) return;
  try {
    await ElMessageBox.confirm(
      `确定审核通过「${selected.value.name}」并转入正式商品库吗？`,
      "审核入库",
      { confirmButtonText: "审核通过", cancelButtonText: "取消", type: "warning" },
    );
  } catch { return; }
  reviewing.value = true;
  try {
    const response = await api.post(`/temp-products/${selected.value.id}/conversion-review/approve`, {
      note: "商品审核页审核通过",
    });
    ElMessage.success(response.message || "已审核入库");
    await loadData();
  } finally { reviewing.value = false; }
}

async function reject() {
  if (!selected.value) return;
  let note = "";
  try {
    const response = await ElMessageBox.prompt("请填写需要补充或修正的内容", "驳回申请", {
      confirmButtonText: "确认驳回",
      cancelButtonText: "取消",
      inputType: "textarea",
      inputPlaceholder: "例如：缺少清晰图片、目标类目不准确、报价依据不足",
      inputValidator: (value) => Boolean(String(value || "").trim()) || "请填写驳回原因",
      beforeClose: createUnsavedPromptBeforeClose({
        message: "当前填写的驳回原因尚未提交，退出后将不会保留。",
      }),
    });
    note = String(response.value || "").trim();
  } catch { return; }
  reviewing.value = true;
  try {
    const response = await api.post(`/temp-products/${selected.value.id}/conversion-review/reject`, { note });
    ElMessage.success(response.message || "已驳回申请");
    await loadData();
  } finally { reviewing.value = false; }
}

onMounted(() => {
  loadData();
});
</script>

<template>
  <div class="review-page">
    <ProductWorkspaceTabs />

    <header class="page-head">
      <div>
        <span class="eyebrow">商品管理</span>
        <h1><ClipboardCheck :size="21" />商品审核</h1>
        <p>集中处理临时商品转正式库申请，审核结果会同步回临时商品列表。</p>
      </div>
      <div class="pending-summary"><span>待审核</span><strong>{{ pendingCount }}</strong></div>
    </header>

    <div class="review-workspace" v-loading="loading">
      <section class="submission-panel">
        <header class="panel-title"><div><h2>申请列表</h2><span>{{ rows.length }} 条</span></div></header>
        <div class="list-filters">
          <label class="search-field">
            <Search :size="15" />
            <input v-model="keyword" type="search" placeholder="搜索简称、名称、品牌、型号或提交人" />
            <button v-if="keyword" type="button" aria-label="清除搜索" @click="keyword = ''"><X :size="14" /></button>
          </label>
          <el-select :model-value="status" @change="selectStatus">
            <el-option v-for="option in statusOptions" :key="option.value" :label="option.label" :value="option.value" />
          </el-select>
        </div>
        <div class="submission-list">
          <button
            v-for="item in rows"
            :key="item.id"
            type="button"
            class="submission-item"
            :class="{ active: selected?.id === item.id }"
            @click="selectedId = item.id"
          >
            <span class="item-icon"><PackageOpen :size="17" /></span>
            <span class="item-copy">
              <strong>{{ item.name }}</strong>
              <small>{{ item.full_name || [item.brand, item.model].filter(Boolean).join(' · ') || '产品名称待补充' }}</small>
              <span><em :class="`is-${item.conversion_status}`">{{ statusLabel(item) }}</em>{{ formatDate(item.conversion_requested_at || item.updated_at) }}</span>
            </span>
          </button>
          <el-empty v-if="!loading && !rows.length" description="当前条件下没有审核申请" :image-size="64" />
        </div>
      </section>

      <section v-if="selected" class="review-panel">
        <header class="panel-title">
          <div><h2>审核详情</h2><span>#{{ selected.id }}</span></div>
          <span class="detail-status" :class="`is-${selected.conversion_status}`">{{ statusLabel(selected) }}</span>
        </header>
        <div class="review-content">
          <div class="product-overview">
            <div class="product-image">
              <el-image v-if="imageUrl(selected)" :src="imageUrl(selected)" fit="cover" />
              <PackageOpen v-else :size="34" />
            </div>
            <div class="product-copy">
              <h3>{{ displayValue(selected.name) }}</h3>
              <p>{{ displayValue(selected.full_name) }}</p>
              <div class="tag-row"><span>{{ displayValue(selected.brand) }}</span><span>{{ displayValue(selected.model) }}</span><span>{{ pathValue(desktopCategories ? displayCategoryPath(selected.category_path) : selected.category_path, selected.category || '未分类') }}</span></div>
            </div>
            <div class="price-copy"><span>指导价</span><strong>{{ formatPrice(selected.guide_price) }}</strong><small>成本 {{ formatPrice(selected.cost_price) }}</small></div>
          </div>

          <section class="detail-section">
            <h4>关键商品信息</h4>
            <div class="detail-fields">
              <div class="detail-field"><span>产品简称</span><strong>{{ displayValue(selected.name) }}</strong></div>
              <div class="detail-field"><span>产品名称</span><strong>{{ displayValue(selected.full_name) }}</strong></div>
              <div class="detail-field"><span>一级分类</span><strong>{{ categoryValue(selected, 0) }}</strong></div>
              <div class="detail-field"><span>二级分类</span><strong>{{ categoryValue(selected, 1) }}</strong></div>
              <div class="detail-field"><span>三级分类</span><strong>{{ categoryValue(selected, 2) }}</strong></div>
              <div v-if="desktopCategories && isNamedCategory(selected.category_path?.[3])" class="detail-field"><span>子分类</span><strong>{{ categoryValue(selected, 3) }}</strong></div>
              <div class="detail-field"><span>单位</span><strong>{{ displayValue(selected.unit) }}</strong></div>
              <div class="detail-field"><span>品牌</span><strong>{{ displayValue(selected.brand) }}</strong></div>
              <div class="detail-field desktop-product-type"><span>产品类型（临时）</span><strong>{{ displayValue(selected.product_type) }}</strong></div>
              <div class="detail-field"><span>型号</span><strong>{{ displayValue(selected.model) }}</strong></div>
              <div class="detail-field"><span>金蝶代码</span><strong>{{ displayValue(selected.kingdee_code) }}</strong></div>
              <div class="detail-field"><span>生命周期</span><strong>{{ displayValue(selected.lifecycle) }}</strong></div>
              <div class="detail-field"><span>产品毛重</span><strong>{{ formatTempProductGrossWeight(selected.gross_weight) }}</strong></div>
              <div class="detail-field"><span>包装方式</span><strong>{{ displayValue(selected.packaging_method) }}</strong></div>
              <div class="detail-field"><span>配置信息</span><p class="pre-wrap">{{ displayValue(selected.configuration_info) }}</p></div>
              <div class="detail-field detail-field--wide"><span>包装尺寸</span><strong>{{ formatTempProductPackageSize(selected.package_size) }}</strong></div>
              <div class="detail-field detail-field--wide"><span>选配件</span><pre>{{ optionalProductSummary(selected) }}</pre></div>
              <div class="detail-field"><span>指导价</span><strong class="price-value">{{ formatPrice(selected.guide_price) }}</strong></div>
              <div class="detail-field"><span>成本价</span><strong class="price-value">{{ formatPrice(selected.cost_price) }}</strong></div>
            </div>
          </section>

          <section class="detail-section">
            <h4>商品图片与产品参数</h4>
            <h5>商品图片</h5>
            <div v-if="!imageUrls(selected).length" class="empty-value">未上传商品图片</div>
            <div v-else class="review-image-grid">
              <el-image
                v-for="(url, index) in imageUrls(selected)"
                :key="`${url}-${index}`"
                :src="url"
                fit="cover"
                :preview-src-list="imageUrls(selected)"
                :initial-index="index"
              />
            </div>
            <h5>产品参数</h5>
            <div v-if="selected.archive_parameters?.length" class="review-parameter-grid"><strong>方案参数</strong><strong>招标参数</strong><strong>投标参数</strong><template v-for="row in selected.archive_parameters" :key="row.id"><p>{{ displayValue(row.scheme) }}</p><p>{{ displayValue(row.tender) }}</p><p>{{ displayValue(row.bid) }}</p></template></div>
            <p v-else class="empty-value">未填写</p>
          </section>

          <section class="detail-section">
            <h4>审核信息</h4>
            <div class="detail-fields">
              <div class="detail-field"><span>提交人</span><strong>{{ displayValue(selected.conversion_requester_name || selected.creator_name) }}</strong></div>
              <div class="detail-field"><span>提交时间</span><strong>{{ formatDate(selected.conversion_requested_at) }}</strong></div>
              <div class="detail-field"><span>创建时间</span><strong>{{ formatDate(selected.created_at) }}</strong></div>
              <div class="detail-field"><span>更新时间</span><strong>{{ formatDate(selected.updated_at) }}</strong></div>
            </div>
          </section>

          <section class="detail-section"><h4>申请说明</h4><p class="pre-wrap">{{ displayValue(selected.conversion_note) }}</p></section>
          <section v-if="selected.conversion_review_note" class="detail-section review-note"><h4>最近审核意见</h4><p>{{ selected.conversion_review_note }}</p></section>
        </div>
        <footer v-if="selected.conversion_status === 'pending' && !selected.converted" class="review-actions">
          <el-button type="danger" plain size="large" :loading="reviewing" @click="reject"><X :size="15" />驳回补充</el-button>
          <el-button type="success" size="large" :loading="reviewing" @click="approve"><Check :size="15" />审核通过</el-button>
        </footer>
      </section>
      <section v-else class="review-panel empty-panel"><el-empty description="选择一条申请查看审核资料" :image-size="72" /></section>
    </div>
  </div>
</template>

<style scoped>
.review-page { min-height: 100%; color: #111827; --border: #e2e8f0; --muted: #64748b; --accent: #2563eb; }
.page-head { display: flex; min-height: 82px; align-items: center; justify-content: space-between; gap: 18px; margin-bottom: 12px; border: 1px solid var(--border); border-radius: 8px; background: #fff; padding: 14px 18px; }
.eyebrow { color: var(--accent); font-size: 12px; font-weight: 700; }
.page-head h1 { display: flex; align-items: center; gap: 8px; margin: 4px 0 0; font-size: 20px; }
.page-head p { margin: 5px 0 0; color: var(--muted); font-size: 13px; }
.pending-summary { display: flex; align-items: center; gap: 12px; border-left: 1px solid var(--border); padding-left: 20px; }
.pending-summary span { color: var(--muted); font-size: 12px; font-weight: 700; }
.pending-summary strong { color: var(--accent); font-size: 26px; font-variant-numeric: tabular-nums; }
.review-workspace { display: grid; min-height: 620px; grid-template-columns: minmax(310px, 380px) minmax(0, 1fr); gap: 12px; }
.submission-panel, .review-panel { min-height: 0; overflow: hidden; border: 1px solid var(--border); border-radius: 8px; background: #fff; }
.submission-panel { display: flex; flex-direction: column; }
.review-panel { display: flex; flex-direction: column; }
.panel-title { display: flex; min-height: 54px; flex-shrink: 0; align-items: center; justify-content: space-between; border-bottom: 1px solid var(--border); padding: 0 16px; }
.panel-title h2 { display: inline; margin: 0; font-size: 15px; }
.panel-title span { margin-left: 8px; color: var(--muted); font-size: 12px; }
.list-filters { display: grid; grid-template-columns: minmax(0, 1fr) 112px; gap: 8px; border-bottom: 1px solid var(--border); padding: 10px; }
.search-field { display: flex; height: 36px; min-width: 0; align-items: center; gap: 8px; border: 1px solid #cbd5e1; border-radius: 6px; padding: 0 10px; color: #94a3b8; }
.search-field:focus-within { border-color: var(--accent); }
.search-field input { min-width: 0; flex: 1; border: 0; outline: 0; color: #334155; }
.search-field button { display: grid; width: 22px; height: 22px; place-items: center; border: 0; background: transparent; color: #94a3b8; }
.submission-list { min-height: 0; flex: 1; overflow-y: auto; }
.submission-item { display: flex; width: 100%; align-items: flex-start; gap: 10px; border: 0; border-bottom: 1px solid #f1f5f9; background: #fff; padding: 13px; text-align: left; cursor: pointer; transition: background .16s ease, box-shadow .16s ease; }
.submission-item:hover { background: #f8fafc; }
.submission-item.active { background: #eff6ff; box-shadow: inset 3px 0 0 var(--accent); }
.item-icon { display: grid; width: 36px; height: 36px; flex-shrink: 0; place-items: center; border-radius: 6px; background: #f1f5f9; color: var(--accent); }
.item-copy { min-width: 0; flex: 1; }
.item-copy strong, .item-copy small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.item-copy strong { color: #17345e; font-size: 13px; }
.item-copy small { margin-top: 4px; color: var(--muted); font-size: 11px; }
.item-copy > span { display: flex; align-items: center; gap: 8px; margin-top: 8px; color: #94a3b8; font-size: 10px; }
.item-copy em, .detail-status { border-radius: 999px; padding: 3px 8px; background: #fff7ed; color: #c2410c; font-style: normal; font-weight: 700; }
.item-copy em.is-rejected, .detail-status.is-rejected { background: #fff1f2; color: #be123c; }
.item-copy em.is-converted, .detail-status.is-converted { background: #ecfdf5; color: #047857; }
.detail-status { margin: 0 !important; }
.review-content { min-height: 0; flex: 1; overflow-y: auto; padding: 16px; }
.product-overview { display: grid; grid-template-columns: 92px minmax(0, 1fr) auto; gap: 14px; align-items: start; border-bottom: 1px solid var(--border); padding-bottom: 16px; }
.product-image { display: grid; width: 92px; height: 92px; place-items: center; overflow: hidden; border: 1px solid var(--border); border-radius: 7px; background: #f8fafc; color: #94a3b8; }
.product-image :deep(.el-image) { width: 100%; height: 100%; }
.product-copy h3 { margin: 2px 0 7px; font-size: 18px; }
.product-copy p { max-width: 68ch; margin: 0; color: var(--muted); font-size: 12px; line-height: 1.6; }
.tag-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
.tag-row span { border-radius: 5px; background: #f1f5f9; padding: 4px 7px; color: #475569; font-size: 11px; }
.price-copy { min-width: 130px; text-align: right; }
.price-copy span, .price-copy small { display: block; color: var(--muted); font-size: 11px; }
.price-copy strong { display: block; margin: 5px 0; color: #be123c; font-size: 20px; font-variant-numeric: tabular-nums; }
.detail-section { margin-top: 14px; border: 1px solid var(--border); border-radius: 7px; padding: 13px; }
.detail-section h4 { margin: 0 0 7px; font-size: 13px; }
.detail-section p { margin: 0; color: #475569; font-size: 12px; line-height: 1.7; }
.detail-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1px; overflow: hidden; border: 1px solid var(--border); border-radius: 6px; background: var(--border); }
.detail-field { min-width: 0; background: #fff; padding: 10px 11px; }
.detail-field--wide { grid-column: 1 / -1; }
.detail-field span { display: block; color: var(--muted); font-size: 11px; }
.detail-field strong, .detail-field p, .detail-field pre { display: block; margin: 5px 0 0; color: #1f2937; font-size: 12px; line-height: 1.65; }
.detail-field strong { overflow-wrap: anywhere; }
.detail-field pre { overflow-x: auto; white-space: pre-wrap; word-break: break-word; font-family: inherit; }
.detail-field .price-value { color: #9f1239; font-size: 16px; font-variant-numeric: tabular-nums; }
.detail-section h5 { margin: 14px 0 7px; color: #334155; font-size: 12px; }
.review-image-grid { display: flex; flex-wrap: wrap; gap: 8px; }
.review-image-grid :deep(.el-image) { width: 84px; height: 84px; overflow: hidden; border: 1px solid var(--border); border-radius: 6px; background: #f8fafc; cursor: zoom-in; }
.empty-value { color: var(--muted); font-size: 12px; }
.review-parameter-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); overflow: hidden; border: 1px solid var(--border); border-radius: 6px; }
.review-parameter-grid > * { min-width: 0; margin: 0; padding: 9px 10px; border-right: 1px solid var(--border); border-bottom: 1px solid var(--border); color: #475569; font-size: 12px; line-height: 1.6; white-space: pre-wrap; }
.review-parameter-grid > :nth-child(3n) { border-right: 0; }
.review-parameter-grid > strong { background: #f8fafc; color: #334155; font-weight: 800; }
.review-note { border-color: #fecdd3; background: #fff7f8; }
.pre-wrap { white-space: pre-wrap; }
.review-actions { display: flex; flex-shrink: 0; justify-content: flex-end; gap: 8px; border-top: 1px solid var(--border); padding: 12px 16px; }
.review-actions :deep(.el-button) { margin: 0; border-radius: 6px; }
.empty-panel { display: grid; place-items: center; }
@media (max-width: 980px) { .review-workspace { grid-template-columns: 1fr; } .submission-panel { min-height: 360px; } .product-overview { grid-template-columns: 76px minmax(0, 1fr); } .price-copy { grid-column: 2; text-align: left; } }
@media (max-width: 680px) { .page-head { align-items: flex-start; flex-direction: column; } .pending-summary { width: 100%; justify-content: space-between; border-left: 0; border-top: 1px solid var(--border); padding: 10px 0 0; } .detail-fields { grid-template-columns: 1fr; } .detail-field--wide { grid-column: auto; } }
@media (max-width: 720px) { .desktop-product-type { display: none; } }
</style>
