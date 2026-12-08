// Money is transmitted as decimal strings and calculated as integer millionths.
export const MONEY_SCALE = 6;
export const MONEY_FACTOR = 1000000n;
export function moneyUnits(value, { signed = false, maxIntegerDigits = null } = {}) {
  const text = String(value ?? '').trim();
  const match = /^(-?)(\d+)(?:\.(\d+))?$/.exec(text);
  if (!match || (!signed && match[1])) throw new Error('金额须为有效数字，最多六位小数');
  const fraction = (match[3] || '').replace(/0+$/, '');
  if (fraction.length > MONEY_SCALE) throw new Error('金额最多保留六位小数');
  const units = BigInt(match[2]) * MONEY_FACTOR + BigInt(fraction.padEnd(MONEY_SCALE, '0'));
  if (maxIntegerDigits != null && units >= 10n ** BigInt(maxIntegerDigits + MONEY_SCALE)) throw new Error('金额超出允许范围');
  return match[1] ? -units : units;
}
export function unitsText(units) {
  const sign = units < 0n ? '-' : '', value = units < 0n ? -units : units;
  return `${sign}${value / MONEY_FACTOR}.${String(value % MONEY_FACTOR).padStart(MONEY_SCALE, '0')}`;
}
export const moneyText = value => unitsText(moneyUnits(value, { signed: true }));
export function isZeroMoney(value) {
  try { return moneyUnits(value) === 0n; } catch { return false; }
}
export function moneyInputText(value) {
  if (value == null || value === '') return '';
  try { return moneyText(value); } catch { return String(value); }
}
export function formatMoney(value) {
  if (value == null || value === '') return '—';
  let normalized;
  try { normalized = moneyText(value); } catch { return '—'; }
  const [whole, fraction] = normalized.split('.');
  return `${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}.${fraction}`;
}
export const sumMoney = values => unitsText(values.reduce((total, value) => total + moneyUnits(value || '0', { signed: true }), 0n));
export const subtractMoney = (a, b) => unitsText(moneyUnits(a || '0', { signed: true }) - moneyUnits(b || '0', { signed: true }));
export const compareMoney = (a, b) => { const x = moneyUnits(a), y = moneyUnits(b); return x < y ? -1 : x > y ? 1 : 0; };
export function multiplyMoney(quantity, price) {
  const q = moneyUnits(quantity), p = moneyUnits(price);
  return unitsText((q * p + MONEY_FACTOR / 2n) / MONEY_FACTOR);
}
export function allocateMoney(amount, weights) {
  const total = moneyUnits(amount), values = weights.map(value => moneyUnits(value || '0'));
  if (!values.length || total <= 0n) throw new Error('请先添加付款明细，并填写大于零的金额');
  if (!values.some(value => value > 0n)) values.fill(1n);
  const denominator = values.reduce((sum, value) => sum + value, 0n);
  const parts = values.map(value => total * value / denominator);
  let remaining = total - parts.reduce((sum, value) => sum + value, 0n);
  const order = values.map((value, index) => ({ index, remainder: total * value % denominator }))
    .sort((a, b) => a.remainder === b.remainder ? a.index - b.index : a.remainder > b.remainder ? -1 : 1);
  for (const { index } of order) { if (!remaining) break; parts[index]++; remaining--; }
  return parts.map(unitsText);
}

export function invoiceAmounts(total, rate) {
  const amount = moneyUnits(total || '0'), denominator = 100n * MONEY_FACTOR + moneyUnits(rate || '0');
  const numerator = amount * 100n * MONEY_FACTOR;
  const base = (numerator + denominator / 2n) / denominator;
  return { base: unitsText(base), amount: unitsText(amount - base) };
}

export const positiveMoney = value => unitsText(moneyUnits(value || '0', { signed: true }) > 0n ? moneyUnits(value, { signed: true }) : 0n);
export const minMoney = (a, b) => compareMoney(a || '0', b || '0') <= 0 ? moneyText(a || '0') : moneyText(b || '0');
export const absoluteMoney = value => { const units = moneyUnits(value, { signed: true }); return unitsText(units < 0n ? -units : units); };
