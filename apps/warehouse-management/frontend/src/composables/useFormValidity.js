import { onBeforeUnmount, onMounted, onUpdated, ref, watch } from 'vue';

function fieldName(control) {
  return control.getAttribute('aria-label') || [...(control.labels || [])].map(label => label.textContent.replace(/\*/g, '').trim()).join(' ') || '当前字段';
}

export function formValidationMessage(form) {
  if (!form) return '';
  for (const control of form.querySelectorAll('input, textarea, select')) {
    if (control.closest('form') !== form || control.disabled || control.readOnly || control.matches(':disabled') || ['button', 'submit', 'hidden', 'reset'].includes(control.type)) continue;
    // A search query is not the selected ID; its component validates that value.
    if (control.closest('[data-warehouse-required-value]')) continue;
    const name = fieldName(control);
    const required = control.required || control.getAttribute('aria-required') === 'true';
    const empty = ['checkbox', 'radio'].includes(control.type) ? !control.checked : !String(control.value ?? '').trim();
    if (required && empty) return `请${['checkbox', 'radio'].includes(control.type) ? '确认' : '填写'}${name}`;
    if (!control.validity.valid) return `${name}填写不完整或格式不正确，请核对允许的范围和精度`;
  }
  return '';
}

// Observe existing constraints; do not add browser validation or emit invalid events.
export function useFormValidity(form) {
  const message = ref('');
  let observer, timer, disposed = false;
  const update = () => { if (!disposed) message.value = formValidationMessage(form.value); };
  const schedule = () => {
    if (timer !== undefined || disposed) return;
    // A capture listener's microtask may run before v-model's input listener.
    // Wait for the complete event dispatch before changing reactive UI state.
    timer = setTimeout(() => { timer = undefined; update(); }, 0);
  };
  watch(form, (node, previous) => {
    observer?.disconnect();
    previous?.removeEventListener('input', schedule, true);
    previous?.removeEventListener('change', schedule, true);
    if (node) {
      node.addEventListener('input', schedule, true);
      node.addEventListener('change', schedule, true);
      observer = new MutationObserver(schedule);
      observer.observe(node, { subtree: true, childList: true, attributes: true, attributeFilter: ['required', 'aria-required', 'disabled', 'readonly', 'min', 'max', 'step', 'type', 'value'] });
    }
    schedule();
  }, { flush: 'post' });
  onMounted(schedule);
  onUpdated(schedule);
  onBeforeUnmount(() => { disposed = true; clearTimeout(timer); observer?.disconnect(); form.value?.removeEventListener('input', schedule, true); form.value?.removeEventListener('change', schedule, true); });
  return message;
}
