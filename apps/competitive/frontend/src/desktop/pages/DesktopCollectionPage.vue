<script setup>
import AppSelect from "@/shared/AppSelect.vue";
import { onBeforeUnmount, onMounted, reactive, shallowRef, watch } from "vue";
import { Plus, Search } from "lucide-vue-next";

import { fetchAllProducts, fetchSubmissions } from "@/features/competitiveApi";
import { parameterTextCount } from "@/features/competitorParameters";
import StatusBadge from "@/shared/StatusBadge.vue";
import DesktopCollectionForm from "@/desktop/components/DesktopCollectionForm.vue";
import DesktopSubmissionDrawer from "@/desktop/components/DesktopSubmissionDrawer.vue";
import DesktopPagination from "@/desktop/components/DesktopPagination.vue";

const emit = defineEmits(["changed", "notify"]);
const rows = shallowRef([]); const loading = shallowRef(false); const pages = shallowRef(0); const total = shallowRef(0); const formOpen = shallowRef(false); const selectedId = shallowRef("");
const productMap = shallowRef(new Map());
const filters = reactive({ page: 1, pageSize: 20, q: "", status: "" }); let timer; let requestVersion = 0;
async function load() {
  const currentRequest = ++requestVersion;
  loading.value = true;
  try {
    const result = await fetchSubmissions(filters, true);
    if (currentRequest !== requestVersion) return;
    rows.value = result.items; pages.value = result.pages; total.value = result.total;
  } catch (reason) {
    if (currentRequest === requestVersion) emit("notify", reason.message || "采集列表加载失败");
  } finally {
    if (currentRequest === requestVersion) loading.value = false;
  }
}
watch(() => [filters.q, filters.status], () => { const changedPage = filters.page !== 1; filters.page = 1; clearTimeout(timer); if (!changedPage) timer = setTimeout(load, 200); }); watch(() => filters.page, load); onMounted(async () => { try { productMap.value = new Map((await fetchAllProducts()).map((product) => [product.id, product])); } catch (reason) { emit("notify", reason.message || "产品数据加载失败"); } await load(); });
function changed(message) { load(); emit("changed", message); }
onBeforeUnmount(() => { clearTimeout(timer); requestVersion += 1; });
</script>

<template>
  <section class="collection-page page-panel">
    <header class="table-actions">
      <h1 class="page-heading collection-heading">采集列表</h1>
      <button class="btn btn-primary" @click="formOpen = true"><Plus :size="15" />新增采集</button>
    </header>
    <div class="table-wrap list"><table class="data-table"><thead><tr><th>序号</th><th>竞品资料</th><th>关联我司产品</th><th>采集地区</th><th>参数</th><th>附件</th><th>状态</th><th>提交日期</th></tr><tr class="table-filter-row"><th></th><th><label class="table-filter-search"><Search :size="13" /><input v-model="filters.q" class="table-filter-control" placeholder="搜索品牌、名称或型号" /></label></th><th></th><th></th><th></th><th></th><th><AppSelect v-model="filters.status" class="table-filter-control" aria-label="采集状态"><option value="">全部状态</option><option>待审核</option><option>待补充</option><option>已采纳</option><option>已过期</option></AppSelect></th><th></th></tr></thead><tbody><tr v-for="(item, index) in rows" :key="item.id" @click="selectedId = item.id"><td>{{ (filters.page - 1) * filters.pageSize + index + 1 }}</td><td><strong>{{ item.brand }} · {{ item.name }}</strong><small>{{ item.model || '-' }}</small></td><td class="linked-product">{{ productMap.get(item.productId) ? `${productMap.get(item.productId).name} · ${productMap.get(item.productId).model || ''}` : '关联产品待补充' }}</td><td>{{ item.region }}{{ item.city ? ` / ${item.city}` : '' }}</td><td>{{ parameterTextCount(item.competitorParameterText) }} 项</td><td>{{ item.attachments.length }} 个</td><td><StatusBadge :status="item.status" /></td><td>{{ item.date }}</td></tr><tr v-if="loading"><td colspan="8" class="table-empty">正在查询数据库...</td></tr><tr v-else-if="!rows.length"><td colspan="8" class="table-empty">你还没有提交采集记录</td></tr></tbody></table></div><DesktopPagination :page="filters.page" :pages="pages" :total="total" :page-size="filters.pageSize" @change="filters.page = $event" /></section>
  <DesktopCollectionForm :open="formOpen" @close="formOpen = false" @notify="emit('notify', $event)" @submitted="changed('竞品资料已提交审核')" />
  <DesktopSubmissionDrawer :id="selectedId" @close="selectedId = ''" @notify="emit('notify', $event)" @changed="changed" />
</template>

<style scoped>
.collection-page { display: flex; min-height: 100%; flex-direction: column; overflow: hidden; }.table-actions { display: flex; min-height: 52px; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid #dfe6ee; padding: 8px 16px; }.collection-heading { font-size: 16px; font-weight: 700; }.table-filter-search { position: relative; display: block; }.table-filter-search svg { position: absolute; z-index: 1; top: 7px; left: 8px; color: #94a3b8; }.table-filter-search input { padding-left: 28px; }.list { min-height: 0; flex: 1; }.list table { min-width: 1080px; }.list tbody tr { cursor: pointer; }.list td strong, .list td small { display: block; }.list td strong { color: #132b50; font-size: 12px; }.list td small { margin-top: 3px; color: #94a3b8; font-size: 10px; }.table-empty { height: 120px !important; color: #94a3b8 !important; text-align: center; }
.linked-product { color: #075ff7 !important; }
</style>
