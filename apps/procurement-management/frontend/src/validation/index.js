import { createFormController } from './form-controller.js';
import { fieldBindings } from './field-adapter.js';

const scopes = new WeakMap();
export const formValidation = {
  beforeMount(element) { element.setAttribute('data-pm-validation', ''); if (element.tagName === 'FORM') element.noValidate = true; },
  mounted(element, binding) { scopes.set(element, createFormController(element, binding.value)); },
  updated(element, binding) { scopes.get(element)?.update(binding.value); },
  beforeUnmount(element) { scopes.get(element)?.destroy(); scopes.delete(element); },
};
export const validationField = {
  beforeMount(element, binding) { element.setAttribute('data-pm-validation-field', ''); fieldBindings.set(element, binding.value || {}); },
  updated(element, binding) {
    fieldBindings.set(element, binding.value || {});
    element.dispatchEvent(new Event('pm-validation-update', { bubbles: true }));
  },
  unmounted(element) { fieldBindings.delete(element); },
};
export default {
  install(app) { app.directive('form-validation', formValidation); app.directive('validation-field', validationField); },
};
