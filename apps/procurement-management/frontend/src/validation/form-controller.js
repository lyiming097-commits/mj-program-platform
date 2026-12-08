import { nextTick } from 'vue';
import { pickerContains } from '@platform-ui/picker-dom.js';
import { createValidationState, flattenFieldErrors, validateRules, validationSignature } from '../domain/form-validation.js';
import { adaptField } from './field-adapter.js';

const controllers = new WeakMap();
const fieldSelector = '[data-pm-validation-field],input:not([type=hidden]),select,textarea,[role=combobox],.platform-date-picker-control';
const scopeSelector = '[data-pm-validation]';

export function createFormController(root, options = {}) {
  const fields = new Map(), state = createValidationState();
  const sources = new WeakMap();
  const serverAssignments = new Map(), pendingServerKeys = new Set(), registeredIds = new Set();
  let serverSignature = '', serverFocusQueued = false, serverRevision = 0;
  let config = options, queued = false, disposed = false, identity = config.identity, action, summary;
  const listeners = [], timers = new Set();
  const listen = (type, listener, capture = true) => { root.addEventListener(type, listener, capture); listeners.push([type, listener, capture]); };
  if (root.tagName === 'FORM') root.noValidate = true;
  function owned(element) { return element.closest(scopeSelector) === root; }
  function sync() {
    if (disposed) return;
    for (const element of root.querySelectorAll(fieldSelector)) {
      if (!owned(element)) continue;
      // A field directive owns its complete composite control; skip its internal search input.
      const explicit = element.closest('[data-pm-validation-field]');
      if (explicit && explicit !== element) continue;
      if (element.matches('[role=combobox]') && element.querySelector('input')) continue;
      if (!fields.has(element)) fields.set(element, adaptField(element));
    }
    for (const [element, field] of fields) if (!root.contains(element) || !owned(element)) {
      field.destroy(); fields.delete(element);
    }
    const errors = flattenFieldErrors(config.errors || {});
    const nextServerSignature = JSON.stringify(errors);
    const serverChanged = serverSignature !== nextServerSignature;
    if (serverChanged) {
      serverSignature = nextServerSignature; serverRevision++; serverAssignments.clear(); pendingServerKeys.clear(); Object.keys(errors).forEach(key => pendingServerKeys.add(key));
      for (const field of fields.values()) if (errors[field.key()]) serverAssignments.set(field.id, {
        message: errors[field.key()], signature: validationSignature(field.value()),
      });
      for (const field of fields.values()) if (errors[field.key()]) pendingServerKeys.delete(field.key());
    }
    const activeIds = new Set([...fields.values()].map(field => field.id));
    for (const id of registeredIds) if (!activeIds.has(id)) { state.forget(id); registeredIds.delete(id); }
    activeIds.forEach(id => registeredIds.add(id));
    const rules = typeof config.rules === 'function' ? config.rules(action) : config.rules || [];
    const ruleErrors = validateRules(rules);
    for (const field of fields.values()) {
      const previous = sources.get(field.element);
      const rowIdentity = field.binding().identity;
      const key = field.key();
      if (pendingServerKeys.has(key)) { serverAssignments.set(field.id,{message:errors[key],signature:validationSignature(field.value())}); pendingServerKeys.delete(key); }
      const assigned = serverAssignments.get(field.id);
      if(assigned && assigned.signature !== validationSignature(field.value()))serverAssignments.delete(field.id);
      const supplied = (assigned && assigned.signature === validationSignature(field.value()) ? assigned.message : '') || field.externalError();
      if (config.only && !config.only(key, action)) { field.render(''); continue; }
      const signature = validationSignature(field.value());
      const source = previous?.message === supplied && previous.rowIdentity === rowIdentity && previous.serverRevision === serverRevision ? previous : { message: supplied, signature, rowIdentity, serverRevision, cleared:false };
      sources.set(field.element, source);
      if(source.signature !== signature)source.cleared=true;
      const stale = Boolean(supplied && source.cleared);
      const serverMessage = stale ? '' : supplied;
      const rule = rules.find(item => item.key === key && item.applicable !== false);
      field.setRule(rule);
      field.render(state.check(field.id, serverMessage || ruleErrors[key] || field.error(), { server: Boolean(serverMessage) }), { suppressExternal: stale, required: rule?.required });
    }
    if (config.focusServerErrors !== false && serverChanged && Object.keys(errors).length && !serverFocusQueued) {
      serverFocusQueued = true;
      nextTick(() => { serverFocusQueued = false; if (!disposed) void focusFirst(errors); });
    }
    if (state.submitted) {
      const invalid = Object.keys(ruleErrors).length || [...fields.values()].some(field => (!config.only || config.only(field.key(), action)) && state.error(field.id));
      if (invalid && !summary && config.summary !== false) {
        summary = document.createElement('p'); summary.className = 'pm-validation-summary pm-form-error'; summary.setAttribute('role', 'alert');
        root.prepend(summary);
      }
      if (invalid && summary) summary.textContent = `请补全标红的信息后重试。${Object.values(ruleErrors)[0] || ''}`;
      else { summary?.remove(); summary = null; }
    }
  }
  function schedule() {
    if (queued || disposed) return;
    queued = true;
    nextTick(() => { queued = false; sync(); });
  }
  function fieldFor(target) { return [...fields.values()].reverse().find(field => pickerContains(field.element, target)); }
  async function focusFirst(errors = {}) {
    const key = Object.keys(errors)[0];
    if (key && config.reveal) await config.reveal(key);
    await nextTick(); sync();
    state.submit([...fields.values()].filter(field => errors[field.key()]).map(field => field.id)); sync();
    const candidates = [...fields.values()].filter(item => state.error(item.id) || item.control()?.getAttribute('aria-invalid') === 'true');
    const matching = candidates.filter(item => item.key() === key);
    // Responsive variants can share a draft path. Focus the currently rendered control.
    const field = matching.find(item => item.element.getClientRects().length) || matching[0]
      || candidates.find(item => item.element.getClientRects().length) || candidates[0];
    if (!field) return;
    field.element.dispatchEvent(new CustomEvent('pm-validation-reveal', { bubbles: true }));
    for (let parent = field.element.parentElement; parent && parent !== root; parent = parent.parentElement) if (parent.tagName === 'DETAILS') parent.open = true;
    await nextTick();
    field.control()?.focus({ preventScroll: true });
    field.control()?.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' });
  }
  function validate({ focus = true, action: nextAction = config.action, only } = {}) {
    action = nextAction;
    const applies = key => (!config.only || config.only(key, action)) && (!only || only(key));
    sync(); state.submit((only || config.only) ? [...fields.values()].filter(field => applies(field.key())).map(field => field.id) : undefined); sync();
    const rules = typeof config.rules === 'function' ? config.rules(action) : config.rules || [];
    const errors = validateRules(rules.filter(rule => applies(rule.key)));
    for (const field of fields.values()) if (applies(field.key()) && state.error(field.id)) errors[field.key() || field.id] = state.error(field.id);
    if (Object.keys(errors).length) { if (focus) void focusFirst(errors); return false; }
    return true;
  }
  function guard(event) {
    if (!owned(event.target)) return;
    if (event.type === 'click') {
      const button = event.target.closest('[data-validation-submit]');
      if (!button || button.disabled || button.getAttribute('aria-disabled') === 'true') return;
    }
    if (config.validateOnSubmit === false) return;
    const nextAction = event.target.closest('[data-validation-submit]')?.dataset.validationSubmit || event.submitter?.dataset.validationSubmit || config.action;
    if (config.disabled || !validate({ action: nextAction })) { event.preventDefault(); event.stopImmediatePropagation(); }
  }
  listen('submit', guard);
  listen('click', guard);
  const onFocusOut = event => {
    const field = fieldFor(event.target);
    if (!field || pickerContains(field.element, event.relatedTarget)) return;
    const blurId=field.id;
    const timer = setTimeout(() => {
      timers.delete(timer);
      if (disposed || field.id!==blurId || !root.contains(field.element) || pickerContains(field.element, document.activeElement)) return;
      state.check(field.id, field.error(), { touch: true }); sync();
    }, 0); timers.add(timer);
  };
  document.addEventListener('focusout', onFocusOut, true);
  listen('input', schedule); listen('change', schedule); listen('pm-validation-update', schedule);
  // Selectors/date pickers emit model changes instead of native change events.
  const observer = new MutationObserver(records => {
    if (records.some(record => record.type === 'childList' && [...record.addedNodes, ...record.removedNodes].some(node => node.nodeType === 1 && !node.matches('.pm-validation-message,.pm-validation-required'))
      || record.type === 'attributes')) schedule();
  });
  observer.observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ['required', 'disabled', 'data-value', 'aria-required', 'data-validation-required', 'data-validation-error'] });
  const reset = () => { state.reset(); summary?.remove(); summary = null; schedule(); };
  const api = { validate, focusFirst, reset };
  controllers.set(root, api); config.gate?.attach(api); sync();
  return {
    update(value = {}) { if (config.gate !== value.gate) { config.gate?.detach(api); value.gate?.attach(api); } config = value; if (identity !== config.identity) { identity = config.identity; state.reset(); serverAssignments.clear(); serverSignature = ''; summary?.remove(); summary = null; } schedule(); },
    validate, focusFirst,
    destroy() { disposed = true; config.gate?.detach(api); observer.disconnect(); document.removeEventListener('focusout', onFocusOut, true); timers.forEach(clearTimeout); listeners.forEach(args => root.removeEventListener(...args)); fields.forEach(field => field.destroy()); summary?.remove(); controllers.delete(root); },
  };
}

export function validateForm(root, options) { return controllers.get(root)?.validate(options) ?? true; }
