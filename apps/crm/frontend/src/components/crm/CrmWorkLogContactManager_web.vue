<script setup>
import { computed, nextTick, onMounted, ref } from 'vue';
import { X } from '@lucide/vue';
import CrmSearchableSelect from './CrmSearchableSelect.vue';
import { loadWorkLogCustomerContext, manageWorkLogContacts } from './crm-api_web.js';
const props = defineProps({ employeeUserId: String, workDate: String, item: Object, inert: Boolean });
const emit = defineEmits(['close', 'confirm', 'saved']);
const dialog = ref(null), loading = ref(true), busy = ref(false), error = ref(''), editable = ref(false);
const contacts = ref([]), revision = ref(''), query = ref(''), selected = ref([]), editor = ref(null), editorSnapshot = ref(''), pending = ref(''), targetKey = ref('');
const dirty = computed(() => Boolean(editor.value && JSON.stringify(editor.value) !== editorSnapshot.value));
const filtered = computed(() => contacts.value.filter(row => [row.name,row.phone,row.position,row.wechat].join(' ').toLowerCase().includes(query.value.trim().toLowerCase())));
const selectedRows = computed(() => contacts.value.filter(row => selected.value.includes(row.contactKey)));
function apply(data) { contacts.value = data.contacts || []; revision.value = data.contactsRevision; editable.value = data.canEditContacts === true; }
async function load() {
  loading.value = true; error.value = '';
  try { apply(await loadWorkLogCustomerContext(props.employeeUserId,props.workDate,props.item.customerId)); }
  catch(e) { error.value = e.message || '联系人读取失败'; }
  finally { loading.value = false; }
}
function refresh() {
  if (busy.value || loading.value) return;
  const reload = () => { editor.value = null; pending.value = ''; selected.value = []; load(); };
  if (dirty.value) emit('confirm', reload); else reload();
}
function edit(row) {
  if (dirty.value) { emit('confirm',()=>{ editor.value = null; edit(row); }); return; }
  pending.value = '';
  editor.value = { key:row.contactKey,name:row.name,phone:row.phone || '',position:row.position || '',wechat:row.wechat || '' };
  editorSnapshot.value = JSON.stringify(editor.value);
  nextTick(()=>dialog.value?.querySelector('[aria-label="联系人姓名"]')?.focus());
}
function confirm(action) {
  if(dirty.value){emit('confirm',()=>{editor.value=null;confirm(action);});return;}
  editor.value=null;pending.value=action;targetKey.value=selected.value[0] || '';
}
async function save(action) {
  if (busy.value || !editable.value) return;
  busy.value = true; error.value = '';
  const keys = action === 'edit' ? [editor.value.key] : [...selected.value];
  const sources = contacts.value.filter(row => keys.includes(row.contactKey));
  try {
    const data = await manageWorkLogContacts(props.employeeUserId,props.workDate,{ customerId:props.item.customerId,revision:revision.value,action,keys,targetKey:targetKey.value,values:editor.value });
    apply(data); selected.value=[]; editor.value=null; pending.value='';
    emit('saved',{...data,sources});
  } catch(e) { error.value = e.message || '联系人保存失败'; }
  finally { busy.value=false; }
}
function requestClose() { if(busy.value)return; if(dirty.value)emit('confirm',()=>emit('close')); else emit('close'); }
defineExpose({ dialog, dirty, busy, requestClose });
onMounted(async()=>{await load();await nextTick();dialog.value?.focus();});
</script>

<template>
  <section ref="dialog" class="contact-manager" role="dialog" aria-modal="true" aria-labelledby="worklog-contact-manager-title" tabindex="-1" :inert="inert">
    <header><h3 id="worklog-contact-manager-title">{{ item.customerName }} · 联系人管理</h3><button type="button" aria-label="关闭联系人管理" :disabled="busy" @click="requestClose"><X :size="16" /></button></header>
    <div class="contact-body">
      <div class="contact-toolbar"><input v-model="query" type="search" aria-label="搜索管理联系人" placeholder="搜索姓名、电话、职务或微信" /><button v-if="editable" type="button" :disabled="busy || selected.length < 2" @click="confirm('merge')">合并选中</button><button v-if="editable" type="button" class="danger" :disabled="busy || !selected.length" @click="confirm('delete')">删除选中</button></div>
      <p v-if="loading" role="status">正在读取联系人…</p>
      <div v-else class="contact-table"><table aria-label="客户联系人管理"><thead><tr><th>选择</th><th>姓名</th><th>职务</th><th>联系电话</th><th>微信</th><th>操作</th></tr></thead><tbody><tr v-for="row in filtered" :key="row.contactKey"><td><input v-model="selected" type="checkbox" :value="row.contactKey" :disabled="busy || !editable || Boolean(pending)" :aria-label="`选择联系人${row.name} ${row.phone || ''}`" /></td><td>{{ row.name }}</td><td>{{ row.position || '—' }}</td><td>{{ row.phone || '—' }}</td><td>{{ row.wechat || '—' }}</td><td><button v-if="editable" type="button" :disabled="busy" :aria-label="`编辑联系人${row.name} ${row.phone || ''}`" @click="edit(row)">编辑</button></td></tr><tr v-if="!filtered.length"><td colspan="6">暂无联系人</td></tr></tbody></table></div>
      <form v-if="editor" class="contact-edit" @submit.prevent="save('edit')"><label v-for="[key,label] in [['name','联系人姓名'],['position','职务'],['phone','联系电话'],['wechat','微信']]" :key="key"><span>{{ label }}<span v-if="key==='name'" class="danger"> *</span></span><input v-model="editor[key]" :aria-label="label" :required="key==='name'" :maxlength="key==='phone'?64:128" :disabled="busy" /></label><div class="contact-edit-actions"><button type="button" :disabled="busy" @click="dirty ? emit('confirm',()=>{editor=null}) : editor=null">取消编辑</button><button type="submit" class="primary" :disabled="busy">保存联系人</button></div></form>
      <div v-if="pending" class="contact-confirm" role="alert">
        <template v-if="pending==='merge'"><p>将选中的 {{ selected.length }} 位联系人合并。保留所选人的资料，空白字段由其他人补齐；原资料保留在客户操作历史中。</p><label>保留联系人<CrmSearchableSelect v-model="targetKey" :options="selectedRows.map(row=>({value:row.contactKey,label:[row.name,row.phone,row.position].filter(Boolean).join(' · ')}))" :clearable="false" :disabled="busy" aria-label="合并后保留联系人" /></label></template>
        <p v-else>确认删除选中的 {{ selected.length }} 位客户联系人？历史拜访记录保留。</p>
        <div class="contact-edit-actions"><button type="button" :disabled="busy" @click="pending=''">取消</button><button type="button" :class="pending==='delete'?'danger':'primary'" :disabled="busy" @click="save(pending)">{{ pending==='merge'?'确认合并':'确认删除' }}</button></div>
      </div>
    </div>
    <p v-if="error" class="contact-error" role="alert">{{ error }} <button type="button" :disabled="busy || loading" @click="refresh">刷新联系人</button></p>
    <footer><span>保存后同步更新客户联系人档案</span><button type="button" :disabled="busy" @click="requestClose">关闭</button></footer>
  </section>
</template>

<style scoped>
.contact-manager { display:flex; flex-direction:column; width:min(980px,calc(100vw - 64px)); max-height:84vh; color:#334155; background:white; border:1px solid var(--worklog-border,#dbe4ee); border-radius:10px; font-size:13px; }
header,footer,.contact-toolbar,.contact-edit-actions { display:flex; align-items:center; gap:10px; }
header,footer { flex-shrink:0; padding:14px 18px; border-bottom:1px solid var(--worklog-border,#dbe4ee); }
header h3 { flex:1; font-size:15px; font-weight:700; color:#0f172a; }
footer { border-bottom:0; border-top:1px solid var(--worklog-border,#dbe4ee); }
footer span { flex:1; color:#64748b; font-size:12px; }
.contact-body { overflow:auto; padding:16px; }
.contact-toolbar { margin-bottom:12px; }
.contact-toolbar>input { flex:1; }
button { border:1px solid #cbd5e1; border-radius:6px; padding:7px 10px; white-space:nowrap; }
button:disabled { opacity:.5; cursor:not-allowed; }
input:not([type=checkbox]) { min-width:0; width:100%; height:36px; padding:6px 9px; border:1px solid #cbd5e1; border-radius:6px; background:white; }
input[type=checkbox] { accent-color:var(--worklog-accent,#0284c7); }
input:focus-visible,button:focus-visible { outline:2px solid var(--worklog-accent,#0284c7); outline-offset:2px; }
.contact-table { overflow:auto; max-height:36vh; }
table { width:100%; border-collapse:collapse; }
th,td { padding:10px; border:1px solid #e2e8f0; text-align:left; overflow-wrap:anywhere; }
th { background:#f8fafc; position:sticky; top:0; }
.contact-edit { display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-top:16px; padding:14px; background:#f8fafc; border:1px solid #dbe4ee; border-radius:8px; }
label { display:grid; gap:6px; }
.contact-edit-actions { grid-column:1/-1; justify-content:flex-end; }
.contact-confirm { display:grid; gap:12px; padding:14px; margin-top:16px; border:1px solid #fcd34d; border-radius:8px; background:#fffbeb; }
.danger,.contact-error { color:#dc2626; }
.contact-error { padding:12px 18px; background:#fff1f2; }
.primary { background:var(--worklog-accent,#0284c7); color:white; border-color:var(--worklog-accent,#0284c7); }
</style>
