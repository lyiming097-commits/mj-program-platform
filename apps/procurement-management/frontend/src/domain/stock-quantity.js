// Display only. Decimal strings stay exact, including values beyond Number's precision.
export function formatDecimal(value, empty = '—', { grouped = false, shift = 0 } = {}) {
  const source = String(value ?? '').trim();
  const match = (typeof value === 'number'
    ? /^([+-]?)(\d+)(?:\.(\d+))?(?:e([+-]?\d+))?$/i
    : /^([+-]?)(\d+)(?:\.(\d+))?$/).exec(source);
  if (!match) return empty;
  const digits = match[2] + (match[3] || '');
  const point = match[2].length + Number(match[4] || 0) + shift;
  const integer = (point <= 0 ? '0' : digits.slice(0, point).padEnd(point, '0')).replace(/^0+(?=\d)/, '');
  const fraction = (point <= 0 ? '0'.repeat(-point) + digits : digits.slice(point)).replace(/0+$/, '');
  const sign = match[1] === '-' && (integer !== '0' || fraction) ? '-' : '';
  const whole = grouped ? integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',') : integer;
  return `${sign}${whole}${fraction ? `.${fraction}` : ''}`;
}

export const formatStockQuantity = formatDecimal;
export const formatRatioPercent = value => {
  const percent = formatDecimal(value, '', { shift: 2 });
  return percent === '' ? '—' : `${percent}%`;
};
