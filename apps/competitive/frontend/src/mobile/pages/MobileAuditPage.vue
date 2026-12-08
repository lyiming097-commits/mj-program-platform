<script setup>
import AppSelect from "@/shared/AppSelect.vue";
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from "vue";
import {
  Camera,
  ChevronRight,
  Download,
  ExternalLink,
  FileUp,
  GitMerge,
  MapPin,
  Pencil,
  PlusCircle,
  RotateCcw,
  Save,
  Search,
  TimerReset,
  Trash2,
  Upload,
} from "lucide-vue-next";

import {
  addAttachment,
  attachmentUrl,
  createCompetitor,
  deleteAttachment,
  extendSubmission,
  fetchSubmissions,
  fetchBootstrap,
  fetchProducts,
  fetchSubmission,
  patchSubmission,
  returnSubmission,
} from "@/features/competitiveApi";
import { submissionPatch } from "@/features/submissionPayload";
import { regionOptionsWithLegacy, selectedProvince } from "@/features/regionOptions";
import { useProtectedAttachments } from "@/composables/useProtectedAttachments";
import MobileLocationPicker from "@/mobile/components/MobileLocationPicker.vue";
import MobileMergeDrawer from "@/mobile/components/MobileMergeDrawer.vue";
import MobileReturnDrawer from "@/mobile/components/MobileReturnDrawer.vue";
import MobileExtendExpiryDrawer from "@/mobile/components/MobileExtendExpiryDrawer.vue";
import MobileAttachmentThumbnail from "@/mobile/components/MobileAttachmentThumbnail.vue";
import AppConfirmDialog from "@/shared/AppConfirmDialog.vue";
import AppDrawer from "@/shared/AppDrawer.vue";
import ParameterTextEditor from "@/shared/ParameterTextEditor.vue";
import MediaPreviewDialog from "@/shared/MediaPreviewDialog.vue";
import SubmissionCover from "@/shared/SubmissionCover.vue";
import { parameterTextCount } from "@/features/competitorParameters";
import StatusBadge from "@/shared/StatusBadge.vue";
import SearchableSelect from "@/shared/SearchableSelect.vue";

const emit = defineEmits(["changed", "notify", "editing-change"]);
const rows = shallowRef([]);
const selected = ref(null);
const products = shallowRef([]);
const settings = shallowRef([]);
const mergeOpen = shallowRef(false);
const locationOpen = shallowRef(false);
const returnOpen = shallowRef(false);
const extendOpen = shallowRef(false);
const actionBusy = shallowRef(false);
const pendingConfirm = shallowRef(null);
const { mediaPreview, downloadingId, previewAttachment, downloadAttachment } = useProtectedAttachments(
  (message) => emit("notify", message),
);
const editing = shallowRef(false);
const saving = shallowRef(false);
const filters = reactive({ page: 1, pageSize: 10, q: "", status: "" });
const pages = shallowRef(0);
const total = shallowRef(0);
let timer;
let listRequestVersion = 0;
let detailRequestVersion = 0;

const settingOptions = computed(() => {
  const result = {};
  for (const item of settings.value) {
    if (!item.enabled) continue;
    (result[item.group] ||= []).push(item);
  }
  return result;
});
const canEdit = computed(() => selected.value && !["待补充", "已过期"].includes(selected.value.status));
const regionOptions = computed(() => regionOptionsWithLegacy(
  settingOptions.value.region, selected.value?.region, selected.value?.city,
));
function productName(productId) {
  return products.value.find((item) => item.id === productId)?.name || "关联产品待补充";
}

function syncRowAttachments() {
  if (!selected.value) return;
  rows.value = rows.value.map((row) => row.id === selected.value.id
    ? { ...row, attachments: [...selected.value.attachments] }
    : row);
}

async function loadProducts() {
  const first = await fetchProducts({ page: 1, pageSize: 100 });
  const result = [...first.items];
  for (let page = 2; page <= first.pages; page += 1) {
    result.push(...(await fetchProducts({ page, pageSize: 100 })).items);
  }
  return result;
}

async function load() {
  const requestVersion = ++listRequestVersion;
  try {
    const result = await fetchSubmissions(filters, false);
    if (requestVersion !== listRequestVersion) return;
    rows.value = result.items;
    pages.value = result.pages;
    total.value = result.total;
  } catch (reason) {
    if (requestVersion === listRequestVersion) emit("notify", reason.message || "审核列表加载失败");
  }
}

async function initialize() {
  try {
    const [bootstrap, productRows] = await Promise.all([fetchBootstrap(), loadProducts()]);
    settings.value = bootstrap.settings || [];
    products.value = productRows;
  } catch (reason) {
    emit("notify", reason.message || "审核选项加载失败");
  }
  await load();
}

async function openSubmission(id) {
  const requestVersion = ++detailRequestVersion;
  try {
    const result = await fetchSubmission(id);
    if (requestVersion !== detailRequestVersion) return;
    selected.value = result;
    editing.value = false;
  } catch (reason) {
    if (requestVersion === detailRequestVersion) emit("notify", reason.message || "审核详情加载失败");
  }
}

function closeDetail() {
  if (editing.value) {
    pendingConfirm.value = { type: "close" };
    return;
  }
  applyCloseDetail();
}

function applyCloseDetail() {
  detailRequestVersion += 1;
  selected.value = null;
  editing.value = false;
}

function changed(message) {
  selected.value = null;
  editing.value = false;
  mergeOpen.value = false;
  returnOpen.value = false;
  extendOpen.value = false;
  load();
  emit("changed", message);
}

function selectLocation(value) {
  Object.assign(selected.value, {
    location: value.address,
    located: true,
    latitude: value.latitude,
    longitude: value.longitude,
    locationAccuracy: value.locationAccuracy,
    locatedAt: value.locatedAt,
    locationSource: "device",
  });
  locationOpen.value = false;
}

function selectRegion(value) {
  Object.assign(selected.value, selectedProvince(value));
}

async function save({ notify = true } = {}) {
  saving.value = true;
  try {
    selected.value = await patchSubmission(selected.value.id, submissionPatch(selected.value));
    editing.value = false;
    if (notify) {
      await load();
      emit("changed", "审核资料已保存");
    }
    return true;
  } catch (reason) {
    emit("notify", reason.message || "保存失败");
    return false;
  } finally {
    saving.value = false;
  }
}

async function approve() {
  try {
    await createCompetitor(selected.value.id, submissionPatch(selected.value));
    changed("已新建竞品");
  } catch (reason) {
    emit("notify", reason.message || "新建竞品失败");
  }
}

async function sendBack(reason) {
  actionBusy.value = true;
  try {
    await returnSubmission(selected.value.id, submissionPatch(selected.value), reason.trim());
    changed("已退回补充");
  } catch (error) {
    emit("notify", error.message || "退回失败");
  } finally {
    actionBusy.value = false;
  }
}

async function extend(expires) {
  actionBusy.value = true;
  try {
    await extendSubmission(selected.value.id, expires);
    changed("有效期已延长");
  } catch (reason) {
    emit("notify", reason.message || "延期失败");
  } finally {
    actionBusy.value = false;
  }
}

async function uploadFiles(fileList, category) {
  const files = Array.from(fileList || []);
  if (!files.length) return;
  saving.value = true;
  try {
    for (const file of files) {
      if (selected.value.attachments.length >= 20) {
        emit("notify", "最多上传 20 个附件");
        break;
      }
      selected.value.attachments.push(await addAttachment(selected.value.id, file, category));
    }
    emit("changed", "审核附件已上传");
  } catch (reason) {
    emit("notify", reason.message || "附件上传失败");
  } finally {
    syncRowAttachments();
    saving.value = false;
  }
}

function removeFile(file) {
  pendingConfirm.value = { type: "delete-file", file };
}

async function confirmPendingAction() {
  const action = pendingConfirm.value;
  pendingConfirm.value = null;
  if (!action) return;
  if (action.type === "close") {
    applyCloseDetail();
    return;
  }
  try {
    await deleteAttachment(selected.value.id, action.file.id);
    selected.value.attachments = selected.value.attachments.filter((item) => item.id !== action.file.id);
    syncRowAttachments();
    emit("changed", "审核附件已删除");
  } catch (reason) {
    emit("notify", reason.message || "附件删除失败");
  }
}

watch(
  () => [filters.q, filters.status],
  () => {
    const changedPage = filters.page !== 1;
    filters.page = 1;
    clearTimeout(timer);
    if (!changedPage) timer = setTimeout(load, 200);
  },
);
watch(() => filters.page, load);
watch(editing, (value) => emit("editing-change", value), { immediate: true });
onMounted(initialize);
onBeforeUnmount(() => {
  clearTimeout(timer);
  listRequestVersion += 1;
  detailRequestVersion += 1;
  emit("editing-change", false);
});
</script>

<template>
  <section class="mobile-audit">
    <div class="audit-tools"><h1>资料审核</h1><label class="search"><Search :size="16" /><input v-model="filters.q" class="control" placeholder="搜索提交人、地区或产品" /></label><AppSelect v-model="filters.status" class="control status" aria-label="审核状态"><option value="">审核状态</option><option>待审核</option><option>待补充</option><option>已采纳</option><option>已过期</option></AppSelect></div>
    <div class="audit-cards"><button v-for="item in rows" :key="item.id" @click="openSubmission(item.id)"><div class="card-main"><SubmissionCover class="submission-icon" :submission="item"><Upload :size="18" aria-hidden="true" /></SubmissionCover><div><span class="title-line"><strong>{{ item.brand }} · {{ item.name }}</strong><ChevronRight :size="17" /></span><p>{{ productName(item.productId) }}</p></div></div><div class="card-foot"><StatusBadge :status="item.status" /><span>{{ item.owner }} · {{ item.region }}{{ item.city }} · {{ item.attachments.length }} 个附件</span></div></button><div v-if="!rows.length" class="empty-state">暂无审核资料</div><footer v-if="pages > 1" class="audit-pagination"><button class="btn" :disabled="filters.page <= 1" @click="filters.page -= 1">上一页</button><span>{{ filters.page }} / {{ pages }} · {{ total }} 条</span><button class="btn" :disabled="filters.page >= pages" @click="filters.page += 1">下一页</button></footer></div>
  </section>

  <AppDrawer :open="Boolean(selected)" title="审核详情" mobile @close="closeDetail">
    <div v-if="selected" class="audit-detail">
      <header class="detail-summary"><div><strong>{{ selected.brand }} · {{ selected.name }}</strong><p>{{ selected.owner }} · {{ selected.date }}</p></div><div><span :class="{ active: editing }">{{ editing ? '编辑中' : '只读' }}</span><StatusBadge :status="selected.status" /></div></header>
      <div v-if="selected.reviewComment" class="comment">{{ selected.reviewComment }}</div>

      <section class="audit-card">
        <header><h3>基础信息</h3><StatusBadge :status="selected.status" /></header>
        <div class="card-body"><label><span>竞品品牌</span><input v-model="selected.brand" class="control" :disabled="!editing" /></label><label><span>产品名称</span><input v-model="selected.name" class="control" :disabled="!editing" /></label><label><span>产品型号</span><input v-model="selected.model" class="control" :disabled="!editing" /></label><label><span>单价</span><input v-model="selected.price" class="control" :disabled="!editing" /></label></div>
      </section>

      <section class="audit-card"><header><h3>关联我司产品</h3></header><div class="card-body"><label><span>我司产品</span><AppSelect v-model="selected.productId" class="control" :disabled="!editing"><option v-for="product in products" :key="product.id" :value="product.id">{{ product.name }} · {{ product.model }}</option></AppSelect></label></div></section>

      <section class="audit-card">
        <header><h3>渠道与现场补充</h3></header>
        <div class="card-body"><label><span>现有经销商</span><input v-model="selected.dealer" class="control" :disabled="!editing" /></label><label><span>现有客户</span><input v-model="selected.customer" class="control" :disabled="!editing" /></label><label><span>一线备注</span><textarea v-model="selected.note" class="control" :disabled="!editing" rows="4" /></label></div>
      </section>

      <section class="audit-card">
        <header><h3>竞争分析与竞品参数</h3></header>
        <div class="card-body"><label><span>竞品优势</span><textarea v-model="selected.advantage" class="control" :disabled="!editing" rows="4" /></label><label><span>竞品劣势</span><textarea v-model="selected.weakness" class="control" :disabled="!editing" rows="4" /></label><label><span>销售应对策略</span><textarea v-model="selected.tactic" class="control" :disabled="!editing" rows="4" /></label><div class="parameter-block"><div class="section-head"><b>竞品参数</b><span>{{ parameterTextCount(selected.competitorParameterText) }} 项</span></div><ParameterTextEditor v-model="selected.competitorParameterText" :readonly="!editing" :rows="8" /></div></div>
      </section>

      <section class="audit-card">
        <header><h3>附件资料包与资料归属</h3><span>{{ selected.attachments.length }} 个附件</span></header>
        <div class="card-body"><div v-if="editing" class="upload-grid"><label class="upload-button"><Camera :size="18" />拍照<input type="file" accept="image/*" capture="environment" hidden @change="uploadFiles($event.target.files, '产品图片'); $event.target.value = ''" /></label><label class="upload-button"><Camera :size="18" />相册<input type="file" accept="image/*" multiple hidden @change="uploadFiles($event.target.files, '产品图片'); $event.target.value = ''" /></label><label class="upload-button"><FileUp :size="18" />文件<input type="file" multiple hidden @change="uploadFiles($event.target.files, '技术参数'); $event.target.value = ''" /></label></div><div v-for="file in selected.attachments" :key="file.id" class="file-row"><MobileAttachmentThumbnail :src="attachmentUrl(selected.id, file.id)" :name="file.name" :type="file.type" /><div><strong>{{ file.name }}</strong><AppSelect v-model="file.category" class="control" :disabled="!editing"><option v-for="option in settingOptions.material_category || []" :key="option.id" :value="option.label">{{ option.label }}</option></AppSelect></div><button type="button" class="icon-btn" :aria-label="`查看原件：${file.name}`" aria-haspopup="dialog" @click="previewAttachment(selected.id, file)"><ExternalLink :size="15" /></button><button type="button" class="icon-btn" :aria-label="`下载附件：${file.name}`" :disabled="Boolean(downloadingId)" @click="downloadAttachment(selected.id, file)"><Download :size="15" /></button><button v-if="editing" type="button" class="icon-btn danger" aria-label="删除附件" @click="removeFile(file)"><Trash2 :size="15" /></button></div><p v-if="!selected.attachments.length" class="muted">暂无附件</p></div>
      </section>

      <section class="audit-card region-audit-card"><header><h3>地点、有效期与提醒</h3></header><div class="card-body"><label><span>采集地区</span><SearchableSelect :model-value="selected.region" :options="regionOptions" option-value="value" :disabled="!editing" aria-label="采集地区" search-placeholder="搜索省份" @update:model-value="selectRegion" /></label><label><span>具体地点</span><button type="button" class="location-button" :disabled="!editing" @click="locationOpen = true"><span>{{ selected.location || '打开地图选择地点' }}</span><MapPin :size="16" /></button></label><label><span>资料有效期</span><AppSelect v-model="selected.validity" class="control" :disabled="!editing"><option v-for="option in settingOptions.validity || []" :key="option.id" :value="option.label">{{ option.label }}</option></AppSelect></label><label><span>有效期至</span><input v-model="selected.expires" type="date" class="control" :disabled="!editing" /></label><label><span>到期提醒责任人</span><AppSelect v-model="selected.reminderOwner" class="control" :disabled="!editing"><option v-for="option in settingOptions.reminder_owner || []" :key="option.id" :value="option.label">{{ option.label }}</option></AppSelect></label></div></section>
    </div>

    <template v-if="selected && selected.status !== '待补充'" #footer>
      <button v-if="canEdit && !editing" type="button" class="btn" @click="editing = true"><Pencil :size="14" />编辑</button>
      <button v-if="editing" type="button" class="btn" :disabled="saving" @click="save()"><Save :size="14" />保存</button>
      <template v-if="selected.status === '待审核'"><button class="btn" @click="returnOpen = true"><RotateCcw :size="14" />退回</button><button v-if="!selected.competitorId" class="btn btn-primary" @click="approve"><PlusCircle :size="14" />新建竞品</button><button class="btn btn-primary" @click="mergeOpen = true"><GitMerge :size="14" />归并竞品</button></template>
      <button v-else-if="selected.status === '已过期'" class="btn btn-primary" @click="extendOpen = true"><TimerReset :size="14" />延长时间</button>
    </template>
  </AppDrawer>

  <MediaPreviewDialog :open="Boolean(mediaPreview)" :media="mediaPreview" mobile @close="mediaPreview = null" @notify="emit('notify', $event)" />

  <MobileLocationPicker v-if="locationOpen" :open="locationOpen" :initial="selected || {}" @close="locationOpen = false" @select="selectLocation" />
  <MobileMergeDrawer :submission="mergeOpen ? selected : null" @close="mergeOpen = false" @notify="emit('notify', $event)" @merged="changed('竞品版本已更新')" />
  <MobileReturnDrawer :open="returnOpen" :initial-value="selected?.reviewComment || ''" :busy="actionBusy" @close="returnOpen = false" @confirm="sendBack" />
  <MobileExtendExpiryDrawer :open="extendOpen" :busy="actionBusy" @close="extendOpen = false" @confirm="extend" />
  <AppConfirmDialog
    :open="Boolean(pendingConfirm)"
    :title="pendingConfirm?.type === 'delete-file' ? '删除附件' : '放弃未保存修改'"
    :description="pendingConfirm?.type === 'delete-file' ? `确定删除附件“${pendingConfirm.file.name}”吗？删除后无法恢复。` : '关闭审核详情后，本次尚未保存的修改将丢失。'"
    :confirm-label="pendingConfirm?.type === 'delete-file' ? '删除' : '放弃并关闭'"
    :danger="pendingConfirm?.type === 'delete-file'"
    mobile
    @cancel="pendingConfirm = null"
    @confirm="confirmPendingAction"
  />
</template>

<style scoped>
.audit-card.region-audit-card { position: relative; z-index: 1; overflow: visible; }
.mobile-audit { min-height: 100%; background: #f4f7fb; }.audit-tools { position: sticky; z-index: 10; top: 0; border-bottom: 1px solid #dfe7f1; background: rgba(255,255,255,.96); padding: 12px 14px; }.mobile-audit h1 { margin: 0 0 10px; color: #172d4e; font-size: 20px; }.search { position: relative; display: block; }.search svg { position: absolute; z-index: 1; top: 13px; left: 12px; color: #94a3b8; }.search input { padding-left: 36px; }.status { margin-top: 8px; }.audit-cards { display: grid; gap: 10px; padding: 14px; }.audit-cards > button { width: 100%; border: 1px solid #dfe7f1; border-radius: 8px; background: #fff; padding: 14px; text-align: left; box-shadow: 0 2px 8px rgba(19,43,80,.04); }.card-main { display: flex; align-items: flex-start; gap: 11px; }.submission-icon { display: grid; width: 44px; height: 44px; flex: 0 0 auto; place-items: center; border-radius: 8px; background: #edf4ff; color: #155eef; }.card-main > div { min-width: 0; flex: 1; }.title-line { display: flex; align-items: flex-start; justify-content: space-between; gap: 7px; }.title-line svg { flex: 0 0 auto; color: #cbd5e1; }.audit-cards strong { display: -webkit-box; overflow: hidden; color: #132b50; font-size: 13px; line-height: 18px; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }.audit-cards p { overflow: hidden; margin: 5px 0 0; color: #075ff7; font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }.card-foot { display: flex; align-items: center; justify-content: space-between; gap: 8px; border-top: 1px solid #edf1f5; margin-top: 11px; padding-top: 10px; }.card-foot > span:last-child { min-width: 0; overflow: hidden; color: #94a3b8; font-size: 9px; text-overflow: ellipsis; white-space: nowrap; }
.audit-detail { display: grid; gap: 11px; margin: -16px; background: #f4f7fb; padding: 14px; }.detail-summary { display: flex; align-items: flex-start; justify-content: space-between; padding: 2px 2px 4px; }.detail-summary strong { color: #132b50; font-size: 14px; }.detail-summary p { margin: 4px 0 0; color: #64748b; font-size: 10px; }.detail-summary > div:last-child { display: flex; align-items: center; gap: 7px; }.detail-summary > div:last-child > span:first-child { color: #94a3b8; font-size: 9px; }.detail-summary > div:last-child > span.active { color: #155eef; }.comment { border: 1px solid #fde68a; border-radius: 6px; background: #fffbeb; padding: 9px; color: #92400e; font-size: 11px; }.audit-card { overflow: hidden; border: 1px solid #dfe7f1; border-radius: 8px; background: #fff; }.audit-card > header { display: flex; min-height: 43px; align-items: center; justify-content: space-between; gap: 8px; border-bottom: 1px solid #edf1f5; padding: 0 13px; }.audit-card > header h3 { margin: 0; color: #17345e; font-size: 12px; }.audit-card > header > span { color: #94a3b8; font-size: 9px; }.card-body { padding: 5px 13px 13px; }.audit-detail label { display: block; margin-top: 9px; }.audit-detail label > span { display: block; margin-bottom: 4px; color: #64748b; font-size: 10px; font-weight: 700; }.control:disabled { border-color: transparent; background: transparent; color: #334155; opacity: 1; }.section-head { display: flex; align-items: center; justify-content: space-between; }.section-head b { color: #64748b; font-size: 10px; }.text-button { display: inline-flex; align-items: center; gap: 3px; border: 0; background: transparent; color: #155eef; font-size: 10px; font-weight: 700; }.parameter-block { border-top: 1px solid #edf1f5; margin-top: 12px; padding-top: 12px; }
.location-button { display: flex; width: 100%; min-height: 40px; align-items: center; gap: 7px; border: 1px solid #d9e1ea; border-radius: 6px; background: #f8fafc; padding: 0 10px; color: #475569; text-align: left; }.location-button:disabled { border-color: #edf1f5; background: #fff; }.location-button span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.parameter { display: grid; grid-template-columns: minmax(0, .8fr) minmax(0, 1.2fr); gap: 6px; margin-top: 6px; }.parameter.editing { grid-template-columns: minmax(0, .8fr) minmax(0, 1.2fr) auto; }.upload-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin: 8px 0; }.upload-button { display: flex !important; min-height: 54px; align-items: center; justify-content: center; gap: 5px; border: 1px solid #dbe5f0; border-radius: 6px; background: #f8fbff; color: #2563eb; font-size: 10px; font-weight: 700; }
.file-row { display: grid; grid-template-columns: minmax(0, 1fr) 34px 34px auto; gap: 5px; align-items: center; border-bottom: 1px solid #edf1f5; padding: 8px 0; }.file-row > div { min-width: 0; }.file-row strong { display: block; overflow: hidden; margin-bottom: 5px; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }.file-row .control { min-height: 32px; padding-block: 4px; font-size: 10px; }.file-row a { text-decoration: none; }.danger { color: #dc2626; }.muted { margin: 6px 0 0; color: #94a3b8; font-size: 10px; }
.audit-detail { min-width: 0; margin: -14px; overflow-x: hidden; }
.file-row :deep(.attachment-thumbnail){width:64px;height:64px}.file-row{grid-template-columns:64px minmax(0,1fr) 34px 34px auto}
.audit-pagination { display: flex; align-items: center; justify-content: center; gap: 10px; color: #64748b; font-size: 10px; }
</style>
