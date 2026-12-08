<script setup>
import AppSelect from "@/shared/AppSelect.vue";
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from "vue";
import {
  Camera,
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
  productImageUrl,
  returnSubmission,
} from "@/features/competitiveApi";
import { submissionPatch } from "@/features/submissionPayload";
import { regionOptionsWithLegacy, selectedProvince } from "@/features/regionOptions";
import { useProtectedAttachments } from "@/composables/useProtectedAttachments";
import DesktopLocationPicker from "@/desktop/components/DesktopLocationPicker.vue";
import DesktopAttachmentThumbnail from "@/desktop/components/DesktopAttachmentThumbnail.vue";
import DesktopMergeDrawer from "@/desktop/components/DesktopMergeDrawer.vue";
import DesktopReturnDialog from "@/desktop/components/DesktopReturnDialog.vue";
import DesktopExtendExpiryDialog from "@/desktop/components/DesktopExtendExpiryDialog.vue";
import AppConfirmDialog from "@/shared/AppConfirmDialog.vue";
import ParameterTextEditor from "@/shared/ParameterTextEditor.vue";
import MediaPreviewDialog from "@/shared/MediaPreviewDialog.vue";
import SubmissionCover from "@/shared/SubmissionCover.vue";
import { parameterTextCount } from "@/features/competitorParameters";
import StatusBadge from "@/shared/StatusBadge.vue";
import SearchableSelect from "@/shared/SearchableSelect.vue";
import DesktopPagination from "@/desktop/components/DesktopPagination.vue";

const emit = defineEmits(["changed", "notify", "editing-change"]);
const rows = shallowRef([]);
const selectedId = shallowRef("");
const draft = ref(null);
const products = shallowRef([]);
const settings = shallowRef([]);
const loading = shallowRef(false);
const saving = shallowRef(false);
const editing = shallowRef(false);
const mergeOpen = shallowRef(false);
const locationOpen = shallowRef(false);
const returnOpen = shallowRef(false);
const extendOpen = shallowRef(false);
const actionBusy = shallowRef(false);
const pendingConfirm = shallowRef(null);
const { mediaPreview, downloadingId, previewAttachment, downloadAttachment } = useProtectedAttachments(
  (message) => emit("notify", message),
);
const filters = reactive({ page: 1, pageSize: 20, q: "", status: "" });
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
const canEdit = computed(() => draft.value && !["待补充", "已过期"].includes(draft.value.status));
const selectedProduct = computed(() => products.value.find((item) => item.id === draft.value?.productId));
const regionOptions = computed(() => regionOptionsWithLegacy(
  settingOptions.value.region, draft.value?.region, draft.value?.city,
));

function formatBytes(size = 0) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${Math.round(size / 1024)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

function syncRowAttachments() {
  if (!draft.value) return;
  rows.value = rows.value.map((row) => row.id === draft.value.id
    ? { ...row, attachments: [...draft.value.attachments] }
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

async function loadDetail(id) {
  const requestVersion = ++detailRequestVersion;
  if (!id) {
    draft.value = null;
    editing.value = false;
    return;
  }
  try {
    const result = await fetchSubmission(id);
    if (requestVersion !== detailRequestVersion) return;
    draft.value = result;
    editing.value = false;
  } catch (reason) {
    if (requestVersion === detailRequestVersion) emit("notify", reason.message || "审核详情加载失败");
  }
}

async function selectRow(id) {
  if (editing.value && id !== selectedId.value) {
    pendingConfirm.value = { type: "switch", id };
    return;
  }
  await applyRowSelection(id);
}

async function applyRowSelection(id) {
  selectedId.value = id;
  await loadDetail(id);
}

async function load() {
  const requestVersion = ++listRequestVersion;
  loading.value = true;
  try {
    const result = await fetchSubmissions(filters, false);
    if (requestVersion !== listRequestVersion) return;
    rows.value = result.items;
    pages.value = result.pages;
    total.value = result.total;
    const id = rows.value.some((row) => row.id === selectedId.value)
      ? selectedId.value
      : (rows.value[0]?.id || "");
    selectedId.value = id;
    await loadDetail(id);
  } catch (reason) {
    if (requestVersion === listRequestVersion) emit("notify", reason.message || "审核列表加载失败");
  } finally {
    if (requestVersion === listRequestVersion) loading.value = false;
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

function changed(message) {
  mergeOpen.value = false;
  returnOpen.value = false;
  extendOpen.value = false;
  editing.value = false;
  selectedId.value = "";
  load();
  emit("changed", message);
}

function selectLocation(value) {
  if (!editing.value || !draft.value) return;
  Object.assign(draft.value, {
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
  Object.assign(draft.value, selectedProvince(value));
}

async function save() {
  saving.value = true;
  try {
    draft.value = await patchSubmission(draft.value.id, submissionPatch(draft.value));
    editing.value = false;
    await load();
    emit("changed", "审核资料已保存");
  } catch (reason) {
    emit("notify", reason.message || "保存失败");
  } finally {
    saving.value = false;
  }
}

function editOrSave() {
  if (editing.value) {
    save();
    return;
  }
  editing.value = true;
}

async function approveNew() {
  try {
    await createCompetitor(draft.value.id, submissionPatch(draft.value));
    changed("已新建竞品");
  } catch (reason) {
    emit("notify", reason.message || "新建竞品失败");
  }
}

async function sendBack(reason) {
  actionBusy.value = true;
  try {
    await returnSubmission(draft.value.id, submissionPatch(draft.value), reason.trim());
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
    await extendSubmission(draft.value.id, expires);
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
      if (draft.value.attachments.length >= 20) {
        emit("notify", "最多上传 20 个附件");
        break;
      }
      draft.value.attachments.push(await addAttachment(draft.value.id, file, category));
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
  if (action.type === "switch") {
    await applyRowSelection(action.id);
    return;
  }
  try {
    await deleteAttachment(draft.value.id, action.file.id);
    draft.value.attachments = draft.value.attachments.filter((item) => item.id !== action.file.id);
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
  <section class="audit-layout">
    <aside class="audit-list">
      <header><h1>提交列表</h1><span>{{ total }} 条</span></header>
      <div class="list-filters"><label><Search :size="15" aria-hidden="true" /><input v-model="filters.q" class="control" aria-label="搜索提交人、地区或产品" placeholder="搜索提交人、地区或产品" /></label><AppSelect v-model="filters.status" class="control" aria-label="审核状态"><option value="">审核状态</option><option>待审核</option><option>待补充</option><option>已采纳</option><option>已过期</option></AppSelect></div>
      <div class="submission-list"><button v-for="item in rows" :key="item.id" type="button" :class="{ active: item.id === selectedId }" @click="selectRow(item.id)"><SubmissionCover class="submission-icon" :submission="item"><Upload :size="17" aria-hidden="true" /></SubmissionCover><span class="submission-copy"><strong>{{ item.brand }} · {{ item.model || item.name }}</strong><small>{{ item.owner }} / {{ item.region }}{{ item.city ? ` / ${item.city}` : '' }} / {{ item.attachments.length }} 个附件</small><span class="submission-status"><StatusBadge :status="item.status" /><small>{{ item.date }}</small></span></span></button><div v-if="!loading && !rows.length" class="empty-state">暂无审核资料</div></div>
      <DesktopPagination compact :page="filters.page" :pages="pages" :total="total" :page-size="filters.pageSize" @change="filters.page = $event" />
    </aside>

    <main class="audit-detail">
      <div v-if="loading && !draft" class="empty-state">正在加载...</div>
      <template v-else-if="draft">
        <header class="detail-head"><h2>审核面板</h2><div class="head-actions"><span :class="{ active: editing }">{{ editing ? '编辑中' : '只读' }}</span><StatusBadge :status="draft.status" /></div></header>

        <div class="detail-scroll">
          <div v-if="draft.reviewComment" class="review-comment">上次审核意见：{{ draft.reviewComment }}</div>

          <section class="audit-section">
            <header><b>01</b><div><h3>产品与关联信息</h3><p>核对竞品身份，并选择用于对照的我司产品</p></div></header>
            <div class="identity-grid">
              <div class="identity competitor"><SubmissionCover class="identity-image" :submission="draft" loading="eager">竞</SubmissionCover><div><small>竞品</small><strong>{{ draft.brand }} · {{ draft.name }}</strong><p>{{ draft.model || '型号待补充' }}</p></div></div>
              <div class="identity product"><span class="identity-image"><span>我</span><img v-if="selectedProduct?.hasImage" :src="productImageUrl(selectedProduct.id)" :alt="selectedProduct.name" @error="$event.currentTarget.style.display='none'" /></span><div><small>我司产品</small><strong>{{ selectedProduct?.name || '尚未关联产品' }}</strong><p>{{ selectedProduct ? `${selectedProduct.model || '-'} · ${selectedProduct.line || '-'}` : '请选择产品' }}</p></div></div>
            </div>
            <div class="section-body">
              <div class="subsection-title"><h4>竞品基础信息</h4></div>
              <div class="field-grid"><label><span>竞品品牌</span><input v-model="draft.brand" class="control" :disabled="!editing" /></label><label><span>产品名称</span><input v-model="draft.name" class="control" :disabled="!editing" /></label><label><span>产品型号</span><input v-model="draft.model" class="control" :disabled="!editing" /></label><label><span>单价</span><input v-model="draft.price" class="control" :disabled="!editing" /></label></div>
              <div class="subsection divided"><div class="subsection-title"><h4>关联我司产品</h4><span>{{ selectedProduct ? `${selectedProduct.fullName || selectedProduct.model || '-'} · ${selectedProduct.productDomain || '-'}` : '未关联' }}</span></div><AppSelect v-model="draft.productId" class="control product-select" :disabled="!editing"><option v-for="product in products" :key="product.id" :value="product.id">{{ product.name }} · {{ product.fullName || product.model || '-' }}</option></AppSelect></div>
            </div>
          </section>

          <section class="audit-section">
            <header><b>02</b><div><h3>现场信息与竞争判断</h3><p>先核对一线信息和竞品参数，再完成竞争分析</p></div></header>
            <div class="section-body">
              <div class="subsection-title"><h4>渠道与一线反馈</h4></div>
              <div class="field-grid"><label><span>现有经销商</span><input v-model="draft.dealer" class="control" :disabled="!editing" /></label><label><span>现有客户</span><input v-model="draft.customer" class="control" :disabled="!editing" /></label><label class="wide"><span>一线备注</span><textarea v-model="draft.note" class="control" :disabled="!editing" rows="4" /></label></div>
              <div class="subsection divided"><div class="subsection-title"><h4>竞品参数</h4><span>{{ parameterTextCount(draft.competitorParameterText) }} 项</span></div><ParameterTextEditor v-model="draft.competitorParameterText" :readonly="!editing" :rows="8" /></div>
              <div class="subsection divided"><div class="subsection-title"><h4>竞争分析与销售策略</h4><span>采纳后同步到竞品看板</span></div><div class="analysis-grid"><label><span>竞品优势</span><textarea v-model="draft.advantage" class="control" :disabled="!editing" rows="5" /></label><label><span>竞品劣势</span><textarea v-model="draft.weakness" class="control" :disabled="!editing" rows="5" /></label><label class="wide"><span>销售应对策略</span><textarea v-model="draft.tactic" class="control" :disabled="!editing" rows="5" /></label></div></div>
            </div>
          </section>

          <section class="audit-section region-audit-section">
            <header><b>03</b><div><h3>资料与有效期</h3><p>检查附件归属，并确认资料使用范围和到期提醒</p></div></header>
            <div class="section-body">
              <div class="subsection-title"><h4>附件资料与归属</h4><div><span>{{ draft.attachments.length }} 个附件</span><div v-if="editing" class="upload-buttons"><label class="btn compact"><Camera :size="14" />照片<input type="file" accept="image/*" multiple hidden @change="uploadFiles($event.target.files, '产品图片'); $event.target.value = ''" /></label><label class="btn compact"><FileUp :size="14" />文件<input type="file" multiple hidden @change="uploadFiles($event.target.files, '技术参数'); $event.target.value = ''" /></label></div></div></div>
              <div class="attachment-grid"><div v-for="file in draft.attachments" :key="file.id" class="file-card"><button type="button" class="file-preview-button" :aria-label="`预览 ${file.name}`" aria-haspopup="dialog" @click="previewAttachment(draft.id, file)"><DesktopAttachmentThumbnail class="file-preview" :src="attachmentUrl(draft.id, file.id)" :name="file.name" :type="file.type" /></button><div><button type="button" class="file-name-button" aria-haspopup="dialog" @click="previewAttachment(draft.id, file)"><strong>{{ file.name }}</strong></button><small>{{ formatBytes(file.size) }} · {{ file.type || '未知类型' }}</small><AppSelect v-model="file.category" class="control" :disabled="!editing"><option v-for="option in settingOptions.material_category || []" :key="option.id" :value="option.label">{{ option.label }}</option></AppSelect></div><button type="button" class="icon-btn" title="查看原件" :aria-label="`查看原件：${file.name}`" aria-haspopup="dialog" @click="previewAttachment(draft.id, file)"><ExternalLink :size="15" /></button><button type="button" class="icon-btn" title="下载" :aria-label="`下载：${file.name}`" :disabled="Boolean(downloadingId)" @click="downloadAttachment(draft.id, file)"><Download :size="15" /></button><button v-if="editing" type="button" class="icon-btn danger" title="删除附件" @click="removeFile(file)"><Trash2 :size="15" /></button></div><p v-if="!draft.attachments.length" class="empty-inline attachment-empty">暂无附件，可由审核人员补充上传</p></div>
              <div class="subsection divided"><div class="subsection-title"><h4>地点、有效期与提醒</h4></div><div class="expiry-grid"><label><span>采集地区</span><SearchableSelect :model-value="draft.region" :options="regionOptions" option-value="value" :disabled="!editing" aria-label="采集地区" search-placeholder="搜索省份" @update:model-value="selectRegion" /></label><label><span>具体地点</span><button type="button" class="location-button" aria-haspopup="dialog" :aria-label="`${editing ? '选择' : '查看'}具体地点：${draft.location || '暂无具体地点'}`" :title="draft.location || '暂无具体地点'" @click="locationOpen = true"><span>{{ draft.location || (editing ? '点击选择具体地点' : '暂无具体地点') }}</span><MapPin :size="15" aria-hidden="true" /></button></label><label><span>资料有效期</span><AppSelect v-model="draft.validity" class="control" :disabled="!editing"><option v-for="option in settingOptions.validity || []" :key="option.id" :value="option.label">{{ option.label }}</option></AppSelect></label><label><span>到期提醒责任人</span><AppSelect v-model="draft.reminderOwner" class="control" :disabled="!editing"><option v-for="option in settingOptions.reminder_owner || []" :key="option.id" :value="option.label">{{ option.label }}</option></AppSelect></label><label><span>有效期至</span><input v-model="draft.expires" type="date" class="control" :disabled="!editing" /></label></div></div>
            </div>
          </section>
        </div>

        <footer v-if="draft.status !== '待补充'" class="audit-actions">
          <button v-if="draft.status === '已过期'" class="btn btn-primary" @click="extendOpen = true"><TimerReset :size="15" />延长时间</button>
          <template v-else>
            <button v-if="canEdit" type="button" class="btn" :class="{ 'btn-primary': editing }" :disabled="saving" @click="editOrSave"><Save v-if="editing" :size="14" /><Pencil v-else :size="14" />{{ editing ? '保存' : '编辑' }}</button>
            <button class="btn btn-danger" @click="returnOpen = true"><RotateCcw :size="15" />退回补充</button>
            <button v-if="draft.status === '待审核'" class="btn" @click="mergeOpen = true"><GitMerge :size="15" />归并竞品</button>
            <button v-if="!draft.competitorId && draft.status === '待审核'" class="btn btn-primary" @click="approveNew"><PlusCircle :size="15" />新建竞品</button>
          </template>
        </footer>
      </template>
      <template v-else>
        <header class="empty-detail-head"><h2>审核面板</h2></header>
        <div class="empty-state detail-empty">请选择一条审核资料</div>
      </template>
    </main>
  </section>

  <DesktopLocationPicker v-if="locationOpen" :open="locationOpen" :initial="draft || {}" :readonly="!editing" @close="locationOpen = false" @select="selectLocation" />
  <DesktopMergeDrawer :submission="mergeOpen ? draft : null" @close="mergeOpen = false" @notify="emit('notify', $event)" @merged="changed('竞品版本已更新')" />
  <DesktopReturnDialog :open="returnOpen" :initial-value="draft?.reviewComment || ''" :busy="actionBusy" @close="returnOpen = false" @confirm="sendBack" />
  <DesktopExtendExpiryDialog :open="extendOpen" :busy="actionBusy" @close="extendOpen = false" @confirm="extend" />
  <MediaPreviewDialog :open="Boolean(mediaPreview)" :media="mediaPreview" @close="mediaPreview = null" @notify="emit('notify', $event)" />
  <AppConfirmDialog
    :open="Boolean(pendingConfirm)"
    :title="pendingConfirm?.type === 'delete-file' ? '删除附件' : '放弃未保存修改'"
    :description="pendingConfirm?.type === 'delete-file' ? `确定删除附件“${pendingConfirm.file.name}”吗？删除后无法恢复。` : '切换资料后，本次尚未保存的修改将丢失。'"
    :confirm-label="pendingConfirm?.type === 'delete-file' ? '删除' : '放弃并切换'"
    :danger="pendingConfirm?.type === 'delete-file'"
    @cancel="pendingConfirm = null"
    @confirm="confirmPendingAction"
  />
</template>

<style scoped>
.audit-section.region-audit-section { position: relative; z-index: 1; overflow: visible; }
.audit-layout { display: grid; flex: 1; min-height: 0; grid-template-columns: 390px minmax(0, 1fr); gap: 16px; overflow: hidden; }.audit-list, .audit-detail { overflow: hidden; border: 1px solid #dfe6ee; border-radius: 8px; background: #fff; box-shadow: 0 1px 2px rgba(15, 23, 42, .05); }.audit-list, .audit-detail { display: flex; min-height: 0; flex-direction: column; }.audit-list > header, .detail-head, .empty-detail-head { display: flex; min-height: 56px; flex: 0 0 auto; align-items: center; justify-content: space-between; border-bottom: 1px solid #dfe6ee; padding: 0 16px; }.audit-list > header h1, .detail-head h2, .empty-detail-head h2 { margin: 0; color: #0f172a; font-size: 16px; font-weight: 700; }.audit-list > header span { color: #64748b; font-size: 11px; }.list-filters { display: grid; grid-template-columns: 1fr 120px; gap: 7px; border-bottom: 1px solid #dfe6ee; padding: 10px 12px; }.list-filters label { position: relative; }.list-filters svg { position: absolute; z-index: 1; top: 11px; left: 9px; color: #94a3b8; }.list-filters input { padding-left: 30px; }.submission-list { min-height: 0; flex: 1; overflow-y: auto; }.submission-list > button { display: flex; width: 100%; min-height: 72px; align-items: center; justify-content: space-between; gap: 8px; border: 0; border-bottom: 1px solid #edf1f5; background: #fff; padding: 12px 16px; text-align: left; }.submission-list > button.active { background: #eff6ffb3; box-shadow: inset 3px 0 #155eef; }.submission-list button div { min-width: 0; }.submission-list strong, .submission-list p { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.submission-list strong { font-size: 12px; }.submission-list p { margin: 5px 0 0; color: #64748b; font-size: 10px; }
.audit-detail { min-width: 0; }.head-actions { display: flex; align-items: center; gap: 7px; }.head-actions > span { color: #94a3b8; font-size: 10px; }.head-actions > span.active { color: #155eef; }.detail-scroll { min-height: 0; flex: 1; overflow-y: auto; background: #f4f6f9; padding: 20px; }.review-comment { margin-bottom: 14px; border: 1px solid #fde68a; border-radius: 6px; background: #fffbeb; padding: 9px 11px; color: #92400e; font-size: 11px; }.detail-empty { min-height: 0; flex: 1; }
.audit-section { overflow: hidden; border: 1px solid #dfe5ed; border-radius: 8px; background: #fff; box-shadow: 0 1px 2px rgba(15,35,65,.04); }.audit-section + .audit-section { margin-top: 20px; }.audit-section > header { display: flex; align-items: flex-start; gap: 12px; border-bottom: 1px solid #e5eaf1; padding: 15px 20px; }.audit-section > header > b { display: grid; width: 28px; height: 28px; flex: 0 0 auto; place-items: center; border-radius: 6px; background: #eaf2ff; color: #155eef; font-size: 11px; }.audit-section > header h3 { margin: 0; color: #172b4d; font-size: 13px; }.audit-section > header p { margin: 4px 0 0; color: #77869b; font-size: 10px; }.section-body { padding: 20px; }.subsection { margin-top: 22px; }.divided { border-top: 1px solid #edf0f4; padding-top: 20px; }.subsection-title { display: flex; min-height: 20px; align-items: center; justify-content: space-between; gap: 12px; }.subsection-title h4 { margin: 0; color: #243858; font-size: 11px; }.subsection-title span { color: #77869b; font-size: 10px; }.subsection-title > div { display: flex; align-items: center; gap: 8px; }
.identity-grid { display: grid; grid-template-columns: 1fr 1fr; border-bottom: 1px solid #e5eaf1; }.identity { display: flex; min-width: 0; align-items: center; gap: 14px; padding: 18px 20px; }.identity.competitor { border-right: 1px solid #e5eaf1; background: #fafbfc; }.identity.product { background: #f7faff; }.identity-image { display: grid; width: 64px; height: 64px; flex: 0 0 auto; place-items: center; border: 1px solid #dce3ec; border-radius: 7px; background: #fff; color: #155eef; font-size: 18px; font-weight: 700; box-shadow: 0 1px 2px rgba(15,35,65,.06); }.identity > div { min-width: 0; }.identity small { color: #77869b; font-size: 10px; font-weight: 700; }.identity strong, .identity p { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.identity strong { margin-top: 5px; color: #172b4d; font-size: 14px; }.identity p { margin: 4px 0 0; color: #6b7c93; font-size: 10px; }
.field-grid, .analysis-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-top: 14px; }.field-grid label, .analysis-grid label, .expiry-grid label { min-width: 0; }.field-grid label > span, .analysis-grid label > span, .expiry-grid label > span { display: block; margin-bottom: 6px; color: #63758f; font-size: 10px; font-weight: 700; }.wide { grid-column: 1 / -1; }.product-select { max-width: 560px; margin-top: 13px; }.control:disabled { border-color: transparent; background: transparent; color: #334155; opacity: 1; }.analysis-grid textarea:disabled { min-height: 96px; border: 1px solid #dfe5ed; background: #fbfdff; padding: 12px; }.compact { min-height: 32px; height: 32px; padding: 0 10px; font-size: 10px; }
.parameter-table { overflow: hidden; border: 1px solid #dfe5ed; border-radius: 7px; margin-top: 13px; }.parameter-head, .parameter { display: grid; grid-template-columns: minmax(140px,.75fr) minmax(0,1.5fr); gap: 10px; }.parameter-head.editing, .parameter.editing { grid-template-columns: minmax(140px,.75fr) minmax(0,1.5fr) 36px; }.parameter-head { background: #f7f8fa; padding: 8px 11px; color: #68778c; font-size: 10px; font-weight: 700; }.parameter { align-items: center; border-top: 1px solid #edf0f4; padding: 10px 11px; }.empty-inline { margin: 0; padding: 28px 12px; color: #92a1b5; font-size: 10px; text-align: center; }
.attachment-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 13px; }.file-card { display: grid; min-width: 0; grid-template-columns: 58px minmax(0,1fr) 32px 32px auto; gap: 7px; align-items: center; border: 1px solid #dfe5ed; border-radius: 7px; background: #fbfcfe; padding: 10px; }.file-preview { display: grid; width: 58px; height: 58px; place-items: center; border: 1px solid #dce3ec; border-radius: 6px; background: #fff; color: #5680b6; }.file-card > div { min-width: 0; }.file-card a { text-decoration: none; }.file-card strong, .file-card small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.file-card strong { color: #243858; font-size: 10px; }.file-card small { margin: 4px 0 6px; color: #77869b; font-size: 9px; }.file-card .control { min-height: 30px; padding-block: 3px; font-size: 9px; }.attachment-empty { grid-column: 1 / -1; border: 1px dashed #cad4e1; border-radius: 7px; background: #fafbfc; }.upload-buttons { display: flex; gap: 6px; }.danger { color: #dc2626; }
.expiry-grid { display: grid; grid-template-columns: repeat(3, minmax(0,1fr)); gap: 14px; margin-top: 14px; }.location-button { display: flex; width: 100%; min-height: 38px; align-items: center; justify-content: space-between; gap: 7px; border: 1px solid #d9e1ea; border-radius: 5px; background: #f8fafc; padding: 0 10px; color: #475569; text-align: left; }.location-button:disabled { border-color: transparent; background: transparent; }.location-button span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.audit-actions { display: flex; min-height: 60px; flex: 0 0 auto; align-items: center; justify-content: flex-end; gap: 8px; border-top: 1px solid #dfe5ed; background: #fff; padding: 10px 16px; }
@media (max-width: 1180px) { .attachment-grid { grid-template-columns: 1fr; }.expiry-grid { grid-template-columns: 1fr 1fr; } }
.submission-list>button{min-height:96px;align-items:flex-start;justify-content:flex-start;padding:16px}.submission-icon{display:grid;width:40px;height:40px;flex:0 0 auto;place-items:center;border-radius:5px;background:#f1f5f9;color:#155eef}.submission-copy{min-width:0;flex:1}.submission-copy strong,.submission-copy>small{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.submission-copy strong{font-size:12px}.submission-copy>small{margin-top:5px;color:#64748b;font-size:10px}.submission-status{display:flex;align-items:center;gap:9px;margin-top:9px}.submission-status>small{color:#64748b;font-size:10px}.detail-scroll{padding:24px}.audit-section+.audit-section{margin-top:24px}.section-body{padding:24px}.identity{padding:20px 24px}.identity-image{width:72px;height:72px;font-size:20px}.field-grid,.analysis-grid{gap:16px;margin-top:16px}.product-select{margin-top:16px}.control:disabled{border-color:#d7e2ef;background:#f8fafc;color:#334155;opacity:1}.location-button:disabled{border-color:#d7e2ef;background:#f8fafc;color:#334155}.audit-actions{min-height:64px;padding:12px 16px}
.identity-image{position:relative;overflow:hidden}.identity-image>img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;background:#fff}.file-preview{width:72px;height:72px}.file-card{grid-template-columns:72px minmax(0,1fr) 34px 34px auto;padding:12px}.file-card strong{font-size:12px}.file-card small{font-size:10.5px}.file-card .control{font-size:11px}.field-grid label>span,.analysis-grid label>span,.expiry-grid label>span{font-size:11px}
.list-filters { grid-template-columns: minmax(0, 1fr); gap: 10px; padding: 14px; }
.list-filters label { display: block; min-width: 0; }
.list-filters svg { top: 50%; left: 11px; transform: translateY(-50%); pointer-events: none; }
.list-filters input { padding-left: 36px; }
.file-preview-button { width: 72px; height: 72px; border: 0; background: transparent; padding: 0; }
.file-name-button { display: block; max-width: 100%; border: 0; background: transparent; padding: 0; text-align: left; cursor: pointer; }
.file-name-button strong { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.audit-actions { min-width: 0; height: auto; flex-wrap: wrap; }
@media (max-width: 1180px) {
  .audit-layout { grid-template-columns: clamp(240px, 29vw, 320px) minmax(0, 1fr); gap: 12px; }
}
@media (max-width: 950px) {
  .expiry-grid { grid-template-columns: 1fr; }
}
@media (max-width: 900px) {
  .audit-layout { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(300px, 42%) minmax(0, 1fr); }
}
</style>
