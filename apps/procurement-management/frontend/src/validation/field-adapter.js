import { moneyUnits } from '../domain/money.js';
import { validateValue } from '../domain/form-validation.js';

export const fieldBindings = new WeakMap();
const controls = 'input:not([type=hidden]),select,textarea,[role=combobox],.platform-date-picker-control';
let sequence = 0;
const rowIds = new WeakMap();
function stableIdentity(value) {
  if (value && typeof value === 'object') {
    if (!rowIds.has(value)) rowIds.set(value, `row-${++sequence}`);
    return rowIds.get(value);
  }
  return `${typeof value}:${value}`;
}

export function adaptField(element) {
  const binding = () => fieldBindings.get(element) || {};
  const collection = () => !element.matches(controls) && Array.isArray(binding().value);
  const control = () => collection() ? element : element.matches(controls) ? element
    : element.querySelector('input[data-value],button[data-value]')
      || element.querySelector('input:not([type=hidden]),select,textarea,.platform-date-picker-control')
      || element.querySelector('[role=combobox]') || ('value' in binding() ? element : null);
  const container = element.closest('.pm-field,label,td,.settings-rule-line') || element;
  const id = `pm-validation-${++sequence}`;
  let messageNode, star, originalDescription, ruleRequired, generatedLabel;
  const externalIds = new Set();
  const generatedErrorIds = new Set();
  const label = () => binding().label || (control()?.getAttribute('aria-label') !== generatedLabel ? control()?.getAttribute('aria-label') : '')
    || container.querySelector(':scope > span:not(.pm-disabled-hint):not(.pm-required):not(.pm-validation-required),:scope > label')?.textContent?.replace(/\*/g, '').trim()
    || [...container.childNodes].find(node => node.nodeType === 3 && node.textContent.trim())?.textContent.trim() || '此项';
  const required = () => binding().required ?? ruleRequired ?? (control()?.required || control()?.getAttribute('aria-required') === 'true'
    || container.dataset.validationRequired === 'true');
  function value() {
    if ('value' in binding()) return control()?.type === 'checkbox' && required() ? binding().value || '' : binding().value;
    const input = control();
    if (input?.type === 'file') return [...input.files];
    if (input?.type === 'checkbox') return input.checked ? true : '';
    return input?.dataset.value ?? input?.value;
  }
  function error() {
    const input = control();
    if (!input || input.matches(':disabled') || input.readOnly || binding().applicable === false) return '';
    const date = ['date', 'datetime-local', 'time', 'month', 'week'].includes(input.type);
    const min = input.getAttribute('min') ?? binding().min, max = input.getAttribute('max') ?? binding().max;
    if (date && value() && min && value() < min) return `${label()}不能早于 ${min}`;
    if (date && value() && max && value() > max) return `${label()}不能晚于 ${max}`;
    const monetary = input.hasAttribute('data-money') && input.getAttribute('data-money') !== 'false';
    if (monetary && value() != null && String(value()).trim() !== '') {
      try {
        const units = moneyUnits(value(), { signed: min != null && String(min).startsWith('-'), maxIntegerDigits: /price|unitCost/i.test(binding().key || '') ? 16 : 18 });
        if (min != null && units < moneyUnits(min, { signed: true })) return `${label()}不能小于 ${min}`;
        if (max != null && units > moneyUnits(max, { signed: true })) return `${label()}不能大于 ${max}`;
      } catch (cause) { return cause.message; }
    }
    const message = validateValue(value(), { ...binding(), required: required(), label: label(), choice: input.matches('select,[data-value]'),
      min: date || monetary ? undefined : min, max: date || monetary ? undefined : max });
    if (message) return message;
    // Use existing HTML format/range constraints, without browser validation bubbles.
    const validity = input.validity;
    if (validity && !validity.valid && !validity.valueMissing) {
      if (validity.badInput || validity.typeMismatch || validity.patternMismatch) return `请填写有效的${label()}`;
      if (validity.stepMismatch) return `${label()}不符合允许的数值步长`;
      if (validity.tooLong) return `${label()}超出允许长度`;
    }
    return '';
  }
  function render(message, { suppressExternal = false, required: nextRequired } = {}) {
    ruleRequired = nextRequired;
    const input = control();
    if (!input) return;
    if ((!input.hasAttribute('aria-label') || input.getAttribute('aria-label') === generatedLabel) && label() !== '此项') {
      generatedLabel = label(); input.setAttribute('aria-label', generatedLabel);
    }
    if (required() && !star && !container.querySelector('.pm-required,.pm-validation-required,.required')) {
      star = document.createElement('span'); star.className = 'pm-validation-required'; star.textContent = ' *'; star.setAttribute('aria-hidden', 'true');
      const caption = collection() ? element.querySelector(':scope > legend') : container.querySelector(':scope > span:not(.pm-disabled-hint):not(.pm-required):not(.pm-validation-required),:scope > label');
      if (caption) caption.append(star); else if (container === element) element.insertAdjacentElement('beforebegin', star); else container.insertBefore(star, container.firstChild);
    }
    if (!required()) { star?.remove(); star = null; }
    const external = container.querySelector(':scope > .pm-field-error:not(.pm-validation-message)');
    if (external && !external.id) { external.id = `${id}-external`; generatedErrorIds.add(external); }
    if (external) external.hidden = suppressExternal;
    if(external?.id)externalIds.add(external.id);
    const externalMessage = suppressExternal ? '' : external?.textContent.trim() || container.dataset.validationError || '';
    const effective = message || externalMessage;
    element.classList.toggle('pm-validation-invalid', Boolean(effective));
    if (originalDescription === undefined) originalDescription = input.getAttribute('aria-describedby') || '';
    const descriptions = new Set((input.getAttribute('aria-describedby') || originalDescription).split(/\s+/).filter(part => part && part !== id && (!externalIds.has(part) || part === external?.id && externalMessage)));
    if (effective) {
      if (input === element && !element.matches(controls) && !element.hasAttribute('tabindex')) element.tabIndex = -1;
      input.setAttribute('aria-invalid', 'true');
      if (!externalMessage || message && message !== externalMessage) {
        if (!messageNode) {
          messageNode = document.createElement('small'); messageNode.id = id;
          messageNode.className = 'pm-field-error pm-validation-message';
          // Never insert an error inside a platform selector's managed DOM.
          const anchor = element.closest('.platform-search-select,.platform-date-picker') || element;
          anchor.insertAdjacentElement('afterend', messageNode);
        }
        if (messageNode.textContent !== effective) messageNode.textContent = effective;
        descriptions.add(id);
      } else { messageNode?.remove(); messageNode = null; if (external?.id) descriptions.add(external.id); }
    } else {
      input.removeAttribute('aria-invalid'); messageNode?.remove(); messageNode = null;
    }
    if (container.dataset.validationError && suppressExternal) container.classList.toggle('pm-field-invalid', Boolean(effective));
    if (descriptions.size) input.setAttribute('aria-describedby', [...descriptions].join(' ')); else input.removeAttribute('aria-describedby');
  }
  return { element, control, container,
    get id() { return binding().identity == null ? id : `${stableIdentity(binding().identity)}:${(binding().key || '').replace(/\.\d+(?=\.|$)/g, '')}`; },
    value, error, render, binding,
    setRule(rule) { ruleRequired = rule?.required; },
    externalError: () => container.dataset.validationError || container.querySelector(':scope > .pm-field-error:not(.pm-validation-message)')?.textContent.trim() || '',
    key: () => binding().key || element.dataset.field || inputName(control()),
    destroy() { render(''); const input = control(); if (generatedLabel && input?.getAttribute('aria-label') === generatedLabel) input.removeAttribute('aria-label'); generatedErrorIds.forEach(node => { if (node.id === `${id}-external`) node.removeAttribute('id'); }); messageNode?.remove(); star?.remove(); element.classList.remove('pm-validation-invalid'); } };
}

function inputName(input) { return input?.name || input?.getAttribute('aria-label') || ''; }
