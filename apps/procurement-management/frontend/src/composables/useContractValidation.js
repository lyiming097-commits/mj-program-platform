import { serverFieldErrors } from '../domain/form-validation.js';
import { nextTick, ref, watch } from 'vue';
import { contractRequiredErrors } from '../domain/contract-validation.js';
import { contractFieldErrors } from '../data/server/contract-errors.js';

export function useContractValidation({ draft, errors, error, enabled, server }) {
  const formElement = ref(null);

  function assertComplete({ participants = false } = {}) {
    if (!enabled()) return;
    const fields = contractRequiredErrors(draft.value, { server: server(), participants });
    if (Object.keys(fields).length) throw Object.assign(new Error('请补全标红的必填信息后重试。'), { fields });
  }

  function fieldErrors(reason) {
    const fields = serverFieldErrors(reason);
    return enabled() ? contractFieldErrors(fields, draft.value) : fields;
  }

  async function revealInvalidFields() {
    await nextTick();
    const root = formElement.value?.$el;
    const invalid = [...(root?.querySelectorAll('[aria-invalid="true"], .pm-field-error') || [])];
    for (const field of invalid) {
      for (let parent = field.parentElement; parent && parent !== root; parent = parent.parentElement) {
        if (parent.tagName === 'DETAILS') parent.open = true;
      }
    }
    return invalid;
  }

  async function focusInvalidField() {
    const invalid = await revealInvalidFields();
    // Disabled controls restore their previous focus after busy ends; focus errors afterwards.
    await nextTick();
    const first = invalid[0];
    const control = first?.matches('input, select, textarea, button') ? first
      : first?.closest('.pm-field')?.querySelector('input, select, textarea, button');
    control?.focus({ preventScroll: true });
    control?.scrollIntoView({ block: 'center', inline: 'nearest' });
  }

  watch(() => enabled() && draft.value ? { ...draft.value } : null, (current, previous) => {
    if (!current || !previous) return;
    for (const key of Object.keys(errors.value)) {
      if (current[key] !== previous[key]) delete errors.value[key];
    }
    if (!Object.keys(errors.value).length) error.value = '';
  });

  watch(() => draft.value?.contractLines?.map(row=>({...row})), (current, previous) => {
    if(!current || !previous || !errors.value.lineErrors)return;
    for(const row of current){
      const old=previous.find(line=>line.id===row.id), fields=errors.value.lineErrors[row.id];
      if(!old || !fields)continue;
      for(const key of Object.keys(fields))if(row[key]!==old[key])delete fields[key];
      if(!Object.keys(fields).length)delete errors.value.lineErrors[row.id];
    }
    if(!Object.keys(errors.value.lineErrors).length)delete errors.value.lineErrors;
    if(!Object.keys(errors.value).length)error.value='';
  });
  return { formElement, assertComplete, fieldErrors, revealInvalidFields, focusInvalidField };
}
