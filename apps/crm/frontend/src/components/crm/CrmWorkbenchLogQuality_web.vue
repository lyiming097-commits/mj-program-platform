<script>
const reviewDrafts = new Map();
</script>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { X } from '@lucide/vue';
import { downloadWorkLogReviewAttachment, loadWorkLogReview, reviewWorkLog } from './crm-api_web.js';
import { homeTaskCreatedTime } from './crm-home_web.js';
import { gainContentText } from './worklog-entry_web.js';
import { worklogPlainText } from './worklog-rich-text_web.js';

const props = defineProps({ row: { type: Object, required: true }, actorId: { type: String, required: true } });
const emit = defineEmits(['close', 'busy', 'reviewed']);
const dialog = ref(null), quality = ref(null), revision = ref('');
const reading = ref(false), saving = ref(false), error = ref(''), downloadError = ref(''), submitted = ref(false);
const downloading = ref('');
const draftKey = JSON.stringify([props.actorId, props.row.employeeUserId, props.row.workDate]);
const rating = ref(reviewDrafts.get(draftKey)?.rating || '');
const note = ref(reviewDrafts.get(draftKey)?.note || '');
const title = computed(() => ['日志审核', props.row.employeeName, props.row.workDate].filter(Boolean).join(' · '));
const snapshot = computed(() => quality.value?.snapshot);
const groups = computed(() => {
  const customers = snapshot.value?.customerItems || [];
  const ids = new Set(customers.flatMap(item => [item.id, ...(item.relatedDetailIds || [])]).filter(Boolean));
  return [
    { title: '客户拜访', rows: [...customers, ...(snapshot.value?.visitItems || []).filter(item => !ids.has(item.id))] },
    { title: '线上交流', rows: snapshot.value?.onlineItems || [] },
  ];
});
const evidence = computed(() => [
  ...(snapshot.value?.validCustomers || []).map(row => ({ ...row, result: '计入', basis: '当天有拜访记录，客户日志已保存，目的、见到的人和内容完整' })),
  ...(snapshot.value?.excludedCustomers || []).map(row => ({ ...row, result: '不计入', basis: row.reasons.join('、') })),
]);
let active = true;
let gesture = null;

function remember() {
  if (rating.value || note.value) reviewDrafts.set(draftKey, { rating: rating.value, note: note.value });
  else reviewDrafts.delete(draftKey);
}

async function load() {
  if (reading.value || saving.value) return;
  reading.value = true;
  error.value = '';
  try {
    const result = await loadWorkLogReview(props.row.employeeUserId, props.row.workDate, { quality: 1 });
    if (!active) return;
    if (!result?.quality) throw new Error('日志评分详情暂不可用');
    revision.value = result.revision;
    quality.value = result.quality;
    if (!quality.value.ratings.includes(rating.value)) rating.value = '';
  } catch (cause) {
    if (active) error.value = cause?.message || '日志读取失败';
  } finally {
    reading.value = false;
  }
}

async function submit() {
  if (saving.value || reading.value || error.value || !quality.value?.canReview || !quality.value.ratings.includes(rating.value)) return;
  saving.value = true;
  emit('busy', true);
  try {
    const result = await reviewWorkLog(props.row.employeeUserId, props.row.workDate, {
      action: 'rateQuality', revision: revision.value, rating: rating.value, note: note.value,
    });
    if (!active) return;
    quality.value = result.quality;
    reviewDrafts.delete(draftKey);
    submitted.value = true;
    emit('reviewed');
  } catch (cause) {
    if (active) error.value = cause?.message || '评价提交失败';
  } finally {
    if (active) {
      saving.value = false;
      emit('busy', false);
    }
  }
}

async function download(attachment) {
  if (downloading.value) return;
  downloading.value = attachment.id;
  downloadError.value = '';
  try {
    const { blob, filename } = await downloadWorkLogReviewAttachment(props.row.employeeUserId, props.row.workDate, quality.value.snapshotId, attachment.id);
    if (!active) return;
    const url = URL.createObjectURL(blob);
    const link = Object.assign(document.createElement('a'), { href: url, download: filename });
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (cause) {
    if (active) downloadError.value = cause?.message || '附件下载失败';
  } finally {
    downloading.value = '';
  }
}

function contactNames(item) {
  const people = item.entryDetails?.contacts;
  return Array.isArray(people) && people.length
    ? people.map(person => [person.name, person.position || person.department].filter(Boolean).join(' · ')).join('、')
    : typeof item.people === 'string' ? item.people : '';
}

function fields(item) {
  return [
    ['目的', item.purpose], ['时间 / 地点', [item.sourceStartTime || item.startTime, item.sourceEndTime || item.endTime, item.place || item.address].filter(Boolean).join(' / ')],
    ['拜访人', item.entryDetails?.companions], ['见到的人', contactNames(item)],
    ['收获', (item.entryDetails?.gains || []).map(gain => [gain.type, worklogPlainText(gainContentText(gain))].filter(Boolean).join(' · ')).join('\n')],
    ['补充内容', worklogPlainText(item.entryDetails?.otherContent || item.otherContent || item.content)],
    ['问题', item.problems], ['结果', item.result || item.discoveries], ['下一步动作', item.nextActions],
  ];
}

function close() { if (!saving.value) emit('close'); }
function constrain(rect, mode, dx = 0, dy = 0) {
  const w = window.innerWidth - 16;
  const h = window.innerHeight - 16;
  const max = Math.min(rect.width, w);
  const minimum = Math.min(360, w);
  let left = Math.max(8, Math.min(rect.left, window.innerWidth - max - 8));
  let top = Math.max(8, Math.min(rect.top, window.innerHeight - Math.min(rect.height, h) - 8));
  let width = max;
  if (mode === 'move') {
    left = Math.max(8, Math.min(left + dx, window.innerWidth - width - 8));
    top = Math.max(8, Math.min(top + dy, window.innerHeight - rect.height - 8));
  } else if (mode === 'left') {
    const right = left + width;
    left = Math.max(8, Math.min(left + dx, right - minimum));
    width = right - left;
  } else if (mode === 'right') {
    width = Math.max(minimum, Math.min(width + dx, window.innerWidth - left - 8));
  }
  Object.assign(dialog.value.style, {
    left: `${left}px`, top: `${top}px`, width: `${width}px`, height: `${Math.min(rect.height, h)}px`, margin: '0',
  });
}
function startMove(event, mode) {
  if (event.button !== 0 || !event.isPrimary || event.target.closest('button')) return;
  event.preventDefault();
  if (mode !== 'move') event.currentTarget.focus();
  event.currentTarget.setPointerCapture(event.pointerId);
  gesture = { mode, rect: dialog.value.getBoundingClientRect(), id: event.pointerId, x: event.clientX, y: event.clientY };
}
function move(event) {
  if (gesture?.id === event.pointerId) constrain(gesture.rect, gesture.mode, event.clientX - gesture.x, event.clientY - gesture.y);
}
function resizeKey(event, side) {
  if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
  event.preventDefault();
  constrain(dialog.value.getBoundingClientRect(), side, event.key === 'ArrowLeft' ? -16 : 16);
}
function fit() { constrain(dialog.value.getBoundingClientRect()); }

onMounted(() => {
  dialog.value.showModal();
  fit();
  window.addEventListener('resize', fit);
  void load();
});
onBeforeUnmount(() => {
  active = false;
  window.removeEventListener('resize', fit);
  if (saving.value) emit('busy', false);
});
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="quality-dialog" :aria-label="title" @cancel.prevent="close" @keydown.stop>
      <header @pointerdown="startMove($event, 'move')" @pointermove="move" @lostpointercapture="gesture = null">
        <h2>{{ title }}</h2>
        <button type="button" aria-label="关闭" title="关闭" autofocus :disabled="saving" @click="close"><X :size="15" aria-hidden="true" /></button>
      </header>
      <div v-for="side in ['left', 'right']" :key="side" class="quality-resize" :class="`is-${side}`" role="separator" tabindex="0"
        aria-orientation="vertical" :aria-label="`调整弹窗${side === 'left' ? '左' : '右'}侧宽度`" @keydown="resizeKey($event, side)"
        @pointerdown="startMove($event, side)" @pointermove="move" @lostpointercapture="gesture = null" />
      <div class="quality-body" :aria-busy="reading || saving">
        <p v-if="submitted" class="quality-success" role="status">评价已提交。</p>
        <p v-if="reading" role="status">正在读取日志…</p>
        <section v-if="quality" class="quality-section">
          <h3>奖罚明细</h3>
          <p>{{ row.employeeName }} · {{ row.workDate }} · {{ quality.history.length ? '已评' : '待评' }}</p>
          <p>有效客户 {{ snapshot?.validCustomers?.length ?? '—' }} · 奖励基数 {{ quality.rewardBase == null ? '—' : quality.rewardBase + ' 元' }} · 当前评级 {{ quality.history[0]?.rating || '待评' }}</p>
          <p>预计奖励 {{ quality.reward == null ? '—' : quality.reward + ' 元' }}</p>
        </section>
        <section v-if="snapshot" class="quality-section">
          <h3>计算依据</h3>
          <p>生效日志评分：{{ quality.history[0]?.rating || '待评' }}</p>
          <h4>有效拜访认定（{{ snapshot.validCustomers?.length }} 个客户）</h4>
          <p class="quality-meta">有效拜访按同一业务员、同一天、同一客户去重。客户须有当天有效拜访记录，且日志中的客户记录已保存，并填写拜访目的、见到的人和实际拜访内容；线上交流和当日小记不计入有效客户数。</p>
          <div class="quality-table"><table>
            <thead><tr><th>客户</th><th>认定结果</th><th>依据</th></tr></thead>
            <tbody><tr v-for="row in evidence" :key="row.id"><td>{{ row.name }}</td><td>{{ row.result }}</td><td>{{ row.basis }}</td></tr></tbody>
          </table></div>
        </section>
        <section v-if="snapshot" class="quality-section">
          <h3>工作日志</h3>
          <p>{{ [snapshot.employeeName, snapshot.workDate, snapshot.city].filter(Boolean).join(' · ') }}</p>
          <p v-if="snapshot.companions">同行 {{ snapshot.companions }}</p>
          <template v-for="group in groups" :key="group.title">
            <h4>{{ group.title }}（{{ group.rows.length }}）</h4>
            <article v-for="(item, index) in group.rows" :key="item.id || index" class="quality-log-item">
              <h4>{{ index + 1 }}. {{ item.customerName || item.title || group.title }}</h4>
              <dl><template v-for="[label, value] in fields(item)" :key="label"><dt>{{ label }}</dt><dd>{{ value }}</dd></template></dl>
            </article>
          </template>
          <h4>当日小记</h4>
          <p class="quality-text">{{ worklogPlainText(snapshot.otherText) }}</p>
          <p v-if="snapshot.attendanceExplanation" class="quality-text">考勤说明 {{ snapshot.attendanceExplanation }}</p>
          <div v-if="snapshot.attachments?.length" class="quality-controls">
            <button v-for="attachment in snapshot.attachments" :key="attachment.id" type="button"
              :disabled="Boolean(downloading)" @click="download(attachment)">{{ downloading === attachment.id ? '下载中…' : attachment.name }}</button>
          </div>
          <p v-if="downloadError" role="alert" class="quality-error">{{ downloadError }}</p>
        </section>
        <section v-if="quality" class="quality-section">
          <h3>审核链条</h3>
          <div class="quality-table"><table>
            <thead><tr><th>审核人</th><th>级次</th><th>评分</th><th>点评</th><th>时间</th></tr></thead>
            <tbody><tr v-for="(entry, index) in quality.history" :key="index">
              <td>{{ entry.reviewerName }}</td><td>{{ entry.rank }}</td><td>{{ entry.rating }}</td><td class="quality-text">{{ entry.note }}</td><td>{{ homeTaskCreatedTime(entry.reviewedAt) }}</td>
            </tr></tbody>
          </table></div>
        </section>
        <p v-if="error" role="alert" class="quality-error">{{ error }} <button type="button" :disabled="reading || saving" @click="load">重新读取</button></p>
        <form v-if="quality?.canReview" class="quality-section" @submit.prevent="submit">
          <fieldset :disabled="reading || saving">
            <legend>提交评价</legend>
            <div class="quality-controls">
              <label v-for="value in quality.ratings" :key="value">
                <input v-model="rating" type="radio" name="workbench-log-quality" :value="value" @change="remember" /> {{ value }}
              </label>
            </div>
            <label class="quality-note">点评<textarea v-model="note" rows="3" maxlength="5000" @input="remember" /></label>
            <button class="quality-primary" type="submit" :disabled="!rating || Boolean(error)">{{ saving ? '正在提交…' : '提交评价' }}</button>
          </fieldset>
        </form>
      </div>
    </dialog>
  </Teleport>
</template>

<style scoped>
.quality-dialog { position:fixed; box-sizing:border-box; inset:0; margin:auto; width:min(820px,calc(100vw - 16px)); height:min(680px,calc(100dvh - 16px)); padding:0; overflow:hidden; border:1px solid var(--mj-border,#dbe3ed); border-radius:7px; background:#fff; color:var(--mj-text,#1f2937); box-shadow:0 14px 44px #17283d38; font-size:13px; line-height:1.45; }
.quality-dialog[open] { display:flex; flex-direction:column; }
.quality-dialog::backdrop { background:#15223866; }
.quality-dialog header { display:flex; justify-content:space-between; align-items:center; flex:none; gap:8px; padding:5px 12px; border-bottom:1px solid var(--mj-border,#dbe3ed); background:var(--mj-surface-soft,#f8fafc); cursor:move; touch-action:none; user-select:none; }
h2 { font-size:14px; font-weight:650; overflow-wrap:anywhere; }
.quality-resize { position:absolute; inset-block:0; z-index:2; width:8px; cursor:ew-resize; touch-action:none; }
.quality-resize.is-left { left:0; }
.quality-resize.is-right { right:0; }
.quality-resize:hover,.quality-resize:focus-visible { background:#1e5da830; }
.quality-body { flex:1; min-height:0; padding:8px 12px; overflow:auto; }
.quality-section { padding:8px 0; border-bottom:1px solid var(--mj-border,#dbe3ed); }
.quality-log-item { padding:5px 0 7px; border-bottom:1px solid var(--mj-border,#dbe3ed); }
.quality-section h3,.quality-section h4,legend { margin:3px 0; font-size:13px; font-weight:650; }
p { margin:4px 0; }
dl { display:grid; grid-template-columns:minmax(68px,max-content) minmax(0,1fr); gap:2px 8px; margin:4px 0; }
dt { color:var(--mj-muted,#64748b); }
dd,.quality-text { white-space:pre-wrap; overflow-wrap:anywhere; }
.quality-table { overflow:auto; }
table { min-width:max-content; width:100%; text-align:left; }
:is(th,td) { padding:4px 5px; border-bottom:1px solid var(--mj-border,#dbe3ed); vertical-align:top; }
th { background:var(--mj-surface-soft,#f8fafc); }
td { max-width:30ch; }
.quality-controls { display:flex; flex-wrap:wrap; align-items:center; gap:5px 8px; margin:4px 0; }
.quality-note { display:grid; gap:4px; margin:5px 0; }
.quality-note textarea { width:100%; resize:vertical; }
fieldset { min-width:0; margin:0; padding:6px 8px; border:1px solid var(--mj-border,#dbe3ed); }
button,textarea { min-height:27px; max-width:100%; padding:2px 6px; border:1px solid var(--mj-border,#dbe3ed); border-radius:4px; background:white; font:inherit; }
header button { min-width:28px; }
button:disabled { opacity:.5; }
.quality-primary { background:var(--mj-primary,#1e5da8); color:white; }
.quality-error { color:var(--mj-danger,#b91c1c); }
.quality-success { color:#177243; font-weight:650; }
.quality-meta { color:var(--mj-muted,#64748b); }
</style>
