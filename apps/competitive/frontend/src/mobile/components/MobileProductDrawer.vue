<script setup>
import { computed, shallowRef, watch } from "vue";
import { ChevronDown, Layers3, PackageSearch, Trash2 } from "lucide-vue-next";

import { deleteCompetitor, fetchCompetitorDetail, fetchCompetitors, fetchProductDetail, productImageUrl } from "@/features/competitiveApi";
import { productArchiveFields } from "@/features/productArchiveFields";
import AppConfirmDialog from "@/shared/AppConfirmDialog.vue";
import AppDrawer from "@/shared/AppDrawer.vue";
import ProductParameterTabs from "@/shared/ProductParameterTabs.vue";
import MobileCompetitorProfile from "./MobileCompetitorProfile.vue";

const props = defineProps({ product: { type: Object, default: null }, access: { type: Object, required: true } });
const emit = defineEmits(["close", "notify", "deleted", "updated"]);
const competitors = shallowRef([]);
const selectedId = shallowRef("");
const loading = shallowRef(false);
const detail = shallowRef(null);
const detailLoading = shallowRef(false);
const versionLoading = shallowRef(false);
const selectorOpen = shallowRef(false);
const deleteOpen = shallowRef(false);
const pendingDiscard = shallowRef(null);
const deleting = shallowRef(false);
const profileDirty = shallowRef(false);
const productDetail = shallowRef(null);
const archiveFields = computed(() => productArchiveFields(productDetail.value || props.product));
const selected = computed(() => competitors.value.find((item) => item.id === selectedId.value) || competitors.value[0] || null);
async function load() { profileDirty.value = false; pendingDiscard.value = null; if (!props.product) { competitors.value = []; productDetail.value = null; selectedId.value = ""; return; } loading.value = true; try { const [competitorResult,detailResult]=await Promise.all([fetchCompetitors({ page:1,pageSize:100,productId:props.product.id }),fetchProductDetail(props.product.id)]); competitors.value=competitorResult.items; productDetail.value=detailResult; if (!competitors.value.some((item) => item.id === selectedId.value)) selectedId.value = competitors.value[0]?.id || ""; } catch (reason) { emit("notify", reason.message); } finally { loading.value = false; } }
async function loadDetail(id) { selectorOpen.value = false; if (!id) { detail.value = null; return; } detailLoading.value = true; try { detail.value = await fetchCompetitorDetail(id); } catch (reason) { emit("notify", reason.message || "竞品详情加载失败"); } finally { detailLoading.value = false; } }
async function switchVersion(versionId) { if (!versionId || versionId === detail.value?.selectedVersion?.id || !selectedId.value) return; versionLoading.value = true; try { detail.value = await fetchCompetitorDetail(selectedId.value, versionId); } catch (reason) { emit("notify", reason.message || "竞品版本加载失败"); } finally { versionLoading.value = false; } }
async function remove() { if (!selectedId.value) return; deleting.value = true; try { const id = selectedId.value; await deleteCompetitor(id); competitors.value = competitors.value.filter((item) => item.id !== id); selectedId.value = competitors.value[0]?.id || ""; deleteOpen.value = false; emit("deleted", id); emit("notify", "竞品已删除"); } catch (reason) { emit("notify", reason.message || "删除失败"); } finally { deleting.value = false; } }
function requestClose() { if (profileDirty.value) pendingDiscard.value = { type: "close" }; else emit("close"); }
function selectCompetitor(id) { selectorOpen.value = false; if (id === selectedId.value) return; if (profileDirty.value) pendingDiscard.value = { type: "switch", id }; else selectedId.value = id; }
function confirmDiscard() { const action = pendingDiscard.value; pendingDiscard.value = null; profileDirty.value = false; if (action?.type === "close") emit("close"); if (action?.type === "switch") selectedId.value = action.id; }
async function handleUpdated(value) { profileDirty.value = false; versionLoading.value = true; try { detail.value = await fetchCompetitorDetail(selectedId.value, value.versionId); competitors.value = competitors.value.map((item) => item.id === value.competitor.id ? value.competitor : item); emit("updated", value.competitor); } catch (reason) { emit("notify", reason.message || "竞品详情刷新失败"); } finally { versionLoading.value = false; } }
watch(() => props.product?.id, load, { immediate: true });
watch(selectedId, loadDetail, { immediate: true });
</script>

<template>
  <AppDrawer :open="Boolean(product)" title="产品与竞品资料" mobile @close="requestClose">
    <div v-if="product" class="mobile-product">
      <section class="product-hero">
        <div class="hero-image"><PackageSearch :size="30" /><img v-if="product.hasImage" :src="productImageUrl(product.id)" :alt="product.name" /></div>
        <div><small>我司产品</small><h1>{{ product.name }}</h1><p>{{ product.fullName || product.model || '-' }}</p><span>{{ product.productDomain || '-' }}</span></div>
      </section>
      <section class="metric-band"><div><small>二级分类</small><strong>{{ product.levelTwo || '-' }}</strong></div><div><small>三级分类</small><strong>{{ product.category || '-' }}</strong></div><div><small>关联竞品</small><strong>{{ competitors.length }} 个</strong></div></section>
      <section class="archive-card"><h2>产品档案</h2><dl><template v-for="field in archiveFields" :key="field[0]"><div v-if="field[2] !== 'parameter'"><dt>{{ field[0] }}</dt><dd>{{ field[1] || '暂未录入' }}</dd></div><div v-else-if="field[0] === '投标参数'" class="parameter-tabs-field"><dt class="visually-hidden">产品参数</dt><dd><ProductParameterTabs :product="productDetail || product" /></dd></div></template></dl></section>
      <section v-if="selected" class="selector-section">
        <header><span><Layers3 :size="15" /><h2>选择关联竞品</h2></span><span class="selector-meta"><small>共 {{ competitors.length }} 个</small><button v-if="access.canManage && !profileDirty" type="button" aria-label="删除当前竞品" @click="deleteOpen = true"><Trash2 :size="14" /></button></span></header>
        <button type="button" class="selector-button" :aria-expanded="selectorOpen" @click="selectorOpen = !selectorOpen"><span><strong>{{ selected.brand }} · {{ selected.name }}</strong><small>{{ selected.model || '型号待补充' }} · {{ selected.status }}</small></span><ChevronDown :size="17" :class="{ open: selectorOpen }" /></button>
        <div v-if="selectorOpen" class="selector-menu"><button v-for="item in competitors" :key="item.id" type="button" :class="{ active: item.id === selectedId }" @click="selectCompetitor(item.id)"><strong>{{ item.brand }} · {{ item.name }}</strong><small>{{ item.model || '型号待补充' }} · {{ item.regions?.join('、') || '暂无地区' }}</small></button></div>
      </section>
      <div v-if="loading || detailLoading" class="empty-state compact">正在加载...</div>
      <MobileCompetitorProfile v-else-if="detail" :detail="detail" :access="access" :show-delete="false" :version-loading="versionLoading" @editing-change="profileDirty = $event" @updated="handleUpdated" @version-change="switchVersion" @notify="emit('notify', $event)" />
      <section v-else class="empty-competitor"><PackageSearch :size="30" /><h2>暂无关联竞品资料</h2><p>该产品还没有经过审核采纳的竞品资料。</p></section>
    </div>
  </AppDrawer>
  <AppConfirmDialog :open="deleteOpen" title="删除竞品？" description="删除后该竞品、关联采集和审核记录会立即隐藏，30 天后自动物理清理。" confirm-label="删除竞品" cancel-label="取消" danger mobile @cancel="!deleting && (deleteOpen = false)" @confirm="remove" />
  <AppConfirmDialog :open="Boolean(pendingDiscard)" title="是否放弃修改" description="当前正式竞品有尚未保存的修改。" confirm-label="确认放弃" cancel-label="继续编辑" danger mobile @cancel="pendingDiscard = null" @confirm="confirmDiscard" />
</template>

<style scoped>
.mobile-product { display: grid; gap: 14px; margin: -14px; background: #f4f7fb; padding: 16px 14px 24px; }
.product-hero { display: grid; grid-template-columns: 96px minmax(0, 1fr); gap: 14px; align-items: center; border-bottom: 1px solid #e3eaf3; background: #fff; margin: -16px -14px 0; padding: 18px 14px; }.hero-image { position: relative; display: grid; width: 96px; height: 96px; place-items: center; overflow: hidden; border: 1px solid #e0e8f3; border-radius: 8px; background: #f8fafc; color: #a6b4c6; }.hero-image img { position: absolute; inset: 0; width: 100%; height: 100%; background: #fff; object-fit: contain; }.product-hero > div:last-child { min-width: 0; }.product-hero small { color: #155eef; font-size: 10px; font-weight: 700; }.product-hero h1 { margin: 5px 0 0; color: #172d4e; font-size: 18px; line-height: 1.35; }.product-hero p { margin: 7px 0 0; color: #7e8fa8; font-size: 11px; }.product-hero > div:last-child > span { display: inline-flex; margin-top: 8px; border-radius: 5px; background: #edf4ff; padding: 4px 8px; color: #155eef; font-size: 10px; font-weight: 700; }
.metric-band { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); divide: none; border-radius: 8px; background: #f6f9fc; padding: 11px 6px; text-align: center; }.metric-band > div + div { border-left: 1px solid #e7edf4; }.metric-band small, .metric-band strong { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.metric-band small { color: #91a0b5; font-size: 9px; }.metric-band strong { margin-top: 4px; color: #2a4162; font-size: 11px; }
.archive-card { overflow: hidden; border: 1px solid #dfe7f1; border-radius: 8px; background: #fff; }.archive-card h2 { margin: 0; border-bottom: 1px solid #e8eef5; padding: 12px 14px; color: #1b3152; font-size: 13px; }.archive-card dl { margin: 0; padding: 0 14px; }.archive-card dl > div { display: grid; grid-template-columns: 88px minmax(0, 1fr); gap: 10px; border-bottom: 1px solid #edf1f6; padding: 11px 0; font-size: 10px; line-height: 1.5; }.archive-card dl > div:last-child { border-bottom: 0; }.archive-card dt { color: #8a9ab1; }.archive-card dd { overflow-wrap: anywhere; margin: 0; color: #2a4162; font-weight: 600; text-align: right; white-space: pre-wrap; }
.archive-card dl > div.parameter-tabs-field { grid-template-columns: minmax(0, 1fr); padding: 12px 0; }
.parameter-tabs-field dd { min-width: 0; text-align: left; }
.visually-hidden { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); clip-path: inset(50%); white-space: nowrap; }
.selector-section { position: relative; }.selector-section > header { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; }.selector-section header > span:first-child { display: flex; align-items: center; gap: 7px; color: #155eef; }.selector-section h2 { margin: 0; color: #1b3152; font-size: 13px; }.selector-meta { display: flex; align-items: center; gap: 7px; }.selector-meta small { color: #8494ac; font-size: 9px; }.selector-meta button { display: grid; width: 28px; height: 28px; place-items: center; border: 1px solid #fecdd3; border-radius: 6px; background: #fff; color: #e11d48; }.selector-button { display: flex; width: 100%; min-height: 48px; align-items: center; justify-content: space-between; gap: 8px; border: 1px solid #cfdbea; border-radius: 8px; background: #fff; padding: 9px 12px; text-align: left; box-shadow: 0 2px 8px rgba(19,43,80,.04); }.selector-button > span { min-width: 0; }.selector-button strong,.selector-button small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.selector-button strong { color: #132b50; font-size: 11px; }.selector-button small { margin-top: 4px; color: #94a3b8; font-size: 9px; }.selector-button svg { flex: 0 0 auto; color: #6f83a0; transition: transform .16s ease; }.selector-button svg.open { transform: rotate(180deg); }.selector-menu { position: absolute; z-index: 5; top: calc(100% + 4px); right: 0; left: 0; overflow: hidden; border: 1px solid #d4deea; border-radius: 8px; background: #fff; padding: 5px; box-shadow: 0 14px 35px rgba(21,48,84,.16); }.selector-menu button { display: block; width: 100%; border: 0; border-radius: 6px; background: transparent; padding: 9px; text-align: left; }.selector-menu button.active { background: #edf4ff; }.selector-menu strong,.selector-menu small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.selector-menu strong { color: #132b50; font-size: 10px; }.selector-menu button.active strong { color: #155eef; }.selector-menu small { margin-top: 3px; color: #94a3b8; font-size: 8px; }.empty-competitor { border: 1px dashed #d8e2ef; border-radius: 8px; background: #fff; padding: 42px 18px; color: #a6b4c6; text-align: center; }.empty-competitor h2 { margin: 10px 0 0; color: #294160; font-size: 13px; }.empty-competitor p { margin: 5px 0 0; color: #8a9ab1; font-size: 10px; line-height: 1.5; }
.compact { min-height: 140px; }
</style>
