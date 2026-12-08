<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId } from 'vue';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
import { setCustomerBusinessLock } from './crm-api_web.js';

const props = defineProps({ customer: { type: Object, required: true }, editing: Boolean, creating: Boolean, saving: Boolean, prepareChange: { type: Function, default: null } });
const emit = defineEmits(['updated', 'active']);
const locked = computed(() => Boolean(props.customer.businessInfoLocked));
const allowed = computed(() => locked.value ? props.customer.canUnlockBusinessInfo : props.customer.canLockBusinessInfo);
const open = ref(false);
const busy = ref(false);
const error = ref('');
const panel = ref(null);
const cancelButton = ref(null);
const id = useId();
let previousFocus;

async function show() {
  if (!allowed.value || !props.editing || props.creating || props.saving) return;
  previousFocus = document.activeElement;
  error.value = '';
  open.value = true;
  emit('active', true);
  window.addEventListener('keydown', keydown, true);
  window.addEventListener('beforeunload', beforeUnload);
  await nextTick();
  cancelButton.value?.focus();
}
async function close() {
  if (busy.value) return;
  open.value = false;
  emit('active', false);
  window.removeEventListener('keydown', keydown, true);
  window.removeEventListener('beforeunload', beforeUnload);
  await nextTick();
  if (previousFocus?.isConnected && !previousFocus.closest('[inert]')) previousFocus.focus();
}
function beforeUnload(event) {
  if (busy.value) { event.preventDefault(); event.returnValue = ''; }
}
function keydown(event) {
  if (!open.value) return;
  if (event.key === 'Escape') {
    event.preventDefault(); event.stopImmediatePropagation(); close(); return;
  }
  if (event.key !== 'Tab') return;
  const buttons = [...panel.value.querySelectorAll('button:not([disabled])')];
  const first = buttons[0], last = buttons.at(-1), active = document.activeElement;
  if (!first) { event.preventDefault(); panel.value.focus(); }
  else if (event.shiftKey && (active === first || !panel.value.contains(active))) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && (active === last || !panel.value.contains(active))) { event.preventDefault(); first.focus(); }
}
async function confirm() {
  if (busy.value || !allowed.value || props.saving) return;
  busy.value = true;
  error.value = '';
  try {
    const customer = props.prepareChange ? await props.prepareChange() : props.customer;
    const updated = await setCustomerBusinessLock(customer, !locked.value);
    emit('updated', updated);
    busy.value = false;
    await close();
  } catch (reason) {
    error.value = reason?.message || '操作失败，请重试';
  } finally { busy.value = false; }
}
onBeforeUnmount(() => {
  window.removeEventListener('keydown', keydown, true);
  window.removeEventListener('beforeunload', beforeUnload);
});
</script>

<template>
  <div class="ml-auto flex flex-wrap items-center justify-end gap-2">
    <span role="status" class="rounded-md border px-2 py-1 text-xs" :class="locked ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-amber-200 bg-amber-50 text-amber-700'">{{ locked ? '已锁定' : '未锁定' }}</span>
    <button v-if="editing && !creating && allowed" type="button" aria-haspopup="dialog" :disabled="saving || busy" class="rounded-md border border-blue-200 bg-white px-3 py-1.5 text-xs font-medium text-blue-600 hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-50" @click="show">{{ locked ? '解锁' : '锁定' }}</button>
    <span v-else-if="editing && locked && !allowed" class="text-xs text-slate-500">仅管理员可解锁</span>
  </div>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-[220] flex items-center justify-center bg-slate-900/40 p-4" data-crm-overlay v-backdrop-dismiss="close">
      <section ref="panel" role="alertdialog" aria-modal="true" :aria-labelledby="`${id}-title`" :aria-describedby="`${id}-message`" :aria-busy="busy" tabindex="-1" class="w-[400px] max-w-full rounded-xl border border-slate-200 bg-white p-5 text-sm shadow-xl outline-none" @click.stop>
        <h2 :id="`${id}-title`" class="font-semibold text-slate-900">{{ locked ? '解锁客户身份' : '确认锁定客户身份' }}</h2>
        <p :id="`${id}-message`" class="mt-3 leading-6 text-slate-600">{{ locked ? '解锁后，具有客户编辑权限的人员可修改客户名称和统一社会信用代码。确认解锁？' : '将锁定客户名称和统一社会信用代码，其他客户资料仍可编辑。未保存的修改会先保存，且只有 CRM 管理员可以解锁。确认锁定？' }}</p>
        <p v-if="error" role="alert" class="mt-3 text-red-600">{{ error }}</p>
        <footer class="mt-5 flex justify-end gap-2">
          <button ref="cancelButton" type="button" :disabled="busy" class="h-9 rounded-md border border-slate-200 px-4 text-slate-600 hover:bg-slate-50 disabled:opacity-50" @click="close">取消</button>
          <button type="button" :disabled="busy" class="h-9 rounded-md bg-blue-600 px-4 text-white hover:bg-blue-700 disabled:opacity-50" @click="confirm">{{ busy ? '处理中…' : locked ? '确认解锁' : '确认锁定' }}</button>
        </footer>
      </section>
    </div>
  </Teleport>
</template>
