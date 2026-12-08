<script setup>
import { computed, nextTick, onMounted, ref } from 'vue';
import { apiGet, apiPost } from '@/api';
import { loadWorkLogConsultations, saveWorkLogConsultation } from './crm-api_web.js';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
const props = defineProps({ employeeUserId: String, workDate: String, editable: Boolean, ensureSaved: Function, inert: Boolean });
const emit = defineEmits(['modal-change', 'confirm']);
const items = ref([]), text = ref(''), error = ref(''), busy = ref(false), loading = ref(false), active = ref(null), results = ref([]), detail = ref(null), dialog = ref(null);
let trigger = null, draftId = crypto.randomUUID();
const dirty = computed(() => Boolean(text.value.trim()));
const answers = computed(() => [...(detail.value?.discussion?.pinned?.items || []), ...(detail.value?.discussion?.regular?.items || [])]);
function close() { if (busy.value) return; active.value = null; detail.value = null; emit('modal-change', false); nextTick(() => trigger?.isConnected && trigger.focus({ preventScroll: true })); }
async function load() {
  try { items.value = (await loadWorkLogConsultations(props.employeeUserId, props.workDate)).items || []; }
  catch (caught) { error.value = caught.message || '咨询记录读取失败'; }
}
async function open(entry) {
  if (!active.value) trigger = document.activeElement;
  active.value = entry; detail.value = null; results.value = []; loading.value = true; error.value = ''; emit('modal-change', true);
  await nextTick(); dialog.value?.focus({ preventScroll: true });
  try {
    if (entry.questionId) detail.value = (await apiGet(`/api/crm/question-answers/${encodeURIComponent(entry.questionId)}?grouped=1`)).item;
    else results.value = (await apiGet('/api/crm/qa/search', { tab: 'knowledge', q: entry.text.slice(0, 500) })).items || [];
  } catch (caught) { error.value = caught.message || '查询失败，请重试'; }
  finally { loading.value = false; }
}
async function saveAndSearch() {
  if (!text.value.trim() || busy.value) return;
  busy.value = true; error.value = '';
  try {
    if (!await props.ensureSaved()) return;
    const data = await saveWorkLogConsultation(props.employeeUserId, props.workDate, { id: draftId, text: text.value.trim() });
    items.value = data.items; const saved = items.value.find(row => row.id === draftId);
    text.value = ''; draftId = crypto.randomUUID(); await open(saved);
  } catch (caught) { error.value = caught.message || '保存失败，问题已保留'; }
  finally { busy.value = false; }
}
async function publish() {
  if (busy.value || !props.editable) return;
  busy.value = true; error.value = '';
  try {
    const data = await saveWorkLogConsultation(props.employeeUserId, props.workDate, { ...active.value, publish: true });
    items.value = data.items; await open(items.value.find(row => row.id === active.value.id));
  } catch (caught) { error.value = caught.message || '提交咨询失败，请重试'; }
  finally { busy.value = false; }
}
async function viewResult(row) {
  loading.value = true; error.value = '';
  try { detail.value = row.kind === 'material' ? { ...(await apiGet(`/api/crm/qa/materials/${row.id}`)).item, material: true } : (await apiGet(`/api/crm/question-answers/${row.id}?grouped=1`)).item; }
  catch (caught) { error.value = caught.message || '详情读取失败'; }
  finally { loading.value = false; }
}
async function confirmAnswer(action) {
  busy.value = true;
  try { const data = await apiPost(`/api/crm/question-answers/${detail.value.id}/workflow`, { action, revision: detail.value.revision, latestCommentId: detail.value.latestCommentId }); detail.value = data.item; await load(); }
  catch (caught) { error.value = caught.message || '确认失败，请重试'; }
  finally { busy.value = false; }
}
defineExpose({ dirty, busy, dialog, requestClose: close });
onMounted(load);
</script>
<template>
  <section class="consultation-section" aria-labelledby="worklog-consultation-heading">
    <h3 id="worklog-consultation-heading">提问咨询</h3>
    <div v-for="entry in items" :key="entry.id" class="consultation-entry"><div>{{ entry.text }}<small>{{ entry.status }}</small></div><button type="button" @click="open(entry)">{{ entry.questionId ? '查看答复' : '查询 / 咨询' }}</button></div>
    <template v-if="editable"><label for="worklog-consultation-text">我的问题</label><textarea id="worklog-consultation-text" v-model="text" placeholder="写下需要咨询的问题" rows="3" maxlength="10000" /><div class="consultation-actions"><button type="button" class="consultation-primary" :disabled="busy || !text.trim()" @click="saveAndSearch">{{ busy ? '保存中…' : '保存并查询' }}</button></div></template>
    <p v-if="error && !active" role="alert" class="consultation-error">{{ error }} <button type="button" @click="load">重试</button></p>
    <Teleport to="#crm-worklog-overlay-root" defer>
      <div v-if="active" class="consultation-mask" data-crm-overlay v-backdrop-dismiss="close">
        <section ref="dialog" class="consultation-dialog" role="dialog" aria-modal="true" aria-labelledby="worklog-consultation-title" tabindex="-1" :inert="inert">
          <header><h3 id="worklog-consultation-title">提问咨询</h3><button type="button" aria-label="关闭提问咨询" :disabled="busy" @click="close">×</button></header>
          <main><strong>{{ active.text }}</strong><p v-if="loading" role="status">正在查询…</p><p v-if="error" role="alert" class="consultation-error">{{ error }} <button type="button" @click="open(active)">重试</button></p>
            <template v-if="!loading && detail"><button v-if="!active.questionId" type="button" @click="detail = null">返回匹配结果</button><h4>{{ detail.question || detail.title }}</h4><p class="consultation-content">{{ detail.description || detail.summary }}</p><p v-if="detail.material" class="consultation-content">{{ detail.content }}</p><article v-for="answer in answers" :key="answer.id"><small>{{ answer.createdByName }} · {{ answer.createdAt }} {{ answer.isPinned ? '· 置顶解答' : '' }}</small><p class="consultation-content">{{ answer.body }}</p></article><p v-if="!detail.material && !answers.length">暂无答复</p><div v-if="detail.permissions?.canConfirm"><button type="button" :disabled="busy" @click="confirmAnswer('satisfied')">满意，接受答复</button><button type="button" :disabled="busy" @click="confirmAnswer('needs_more')">需要补充</button></div></template>
            <template v-else-if="!loading"><h4>知识库匹配结果</h4><p v-if="!results.length">暂无匹配资料，可以提交咨询，由同事解答。</p><button v-for="row in results" :key="row.id" type="button" class="consultation-result" @click="viewResult(row)"><strong>{{ row.title }}</strong><span>{{ row.summary }}</span></button></template>
          </main>
          <footer><button type="button" :disabled="busy" @click="close">返回日志</button><button v-if="!active.questionId && editable" type="button" class="consultation-primary" :disabled="busy" @click="publish">未解决，提交咨询</button></footer>
        </section>
      </div>
    </Teleport>
  </section>
</template>
<style scoped>
.consultation-section { border:1px solid #dbe4ee; border-radius:8px; padding:12px; margin:10px; background:white; font-size:12px; color:#334155; } h3 { font-size:14px; font-weight:700; color:#0f172a; margin-bottom:14px; } label { display:block; margin-bottom:6px; } textarea { width:100%; border:1px solid #cbd5e1; border-radius:6px; padding:9px; background:#f8fafc; resize:vertical; } button { border:1px solid #bae6fd; border-radius:6px; padding:7px 10px; color:#0369a1; background:#e0f2fe; } button:disabled { opacity:.5; } button:focus-visible,textarea:focus-visible { outline:2px solid #0284c7; outline-offset:2px; } .consultation-primary { color:white; background:#0284c7; border-color:#0284c7; } .consultation-actions { display:flex; justify-content:flex-end; margin-top:10px; } .consultation-entry { display:flex; justify-content:space-between; align-items:center; gap:12px; padding:10px; border:1px solid #e2e8f0; border-radius:6px; margin-bottom:10px; } small { display:block; color:#64748b; margin-top:4px; } .consultation-mask { position:fixed; inset:0; z-index:260; display:flex; align-items:center; justify-content:center; background:rgb(15 23 42 / .32); } .consultation-dialog { width:min(800px,90vw); max-height:84vh; display:flex; flex-direction:column; border-radius:10px; overflow:hidden; background:white; font-size:13px; } header,footer { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:16px; border-bottom:1px solid #e2e8f0; } header h3 { margin:0; } footer { border-top:1px solid #e2e8f0; border-bottom:0; justify-content:flex-end; } main { padding:18px; overflow:auto; min-height:0; } h4 { font-weight:700; margin:18px 0 10px; } .consultation-result { display:flex; flex-direction:column; gap:6px; text-align:left; width:100%; background:#f8fafc; margin-top:10px; } .consultation-content { white-space:pre-wrap; line-height:1.8; overflow-wrap:anywhere; margin:10px 0; } article { border:1px solid #e2e8f0; border-radius:6px; padding:10px; margin-top:10px; } .consultation-error { color:#dc2626; margin:10px 0; }
</style>
