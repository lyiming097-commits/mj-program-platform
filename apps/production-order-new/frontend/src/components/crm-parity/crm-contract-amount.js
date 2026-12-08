export function hasManualContractAmount(details = {}) {
  return Object.prototype.hasOwnProperty.call(details, 'contractAmountOverride');
}

export function contractAmountError(details = {}) {
  if (!hasManualContractAmount(details)) return '';
  const raw = String(details.contractAmountOverride ?? '').trim();
  if (!raw) return '请填写合同金额';
  if (!/^(?:\d+(?:\.\d{0,2})?|\.\d{1,2})$/.test(raw)) return '合同金额须为非负数，最多两位小数';
  const [whole, fraction = ''] = raw.split('.');
  if (BigInt(`${whole || '0'}${fraction.padEnd(2, '0')}`) > 9999999999999999n) return '合同金额超出允许范围';
  return '';
}

export function initialOpportunityContractAmount(opportunity = {}) {
  // CRM's totalAmount is the whole project budget, not our contract amount.
  const value = opportunity.ourAmount;
  if (value === null || value === undefined || typeof value === 'boolean') return null;
  const amount = String(value).trim();
  if (contractAmountError({ contractAmountOverride: amount })) return null;
  return Number(amount).toFixed(2);
}

export function effectiveContractAmount(details = {}) {
  if (hasManualContractAmount(details)) {
    return contractAmountError(details) ? 0 : Number(details.contractAmountOverride);
  }
  return Number((details.productLines || []).reduce((sum, line) => (
    sum + (Number(line?.salePrice) || 0) * (Number(line?.quantity) || 0)
  ), 0).toFixed(2));
}
