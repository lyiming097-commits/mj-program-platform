import { moneyUnits } from './money.js';
/** Action rules operate on draft values, independently of rendered tabs. */
export const isEmpty = value => value == null || (typeof value === 'string' && !value.trim()) || (Array.isArray(value) && !value.length);

const fileIds = new WeakMap();
let fileSequence = 0;
/** File bytes are not serialized; replacing even an identical upload clears its old server error. */
export function validationSignature(value) {
  return JSON.stringify(value, (_key, item) => {
    if (typeof Blob === 'undefined' || !(item instanceof Blob)) return item;
    if (!fileIds.has(item)) fileIds.set(item, ++fileSequence);
    return { fileId: fileIds.get(item), name: item.name, size: item.size, type: item.type, lastModified: item.lastModified };
  });
}

export function validateValue(value, rule = {}) {
  if (rule.applicable === false) return '';
  if (rule.error) return rule.error;
  const label = rule.label || '此项';
  if (rule.required && isEmpty(value)) return rule.message || `请${rule.choice ? '选择' : '填写'}${label}`;
  if (isEmpty(value)) return '';
  const monetary = rule.money || /(?:amount|price|freight|discount|unitCost)$/i.test(rule.key || '');
  if (monetary) {
    try {
      const units = moneyUnits(value, { signed: rule.min != null && String(rule.min).startsWith('-'), maxIntegerDigits: /price|unitCost/i.test(rule.key || '') ? 16 : 18 });
      if (rule.min != null && units < moneyUnits(rule.min, { signed: true })) return `${label}不能小于 ${rule.min}`;
      if (rule.max != null && units > moneyUnits(rule.max, { signed: true })) return `${label}不能大于 ${rule.max}`;
    } catch (cause) { return cause.message; }
  }
  if (!monetary && rule.min != null && Number(value) < Number(rule.min)) return `${label}不能小于 ${rule.min}`;
  if (!monetary && rule.max != null && Number(value) > Number(rule.max)) return `${label}不能大于 ${rule.max}`;
  if (rule.validate) return rule.validate(value) || '';
  return '';
}

export function validateRules(rules = []) {
  return Object.fromEntries(rules.flatMap(rule => {
    const message = validateValue(rule.value, rule);
    return message ? [[rule.key, message]] : [];
  }));
}

export const errorRules = errors => Object.entries(flattenFieldErrors(errors)).map(([key, error]) => ({ key, error }));

export function serverFieldErrors(cause) {
  if (!cause) return {};
  if (cause.status && ![400, 422].includes(Number(cause.status))) return {};
  return { ...flattenFieldErrors(cause.data?.detail), ...flattenFieldErrors(cause.fields) };
}

export function flattenFieldErrors(value, prefix = '', result = {}) {
  if (Array.isArray(value) && value.every(item => typeof item === 'string')) {
    if (prefix) result[prefix] = value.join('；');
  } else if (value && typeof value === 'object') {
    for (const [key, item] of Object.entries(value)) flattenFieldErrors(item, prefix ? `${prefix}.${key}` : key, result);
  } else if (value != null && prefix) result[prefix] = String(value);
  return result;
}

/** State is keyed by field identity, not by a mutable row's visual index. */
export function createValidationState() {
  let submitted = false;
  const touched = new Set(), failures = new Map();
  return {
    get submitted() { return submitted; },
    error(id) { return failures.get(id) || ''; },
    check(id, message, { touch = false, server = false } = {}) {
      if (touch) touched.add(id);
      if (submitted || touched.has(id) || server || failures.has(id)) {
        if (message) failures.set(id, message); else failures.delete(id);
      }
      return failures.get(id) || '';
    },
    submit(ids) { if (ids) ids.forEach(id => touched.add(id)); else submitted = true; },
    forget(id) { touched.delete(id); failures.delete(id); },
    reset() { submitted = false; touched.clear(); failures.clear(); },
  };
}
