<script setup>
import { computed, ref, shallowRef, watch } from "vue";
import { Download, ExternalLink, FileText, MapPin, Pencil, Save, Trash2, X } from "lucide-vue-next";

import { attachmentUrl, productImageUrl, updateCompetitor } from "@/features/competitiveApi";
import { useProtectedAttachments } from "@/composables/useProtectedAttachments";
import {
  competitorDraft,
  competitorPayloadKey,
  competitorUpdatePayload,
} from "@/features/competitorPayload";
import { productArchiveFields } from "@/features/productArchiveFields";
import AppConfirmDialog from "@/shared/AppConfirmDialog.vue";
import CompetitorEditForm from "@/shared/CompetitorEditForm.vue";
import CompetitorVersionSelect from "@/shared/CompetitorVersionSelect.vue";
import MediaPreviewDialog from "@/shared/MediaPreviewDialog.vue";
import ProductParameterTabs from "@/shared/ProductParameterTabs.vue";
import StatusBadge from "@/shared/StatusBadge.vue";
import MobileLocationPreview from "./MobileLocationPreview.vue";

const props = defineProps({
  detail: { type: Object, required: true },
  access: { type: Object, required: true },
  showDelete: { type: Boolean, default: true },
  versionLoading: { type: Boolean, default: false },
});
const emit = defineEmits(["delete-request", "editing-change", "notify", "updated", "version-change"]);
const tab = shallowRef("company");
const draft = ref(null);
const editing = shallowRef(false);
const saving = shallowRef(false);
const discardOpen = shallowRef(false);
const { mediaPreview, downloadingId, downloadAttachment } = useProtectedAttachments(
  (message) => emit("notify", message),
);
const originalPayloadKey = shallowRef("");
const tabs = [["company", "竞品资料"], ["regions", "地区资料"], ["media", "富媒体资料"], ["history", "版本记录"]];
const archiveFields = computed(() => productArchiveFields(props.detail.product));
const latestSource = computed(() => props.detail.regionSources?.[0] || null);
function hasCoordinates(item) {
  return item?.latitude != null
    && item?.longitude != null
    && Number.isFinite(Number(item.latitude))
    && Number.isFinite(Number(item.longitude));
}
function coordinateText(item) {
  if (!hasCoordinates(item)) return "";
  return `经度 ${Number(item.longitude).toFixed(6)} · 纬度 ${Number(item.latitude).toFixed(6)}`;
}
function previewProductImage() {
  mediaPreview.value = {
    id: `product-${props.detail.product.id}`,
    name: `${props.detail.product.name} · 产品档案主图`,
    type: "image/jpeg",
    previewUrl: productImageUrl(props.detail.product.id, "preview"),
  };
}
function previewAttachment(item) {
  mediaPreview.value = {
    id: item.id,
    name: item.name,
    type: item.type,
    previewUrl: attachmentUrl(item.submissionId, item.id),
  };
}
const dirty = computed(() => Boolean(
  editing.value
  && draft.value
  && competitorPayloadKey(draft.value) !== originalPayloadKey.value,
));

function startEditing() {
  draft.value = competitorDraft(props.detail);
  originalPayloadKey.value = competitorPayloadKey(draft.value);
  tab.value = "company";
  editing.value = true;
}

function stopEditing() {
  editing.value = false;
  draft.value = null;
  originalPayloadKey.value = "";
  discardOpen.value = false;
}

async function save() {
  if (!draft.value || !dirty.value) return;
  saving.value = true;
  try {
    const result = await updateCompetitor(
      props.detail.competitor.id,
      competitorUpdatePayload(draft.value),
    );
    stopEditing();
    emit("updated", {
      competitor: result.competitor,
      versionId: result.release?.id || props.detail.selectedVersion?.id || "",
    });
    emit("notify", "正式竞品已保存");
  } catch (reason) {
    emit("notify", reason.message || "正式竞品保存失败");
  } finally {
    saving.value = false;
  }
}

watch(() => props.detail.competitor.id, () => { tab.value = "company"; stopEditing(); });
watch(dirty, (value) => emit("editing-change", value), { immediate: true });
</script>

<template>
  <div class="mobile-detail">
    <template v-if="editing && draft">
      <section class="edit-identity"><div><span>正在编辑正式竞品</span><strong>{{ draft.brand }} · {{ draft.name }}</strong></div><small>{{ detail.product.name }}</small></section>
      <form :id="`mobile-formal-competitor-edit-${detail.competitor.id}`" @submit.prevent="save"><CompetitorEditForm v-model="draft" :parameter-source="detail.parameterSource" mobile /></form>
      <div class="mobile-edit-actions"><button type="button" class="btn" :disabled="saving" @click="dirty ? (discardOpen = true) : stopEditing()"><X :size="15" />取消</button><button type="submit" class="btn btn-primary" :form="`mobile-formal-competitor-edit-${detail.competitor.id}`" :disabled="saving || !dirty"><Save :size="15" />{{ saving ? '保存中...' : '保存修改' }}</button></div>
    </template>

    <template v-else>
      <nav class="detail-tabs" aria-label="竞品资料分类"><button v-for="item in tabs" :key="item[0]" type="button" :class="{ active: tab === item[0] }" @click="tab = item[0]">{{ item[1] }}</button></nav>

      <template v-if="tab === 'company'">
        <section class="identity"><div><strong>{{ detail.competitor.brand }} · {{ detail.competitor.name }}</strong><p>{{ detail.competitor.model || '型号待补充' }}</p></div><StatusBadge :status="detail.competitor.status" /></section>
        <section class="mobile-section"><h3>我司产品</h3><dl><template v-for="field in archiveFields" :key="field[0]"><div v-if="field[2] !== 'parameter'" :class="{ wide: ['规格描述', '备注'].includes(field[0]) }"><dt>{{ field[0] }}</dt><dd>{{ field[1] || '-' }}</dd></div><div v-else-if="field[0] === '投标参数'" class="wide parameter-tabs-field"><dt class="visually-hidden">产品参数</dt><dd><ProductParameterTabs :product="detail.product" /></dd></div></template></dl></section>
        <section class="mobile-section"><header class="competitor-section-head"><h3>竞品</h3><CompetitorVersionSelect :model-value="detail.selectedVersion?.id || ''" :versions="detail.versions || []" :loading="versionLoading" mobile @update:model-value="emit('version-change', $event)" /></header><dl><div><dt>品牌</dt><dd>{{ detail.competitor.brand || '-' }}</dd></div><div><dt>产品名称</dt><dd>{{ detail.competitor.name || '-' }}</dd></div><div><dt>型号</dt><dd>{{ detail.competitor.model || '-' }}</dd></div><div><dt>单价</dt><dd>{{ detail.competitor.price || '-' }}</dd></div><div><dt>经销商</dt><dd>{{ detail.competitor.dealer || '-' }}</dd></div><div><dt>客户</dt><dd>{{ latestSource?.customer || '-' }}</dd></div><div class="wide"><dt>备注</dt><dd>{{ latestSource?.note || '-' }}</dd></div><div><dt>地区</dt><dd>{{ detail.competitor.regions.join('、') || '-' }}</dd></div><div><dt>有效期</dt><dd :class="{ expired: detail.competitor.status === '已过期' }">{{ detail.competitor.expires }}</dd></div></dl></section>
        <section class="mobile-section"><h3>竞品参数</h3><div v-for="(item, index) in detail.parameters" :key="item.id" class="parameter-row"><b>{{ index + 1 }}</b><span>{{ item.text }}</span></div><p v-if="!detail.parameters.length" class="muted">暂无参数</p></section>
        <section class="mobile-section"><h3>竞争分析</h3><article><b>竞品优势</b><p>{{ detail.advantage || '-' }}</p></article><article><b>竞品劣势</b><p>{{ detail.weakness || '-' }}</p></article><article><b>销售应对策略</b><p>{{ detail.tactic || '-' }}</p></article></section>
      </template>

      <section v-else-if="tab === 'regions'" class="mobile-section region-section">
        <div class="section-title"><h3>地区业务员资料</h3><span>{{ Math.max(detail.competitor.sources, detail.regionSources.length) }} 条来源</span></div>
        <article v-for="item in detail.regionSources" :key="item.id" class="source-card">
          <MobileLocationPreview v-if="hasCoordinates(item)" :latitude="Number(item.latitude)" :longitude="Number(item.longitude)" />
          <div v-else class="source-map-empty"><MapPin :size="21" /><span>该来源未记录地图坐标</span></div>
          <div class="source-card-body">
            <header><strong>{{ item.region }}{{ item.city }} · {{ item.owner }}</strong><StatusBadge :status="item.status" /></header>
            <div class="source-location"><MapPin :size="15" /><div><b>具体地点</b><p>{{ item.location || '未记录具体地点' }}</p><small v-if="hasCoordinates(item)">{{ coordinateText(item) }}</small><small v-else-if="item.location">仅记录地址，没有可展示的地图坐标</small></div></div>
            <dl><div><dt>价格</dt><dd>{{ item.price || '-' }}</dd></div><div><dt>经销商</dt><dd>{{ item.dealer || '-' }}</dd></div><div><dt>客户</dt><dd>{{ item.customer || '-' }}</dd></div><div><dt>采集时间</dt><dd>{{ item.date }}</dd></div><div class="wide"><dt>备注</dt><dd>{{ item.note || '-' }}</dd></div></dl>
          </div>
        </article>
        <div v-if="!detail.regionSources.length" class="empty-state">暂无地区来源</div>
      </section>

      <section v-else-if="tab === 'media'" class="mobile-section"><div class="section-title"><h3>资料包</h3><span>产品档案 + {{ detail.competitor.sources }} 条业务资料</span></div><button v-if="detail.product.hasImage" type="button" class="media-card product-media-card" aria-haspopup="dialog" @click="previewProductImage"><img :src="productImageUrl(detail.product.id)" :alt="detail.product.name" /><span><strong>产品档案主图</strong><span>{{ detail.product.name }}</span></span></button><article v-for="item in detail.media" :key="item.id" class="media-card"><button type="button" class="media-card-main" aria-haspopup="dialog" :aria-label="`预览 ${item.name}`" @click="previewAttachment(item)"><img v-if="item.type?.startsWith('image/')" :src="attachmentUrl(item.submissionId,item.id)" :alt="item.name" /><span v-else class="file-icon"><FileText :size="18" /></span><span><strong>{{ item.category }}</strong><span>{{ item.name }}</span><small>{{ Math.max(1,Math.round(item.size/1024)) }} KB</small></span></button><button type="button" class="media-icon-action" aria-label="查看原件" aria-haspopup="dialog" @click="previewAttachment(item)"><ExternalLink :size="16" /></button><button type="button" class="media-icon-action" :aria-label="`下载：${item.name}`" :disabled="Boolean(downloadingId)" @click="downloadAttachment(item.submissionId, item)"><Download :size="16" /></button></article><p v-if="!detail.product.hasImage && !detail.media.length" class="muted">暂无富媒体资料</p></section>

      <section v-else class="mobile-section"><div class="section-title"><h3>版本记录</h3><span>{{ detail.history?.length || 0 }} 条操作记录</span></div><article v-for="(item,index) in detail.history || []" :key="item.id" class="version-card"><span class="timeline-dot" /><span v-if="index < detail.history.length-1" class="timeline-line" /><div><header><b>{{ item.version }}</b><time>{{ item.date }}</time><em>{{ item.action }}</em></header><p>{{ item.note }}</p><small>{{ item.action === '人工编辑' ? `修改人：${item.changedBy} · 正式档案修改` : item.sourceSubmissionId ? `审核人：${item.changedBy} · 关联采集资料已归档` : '历史导入记录' }}</small></div></article><p v-if="!detail.history?.length" class="muted">暂无版本记录</p></section>

      <div v-if="access.canReview || (showDelete && access.canManage)" class="profile-actions" :class="{ single: !(showDelete && access.canManage) }"><button v-if="access.canReview" type="button" class="btn btn-primary" @click="startEditing"><Pencil :size="16" />编辑竞品</button><button v-if="showDelete && access.canManage" type="button" class="btn btn-danger" @click="emit('delete-request')"><Trash2 :size="16" />删除竞品</button></div>
    </template>
  </div>
  <AppConfirmDialog :open="discardOpen" title="是否放弃修改" description="当前正式竞品有尚未保存的修改。" confirm-label="确认放弃" cancel-label="继续编辑" danger mobile @cancel="discardOpen = false" @confirm="stopEditing" />
  <MediaPreviewDialog :open="Boolean(mediaPreview)" :media="mediaPreview" mobile @close="mediaPreview = null" @notify="emit('notify', $event)" />
</template>

<style scoped>
.mobile-detail{display:grid;gap:10px;background:#f4f7fb}.detail-tabs{position:sticky;z-index:2;top:0;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:3px;overflow:hidden;border-bottom:1px solid #dfe6ee;background:#eef3f8;margin:0 -14px 2px;padding:8px 10px}.detail-tabs button{min-width:0;height:34px;border:0;border-radius:5px;background:transparent;padding:0 2px;color:#64748b;font-size:9px;font-weight:700}.detail-tabs button.active{background:#fff;color:#1d4ed8;box-shadow:0 1px 3px rgba(15,23,42,.1)}.identity{display:flex;align-items:center;justify-content:space-between;border:1px solid #dfe7f1;border-radius:8px;background:#fff;padding:12px}.identity strong{font-size:14px}.identity p{margin:3px 0 0;color:#64748b;font-size:10px}.mobile-section{border:1px solid #dfe7f1;border-radius:8px;background:#fff;padding:12px}.mobile-section h3{margin:0 0 9px;font-size:12px}.section-title{display:flex;align-items:center;justify-content:space-between;gap:8px}.section-title span{color:#64748b;font-size:8px}.mobile-section dl{display:grid;grid-template-columns:1fr 1fr;gap:9px 12px;margin:0}.mobile-section dl .wide{grid-column:1/-1}.mobile-section dt{color:#94a3b8;font-size:8px}.mobile-section dd{margin:3px 0 0;color:#334155;font-size:10px;line-height:1.5;white-space:pre-wrap}.expired{color:#dc2626!important;font-weight:700}.mobile-section article>b{font-size:10px}.mobile-section article>p{margin:4px 0 8px;color:#475569;font-size:10px;line-height:1.55}.parameter-row{display:grid;grid-template-columns:24px minmax(0,1fr);align-items:start;gap:9px;border-bottom:1px solid #edf1f5;padding:8px 0;font-size:10px}.parameter-row b{display:grid;width:22px;height:22px;place-items:center;border-radius:50%;background:#e6eef9;color:#245a9e;font-size:9px}.parameter-row span{color:#475569;line-height:1.6;overflow-wrap:anywhere}.source-card{overflow:hidden;border:1px solid #dfe6ee;border-radius:7px;margin-top:8px;background:#fff}.source-card :deep(.location-preview){border-bottom:1px solid #dfe6ee}.source-card-body{padding:10px}.source-card-body>header{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:9px}.source-card-body>header strong{font-size:10px}.source-map-empty{display:grid;min-height:110px;place-content:center;gap:7px;background:#eef3f8;color:#8493a8;text-align:center}.source-map-empty svg{margin:auto}.source-map-empty span{font-size:9px}.source-location{display:grid;grid-template-columns:22px minmax(0,1fr);gap:6px;border-block:1px solid #edf1f5;margin-bottom:10px;padding:9px 0;color:#2563eb}.source-location b,.source-location p,.source-location small{display:block}.source-location b{color:#94a3b8;font-size:8px}.source-location p{margin:3px 0 0;color:#334155;font-size:10px;line-height:1.5;overflow-wrap:anywhere}.source-location small{margin-top:3px;color:#8493a8;font-size:8px;line-height:1.45}.media-card{display:grid;grid-template-columns:54px minmax(0,1fr) 32px 32px;align-items:center;gap:7px;border:1px solid #dfe6ee;border-radius:6px;margin-top:8px;padding:8px;color:inherit;text-decoration:none}.media-card>img{width:54px;height:50px;border-radius:5px;object-fit:cover}.file-icon{display:grid;width:42px;height:42px;place-items:center;border-radius:6px;background:#eff6ff;color:#2563eb}.media-card>div{min-width:0}.media-card strong,.media-card span,.media-card small{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.media-card strong{font-size:9px}.media-card div span{margin-top:3px;color:#64748b;font-size:8px}.media-card small{margin-top:3px;color:#2563eb;font-size:7px}.media-card>a{display:grid;width:32px;height:32px;place-items:center;border:1px solid #dfe6ee;border-radius:5px;color:#475569}.version-card{position:relative;display:grid!important;grid-template-columns:18px 1fr;gap:7px;margin:0!important;padding:2px 0 17px!important}.timeline-dot{position:relative;z-index:1;width:11px;height:11px;margin-top:4px;border:3px solid #dbeafe;border-radius:50%;background:#2563eb}.timeline-line{position:absolute;top:13px;bottom:-2px;left:5px;width:1px;background:#dbe5f0}.version-card header{display:flex;align-items:center;gap:6px}.version-card time{color:#64748b;font-size:8px}.version-card em{border-radius:8px;background:#ecfdf5;padding:2px 5px;color:#047857;font-size:7px;font-style:normal}.version-card p{margin:6px 0 4px!important;border-radius:5px;background:#f8fafc;padding:7px;color:#475569;font-size:9px!important}.version-card small{color:#94a3b8;font-size:7px}.muted{color:#94a3b8;font-size:10px}.mobile-section dl .parameter-field{border-top:1px solid #edf1f5;padding-top:9px}.parameter-field dt{color:#526987;font-size:9px;font-weight:700}.parameter-field dd{margin-top:7px}.edit-identity{display:flex;align-items:center;justify-content:space-between;gap:10px;border:1px solid #bfdbfe;border-radius:8px;background:#eff6ff;padding:11px 12px}.edit-identity div{min-width:0}.edit-identity span,.edit-identity strong{display:block}.edit-identity span,.edit-identity small{color:#64748b;font-size:9px}.edit-identity strong{overflow:hidden;margin-top:4px;color:#17345e;font-size:12px;text-overflow:ellipsis;white-space:nowrap}.edit-identity small{max-width:38%;text-align:right}.mobile-edit-actions,.profile-actions{display:grid;grid-template-columns:1fr 1fr;gap:8px}.mobile-edit-actions{position:sticky;z-index:3;bottom:-14px;border-top:1px solid #dfe6ee;background:#f8fafc;margin:2px -14px -14px;padding:10px 14px max(10px,env(safe-area-inset-bottom))}.mobile-edit-actions .btn,.profile-actions .btn{min-height:44px;justify-content:center}.profile-actions.single{grid-template-columns:1fr}
.mobile-section dl .parameter-tabs-field{border-top:1px solid #edf1f5;padding-top:11px}.parameter-tabs-field dd{min-width:0;margin-top:0;text-align:left}.visually-hidden{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);clip-path:inset(50%);white-space:nowrap}
.media-card{grid-template-columns:minmax(0,1fr) 40px 40px}.product-media-card{display:flex;width:100%;grid-template-columns:none;gap:8px;background:#fff;text-align:left;font:inherit}.media-card-main{display:grid;min-width:0;grid-template-columns:54px minmax(0,1fr);align-items:center;gap:7px;border:0;background:transparent;padding:0;text-align:left;font:inherit}.media-card-main>img{width:54px;height:50px;border-radius:5px;object-fit:cover}.media-card .file-icon{display:grid}.media-card-main>span:last-child,.product-media-card>span{min-width:0}.media-card-main>span:last-child>span,.product-media-card>span>span{margin-top:3px;color:#64748b;font-size:8px}.media-card>a,.media-icon-action{display:grid;width:40px;height:40px;place-items:center;border:1px solid #dfe6ee;border-radius:5px;background:#fff;color:#475569}.media-card-main:focus-visible,.product-media-card:focus-visible,.media-icon-action:focus-visible{outline:2px solid #3b82f6;outline-offset:2px}
.competitor-section-head{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px}.competitor-section-head h3{margin:0}.competitor-section-head :deep(.version-select){width:min(196px,68%)}
</style>
