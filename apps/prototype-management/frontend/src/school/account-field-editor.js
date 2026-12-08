import { computed, nextTick, onBeforeUnmount, ref } from 'vue';

// One field per account workspace. Requests only contain the edited field.
export function useAccountFieldEditor({ canEdit, save, allowDiscard, onSaved }) {
  const editing = ref(null), saving = ref(false), error = ref('');
  const dirty = computed(() => !!editing.value && editing.value.value !== editing.value.initial);
  const busy = computed(() => saving.value);
  let generation = 0, trigger = null;
  const labels = { name: '姓名', schoolIdentity: '校内身份', school_identity: '校内身份' };
  function focusBack() { const previous = trigger; nextTick(() => { if (previous?.isConnected && !previous.closest('[inert]')) previous.focus({ preventScroll: true }); }); }
  function discard(restoreFocus = false) { generation++; editing.value = null; error.value = ''; if (restoreFocus) focusBack(); }
  async function cancel() {
    if (busy.value) return false;
    const current = editing.value;
    if (!current) return true;
    if (dirty.value && !await allowDiscard()) {
      nextTick(() => requestAnimationFrame(() => { const input = document.querySelector('[data-account-field-editor] input'); if (editing.value === current && input && !input.closest('[inert]')) input.focus({ preventScroll: true }); }));
      return false;
    }
    if (current !== editing.value) return false;
    discard(true); return true;
  }
  async function request(account, field) {
    if (!Object.hasOwn(labels, field) || busy.value || !canEdit(account, field)) return;
    if (editing.value?.accountId === account.id && editing.value.field === field) return;
    if (editing.value && !await cancel()) return;
    if (!canEdit(account, field)) return;
    trigger = document.activeElement;
    const initial = String(account[field] || '');
    editing.value = { accountId: account.id, field, label: labels[field], value: initial, initial, account };
    error.value = '';
  }
  async function submit() {
    const current = editing.value;
    if (!current || busy.value || !canEdit(current.account, current.field)) return;
    const value = current.value.trim();
    error.value = '';
    if (((current.field === 'name' && !value) || value.length > (current.field === 'name' ? 200 : 100) || /[\r\n]/.test(value))) {
      error.value = current.field === 'name' ? '请输入姓名，最多 200 字。' : '校内身份请填写不超过 100 字的单行文字。'; return;
    }
    if (value === current.initial) { discard(true); return; }
    const attempt = generation;
    saving.value = true;
    try {
      const saved = await save(current.accountId, { [current.field]: value });
      if (attempt !== generation || editing.value !== current) return;
      onSaved(saved); discard(true);
    } catch (reason) {
      if (attempt === generation && editing.value === current) {
        const snake = current.field.replace(/[A-Z]/g, letter => '_' + letter.toLowerCase());
        const fields = reason.fields || reason.data?.fields || {};
        const messages = fields[snake] || fields[current.field];
        error.value = Array.isArray(messages) ? messages.join(' ') : messages || reason.message || '保存失败，请重试。';
      }
    } finally { saving.value = false; }
  }
  onBeforeUnmount(() => discard());
  return { editing, dirty, busy, error, request, cancel, submit, discard };
}
