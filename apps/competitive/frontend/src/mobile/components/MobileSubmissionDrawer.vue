<script setup>
import AppSelect from "@/shared/AppSelect.vue";
import { computed, ref, shallowRef, watch } from "vue";
import {
  Camera,
  Download,
  ExternalLink,
  FileUp,
  MapPin,
  Pencil,
  Save,
  Send,
  Trash2,
} from "lucide-vue-next";

import {
  addAttachment,
  deleteAttachment,
  fetchBootstrap,
  fetchProducts,
  fetchSubmission,
  patchSubmission,
  resubmitSubmission,
} from "@/features/competitiveApi";
import { useProtectedAttachments } from "@/composables/useProtectedAttachments";
import { parameterTextCount } from "@/features/competitorParameters";
import { submissionPatch } from "@/features/submissionPayload";
import { regionOptionsWithLegacy, selectedProvince } from "@/features/regionOptions";
import AppConfirmDialog from "@/shared/AppConfirmDialog.vue";
import AppDrawer from "@/shared/AppDrawer.vue";
import ParameterTextEditor from "@/shared/ParameterTextEditor.vue";
import MediaPreviewDialog from "@/shared/MediaPreviewDialog.vue";
import StatusBadge from "@/shared/StatusBadge.vue";
import SearchableSelect from "@/shared/SearchableSelect.vue";
import MobileLocationPicker from "./MobileLocationPicker.vue";

const props = defineProps({ id: { type: String, default: "" } });
const emit = defineEmits(["close", "changed", "notify"]);
const item = ref(null);
const products = shallowRef([]);
const settings = shallowRef([]);
const loading = shallowRef(false);
const saving = shallowRef(false);
const editing = shallowRef(false);
const locationOpen = shallowRef(false);
const pendingConfirm = shallowRef(null);
const { mediaPreview, downloadingId, previewAttachment, downloadAttachment } = useProtectedAttachments(
  (message) => emit("notify", message),
);
const open = computed(() => Boolean(props.id));
const settingOptions = computed(() => {
  const result = {};
  for (const setting of settings.value) {
    if (!setting.enabled) continue;
    (result[setting.group] ||= []).push(setting);
  }
  return result;
});
const regionOptions = computed(() => regionOptionsWithLegacy(
  settingOptions.value.region, item.value?.region, item.value?.city,
));

function selectRegion(region) {
  Object.assign(item.value, selectedProvince(region));
}
const canEdit = computed(() => item.value?.status !== "已过期");

async function loadProducts() {
  const first = await fetchProducts({ page: 1, pageSize: 100 });
  const rows = [...first.items];
  for (let page = 2; page <= first.pages; page += 1) {
    rows.push(...(await fetchProducts({ page, pageSize: 100 })).items);
  }
  return rows;
}

async function load() {
  if (!props.id) return;
  loading.value = true;
  editing.value = false;
  try {
    const [submission, bootstrap, productRows] = await Promise.all([
      fetchSubmission(props.id),
      fetchBootstrap(),
      loadProducts(),
    ]);
    item.value = submission;
    settings.value = bootstrap.settings || [];
    products.value = productRows;
  } catch (reason) {
    emit("notify", reason.message || "详情加载失败");
  } finally {
    loading.value = false;
  }
}

function requestClose() {
  if (editing.value) {
    pendingConfirm.value = { type: "close" };
    return;
  }
  applyClose();
}

function applyClose() {
  editing.value = false;
  emit("close");
}

function selectLocation(value) {
  Object.assign(item.value, {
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

async function save({ notify = true } = {}) {
  saving.value = true;
  try {
    item.value = await patchSubmission(props.id, submissionPatch(item.value));
    editing.value = false;
    if (notify) emit("changed", "采集资料已保存");
    return true;
  } catch (reason) {
    emit("notify", reason.message || "保存失败");
    return false;
  } finally {
    saving.value = false;
  }
}

async function resubmit() {
  if (!(await save({ notify: false }))) return;
  saving.value = true;
  try {
    item.value = await resubmitSubmission(props.id);
    emit("changed", "已重新提交审核");
  } catch (reason) {
    emit("notify", reason.message || "提交失败");
  } finally {
    saving.value = false;
  }
}

async function uploadFiles(fileList, category) {
  const files = Array.from(fileList || []);
  if (!files.length) return;
  saving.value = true;
  try {
    for (const file of files) {
      if (item.value.attachments.length >= 20) {
        emit("notify", "最多上传 20 个附件");
        break;
      }
      item.value.attachments.push(await addAttachment(props.id, file, category));
    }
    emit("changed", "附件已上传");
  } catch (reason) {
    emit("notify", reason.message || "附件上传失败");
  } finally {
    saving.value = false;
  }
}

function removeAttachment(file) {
  pendingConfirm.value = { type: "delete-file", file };
}

async function confirmPendingAction() {
  const action = pendingConfirm.value;
  pendingConfirm.value = null;
  if (!action) return;
  if (action.type === "close") {
    applyClose();
    return;
  }
  try {
    await deleteAttachment(props.id, action.file.id);
    item.value.attachments = item.value.attachments.filter((row) => row.id !== action.file.id);
    emit("changed", "附件已删除");
  } catch (reason) {
    emit("notify", reason.message || "附件删除失败");
  }
}

watch(() => props.id, load, { immediate: true });
</script>

<template>
  <AppDrawer :open="open" title="采集详情" mobile @close="requestClose">
    <div v-if="loading" class="empty-state">正在加载...</div>
    <div v-else-if="item" class="mobile-submission">
      <header>
        <div><strong>{{ item.brand }} · {{ item.name }}</strong><p>{{ item.model }} · {{ item.date }}</p></div>
        <StatusBadge :status="item.status" />
      </header>
      <div v-if="item.reviewComment" class="comment"><b>审核意见</b><p>{{ item.reviewComment }}</p></div>

      <section class="form-section">
        <h3>基础资料</h3>
        <label><span>关联我司产品</span><AppSelect v-model="item.productId" class="control" :disabled="!editing"><option v-for="product in products" :key="product.id" :value="product.id">{{ product.name }} · {{ product.fullName || product.model || '-' }}</option></AppSelect></label>
        <div class="field-grid">
          <label><span>竞品品牌</span><input v-model="item.brand" class="control" :disabled="!editing" /></label>
          <label><span>产品名称</span><input v-model="item.name" class="control" :disabled="!editing" /></label>
          <label><span>产品型号</span><input v-model="item.model" class="control" :disabled="!editing" /></label>
          <label><span>单价</span><input v-model="item.price" class="control" :disabled="!editing" /></label>
          <label><span>采集地区</span><SearchableSelect :model-value="item.region" :options="regionOptions" option-value="value" :disabled="!editing" aria-label="采集地区" search-placeholder="搜索省份" @update:model-value="selectRegion" /></label>
          <label><span>有效期</span><AppSelect v-model="item.validity" class="control" :disabled="!editing"><option v-for="option in settingOptions.validity || []" :key="option.id" :value="option.label">{{ option.label }}</option></AppSelect></label>
        </div>
        <label><span>具体地点</span><button type="button" class="location-button" :disabled="!editing" @click="locationOpen = true"><MapPin :size="16" /><span>{{ item.location || "打开地图选择地点" }}</span></button></label>
        <label><span>提醒责任人</span><AppSelect v-model="item.reminderOwner" class="control" :disabled="!editing"><option v-for="option in settingOptions.reminder_owner || []" :key="option.id" :value="option.label">{{ option.label }}</option></AppSelect></label>
      </section>

      <section class="form-section">
        <h3>渠道与竞争判断</h3>
        <div class="field-grid"><label><span>客户</span><input v-model="item.customer" class="control" :disabled="!editing" /></label><label><span>经销商</span><input v-model="item.dealer" class="control" :disabled="!editing" /></label></div>
        <label><span>备注</span><textarea v-model="item.note" class="control" :disabled="!editing" /></label>
        <label><span>竞品优势</span><textarea v-model="item.advantage" class="control" :disabled="!editing" /></label>
        <label><span>竞品劣势</span><textarea v-model="item.weakness" class="control" :disabled="!editing" /></label>
        <label><span>销售应对策略</span><textarea v-model="item.tactic" class="control" :disabled="!editing" /></label>
      </section>

      <section>
        <div class="section-head"><h3>竞品参数</h3><span>{{ parameterTextCount(item.competitorParameterText) }} 项</span></div>
        <ParameterTextEditor v-model="item.competitorParameterText" :readonly="!editing" :rows="8" />
      </section>

      <section>
        <div class="section-head"><h3>照片 / 文件</h3><span>{{ item.attachments.length }} 个附件</span></div>
        <div v-if="editing" class="upload-grid">
          <label class="upload-button"><Camera :size="18" />拍照<input type="file" accept="image/*" capture="environment" hidden @change="uploadFiles($event.target.files, '产品图片'); $event.target.value = ''" /></label>
          <label class="upload-button"><Camera :size="18" />相册<input type="file" accept="image/*" multiple hidden @change="uploadFiles($event.target.files, '产品图片'); $event.target.value = ''" /></label>
          <label class="upload-button"><FileUp :size="18" />文件<input type="file" multiple hidden @change="uploadFiles($event.target.files, '技术参数'); $event.target.value = ''" /></label>
        </div>
        <div v-for="file in item.attachments" :key="file.id" class="file-row">
          <div><strong>{{ file.name }}</strong><AppSelect v-model="file.category" class="control" :disabled="!editing"><option v-for="option in settingOptions.material_category || []" :key="option.id" :value="option.label">{{ option.label }}</option></AppSelect></div>
          <button type="button" class="icon-btn" :aria-label="`查看原件：${file.name}`" aria-haspopup="dialog" @click="previewAttachment(item.id, file)"><ExternalLink :size="15" /></button>
          <button type="button" class="icon-btn" :aria-label="`下载附件：${file.name}`" :disabled="Boolean(downloadingId)" @click="downloadAttachment(item.id, file)"><Download :size="15" /></button>
          <button v-if="editing" type="button" class="icon-btn danger" aria-label="删除附件" @click="removeAttachment(file)"><Trash2 :size="15" /></button>
        </div>
        <p v-if="!item.attachments.length" class="muted">暂无附件</p>
      </section>
    </div>
    <template v-if="item" #footer>
      <button v-if="canEdit && !editing" type="button" class="btn" @click="editing = true"><Pencil :size="14" />编辑</button>
      <button v-if="editing" type="button" class="btn" :disabled="saving" @click="save()"><Save :size="14" />保存</button>
      <button v-if="['待补充', '已采纳'].includes(item.status)" type="button" class="btn btn-primary" :disabled="saving" @click="resubmit"><Send :size="14" />重新提交</button>
    </template>
  </AppDrawer>
  <MediaPreviewDialog :open="Boolean(mediaPreview)" :media="mediaPreview" mobile @close="mediaPreview = null" @notify="emit('notify', $event)" />
  <MobileLocationPicker v-if="locationOpen" :open="locationOpen" :initial="item || {}" @close="locationOpen = false" @select="selectLocation" />
  <AppConfirmDialog
    :open="Boolean(pendingConfirm)"
    :title="pendingConfirm?.type === 'delete-file' ? '删除附件' : '放弃未保存修改'"
    :description="pendingConfirm?.type === 'delete-file' ? `确定删除附件“${pendingConfirm.file.name}”吗？删除后无法恢复。` : '关闭采集详情后，本次尚未保存的修改将丢失。'"
    :confirm-label="pendingConfirm?.type === 'delete-file' ? '删除' : '放弃并关闭'"
    :danger="pendingConfirm?.type === 'delete-file'"
    mobile
    @cancel="pendingConfirm = null"
    @confirm="confirmPendingAction"
  />
</template>

<style scoped>
.mobile-submission { display: grid; gap: 14px; }.mobile-submission > header { display: flex; align-items: flex-start; justify-content: space-between; border-bottom: 1px solid #dfe6ee; padding-bottom: 12px; }.mobile-submission > header strong { font-size: 14px; }.mobile-submission > header p { margin: 4px 0 0; color: #64748b; font-size: 10px; }.comment { border: 1px solid #fde68a; border-radius: 6px; background: #fffbeb; padding: 10px; color: #78350f; }.comment b { font-size: 11px; }.comment p { margin: 5px 0 0; font-size: 12px; }
.mobile-submission section { border-top: 1px solid #dfe6ee; padding-top: 12px; }.mobile-submission section h3 { margin: 0 0 8px; font-size: 13px; }.mobile-submission label { display: block; margin-top: 9px; }.mobile-submission label > span { display: block; margin-bottom: 4px; color: #64748b; font-size: 10px; font-weight: 700; }.field-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0 8px; }.control:disabled { border-color: #edf1f5; background: #fff; color: #334155; opacity: 1; }.section-head { display: flex; align-items: center; justify-content: space-between; }.section-head h3 { margin: 0; }.section-head > span { color: #94a3b8; font-size: 10px; }
.location-button { display: flex; width: 100%; min-height: 40px; align-items: center; gap: 7px; border: 1px solid #d9e1ea; border-radius: 6px; background: #f8fafc; padding: 0 10px; color: #475569; text-align: left; }.location-button:disabled { border-color: #edf1f5; background: #fff; }.location-button span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.parameter-row { display: grid; grid-template-columns: minmax(0, .8fr) minmax(0, 1.2fr); gap: 6px; margin-top: 7px; }.parameter-row.editing { grid-template-columns: minmax(0, .8fr) minmax(0, 1.2fr) 34px; }.upload-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin: 8px 0; }.upload-button { display: flex !important; min-height: 54px; align-items: center; justify-content: center; gap: 5px; border: 1px solid #dbe5f0; border-radius: 6px; background: #f8fbff; color: #2563eb; font-size: 10px; font-weight: 700; }
.file-row { display: grid; grid-template-columns: minmax(0, 1fr) 34px 34px auto; gap: 5px; align-items: center; border-bottom: 1px solid #edf1f5; padding: 8px 0; }.file-row > div { min-width: 0; }.file-row strong { display: block; overflow: hidden; margin-bottom: 5px; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }.file-row .control { min-height: 32px; padding-block: 4px; font-size: 10px; }.file-row a { text-decoration: none; }.danger { color: #dc2626; }.muted { margin: 6px 0 0; color: #94a3b8; font-size: 11px; }
</style>
