// Keep the format algorithm aligned with backend customer_registry.valid_credit_no.
// Advisory only: never include this in customerRegistryErrors or save blocking.
const CREDIT_ALPHABET = '0123456789ABCDEFGHJKLMNPQRTUWXY';
const CREDIT_WEIGHTS = [1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28];

export function customerCreditWarning(value) {
  const code = String(value || '').trim().toUpperCase();
  if (!code) return '';
  const valid = code.length === 18 && [...code].every(char => CREDIT_ALPHABET.includes(char))
    && CREDIT_ALPHABET[(31 - CREDIT_WEIGHTS.reduce((sum, weight, index) => sum + CREDIT_ALPHABET.indexOf(code[index]) * weight, 0) % 31) % 31] === code[17];
  return valid ? '' : '统一社会信用代码校验未通过，请核对；不影响保存，客户仍为未核验状态。';
}

export function customerRegistryErrors(profile, savedProfile, customerName, savedName) {
  const errors = {};
  const source = profile ? profile.source : 'registry';
  const name = String(customerName || '').trim();
  if (!['registry', 'manual'].includes(source)) errors.source = '请选择客户类型';
  if (!name) errors.name = '请填写客户名称';
  else if (source === 'registry' && !profile?.selectionToken) {
    const unchanged = savedProfile?.revision > 0
      && profile.revision === savedProfile.revision
      && name === String(savedName || '').trim()
      && ['source', 'creditNo'].every(key => (
        String(profile[key] || '').trim() === String(savedProfile[key] || '').trim()
      ));
    if (!unchanged) errors.name = '请查询并选择工商客户';
  }
  return errors;
}
