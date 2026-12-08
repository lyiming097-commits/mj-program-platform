<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { ChevronLeft, ChevronRight, Download, File, Image, Plus, RefreshCw } from '@lucide/vue';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';
import { downloadWorkbenchActivityFile, loadWorkbenchActivities, saveWorkbenchActivity } from './crm-api_web.js';

const props = defineProps({ actorId: { type: String, required: true } });
const emit = defineEmits(['dirty-change', 'busy-change']);
const activityTypes = ['全国展会', '地方展会', '经销商会议', '客户交流', '产品培训', '其他'];
const recordFields = [['participants', '参与人员／客户', 1000], ['process', '活动经过', 6000], ['outcome', '活动成果与总结', 6000], ['followUp', '后续跟进', 3000]];
const layouts = { compact: '紧凑', standard: '标准', large: '宽松' };
const imageTypes = new Set(['image/jpeg', 'image/png', 'image/webp', 'image/gif']);
const localDay = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai', dateStyle: 'short' });
const state = ref(null);
const selection = ref('');
const source = ref('all');
const search = ref('');
const tab = ref('detail');
const author = ref('');
const draft = ref(null);
const snapshot = ref('');
const files = ref([]);
const draftHeading = ref(null);
const loading = ref(false);
const saving = ref(false);
const loadError = ref('');
const error = ref('');
const notice = ref('');
const size = ref('compact');
const adaptive = ref(true);
const confirmDiscard = ref(false);
const downloadBusyId = ref('');
const slide = ref(0), mediaUrl = ref(''), mediaError = ref(false), paused = ref(false), hovered = ref(false);
let request = 0;
let generation = 0, mediaRequest = 0, rotation, afterDiscard;
let trigger;

const items = computed(() => {
  const terms = search.value.normalize('NFKC').trim().toLowerCase().split(/\s+/).filter(Boolean);
  return (state.value?.activities || []).filter(row => {
    const value = [row.title, row.type, row.location, row.organizer, row.ownerName].join(' ').normalize('NFKC').toLowerCase();
    return (source.value === 'all' || source.value === row.scope) && terms.every(term => value.includes(term));
  });
});
const item = computed(() => items.value.find(row => row.id === selection.value) || items.value[0]);
const ownRecord = computed(() => item.value?.records.find(row => row.authorId === props.actorId));
const viewRecord = computed(() => item.value?.records.find(row => row.authorId === (author.value || props.actorId)));
const authors = computed(() => item.value?.records.filter(row => row.authorId !== props.actorId) || []);
const photos = computed(() => viewRecord.value?.attachments.filter(file => imageTypes.has(file.type)) || []);
const photo = computed(() => photos.value[slide.value]);
const formTitle = computed(() => draft.value?.action === 'saveRecord'
  ? draft.value.revision ? '编辑活动登记' : '登记活动'
  : draft.value?.id ? '编辑活动安排' : draft.value?.scope === 'company' ? '发布公司活动' : '新增个人活动');
const saveLabel = computed(() => draft.value?.action === 'saveRecord' ? '保存登记'
  : draft.value?.scope === 'company' && !draft.value.id ? '发布活动' : '保存活动');
const pending = computed(() => !!draft.value && (JSON.stringify(draft.value) !== snapshot.value || files.value.length > 0));
const preferencesKey = () => `crm-workbench-activities-layout:${props.actorId}`;
const time = value => String(value || '').replace('T', ' ');

function readPreferences() {
  try {
    const stored = JSON.parse(localStorage.getItem(preferencesKey()));
    size.value = Object.hasOwn(layouts, stored?.size) ? stored.size : 'compact';
    adaptive.value = stored?.adaptive !== false;
  } catch {
    size.value = 'compact';
    adaptive.value = true;
  }
}

watch([size, adaptive], () => {
  try {
    localStorage.setItem(preferencesKey(), JSON.stringify({ size: size.value, adaptive: adaptive.value }));
  } catch {
    // The current layout is still usable when storage is disabled.
  }
});
watch(pending, value => emit('dirty-change', value), { flush: 'sync' });
watch(saving, value => emit('busy-change', value), { flush: 'sync' });
watch(() => JSON.stringify(draft.value), () => { error.value = ''; });

function accept(data, actorId) {
  if (!Array.isArray(data?.activities) || String(data.actorId) !== actorId) throw new Error('活动与当前登录身份不匹配');
  state.value = data;
}

async function refresh() {
  if (!props.actorId || saving.value) return;
  const sequence = ++request;
  const actorId = props.actorId;
  loading.value = true;
  loadError.value = '';
  try {
    const data = await loadWorkbenchActivities();
    if (sequence === request) accept(data, actorId);
  } catch (cause) {
    if (sequence === request) {
      if ([401, 403].includes(cause?.status)) state.value = null;
      loadError.value = cause?.status === 404 ? '当前服务暂未提供活动管理' : cause?.message || '活动加载失败';
    }
  } finally {
    if (sequence === request) loading.value = false;
  }
}

watch(() => props.actorId, () => {
  ++generation;
  ++request;
  state.value = null;
  selection.value = search.value = author.value = '';
  source.value = 'all';
  tab.value = 'detail';
  downloadBusyId.value = '';
  clearDraft(false);
  notice.value = '';
  saving.value = false;
  readPreferences();
  refresh();
}, { immediate: true });
watch(() => item.value?.id, () => { author.value = ''; slide.value = 0; });
watch(() => viewRecord.value?.id, () => { slide.value = 0; });
watch(() => photos.value.length, length => { if (slide.value >= length) slide.value = 0; });
watch([() => item.value?.id, () => photo.value?.id, tab], loadPhoto);

function choose(row) {
  if (item.value?.id !== row.id) leaveDraft(() => {
    selection.value = row.id;
    tab.value = 'detail';
  });
}

function switchTab(next) {
  if (tab.value !== next) leaveDraft(() => { tab.value = next; });
}

function begin(payload, target) {
  trigger = target;
  files.value = [];
  snapshot.value = JSON.stringify(payload);
  draft.value = payload;
  error.value = notice.value = '';
  tab.value = 'detail';
  nextTick(() => draftHeading.value?.focus());
}

function newActivityToken() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  return Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
}

function editActivity(event, scope, row = null) {
  const target = event.currentTarget;
  leaveDraft(() => begin({
    action: 'saveActivity', scope, id: row?.id || '', revision: row?.revision || '',
    ...(row ? {} : { token: newActivityToken() }),
    title: row?.title || '', type: row ? row.type : activityTypes[scope === 'company' ? 0 : 3],
    startAt: row ? row.startAt : `${localDay.format(new Date())}T09:00`, endAt: row?.endAt || '',
    location: row?.location || '', organizer: row?.organizer || '', description: row?.description || '',
  }, target));
}

function editRecord(event) {
  const record = ownRecord.value;
  if (!item.value?.canRecord || draft.value || saving.value) return;
  author.value = '';
  begin({
    action: 'saveRecord', activityId: item.value.id, revision: record?.revision || '',
    participants: record?.participants || '', process: record?.process || '', outcome: record?.outcome || '',
    followUp: record?.followUp || '', keepAttachments: record?.attachments.map(file => file.id) || [],
  }, event.currentTarget);
}

function clearDraft(restoreFocus = true) {
  const target = trigger;
  trigger = afterDiscard = null;
  draft.value = null;
  files.value = [];
  snapshot.value = '';
  confirmDiscard.value = false;
  error.value = '';
  if (restoreFocus) nextTick(() => target?.isConnected && target.focus({ preventScroll: true }));
}

function leaveDraft(action) {
  if (saving.value) return;
  if (pending.value) {
    afterDiscard = action;
    confirmDiscard.value = true;
    return;
  }
  clearDraft(!action);
  if (action) notice.value = '';
  action?.();
}

function discard() {
  const action = afterDiscard;
  clearDraft(!action);
  if (action) notice.value = '';
  action?.();
}

function addFiles(event) {
  const added = [...event.target.files];
  event.target.value = '';
  if (!added.length) return;
  const next = [...files.value, ...added];
  const kept = draft.value.keepAttachments || [];
  const previousSize = (ownRecord.value?.attachments || [])
    .filter(file => kept.includes(file.id)).reduce((sum, file) => sum + file.size, 0);
  const maxFile = 5 * 1024 * 1024;
  if (next.length + kept.length > 8 || next.some(file => !file.size || file.size > maxFile) || next.reduce((sum, file) => sum + file.size, previousSize) > 4 * maxFile) {
    error.value = '每条登记最多八个附件，单个不超过 5 MiB，合计不超过 20 MiB';
    return;
  }
  files.value = next;
  error.value = '';
}

async function save() {
  if (saving.value || !draft.value) return;
  const current = generation;
  const actorId = props.actorId;
  const payload = draft.value;
  ++request;
  saving.value = true;
  loading.value = false;
  error.value = '';
  loadError.value = '';
  let reload = false;
  try {
    const data = await saveWorkbenchActivity(payload, files.value);
    if (current !== generation) return;
    accept(data, actorId);
    selection.value = data.savedActivityId || payload.activityId || payload.id || '';
    if (payload.action === 'saveActivity') {
      source.value = 'all';
      search.value = '';
    }
    author.value = '';
    notice.value = payload.action === 'saveRecord' ? '活动登记已保存'
      : payload.id ? '活动安排已更新' : payload.scope === 'company' ? '公司活动已发布' : '个人活动已新增';
    clearDraft();
  } catch (cause) {
    if (current === generation) {
      error.value = cause?.message || '活动保存失败，请重试';
      reload = [403, 404, 409].includes(cause?.status);
    }
  } finally {
    if (current === generation) {
      saving.value = false;
      if (reload) void refresh();
    }
  }
}

function releasePhoto() {
  if (mediaUrl.value) URL.revokeObjectURL(mediaUrl.value);
  mediaUrl.value = '';
}

async function loadPhoto() {
  const sequence = ++mediaRequest;
  const file = photo.value;
  releasePhoto();
  mediaError.value = false;
  if (!file || tab.value !== 'detail') return;
  try {
    const blob = await downloadWorkbenchActivityFile(item.value.id, file.id);
    if (sequence === mediaRequest) {
      if (!imageTypes.has(blob.type)) throw new Error('照片无法打开');
      mediaUrl.value = URL.createObjectURL(blob);
    }
  } catch {
    if (sequence === mediaRequest) mediaError.value = true;
  }
}

function shiftSlide(delta) {
  if (photos.value.length < 2) return;
  slide.value = (slide.value + delta + photos.value.length) % photos.value.length;
}

async function downloadFile(file) {
  if (downloadBusyId.value) return;
  const current = generation;
  downloadBusyId.value = file.id;
  loadError.value = '';
  try {
    const blob = await downloadWorkbenchActivityFile(item.value.id, file.id);
    if (current !== generation) return;
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = file.name;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (cause) {
    if (current === generation) loadError.value = cause?.message || '附件读取失败';
  } finally {
    if (current === generation) downloadBusyId.value = '';
  }
}

onMounted(() => {
  paused.value = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  window.addEventListener('focus', refresh);
  rotation = window.setInterval(() => {
    if (tab.value === 'detail' && !paused.value && !hovered.value && !draft.value && !document.hidden) shiftSlide(1);
  }, 5500);
});

onBeforeUnmount(() => {
  ++generation;
  ++request;
  ++mediaRequest;
  releasePhoto();
  window.clearInterval(rotation);
  window.removeEventListener('focus', refresh);
  emit('dirty-change', false);
  emit('busy-change', false);
});
</script>

<template>
  <section class="crm-workbench-activities" aria-label="活动管理" :aria-busy="loading || saving"
    :data-activity-size="size" :data-activity-adaptive="adaptive">
    <header class="crm-activity-toolbar">
      <h2>活动管理</h2>
      <input v-model="search" type="search" placeholder="搜索活动" aria-label="搜索活动" :disabled="Boolean(draft) || saving" @input="notice = ''" />
      <button v-if="state?.canCreate" type="button" class="is-primary" aria-label="新增个人活动" :disabled="saving" @click="editActivity($event, 'personal')">
        <Plus :size="15" aria-hidden="true" />个人活动
      </button>
      <button v-if="state?.canPublish" type="button" :disabled="saving" @click="editActivity($event, 'company')">发布公司活动</button>
      <details class="crm-activity-layout">
        <summary title="活动卡片设置">显示</summary>
        <div>
          <select v-model="size" aria-label="活动卡片大小"><option v-for="(label, key) in layouts" :key="key" :value="key">{{ label }}</option></select>
          <label><input v-model="adaptive" type="checkbox" /> 自适应</label>
        </div>
      </details>
      <button type="button" class="crm-activity-icon-button" aria-label="刷新活动" title="刷新活动" :disabled="loading || saving" @click="refresh">
        <RefreshCw :size="15" aria-hidden="true" />
      </button>
    </header>
    <p v-if="loadError" class="crm-activity-message" role="alert">{{ loadError }} <button type="button" :disabled="loading || saving" @click="refresh">重试</button></p>
    <p v-if="notice" class="crm-activity-message" role="status">{{ notice }}</p>
    <p v-if="loading && !state" class="crm-activity-empty" role="status">正在读取活动…</p>
    <div v-if="state" class="crm-activity-content">
      <section class="crm-activity-list" aria-label="活动列表">
        <header class="crm-activity-list-head">
          <h3>活动列表</h3>
          <span class="crm-activity-muted">{{ items.length }} 场</span>
          <select v-model="source" aria-label="活动来源" :disabled="Boolean(draft) || saving">
            <option value="all">全部活动</option><option value="company">公司活动</option><option value="personal">个人活动</option>
          </select>
        </header>
        <div v-if="items.length" class="crm-activity-list-scroll" role="region" aria-label="活动列表表格" tabindex="0">
          <table>
            <thead><tr><th scope="col">时间</th><th scope="col">活动</th><th scope="col">来源</th><th scope="col">我的登记</th></tr></thead>
            <tbody>
              <tr v-for="row in items" :key="row.id" :data-activity-id="row.id" :class="{ 'is-selected': item?.id === row.id }">
                <td><time :datetime="row.startAt">{{ time(row.startAt) }}</time></td>
                <td><button type="button" class="crm-activity-link" :aria-pressed="item?.id === row.id" :disabled="saving" @click="choose(row)">{{ row.title }}</button>
                  <small>{{ [row.type, row.location].filter(Boolean).join(' · ') }}</small></td>
                <td><span class="crm-activity-tag" :data-tone="row.scope">{{ row.scope === 'company' ? '公司' : '个人' }}</span></td>
                <td>
                  <span v-if="row.records.some(record => record.authorId === actorId)" class="crm-activity-tag" data-tone="done">已登记</span>
                  <span v-else-if="row.canRecord" class="crm-activity-tag" data-tone="muted">未登记</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="crm-activity-empty" role="status">{{ state.activities.length ? '没有符合筛选条件的活动。' : '暂无活动。' }}</p>
      </section>
      <section v-if="item || draft" :class="{ 'crm-activity-detail': draft?.action !== 'saveActivity' }" :aria-label="draft?.action !== 'saveActivity' ? '活动详情' : undefined">
        <template v-if="item && draft?.action !== 'saveActivity'">
          <header class="crm-activity-detail-head">
            <h3>活动详情</h3>
            <span v-if="item.type" class="crm-activity-tag" :data-tone="item.scope">{{ item.type }}</span>
            <div class="crm-activity-tabs" role="group" aria-label="活动详情视图">
              <button type="button" :aria-pressed="tab === 'detail'" :disabled="saving" @click="switchTab('detail')">详情与办理</button>
              <button type="button" :aria-pressed="tab === 'summary'" :disabled="saving" @click="switchTab('summary')">活动总结</button>
            </div>
          </header>
          <label v-if="authors.length" class="crm-activity-author">登记人
            <select v-model="author" aria-label="登记人" :disabled="Boolean(draft) || saving">
              <option value="">我的登记</option>
              <option v-for="record in authors" :key="record.authorId" :value="record.authorId">{{ record.authorName }}</option>
            </select>
          </label>
          <template v-if="tab === 'detail'">
            <div v-if="!photo" class="crm-activity-gallery-empty"><Image :size="15" aria-hidden="true" />暂无现场照片</div>
            <figure v-else class="crm-activity-gallery" aria-label="活动现场照片" @mouseenter="hovered = true" @mouseleave="hovered = false"
              @keydown.left.prevent="shiftSlide(-1)" @keydown.right.prevent="shiftSlide(1)">
              <div class="crm-activity-media">
                <span v-if="mediaError" role="status">照片无法打开</span>
                <img v-else-if="mediaUrl" :key="photo.id" :src="mediaUrl" :alt="photo.name || '现场照片'" @error="mediaError = true" />
                <span v-else role="status">正在读取照片…</span>
              </div>
              <figcaption>
                <span>{{ photo.name }}</span><span class="crm-activity-muted">{{ slide + 1 }} / {{ photos.length }}</span>
                <template v-if="photos.length > 1">
                  <button type="button" class="crm-activity-icon-button" aria-label="上一张照片" @click="shiftSlide(-1)"><ChevronLeft :size="15" aria-hidden="true" /></button>
                  <button type="button" :aria-label="paused ? '播放照片轮播' : '暂停照片轮播'" @click="paused = !paused">{{ paused ? '播放' : '暂停' }}</button>
                  <button type="button" class="crm-activity-icon-button" aria-label="下一张照片" @click="shiftSlide(1)"><ChevronRight :size="15" aria-hidden="true" /></button>
                </template>
              </figcaption>
            </figure>
          </template>
          <div class="crm-activity-title">
            <h4>{{ item.title }}</h4>
            <span class="crm-activity-tag" :data-tone="item.scope">{{ item.scope === 'company' ? '公司活动' : '个人活动' }}</span>
          </div>
          <dl v-if="tab === 'detail'" class="crm-activity-facts">
            <div v-for="[label, value] in [['活动时间', [time(item.startAt), time(item.endAt)].filter(Boolean).join(' 至 ')], ['活动地点', item.location], ['组织方', item.organizer || item.ownerName], ['活动安排', item.description]]" :key="label">
              <dt>{{ label }}</dt><dd>{{ value }}</dd>
            </div>
          </dl>
          <div class="crm-activity-record-head">
            <h4>{{ tab === 'detail' ? '活动登记' : '活动总结' }}</h4>
            <button v-if="!draft && item.canRecord" type="button" class="is-primary" @click="editRecord">{{ ownRecord ? '编辑登记' : '登记活动' }}</button>
            <button v-if="!draft && item.canEdit && tab === 'detail'" type="button" @click="editActivity($event, item.scope, item)">编辑活动安排</button>
          </div>
        </template>
        <form v-if="draft" class="crm-activity-form" :aria-label="formTitle" @submit.prevent="save">
          <h4 ref="draftHeading" tabindex="-1">{{ formTitle }}</h4>
          <fieldset class="crm-activity-fields" :disabled="saving">
            <template v-if="draft.action === 'saveActivity'">
              <label>活动名称<input v-model="draft.title" maxlength="150" required /></label>
              <label>活动类型<select v-model="draft.type" aria-label="活动类型" required><option v-for="type in activityTypes" :key="type">{{ type }}</option></select></label>
              <label>开始时间<input v-model="draft.startAt" type="datetime-local" required /></label>
              <label>结束时间<input v-model="draft.endAt" type="datetime-local" :min="draft.startAt || undefined" /></label>
              <label>活动地点<input v-model="draft.location" maxlength="160" /></label>
              <label>组织方<input v-model="draft.organizer" maxlength="160" /></label>
              <label class="crm-activity-wide">活动安排<textarea v-model="draft.description" maxlength="4000" rows="3" /></label>
            </template>
            <template v-else>
              <label v-for="([key, label, limit], index) in recordFields" :key="key" :class="{ 'crm-activity-wide': index > 0 }">
                {{ label }}
                <input v-if="index === 0" v-model="draft[key]" :maxlength="limit" />
                <textarea v-else v-model="draft[key]" :maxlength="limit" :rows="key === 'followUp' ? 2 : 3" />
              </label>
              <div class="crm-activity-wide crm-activity-file-field">
                <label>现场照片和活动附件<input type="file" multiple accept=".jpg,.jpeg,.png,.webp,.gif,.pdf,.docx,.xlsx,.pptx,.txt" @change="addFiles" /></label>
                <ul v-if="draft.keepAttachments.length || files.length" aria-label="附件">
                  <li v-for="file in (ownRecord?.attachments || []).filter(file => draft.keepAttachments.includes(file.id))" :key="file.id">
                    <span>{{ file.name }}</span><button type="button" :aria-label="'移除 ' + file.name" @click="draft.keepAttachments = draft.keepAttachments.filter(id => id !== file.id)">移除</button>
                  </li>
                  <li v-for="(file, index) in files" :key="index">
                    <span>{{ file.name }}</span><button type="button" :aria-label="'移除 ' + file.name" @click="files.splice(index, 1)">移除</button>
                  </li>
                </ul>
              </div>
            </template>
          </fieldset>
          <p v-if="error" class="crm-activity-message" role="alert">{{ error }}</p>
          <footer class="crm-activity-actions"><button type="submit" class="is-primary" :disabled="saving">{{ saving ? '正在保存…' : saveLabel }}</button>
            <button type="button" :disabled="saving" @click="leaveDraft()">取消</button></footer>
        </form>
        <template v-else-if="viewRecord">
          <dl class="crm-activity-facts">
            <div v-for="[key, label] in (tab === 'detail' ? recordFields.slice(0, 2) : recordFields.slice(2))" :key="key"><dt>{{ label }}</dt><dd>{{ viewRecord[key] }}</dd></div>
          </dl>
          <ul v-if="tab === 'detail' && viewRecord.attachments.length" class="crm-activity-attachments" aria-label="活动附件">
            <li v-for="file in viewRecord.attachments" :key="file.id">
              <File :size="15" aria-hidden="true" /><span>{{ file.name }}</span>
              <button type="button" class="crm-activity-icon-button" :aria-label="'下载 ' + file.name" :title="'下载 ' + file.name" :disabled="Boolean(downloadBusyId)" @click="downloadFile(file)">
                <Download :size="15" aria-hidden="true" />
              </button>
            </li>
          </ul>
        </template>
        <p v-else class="crm-activity-empty">{{ tab === 'detail' ? '暂无活动登记。' : '暂无活动总结。' }}</p>
      </section>
    </div>
  </section>
  <PlatformUnsavedChangesDialog :open="confirmDiscard" @cancel="confirmDiscard = false; afterDiscard = null" @confirm="discard" />
</template>

<style scoped>
.crm-workbench-activities {
  container: crm-activities / inline-size;
  min-width: 0;
  color: #243246;
  background: #f3f6fa;
  font-size: 12px;
  line-height: 1.45;
  --activity-border: #d6e0eb;
  --activity-muted: #53667c;
  --activity-blue: #245cba;
  --activity-card-width: 136px;
  --activity-gap: 6px;
  --activity-padding: 7px;
  --activity-photo: 185px;
}
.crm-workbench-activities[data-activity-size=standard] {
  --activity-card-width: 164px;
  --activity-gap: 8px;
  --activity-padding: 10px;
  --activity-photo: 240px;
}
.crm-workbench-activities[data-activity-size=large] {
  --activity-card-width: 195px;
  --activity-gap: 10px;
  --activity-padding: 12px;
  --activity-photo: 320px;
}
.crm-workbench-activities :is(h2, h3, h4, dl, dd, p, figure, fieldset, ul) { margin: 0; }
.crm-workbench-activities h2 { font-size: 14px; }
.crm-workbench-activities h3 { font-size: 13px; }
.crm-workbench-activities h4 { font-size: 12px; }
.crm-workbench-activities :is(button, select, input:not([type=checkbox]), textarea, summary) {
  min-width: 0;
  min-height: 28px;
  padding: 3px 7px;
  border: 1px solid #c5d3e2;
  border-radius: 5px;
  background: #fff;
  color: #243246;
  font: inherit;
}
.crm-workbench-activities :is(button, select, summary, input[type=checkbox]) { cursor: pointer; }
.crm-workbench-activities :is(button, summary):hover { border-color: #83a6dc; }
.crm-workbench-activities :disabled { opacity: .62; cursor: default; }
.crm-workbench-activities :focus-visible { outline: 2px solid #2454a7; outline-offset: -2px; }
.crm-workbench-activities label { min-width: 0; }
.crm-workbench-activities input[type=checkbox] { margin: 0; accent-color: var(--activity-blue); }
.crm-workbench-activities button.is-primary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  border-color: var(--activity-blue);
  background: var(--activity-blue);
  color: #fff;
  font-weight: 650;
}
.crm-workbench-activities button.is-primary:focus-visible { outline-color: #fff; }
.crm-workbench-activities button.crm-activity-icon-button {
  display: grid;
  flex: 0 0 28px;
  place-items: center;
  width: 28px;
  padding: 0;
}
.crm-activity-toolbar, .crm-activity-list-head, .crm-activity-detail-head, .crm-activity-record-head,
.crm-activity-actions, .crm-activity-title, .crm-activity-author {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 7px;
}
.crm-activity-toolbar { padding: 7px 8px; border-bottom: 1px solid var(--activity-border); background: #fff; }
.crm-activity-toolbar > :is(h2, button, details) { flex: none; white-space: nowrap; }
.crm-activity-toolbar input[type=search] { flex: 1 1 118px; width: 118px; margin-inline-start: auto; }
.crm-activity-layout { position: relative; }
.crm-activity-layout summary { display: flex; align-items: center; list-style: none; }
.crm-activity-layout summary::-webkit-details-marker { display: none; }
.crm-activity-layout > div {
  position: absolute;
  inset: calc(100% + 4px) 0 auto auto;
  z-index: 3;
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 6px;
  border: 1px solid var(--activity-border);
  border-radius: 5px;
  background: #fff;
  box-shadow: 0 2px 8px #23334c1f;
}
.crm-activity-layout label { display: inline-flex; align-items: center; gap: 3px; }
.crm-activity-content { display: grid; gap: 8px; padding: 8px; }
.crm-activity-content > * { min-width: 0; }
.crm-activity-list, .crm-activity-detail, .crm-activity-form {
  display: grid;
  gap: var(--activity-gap);
  min-width: 0;
  padding: var(--activity-padding);
  border: 1px solid var(--activity-border);
  border-radius: 6px;
  background: #fff;
  overflow-wrap: anywhere;
}
.crm-activity-list-head select, .crm-activity-tabs { margin-inline-start: auto; }
.crm-activity-list-scroll { max-height: min(29vh, 255px); overflow: auto; border: 1px solid var(--activity-border); border-radius: 4px; }
.crm-activity-list-scroll table { width: 100%; min-width: 348px; border-spacing: 0; }
.crm-activity-list-scroll :is(th, td) { padding: 4px 6px; border-bottom: 1px solid #e5ebf3; text-align: start; vertical-align: middle; }
.crm-activity-list-scroll th { position: sticky; top: 0; z-index: 1; background: #eff4f9; color: #42576d; white-space: nowrap; }
.crm-activity-list-scroll tr:last-child td { border-bottom: 0; }
.crm-activity-list-scroll tr.is-selected td { background: #ecf4ff; }
.crm-activity-list-scroll tr.is-selected td:first-child { box-shadow: inset 3px 0 var(--activity-blue); }
.crm-activity-list-scroll td:first-child { white-space: nowrap; font-variant-numeric: tabular-nums; }
.crm-activity-list-scroll td:nth-child(2) { width: 100%; }
.crm-activity-list-scroll td:is(:nth-child(3), :nth-child(4)) { min-width: max-content; white-space: nowrap; }
.crm-activity-list-scroll td small { display: block; color: var(--activity-muted); font-size: 11px; }
.crm-workbench-activities button.crm-activity-link {
  min-height: 22px;
  max-width: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  color: #204d95;
  text-align: start;
  font-weight: 650;
  overflow-wrap: anywhere;
}
.crm-workbench-activities button.crm-activity-link:hover { text-decoration: underline; }
.crm-activity-tag {
  display: inline-block;
  max-width: 100%;
  padding: 1px 4px;
  border-radius: 4px;
  background: #e8f0ff;
  color: #27508b;
  font-size: 11px;
  font-weight: 650;
}
.crm-activity-tag + .crm-activity-tag { margin-inline-start: 3px; }
.crm-activity-tag[data-tone=personal] { background: #ede9fb; color: #59438d; }
.crm-activity-tag[data-tone=done] { background: #e4f3eb; color: #206a4e; }
.crm-activity-tag[data-tone=muted] { background: #edf1f4; color: #506275; }
.crm-activity-detail-head { padding-bottom: 5px; border-bottom: 1px solid #e4ebf3; }
.crm-activity-tabs { display: inline-flex; flex-wrap: wrap; gap: 4px; }
.crm-activity-tabs button[aria-pressed=true] { border-color: #a6c0e4; background: #edf4ff; color: #1e509e; font-weight: 650; }
.crm-activity-title h4 { font-size: 15px; }
.crm-activity-muted, .crm-activity-empty, .crm-activity-gallery-empty { color: var(--activity-muted); }
.crm-activity-empty { padding: 3px 0; }
.crm-activity-gallery-empty {
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 34px;
  padding: 4px 8px;
  border: 1px dashed var(--activity-border);
  border-radius: 5px;
}
.crm-activity-gallery { border: 1px solid var(--activity-border); border-radius: 6px; overflow: hidden; background: #eff3f7; }
.crm-activity-media { display: grid; place-items: center; height: min(var(--activity-photo), 35vh); min-height: 100px; color: var(--activity-muted); }
.crm-activity-media img { display: block; width: 100%; height: 100%; min-height: 0; object-fit: contain; }
.crm-activity-gallery figcaption { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; padding: 4px 6px; }
.crm-activity-gallery figcaption > span:first-child { flex: 1 1 92px; }
.crm-activity-facts, .crm-activity-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, var(--activity-card-width)), 1fr));
  gap: var(--activity-gap);
}
.crm-workbench-activities[data-activity-adaptive=false] :is(.crm-activity-facts, .crm-activity-fields) { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.crm-activity-facts > div { min-width: 0; padding: 5px 7px; background: #f5f8fb; border-radius: 4px; }
.crm-activity-facts dt { color: var(--activity-muted); }
.crm-activity-facts dd { white-space: pre-wrap; }
.crm-activity-record-head { padding-top: 5px; border-top: 1px solid #e4ebf3; }
.crm-activity-record-head h4 { margin-inline-end: auto; }
.crm-activity-message { margin: 4px 8px !important; color: #236747; }
.crm-activity-message[role=alert] { color: #a3292c; }
.crm-activity-form .crm-activity-message { margin: 0 !important; }
.crm-activity-detail .crm-activity-form { border: 0; padding: 0; }
.crm-activity-fields { min-width: 0; padding: 0; border: 0; }
.crm-activity-fields label { display: grid; gap: 3px; }
.crm-activity-fields input, .crm-activity-fields textarea, .crm-activity-fields select { width: 100%; box-sizing: border-box; }
.crm-activity-fields textarea { resize: vertical; }
.crm-activity-wide { grid-column: 1 / -1; }
.crm-activity-file-field ul, .crm-activity-attachments { display: grid; gap: 4px; list-style: none; padding: 0; }
.crm-activity-file-field ul { margin-top: 4px; }
.crm-activity-file-field li, .crm-activity-attachments li { display: flex; align-items: center; gap: 6px; min-width: 0; }
.crm-activity-file-field li > span, .crm-activity-attachments li > span { flex: 1; min-width: 0; overflow-wrap: anywhere; }

@container crm-activities (max-width: 440px) {
  .crm-activity-toolbar { flex-wrap: nowrap; overflow-x: auto; }
  .crm-activity-toolbar input[type=search] { min-width: 72px; }
  .crm-activity-layout > div { position: static; box-shadow: none; }
  .crm-activity-content { padding: 5px; }
  .crm-activity-list-scroll { max-height: 220px; }
}
@container crm-activities (max-width: 280px) {
  .crm-workbench-activities[data-activity-adaptive=false] :is(.crm-activity-facts, .crm-activity-fields) { grid-template-columns: minmax(0, 1fr); }
  .crm-activity-tabs { margin-inline-start: 0; }
}
</style>
