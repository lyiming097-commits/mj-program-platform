import { computed, inject, onBeforeUnmount, provide, shallowReactive, toValue } from 'vue';

const REQUIRED_FIELDS = Symbol('warehouse-required-fields');

// Labels register their business requirement, independently of transient busy state.
export function provideRequiredFields(readonly = false) {
  const fields = shallowReactive(new Map());
  const validations = shallowReactive(new Map());
  const scope = {
    readonly: computed(() => Boolean(toValue(readonly))),
    register(required) {
      const key = Symbol();
      fields.set(key, required);
      return () => fields.delete(key);
    },
    hasRequired: computed(() => !Boolean(toValue(readonly)) && [...fields.values()].some(toValue)),
    validationMessage: computed(() => Boolean(toValue(readonly)) ? '' : [...validations.values()].map(toValue).find(Boolean) || ''),
    registerValidation(message) {
      const key = Symbol();
      validations.set(key, message);
      return () => validations.delete(key);
    },
  };
  provide(REQUIRED_FIELDS, scope);
  return scope;
}

export function useRequiredValue(required, value, label, disabled = false) {
  const scope = inject(REQUIRED_FIELDS, null);
  const message = computed(() => toValue(required) && !toValue(disabled) && !String(toValue(value) ?? '').trim() ? `请选择${toValue(label)}` : '');
  const unregister = scope?.registerValidation(message);
  if (unregister) onBeforeUnmount(unregister);
}

export function useRequiredField(required) {
  const scope = inject(REQUIRED_FIELDS, null);
  const visible = computed(() => Boolean(toValue(required)) && !scope?.readonly.value);
  const unregister = scope?.register(visible);
  if (unregister) onBeforeUnmount(unregister);
  return visible;
}
