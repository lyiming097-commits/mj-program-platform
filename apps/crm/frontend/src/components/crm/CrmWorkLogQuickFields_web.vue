<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue';
import CrmAttendanceDialog from './CrmAttendanceDialog_web.vue';
import CrmWorkLogCompactText from './CrmWorkLogCompactText_web.vue';
import { Check, Paperclip, Pencil, Plus, Trash2, Users, X } from '@lucide/vue';
import { GAIN_TYPES, VISIT_SUMMARY_FIELDS, visitSummaryValue, gainContentText, newEntryId, normalizeContact, sameContact } from './worklog-entry_web.js';
import { formatWorkLogAttachmentName } from './worklog-attachment_web.js';
const props = defineProps({
  mode: { type: String, default: 'all' },
  item: { type: Object, required: true }, editable: Boolean, busy: Boolean,
  canManageContacts: Boolean,
  localContactsOnly: Boolean,
  knownContacts: { type: Array, default: () => [] }, loading: Boolean, error: { type: String, default: '' },
  attachments: { type: Array, default: () => [] }, saveContacts: { type: Function, default: null },
  showAttachments: { type: Boolean, default: true },
  compact: { type: Boolean, default: false },
  actionError: { type: String, default: '' },
  gainErrors: { type: Array, default: () => [] }, attendeeError: { type: String, default: '' },
  fieldErrors: { type: Object, default: () => ({}) },
});
const emit = defineEmits(['upload', 'download', 'preview', 'remove-attachment', 'retry', 'delete-contact', 'clear-gain-error', 'clear-attendee-error', 'clear-field-error', 'contact-picker-change']);
const pendingDelete = ref(null);
const contactTable = ref(null);
const editingContactKey = ref('');
const contactSnapshot = ref(null);
const contactEditError = ref('');
const contactEditNotice = ref('');
const contactsMountId = `worklog-compact-contacts-${useId()}`;
const contactPickerOpen = ref(false);
const contactSelectButton = ref(null);
const contactQuery = ref('');
function openContactPicker() {
  if (!props.editable || props.busy) return;
  contactQuery.value = '';
  contactPickerOpen.value = true;
}
async function closeContactPicker() {
  if (props.busy || !ensureContactSaved()) return;
  pendingDelete.value = null;
  contactPickerOpen.value = false;
  await nextTick();
  contactSelectButton.value?.focus({ preventScroll: true });
}
watch(contactPickerOpen, open => emit('contact-picker-change', open));
onBeforeUnmount(() => { if (contactPickerOpen.value) emit('contact-picker-change', false); });
const entries = computed(() => props.item.entryDetails.contacts);
const canEditContactRows = computed(() => props.editable && (props.canManageContacts || props.localContactsOnly));
const contactColumnWidths = computed(() => props.compact
  ? (canEditContactRows.value ? ['9%', '16%', '22%', '17%', '18%', '18%'] : ['9%', '20%', '25%', '23%', '23%'])
  : ['48px', '120px', '140px', '120px', '120px', ...(canEditContactRows.value ? ['108px'] : [])]);
const selected = person => entries.value.findIndex(row => sameContact(row, person));
const contactKey = person => person.customerContactId || person.id || `${person.name || ''}:${person.phone || ''}`;
const isContactEditing = person => editingContactKey.value === contactKey(person);
const contactRows = computed(() => {
  const rows = [];
  // Customer records are the current source; explicit draft edits take precedence.
  for (const person of [...props.knownContacts, ...entries.value]) {
    if (!rows.some(row => sameContact(row, person))) rows.push(person);
  }
  for (const person of props.item.entryDetails.contactUpdates || []) {
    const index = rows.findIndex(row => sameContact(row, person));
    const edited = !person.original || ['name', 'phone', 'wechat', 'position'].some(field => Object.hasOwn(person, field) && person[field] !== (person.original[field] ?? person[field]));
    if (index < 0) rows.push(person);
    else if (edited) rows[index] = person;
  }
  return rows;
});
const selectedContactRows = computed(() => entries.value.map(person => contactRows.value.find(row => sameContact(row, person)) || person));
const visibleContactRows = computed(() => !props.compact || !contactQuery.value.trim() ? contactRows.value
  : contactRows.value.filter(person => [person.name, person.phone, person.wechat, person.position].join(' ').toLowerCase().includes(contactQuery.value.trim().toLowerCase())));
const gainAttachmentSections = {
  商机信息: 'gain-opportunity',
  竞品信息: 'gain-competitor',
  行业信息: 'gain-industry',
  产品信息: 'gain-product',
  其他: 'gain-other',
};
const gainRows = computed(() => GAIN_TYPES.flatMap(type => {
  const records = props.item.entryDetails.gains.filter(gain => gain.type === type);
  return records.length ? [{ type, content: records.map(gainContentText).filter(Boolean).join('\n'), section: gainAttachmentSections[type] }] : [];
}));
const summaryRows = computed(() => VISIT_SUMMARY_FIELDS.map(row => ({ ...row, value: visitSummaryValue(props.item, row.key) })));
function updateSummaryValue(key, value) {
  if (key === 'otherContent') props.item.entryDetails.otherContent = value;
  else props.item[key] = value;
  emit('clear-field-error', key);
}
function toggleVisit(person, checked) {
  if (!props.editable || props.busy || props.loading || props.error || !ensureContactSaved()) return;
  const index = selected(person);
  if (checked && index < 0) entries.value.push(normalizeContact({ ...person, id: person.id || newEntryId('contact') }));
  else if (!checked && index >= 0) entries.value.splice(index, 1);
  if (checked && textValue(person.name)) emit('clear-attendee-error');
}
function toggleContactRow(person, event) {
  if (event.target.closest('button,input,select,textarea,a')) return;
  toggleVisit(person, selected(person) < 0);
}
function toggleContactRowKey(person, event) {
  if (event.target !== event.currentTarget || !['Enter', ' '].includes(event.key)) return;
  event.preventDefault();
  toggleVisit(person, selected(person) < 0);
}
function startContactEdit(person) {
  if (!canEditContactRows.value || props.busy || props.loading || props.error || !ensureContactSaved()) return;
  contactEditError.value = '';
  contactSnapshot.value = {
    contacts: JSON.parse(JSON.stringify(entries.value)),
    hadContactUpdates: Array.isArray(props.item.entryDetails.contactUpdates),
    contactUpdates: JSON.parse(JSON.stringify(props.item.entryDetails.contactUpdates || [])),
  };
  editingContactKey.value = contactKey(person);
}
function ensureContactSaved() {
  if (!editingContactKey.value) return true;
  contactEditNotice.value = '请先保存当前联系人后再进行选择或其他操作';
  nextTick(() => {
    const row = contactTable.value?.querySelector('[data-contact-editing]');
    if (!row) return;
    const saveButton = row.querySelector('[data-contact-save]');
    (saveButton || row).scrollIntoView({ block: 'center', inline: 'nearest', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    saveButton?.focus({ preventScroll: true });
  });
  return false;
}
watch(editingContactKey, () => { contactEditNotice.value = ''; });
function cancelContactEdit() {
  if (!contactSnapshot.value) return;
  props.item.entryDetails.contacts = JSON.parse(JSON.stringify(contactSnapshot.value.contacts));
  if (contactSnapshot.value.hadContactUpdates) props.item.entryDetails.contactUpdates = JSON.parse(JSON.stringify(contactSnapshot.value.contactUpdates));
  else delete props.item.entryDetails.contactUpdates;
  contactSnapshot.value = null;
  editingContactKey.value = '';
  contactEditError.value = '';
  pendingDelete.value = null;
}
async function saveContactEdit(person) {
  if (!isContactEditing(person) || props.busy || !props.saveContacts) return;
  if (!textValue(person.name)) {
    contactEditError.value = '联系人姓名必填';
    await nextTick();
    contactTable.value?.querySelector('input[data-contact-name]')?.focus();
    return;
  }
  if (await props.saveContacts()) {
    contactSnapshot.value = null;
    editingContactKey.value = '';
    contactEditError.value = '';
    pendingDelete.value = null;
  }
}
function textValue(value) { return String(value ?? '').trim(); }
function changeContact(person, field, value) {
  if (!isContactEditing(person) || !canEditContactRows.value || props.busy || props.loading) return;
  if (field === 'name') contactEditError.value = '';
  const updates = props.item.entryDetails.contactUpdates ||= [];
  let draft = updates.find(row => sameContact(row, person));
  if (!draft) {
    draft = normalizeContact({ ...person, id: person.id || newEntryId('contact') });
    updates.push(draft);
  }
  const index = selected(person);
  draft[field] = value;
  if (index >= 0) entries.value[index] = normalizeContact(draft);
  if (field === 'name' && index >= 0 && textValue(value)) emit('clear-attendee-error');
}
async function add() {
  if (!canEditContactRows.value || props.busy || props.loading || props.error || !ensureContactSaved() || contactRows.value.length >= 100) return;
  if (props.compact) contactQuery.value = '';
  const person = normalizeContact({ id: newEntryId('contact'), wechat: '' });
  contactEditError.value = '';
  (props.item.entryDetails.contactUpdates ||= []).push(person);
  contactSnapshot.value = {
    contacts: JSON.parse(JSON.stringify(entries.value)),
    hadContactUpdates: true,
    contactUpdates: JSON.parse(JSON.stringify(props.item.entryDetails.contactUpdates.filter(row => row.id !== person.id))),
  };
  editingContactKey.value = contactKey(person);
  await nextTick();
  const nameInputs = contactTable.value?.querySelectorAll('input[data-contact-name]');
  nameInputs?.item(nameInputs.length - 1)?.focus();
}
function archived(person) { return !props.localContactsOnly && props.knownContacts.find(row => (person.customerContactId && row.customerContactId === person.customerContactId) || row.id === person.id); }
function removeDraft(person) {
  const index = selected(person);
  if (index >= 0) entries.value.splice(index, 1);
  props.item.entryDetails.contactUpdates = (props.item.entryDetails.contactUpdates || []).filter(row => !sameContact(row, person));
  contactSnapshot.value = null;
  editingContactKey.value = '';
  contactEditError.value = '';
}
function deleteContact() {
  if (!pendingDelete.value || props.busy) return;
  emit('delete-contact', pendingDelete.value);
  pendingDelete.value = null;
  contactSnapshot.value = null;
  editingContactKey.value = '';
}
function files(section) { return props.attachments.filter(file => file.section === section && (file.visitDetailId === props.item.id || props.item.relatedDetailIds?.includes(file.visitDetailId))); }

function updateGainContent(type, value) {
  const gains = props.item.entryDetails.gains;
  const firstIndex = gains.findIndex(gain => gain.type === type);
  if (firstIndex < 0) return;
  const first = gains[firstIndex];
  Object.assign(first, { note: value, title: '', product: '', amount: '', stage: '' });
  const seen = new Set();
  props.item.entryDetails.gains = gains.filter(gain => {
    if (gain.type !== type) return true;
    if (seen.has(type)) return false;
    seen.add(type);
    return true;
  });
  emit('clear-gain-error', type);
}
function toggleGainType(type, checked) {
  if (!props.editable || props.busy) return;
  const gains = props.item.entryDetails.gains;
  const indexes = gains.map((gain, index) => gain.type === type ? index : -1).filter(index => index >= 0);
  if (checked && !indexes.length) gains.push({ id: newEntryId('gain'), type, title: '', product: '', amount: '', stage: '', note: '' });
  if (!checked && indexes.length) gains.splice(0, gains.length, ...gains.filter(gain => gain.type !== type));
  if (checked) emit('clear-gain-error', '__type__');
}
defineExpose({ ensureContactSaved, hasUnsavedContact: computed(() => Boolean(editingContactKey.value)) });
</script>

<template>
  <div class="worklog-quick-fields" :class="{ 'is-compact': compact, 'is-editable': editable }">
    <div v-if="compact" class="worklog-compact-table-wrap">
      <table class="worklog-compact-table" aria-label="客户登记内容">
        <colgroup><col class="worklog-compact-label-col" /><col /></colgroup>
        <tbody>
          <tr>
            <th scope="row">拜访目的</th>
            <td><input :id="`worklog-purpose-${item.id}`" v-model="item.purpose" class="worklog-compact-input" :disabled="!editable || busy" :required="editable" :aria-invalid="Boolean(fieldErrors.purpose)" :aria-describedby="fieldErrors.purpose ? `worklog-purpose-error-${item.id}` : undefined" aria-label="拜访目的" maxlength="128" @input="emit('clear-field-error', 'purpose')" /><small v-if="fieldErrors.purpose" :id="`worklog-purpose-error-${item.id}`" class="worklog-entry-error" role="alert">{{ fieldErrors.purpose }}</small></td>
          </tr>
          <tr>
            <td colspan="2">
              <div class="worklog-contact-fields worklog-compact-contact-maintenance">
                <div class="worklog-contact-heading">
                  <h5>本次拜访客户联系人<span class="worklog-required-mark" aria-label="必填">*</span></h5>
                  <button v-show="editable" ref="contactSelectButton" type="button" class="worklog-contact-select is-primary" :disabled="!editable || busy" aria-label="选择本次拜访客户联系人" @click="openContactPicker">选择</button>
                </div>
                <div :id="`worklog-attendees-${item.id}`" class="worklog-people-scroll" tabindex="-1" :aria-invalid="Boolean(attendeeError)" :aria-describedby="attendeeError ? `worklog-attendees-error-${item.id}` : undefined">
                  <table class="worklog-contact-table" aria-label="本次拜访客户联系人">
                    <colgroup><col v-for="(width, index) in ['9%', '20%', '25%', '23%', '23%']" :key="index" :style="{ width }" /></colgroup>
                    <thead><tr><th v-for="label in ['序号', '联系人姓名', '联系人手机', '微信', '职位']" :key="label" scope="col">{{ label }}</th></tr></thead>
                    <tbody><tr v-for="(person, index) in selectedContactRows" :key="contactKey(person)"><td>{{ index + 1 }}</td><td>{{ person.name || '—' }}</td><td>{{ person.phone || '—' }}</td><td>{{ person.wechat || '—' }}</td><td>{{ person.position || '—' }}</td></tr><tr v-if="!selectedContactRows.length"><td colspan="5" class="worklog-entry-empty">{{ editable ? '请选择本次拜访的客户联系人' : '未记录联系人' }}</td></tr></tbody>
                  </table>
                </div>
                <small v-if="attendeeError" :id="`worklog-attendees-error-${item.id}`" class="worklog-entry-error" role="alert">{{ attendeeError }}</small>
              </div>
            </td>
          </tr>
          <tr v-if="editable">
            <th scope="row">收获类型</th>
            <td><div :id="`worklog-gain-types-${item.id}`" class="worklog-gain-types" role="group" aria-label="选择收获类型" tabindex="-1" :aria-invalid="gainErrors.includes('__type__')"><label v-for="type in GAIN_TYPES" :key="type" class="worklog-gain-type"><input type="checkbox" :aria-label="type" :checked="item.entryDetails.gains.some(gain => gain.type === type)" :disabled="busy" @change="toggleGainType(type, $event.target.checked)" /><span>{{ type }}</span></label></div><small v-if="gainErrors.includes('__type__')" class="worklog-entry-error" role="alert">请选择收获类型</small></td>
          </tr>
          <tr v-for="gain in gainRows" :key="gain.type">
            <th scope="row">{{ gain.type }}</th>
            <td><CrmWorkLogCompactText v-if="editable" :model-value="gain.content" :disabled="busy" :aria-label="`${gain.type}收获内容`" :aria-invalid="gainErrors.includes(gain.type)" required maxlength="50000" @update:model-value="updateGainContent(gain.type, $event)" /><div v-else class="worklog-compact-value" :title="gain.content">{{ gain.content || '—' }}</div><small v-if="gainErrors.includes(gain.type)" class="worklog-entry-error" role="alert">{{ gain.type }}收获内容必填</small></td>
          </tr>
          <tr v-for="row in summaryRows" :key="row.key">
            <th scope="row">{{ row.label }}</th>
            <td><CrmWorkLogCompactText :id="`worklog-${row.key}-${item.id}`" :model-value="row.value || ''" :disabled="!editable || busy" :required="editable" :aria-label="row.label" :aria-invalid="Boolean(fieldErrors[row.key])" :aria-describedby="fieldErrors[row.key] ? `worklog-${row.key}-error-${item.id}` : undefined" @update:model-value="updateSummaryValue(row.key, $event)" /><small v-if="fieldErrors[row.key]" :id="`worklog-${row.key}-error-${item.id}`" class="worklog-entry-error" role="alert">{{ fieldErrors[row.key] }}</small></td>
          </tr>
        </tbody>
      </table>
    </div>
    <CrmAttendanceDialog v-if="compact" :open="contactPickerOpen" width="920px" :labelled-by="`${contactsMountId}-title`" :close-on-backdrop="!busy" :close-on-escape="!busy" @close="closeContactPicker">
      <header class="worklog-contact-picker-head"><div><h3 :id="`${contactsMountId}-title`">选择客户联系人</h3><span>{{ item.customerName }}</span></div><button type="button" :disabled="busy" aria-label="关闭选择客户联系人" @click="closeContactPicker"><X :size="18" aria-hidden="true" /></button></header>
      <div class="worklog-contact-picker-body">
        <input v-model="contactQuery" type="search" aria-label="搜索客户联系人" placeholder="搜索姓名、手机、微信或职位" :disabled="busy || !!editingContactKey" />
        <div :id="contactsMountId" />
        <p v-if="actionError" class="worklog-entry-error" role="alert">{{ actionError }}</p>
      </div>
      <footer class="worklog-contact-picker-footer"><button type="button" class="is-primary" :disabled="busy" @click="closeContactPicker">完成选择</button></footer>
    </CrmAttendanceDialog>
    <Teleport v-if="!compact || contactPickerOpen" :to="`#${contactsMountId}`" :disabled="!compact" defer>
    <div v-if="mode !== 'gains'" class="worklog-contact-fields">
      <template v-if="editable">
        <p v-if="localContactsOnly" class="text-xs text-slate-600">仅记录本次沟通联系人，不修改客户档案。</p>
        <p v-if="loading" role="status">正在读取联系人…</p>
        <p v-else-if="error" role="alert">{{ error }} <button type="button" @click="emit('retry')">重试</button></p>
      </template>
      <div class="worklog-contact-heading">
        <h5><span>本次拜访客户联系人</span><span class="worklog-required-mark" aria-label="必填">*</span></h5>
      </div>
      <div :id="compact ? `${contactsMountId}-list` : `worklog-attendees-${item.id}`" class="worklog-people-scroll" tabindex="0" role="region" aria-label="本次拜访客户联系人" :aria-describedby="!compact && attendeeError ? `worklog-attendees-error-${item.id}` : undefined" :aria-invalid="Boolean(attendeeError)">
        <table ref="contactTable" class="worklog-contact-table" :class="{ 'has-actions': canEditContactRows }" :aria-label="compact ? '客户联系人选择' : '本次拜访客户联系人'">
          <colgroup><col v-for="(width, index) in contactColumnWidths" :key="index" :style="{ width }" /></colgroup>
          <thead><tr><th v-for="label in (canEditContactRows ? ['序号', '联系人姓名', '联系人手机', '微信', '职位', '操作'] : ['序号', '联系人姓名', '联系人手机', '微信', '职位'])" :key="label" :class="{ 'worklog-contact-index': label === '序号', 'worklog-contact-ops': label === '操作' }" scope="col">{{ label }}</th></tr></thead>
          <tbody>
            <tr v-for="(person, index) in visibleContactRows" :key="person.customerContactId || person.id || `${person.name}:${person.phone}`" class="worklog-contact-row" :class="{ 'is-visited': selected(person) >= 0, 'is-row-editable': editable, 'is-selection-locked': !!editingContactKey, 'has-edit-notice': isContactEditing(person) && !!contactEditNotice }" :data-contact-editing="isContactEditing(person) || undefined" :tabindex="editable ? 0 : undefined" :aria-selected="selected(person) >= 0" @click="toggleContactRow(person, $event)" @keydown="toggleContactRowKey(person, $event)">
              <td class="worklog-contact-index"><button type="button" :disabled="!editable || busy || loading || !!error" :aria-disabled="!!editingContactKey || undefined" :aria-label="`${selected(person) >= 0 ? '取消本次拜访' : '标记本次拜访'}：${person.name || `第${index + 1}位联系人`}`" :title="editingContactKey ? '请先保存当前联系人后再选择' : selected(person) >= 0 ? '本次拜访' : '未标记本次拜访'" @click.stop="toggleVisit(person, selected(person) < 0)"><Check v-if="selected(person) >= 0" :size="15" aria-hidden="true" /><span v-else>{{ index + 1 }}</span></button></td>
              <td>
                <input v-if="isContactEditing(person)" data-contact-name :value="person.name" :disabled="busy || loading || !!error" :aria-label="`第${index + 1}位联系人姓名`" :aria-invalid="Boolean(contactEditError)" required maxlength="128" @input="changeContact(person, 'name', $event.target.value)" />
                <span v-else>{{ person.name || '—' }}</span>
                <small v-if="isContactEditing(person) && contactEditError" class="worklog-entry-warning" role="alert">{{ contactEditError }}</small>
              </td>
              <td><input v-if="isContactEditing(person)" :value="person.phone" type="tel" :disabled="busy || loading || !!error" :aria-label="`第${index + 1}位联系人手机`" maxlength="64" @input="changeContact(person, 'phone', $event.target.value)" /><span v-else>{{ person.phone || '—' }}</span></td>
              <td><input v-if="isContactEditing(person)" :value="person.wechat || ''" :disabled="busy || loading || !!error" :aria-label="`第${index + 1}位联系人微信`" maxlength="128" @input="changeContact(person, 'wechat', $event.target.value)" /><span v-else>{{ person.wechat || '—' }}</span></td>
              <td><input v-if="isContactEditing(person)" :value="person.position" :disabled="busy || loading || !!error" :aria-label="`第${index + 1}位联系人职位`" maxlength="128" @input="changeContact(person, 'position', $event.target.value)" /><span v-else>{{ person.position || '—' }}</span></td>
              <td v-if="canEditContactRows" class="worklog-contact-row-actions">
                <div v-if="isContactEditing(person)" class="worklog-contact-edit-actions">
                  <span v-if="contactEditNotice" :id="`contact-edit-notice-${item.id}`" class="worklog-contact-edit-notice" role="status">{{ contactEditNotice }}</span>
                  <button type="button" class="is-primary" data-contact-save :disabled="busy || loading || !!error" :aria-label="`保存${person.name || `第${index + 1}位联系人`}`" :aria-describedby="contactEditNotice ? `contact-edit-notice-${item.id}` : undefined" title="保存" @click.stop="saveContactEdit(person)"><Check :size="14" aria-hidden="true" /></button>
                  <button type="button" :disabled="busy" :aria-label="`取消编辑${person.name || `第${index + 1}位联系人`}`" title="取消" @click.stop="cancelContactEdit"><X :size="14" aria-hidden="true" /></button>
                  <button type="button" class="worklog-entry-remove" :disabled="busy || loading || !!error" :aria-label="`删除${archived(person) ? '客户联系人' : '新增联系人'}${person.name || `第${index + 1}位联系人`}`" title="删除" @click.stop="archived(person) ? pendingDelete = archived(person) : removeDraft(person)"><Trash2 :size="14" aria-hidden="true" /></button>
                </div>
                <button v-else type="button" class="worklog-contact-edit-button" :disabled="busy || loading || !!error" :aria-disabled="!!editingContactKey || undefined" :aria-label="`编辑联系人${person.name || `第${index + 1}位联系人`}`" :title="editingContactKey ? '请先保存当前联系人后再操作' : '编辑联系人'" @click.stop="startContactEdit(person)"><Pencil :size="14" aria-hidden="true" /><span>编辑</span></button>
              </td>
            </tr>
            <tr v-if="!visibleContactRows.length && !loading"><td :colspan="canEditContactRows ? 6 : 5" class="worklog-entry-empty">{{ contactQuery ? '没有匹配的联系人' : '暂无联系人' }}</td></tr>
            <tr v-if="canEditContactRows" class="worklog-contact-add-row" :class="{ 'is-disabled': busy || loading || !!error || !!editingContactKey || contactRows.length >= 100 }" @click="add">
              <td :colspan="6"><button type="button" :disabled="busy || loading || !!error || contactRows.length >= 100" :aria-disabled="!!editingContactKey || undefined" @click.stop="add"><Plus :size="14" aria-hidden="true" /><span>添加联系人</span></button></td>
            </tr>
          </tbody>
        </table>
      </div>
      <small v-if="attendeeError && !compact" :id="`worklog-attendees-error-${item.id}`" class="worklog-entry-error" role="alert">{{ attendeeError }}</small>
      <div v-if="pendingDelete" class="worklog-contact-confirm" role="alert">确认从客户档案删除“{{ pendingDelete.name }}”？历史记录保留。<button type="button" :disabled="busy" @click="pendingDelete = null">取消</button><button type="button" class="worklog-entry-remove" :disabled="busy" @click="deleteContact">确认删除联系人</button></div>
    </div>
    </Teleport>

    <section v-if="mode !== 'contacts' && !compact" class="worklog-gain-fields" :aria-labelledby="`worklog-gain-heading-${item.id}`">
      <h5 :id="`worklog-gain-heading-${item.id}`">得到的收获</h5>
      <div :id="`worklog-gain-types-${item.id}`" tabindex="-1" class="worklog-gain-types" role="group" aria-label="选择收获类型" aria-required="true" :aria-invalid="gainErrors.includes('__type__')" :aria-describedby="gainErrors.includes('__type__') ? `worklog-gain-type-error-${item.id}` : undefined">
        <span class="worklog-gain-types-label">收获类型<span class="worklog-required-mark" aria-label="必填">*</span>：</span>
        <label v-for="type in GAIN_TYPES" :key="type" class="worklog-gain-type">
          <input type="checkbox" :aria-label="type" :checked="item.entryDetails.gains.some(gain => gain.type === type)" :disabled="!editable || busy" @change="toggleGainType(type, $event.target.checked)" />
          <span>{{ type }}</span>
        </label>
      </div>
      <div class="worklog-people-scroll">
        <table class="worklog-gain-table" aria-label="结构化收获">
          <colgroup><col style="width:120px" /><col /><col v-if="showAttachments" style="width:180px" /></colgroup>
          <thead><tr><th scope="col">收获类型</th><th scope="col">收获内容<span class="worklog-required-mark" aria-label="必填">*</span></th><th v-if="showAttachments" scope="col">图片附件</th></tr></thead>
          <tbody>
            <tr v-for="gain in gainRows" :key="gain.type">
              <td><span class="worklog-entry-chip">{{ gain.type }}</span></td>
              <td><textarea :value="gain.content" :disabled="!editable || busy" :aria-label="`${gain.type}收获内容`" :aria-invalid="gainErrors.includes(gain.type)" :required="editable" rows="1" maxlength="50000" @input="updateGainContent(gain.type, $event.target.value)" />
                <small v-if="gainErrors.includes(gain.type)" class="worklog-entry-warning" role="alert">{{ gain.type }}收获内容必填</small>
              </td>
              <td v-if="showAttachments">
                <div class="worklog-summary-attachment-cell">
                  <ul v-if="files(gain.section).length" class="worklog-summary-file-list" :aria-label="`${gain.type}图片附件`">
                    <li v-for="file in files(gain.section)" :key="file.id" class="worklog-summary-file">
                      <button type="button" :aria-label="file.name" :title="file.name" @click="emit('preview', file)">{{ formatWorkLogAttachmentName(file.name, 14) }}</button>
                      <button v-if="editable" type="button" :disabled="busy" :aria-label="`删除${file.name}`" title="删除图片附件" @click="emit('remove-attachment', file)"><X :size="13" aria-hidden="true" /></button>
                    </li>
                  </ul>
                  <button v-if="editable" type="button" class="worklog-summary-upload" :disabled="busy" :aria-label="`上传${gain.type}图片附件`" :title="`上传${gain.type}图片附件`" @click="emit('upload', gain.section)"><Paperclip :size="14" aria-hidden="true" /><span>上传</span></button>
                </div>
              </td>
            </tr>
            <tr v-if="!gainRows.length"><td :colspan="showAttachments ? 3 : 2" class="worklog-gain-empty" aria-hidden="true"></td></tr>
          </tbody>
        </table>
      </div>
      <small v-if="gainErrors.includes('__type__')" :id="`worklog-gain-type-error-${item.id}`" class="worklog-entry-error" role="alert">请选择收获类型</small>
      <div v-if="showAttachments && files('gains').length" class="worklog-legacy-attachments"><span>历史未分类图片附件</span><ul class="worklog-summary-file-list"><li v-for="file in files('gains')" :key="file.id" class="worklog-summary-file"><button type="button" :aria-label="file.name" :title="file.name" @click="emit('preview', file)">{{ formatWorkLogAttachmentName(file.name, 14) }}</button><button v-if="editable" type="button" :disabled="busy" :aria-label="`删除${file.name}`" title="删除图片附件" @click="emit('remove-attachment', file)"><X :size="13" aria-hidden="true" /></button></li></ul></div>
      <div class="worklog-people-scroll worklog-summary-scroll">
        <table class="worklog-summary-table" aria-label="拜访日志补充记录">
          <colgroup><col style="width: 120px" /><col /><col v-if="showAttachments" style="width: 180px" /></colgroup>
          <thead><tr><th scope="col">记录项目</th><th scope="col">内容</th><th v-if="showAttachments" scope="col">图片附件</th></tr></thead>
          <tbody>
            <tr v-for="row in summaryRows" :key="row.key">
              <th scope="row">{{ row.label }}<span class="worklog-required-mark" aria-label="必填">*</span></th>
              <td><textarea :id="`worklog-${row.key}-${item.id}`" :value="row.value || ''" class="worklog-summary-input" :disabled="!editable || busy" :required="editable" :aria-label="row.label" :aria-invalid="Boolean(fieldErrors[row.key])" :aria-describedby="fieldErrors[row.key] ? `worklog-${row.key}-error-${item.id}` : undefined" rows="1" @input="updateSummaryValue(row.key, $event.target.value)" /><small v-if="fieldErrors[row.key]" :id="`worklog-${row.key}-error-${item.id}`" class="worklog-entry-error" role="alert">{{ fieldErrors[row.key] }}</small></td>
              <td v-if="showAttachments">
                <div class="worklog-summary-attachment-cell">
                  <ul v-if="files(row.section).length" class="worklog-summary-file-list" :aria-label="`${row.label}图片附件`">
                    <li v-for="file in files(row.section)" :key="file.id" class="worklog-summary-file">
                      <button type="button" :aria-label="file.name" :title="file.name" @click="emit('preview', file)">{{ formatWorkLogAttachmentName(file.name, 14) }}</button>
                      <button v-if="editable" type="button" :disabled="busy" :aria-label="`删除${file.name}`" title="删除图片附件" @click="emit('remove-attachment', file)"><X :size="13" aria-hidden="true" /></button>
                    </li>
                  </ul>
                  <button v-if="editable" type="button" class="worklog-summary-upload" :disabled="busy" :aria-label="`上传${row.label}图片附件`" :title="`上传${row.label}图片附件`" @click="emit('upload', row.section)"><Paperclip :size="14" aria-hidden="true" /><span>上传</span></button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.worklog-compact-table-wrap { min-width:0; overflow:hidden; border:1px solid var(--worklog-border, #e2e8f0); border-radius:var(--worklog-control-radius, 8px); background:var(--mj-surface, #fff); }
.worklog-quick-fields .worklog-compact-table { width:100%; min-width:0; border-collapse:collapse; table-layout:fixed; }
.worklog-compact-label-col { width:120px; }
.worklog-compact-table > tbody > tr > :is(th,td) { border:0; border-bottom:1px solid var(--worklog-border, #e2e8f0); padding:5px 8px; text-align:left; vertical-align:top; font-size:12px; line-height:20px; }
.worklog-compact-table > tbody > tr:last-child > :is(th,td) { border-bottom:0; }
.worklog-compact-table > tbody > tr > th { border-right:1px solid var(--worklog-border, #e2e8f0); background:transparent; color:var(--mj-muted, #64748b); font-weight:500; padding-top:9px; }
.worklog-quick-fields.is-compact .worklog-compact-input { display:block; box-sizing:border-box; width:100%; min-width:0; min-height:28px; height:28px; max-height:116px; margin:0; border:1px solid transparent; border-radius:4px; padding:3px 4px; background:transparent; color:var(--mj-text, #0f172a); font-size:13px; line-height:20px; }
.worklog-quick-fields.is-compact.is-editable .worklog-compact-input { border-color:var(--worklog-border, #e2e8f0); background:var(--mj-surface, #fff); }
.worklog-quick-fields.is-compact .worklog-compact-input:hover:not(:disabled) { border-color:var(--worklog-border, #e2e8f0); }
.worklog-quick-fields.is-compact .worklog-compact-input:focus { border-color:var(--mj-primary, #2563eb); outline:2px solid var(--mj-primary-soft, #eff6ff); }
.worklog-quick-fields.is-compact .worklog-compact-input[aria-invalid="true"] { border-color:var(--mj-danger, #dc2626); }
.worklog-compact-value { display:-webkit-box; -webkit-box-orient:vertical; -webkit-line-clamp:3; overflow:hidden; padding:3px 4px; color:var(--mj-text, #0f172a); white-space:pre-wrap; overflow-wrap:anywhere; }
.worklog-quick-fields .worklog-compact-link { min-height:24px; border:0; padding:0 4px; background:transparent; color:var(--mj-primary, #2563eb); font-size:12px; font-weight:400; }
.worklog-compact-contact-maintenance { min-width:0; padding:3px 0; }
.worklog-quick-fields.is-compact .worklog-contact-table { min-width:0; }
.worklog-quick-fields.is-compact .worklog-contact-table :is(th, td) { padding:5px 6px; overflow-wrap:anywhere; }
.worklog-quick-fields.is-compact .worklog-contact-table .worklog-contact-index { padding:3px 2px; }
.worklog-quick-fields.is-compact .worklog-contact-index button { width:24px; min-width:24px; padding:0; }
.worklog-quick-fields.is-compact .worklog-contact-edit-button { width:100%; min-width:0; padding:0; gap:2px; font-size:12px; }
.worklog-quick-fields.is-compact .worklog-contact-edit-actions { flex-wrap:wrap; justify-content:center; }
.worklog-quick-fields.is-compact .worklog-gain-type { min-height:var(--mj-choice-height, 26px); padding:0 8px; font-size:12px; line-height:18px; }
.worklog-quick-fields { display: grid; gap: var(--worklog-module-gap, 20px); min-width: 0; }
.worklog-contact-fields { display: grid; gap: 8px; min-width: 0; }
.worklog-contact-heading,.worklog-gain-fields > h5 { display: flex; align-items: center; min-height: 20px; margin: 0; }
.worklog-contact-heading h5 { display: inline-flex; align-items: center; gap: 6px; margin: 0; color: #0f172a; font-size: 12px; font-weight: 600; line-height: 20px; }
.worklog-contact-select { margin-left:auto; min-height:28px; padding:0 12px; font-size:12px; }
.worklog-contact-picker-head { display:flex; flex-shrink:0; align-items:center; justify-content:space-between; gap:12px; padding:16px; border-bottom:1px solid var(--worklog-border, #e2e8f0); }
.worklog-contact-picker-head h3 { margin:0; color:var(--mj-text, #0f172a); font-size:16px; font-weight:600; }
.worklog-contact-picker-head span { color:var(--mj-muted, #64748b); font-size:12px; }
.worklog-contact-picker-head > button { width:32px; min-height:32px; padding:0; }
.worklog-contact-picker-body { display:grid; min-height:0; gap:12px; overflow:auto; padding:16px; font-size:13px; color:var(--mj-body, #475569); }
.worklog-contact-picker-body .worklog-contact-table { min-width:0; }
.worklog-contact-picker-footer { display:flex; flex-shrink:0; justify-content:center; padding:12px 16px; border-top:1px solid var(--worklog-border, #e2e8f0); }
.worklog-contact-select.is-primary, .worklog-contact-picker-footer .is-primary { background:var(--mj-primary, #2563eb); border-color:var(--mj-primary, #2563eb); color:var(--mj-surface, #fff); }
.worklog-contact-select.is-primary:hover:not(:disabled), .worklog-contact-picker-footer .is-primary:hover:not(:disabled) { background:var(--mj-primary-hover, #1d4ed8); }
.worklog-gain-fields > h5 { margin: 0; color: #0f172a; font-size: 12px; font-weight: 600; line-height: 20px; }
p { line-height: 1.6; margin-top: 3px; }
input:not([type=checkbox]), select, textarea { width: 100%; min-width: 0; border: 1px solid var(--worklog-border, #e2e8f0); border-radius: var(--worklog-control-radius, 8px); padding: 7px 8px; background: white; color: #334155; font-size: 13px; }
input:not([type=checkbox]), select { min-height: 36px; }
input:disabled,select:disabled,textarea:disabled { background: #f8fafc; color: #475569; }
input:focus-visible,select:focus-visible,textarea:focus-visible,button:focus-visible { outline: 2px solid var(--worklog-accent, #2563eb); outline-offset: 2px; }
textarea { resize: vertical; min-height: 82px; }
button { display: inline-flex; min-height: var(--worklog-control-height, 36px); flex-shrink: 0; align-items: center; justify-content: center; border: 1px solid var(--worklog-border, #e2e8f0); border-radius: var(--worklog-control-radius, 8px); background: white; padding: 0 12px; color: #475569; font-size: 13px; font-weight: 600; }
button:hover:not(:disabled) { background: var(--worklog-soft, #f8fafc); }
button:disabled,button[aria-disabled="true"] { opacity: .5; cursor: not-allowed; }
.worklog-contact-edit-button { min-height: 30px; gap: 5px; padding: 0 9px; font-size: 12px; }
.worklog-contact-edit-actions { position: relative; display: flex; align-items: center; justify-content: flex-end; gap: 4px; white-space: nowrap; }
.worklog-contact-edit-notice { position: absolute; right: calc(100% - 28px); bottom: calc(100% + 6px); z-index: 3; width: max-content; max-width: 300px; border: 1px solid #fcd34d; border-radius: var(--worklog-control-radius, 8px); background: #fffbeb; padding: 6px 9px; color: var(--mj-warning, #b45309); font-size: 12px; font-weight: 500; line-height: 18px; white-space: normal; box-shadow: 0 2px 8px rgb(15 23 42 / .08); }
.worklog-contact-edit-actions button { width: 28px; min-height: 28px; padding: 0; }
.worklog-contact-edit-actions button.is-primary { border-color: var(--mj-primary, #2563eb); background: var(--mj-primary, #2563eb); color: white; }
.worklog-contact-edit-actions button.is-primary:hover:not(:disabled) { background: var(--mj-primary-hover, #1d4ed8); }
.worklog-contact-confirm { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; padding: 10px; background: #fff1f2; color: #dc2626; }
small { display: block; font-size: 11px; line-height: 1.6; margin-top: 3px; }
.worklog-people-scroll { min-width: 0; overflow-x: auto; border-radius: var(--worklog-control-radius, 8px); }
table { width: 100%; min-width: 548px; table-layout: fixed; border-collapse: collapse; }
.worklog-contact-table.has-actions { min-width: 656px; }
.worklog-contact-table thead th { text-align: center; }
th,td { padding: 6px 8px; text-align: left; border: 1px solid var(--worklog-border, #e2e8f0); vertical-align: middle; }
th { font-size: 12px; font-weight: 700; background: var(--worklog-soft, #f8fafc); }
.worklog-contact-row.is-row-editable { cursor: pointer; }
.worklog-contact-row td { transition: background-color 100ms ease; }
.worklog-contact-row.is-row-editable:hover td { background: #f8fafc; }
.worklog-contact-row.is-visited td { background: #eff6ff; }
.worklog-contact-row.is-visited:hover td { background: #dbeafe; }
.worklog-contact-row.is-selection-locked { cursor: not-allowed; }
.worklog-contact-row.has-edit-notice td { background: #fffbeb; }
.worklog-contact-index { position: sticky; left: 0; z-index: 2; width: 48px; padding: 3px; text-align: center; background: var(--mj-surface, #fff); box-shadow: 1px 0 var(--worklog-border, #e2e8f0); }
.worklog-contact-index button { width: 28px; min-height: 28px; padding: 0; border-radius: 6px; color: #475569; font-variant-numeric: tabular-nums; }
.worklog-contact-row.is-visited .worklog-contact-index button { border-color: #93c5fd; background: #dbeafe; color: #1d4ed8; }
.worklog-contact-ops { text-align: center; }
.worklog-contact-row-actions { width: 108px; text-align: center; }
.worklog-contact-add-row { cursor: pointer; }
.worklog-contact-add-row.is-disabled { cursor: not-allowed; }
.worklog-contact-add-row td { padding: 0; background: #f8fafc; }
.worklog-contact-add-row button { width: 100%; min-height: 34px; gap: 5px; border: 0; background: transparent; padding: 0 8px; color: #2563eb; font-size: 12px; }
.worklog-contact-add-row:hover:not(.is-disabled) td { background: #eff6ff; }
.worklog-contact-add-row:hover:not(.is-disabled) button { color: #1d4ed8; }
td:first-child { text-align: center; }
td textarea { min-height: 36px; }
.worklog-entry-remove { min-height: 28px; border: 0; background: transparent; color: #dc2626; padding: 0 6px; }
td.worklog-entry-empty { text-align: left; color: #64748b; padding: 20px; }
.worklog-entry-warning { color: #b45309; }
.worklog-entry-error { display: block; color: #dc2626; font-size: 12px; line-height: 18px; }
.worklog-required-mark { margin-left: 4px; color: #dc2626; }
.worklog-gain-fields { display: grid; gap: 8px; min-width: 0; }
.worklog-summary-table { width: 100%; min-width: 0; table-layout: fixed; border-collapse: collapse; color: #475569; font-size: 12px; }
.worklog-summary-table th,.worklog-summary-table td { border: 1px solid var(--worklog-border, #e2e8f0); padding: 6px 8px; vertical-align: middle; }
.worklog-summary-table thead th { background: #f8fafc; color: #64748b; font-size: 12px; font-weight: 600; text-align: center; }
.worklog-summary-table tbody th { background: #f8fafc; color: #0f172a; font-weight: 600; text-align: center; }
.worklog-summary-attachment-cell { display: flex; min-width: 0; flex-direction: column; align-items: flex-end; gap: 5px; }
.worklog-summary-file-list { display: grid; width: 100%; min-width: 0; gap: 4px; margin: 0; padding: 0; list-style: none; }
.worklog-summary-upload { display: inline-flex; min-height: 28px; align-items: center; gap: 4px; border: 1px solid #2563eb; border-radius: 5px; padding: 0 7px; background: #2563eb; color: #fff; font-size: 12px; white-space: nowrap; }
.worklog-summary-upload:hover:not(:disabled) { border-color: #1d4ed8; background: #1d4ed8; color: #fff; }
.worklog-summary-upload:disabled { cursor: not-allowed; opacity: .55; }
.worklog-summary-file { display: flex; width: 100%; min-width: 0; align-items: center; border: 1px solid #e2e8f0; border-radius: 5px; background: #f8fafc; }
.worklog-summary-file > button:first-child { overflow: hidden; min-width: 0; flex: 1; min-height: 26px; border: 0; padding: 0 5px; background: transparent; color: #475569; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; text-align: left; }
.worklog-summary-file > button:last-child { display: inline-flex; width: 24px; min-width: 24px; height: 26px; align-items: center; justify-content: center; border: 0; padding: 0; background: transparent; color: #dc2626; }
.worklog-summary-file > button:last-child:disabled { cursor: not-allowed; opacity: .55; }
.worklog-summary-input { display: block; min-height: 36px; max-height: 116px; field-sizing: content; resize: vertical; overflow: auto; white-space: pre-wrap; line-height: 20px; }
.worklog-summary-input[aria-invalid="true"] { border-color: var(--mj-danger, #dc2626); }
.worklog-entry-chip { display: inline-flex; border-radius: 5px; border: 1px solid #bae6fd; background: #e0f2fe; color: #0369a1; padding: 3px 7px; margin-right: 6px; }
.worklog-entry-chip.is-warning { border-color: #fde68a; background: #fffbeb; color: #b45309; }
.worklog-gain-types { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.worklog-gain-types-label { font-size: 12px; color: #0f172a; font-weight: 600; white-space: nowrap; }
.worklog-gain-type { display: inline-flex; align-items: center; gap: 6px; min-height: 30px; padding: 0 9px; border: 1px solid var(--worklog-border, #e2e8f0); border-radius: 6px; background: white; color: #475569; cursor: pointer; }
.worklog-gain-type:has(input:checked) { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }
.worklog-gain-type input { width: 14px; height: 14px; accent-color: #2563eb; }
.worklog-gain-table { min-width: 0; }
.worklog-gain-table th,.worklog-gain-table td { vertical-align: middle; }
.worklog-gain-table thead th { text-align: center; }
.worklog-gain-table .worklog-gain-empty { height: 52px; padding: 0; }
.worklog-gain-table td textarea { min-height: 36px; max-height: 116px; field-sizing: content; overflow: auto; line-height: 20px; }
.worklog-legacy-attachments { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; color: #64748b; font-size: 11px; }
.worklog-other-content { display: grid; gap: 8px; padding: 4px 0 0; }
.worklog-other-heading { display: flex; align-items: center; justify-content: space-between; gap: 8px; color: #334155; font-size: 13px; }
.worklog-entry-attachments { display: flex; flex-wrap: wrap; gap: 6px; }
.worklog-entry-attachments span { display: flex; }
</style>
