<script setup>
import AppSelect from "@/shared/AppSelect.vue";
import { onBeforeUnmount, onMounted, reactive, shallowRef, watch } from "vue";
import { Plus, Search } from "lucide-vue-next";
import { fetchAllProducts, fetchSubmissions } from "@/features/competitiveApi";
import { parameterTextCount } from "@/features/competitorParameters";
import StatusBadge from "@/shared/StatusBadge.vue";
import MobileCollectionForm from "@/mobile/components/MobileCollectionForm.vue";
import MobileSubmissionDrawer from "@/mobile/components/MobileSubmissionDrawer.vue";

const emit = defineEmits(["changed", "notify"]);
const rows = shallowRef([]); const pages = shallowRef(0); const total = shallowRef(0); const formOpen = shallowRef(false); const selectedId = shallowRef(""); const productMap = shallowRef(new Map()); const filters = reactive({ page: 1, pageSize: 10, q: "", status: "" }); let timer; let requestVersion = 0;
async function load() {
  const currentRequest = ++requestVersion;
  try {
    const result = await fetchSubmissions(filters, true);
    if (currentRequest !== requestVersion) return;
    rows.value = result.items; pages.value = result.pages; total.value = result.total;
  } catch (reason) {
    if (currentRequest === requestVersion) emit("notify", reason.message || "采集列表加载失败");
  }
}
watch(() => [filters.q, filters.status], () => { const changedPage = filters.page !== 1; filters.page = 1; clearTimeout(timer); if (!changedPage) timer = setTimeout(load, 200); }); watch(() => filters.page, load); onMounted(async () => { try { productMap.value = new Map((await fetchAllProducts()).map((product) => [product.id, product])); } catch (reason) { emit("notify", reason.message || "产品数据加载失败"); } await load(); });
function changed(message) { load(); emit("changed", message); }
onBeforeUnmount(() => { clearTimeout(timer); requestVersion += 1; });
</script>

<template>
  <section class="mobile-collection">
    <div class="collection-tools">
      <header><h1>我的采集</h1><button class="btn btn-primary" @click="formOpen = true"><Plus :size="15" />新增</button></header>
      <label class="search"><Search :size="16" /><input v-model="filters.q" class="control" placeholder="搜索品牌、产品或型号" /></label>
      <AppSelect v-model="filters.status" class="control status-filter" aria-label="采集状态"><option value="">采集状态</option><option>待审核</option><option>待补充</option><option>已采纳</option><option>已过期</option></AppSelect>
    </div>
    <div class="collection-body">
      <p class="total-copy">仅显示本人提交的采集记录 · 共 {{ total }} 条</p>
      <div class="cards"><button v-for="item in rows" :key="item.id" class="submission-card" @click="selectedId = item.id"><div class="card-head"><strong>{{ item.brand }} · {{ item.name }}</strong><StatusBadge :status="item.status" /></div><p>{{ item.model || '-' }}</p><b class="linked-product">{{ productMap.get(item.productId) ? `${productMap.get(item.productId).name} · ${productMap.get(item.productId).model}` : '关联产品待补充' }}</b><div class="card-foot"><span>{{ item.region }}{{ item.city ? ` / ${item.city}` : '' }} · {{ parameterTextCount(item.competitorParameterText) }} 项参数 · {{ item.attachments.length }} 个附件</span><small>{{ item.date }}</small></div></button><div v-if="!rows.length" class="empty-state">还没有采集记录</div></div>
      <footer><button class="btn" :disabled="filters.page <= 1" @click="filters.page--">上一页</button><span>{{ filters.page }} / {{ pages || 1 }}</span><button class="btn" :disabled="filters.page >= pages" @click="filters.page++">下一页</button></footer>
    </div>
  </section>
  <MobileCollectionForm :open="formOpen" @close="formOpen = false" @notify="emit('notify', $event)" @submitted="changed('竞品资料已提交审核')" />
  <MobileSubmissionDrawer :id="selectedId" @close="selectedId = ''" @notify="emit('notify', $event)" @changed="changed" />
</template>

<style scoped>
.mobile-collection { min-height: 100%; background: #f4f7fb; }.collection-tools { position: sticky; z-index: 10; top: 0; border-bottom: 1px solid #dfe7f1; background: rgba(255,255,255,.96); padding: 12px 14px; }.collection-tools header { display: flex; align-items: center; justify-content: space-between; }.mobile-collection h1 { margin: 0; color: #172d4e; font-size: 20px; }.search { position: relative; display: block; margin-top: 10px; }.search svg { position: absolute; z-index: 1; top: 13px; left: 12px; color: #94a3b8; }.search input { padding-left: 36px; }.status-filter { margin-top: 8px; }.collection-body { padding: 14px; }.cards { display: grid; gap: 10px; margin-top: 10px; }.submission-card { width: 100%; border: 1px solid #dfe7f1; border-radius: 8px; background: #fff; padding: 14px; text-align: left; box-shadow: 0 2px 8px rgba(19,43,80,.04); }.card-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; }.card-head strong { overflow: hidden; color: #132b50; font-size: 13px; text-overflow: ellipsis; white-space: nowrap; }.submission-card p { margin: 6px 0; color: #64748b; font-size: 11px; }.linked-product { display: block; overflow: hidden; margin-bottom: 10px; color: #075ff7; font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }.card-foot { display: flex; align-items: center; justify-content: space-between; gap: 8px; border-top: 1px solid #edf1f5; padding-top: 10px; }.card-foot span { min-width: 0; overflow: hidden; color: #64748b; font-size: 9px; text-overflow: ellipsis; white-space: nowrap; }.card-foot small { flex: 0 0 auto; color: #94a3b8; font-size: 9px; }.mobile-collection footer { display: flex; align-items: center; justify-content: center; gap: 10px; padding: 15px 0 4px; color: #64748b; font-size: 10px; }.total-copy { margin: 0; color: #71839d; font-size: 10px; }
</style>
