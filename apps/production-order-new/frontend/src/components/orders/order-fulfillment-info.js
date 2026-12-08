// The old percentage remains a source for the initial sentence only. Once the
// user edits it, manualTerm (including an intentionally empty value) owns it.
export function paymentTermText(payment = {}, amount = 0) {
  if (payment.mode === 'manual') return String(payment.manualTerm ?? '');
  const raw = payment.advancePercent;
  const percent = Math.min(100, Math.max(0, Number(raw === '' || raw == null ? 30 : raw) || 0));
  const total = Math.max(0, Number(amount) || 0);
  const advance = Math.round(total * percent) / 100;
  const money = value => value.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return `根据双方约定，合同签订后3个工作日内，甲方支付合同总额的${percent}%货款${total ? `，即${money(advance)}元` : ''}，剩余${100 - percent}%的货款${total ? `${money(total - advance)}元` : ''}在发货前一次性付清。`;
}

export function hasSectionText(details = {}, key) {
  return Object.hasOwn(details.sectionOverrides || {}, key);
}
