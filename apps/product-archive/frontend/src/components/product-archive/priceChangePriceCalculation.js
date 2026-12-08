import { PRODUCT_AUTO_PRICE_RULES, isCooperativeEquipment } from './productPriceCalculation.js';

function decimal(value) {
  if (value == null || typeof value === 'boolean') return null;
  const raw = String(value).replace(/,/g, '').trim();
  if (!raw || !Number.isFinite(Number(raw))) return null;
  const match = raw.match(/^([+-]?)(\d+(?:\.\d*)?|\.\d+)(?:e([+-]?\d+))?$/i);
  if (!match) return null;
  const numeric = Number(raw);
  if (!numeric) return { numerator: 0n, denominator: 1n, value: 0 };
  const [whole, fraction = ''] = match[2].split('.');
  const scale = Number(match[3] || 0) - fraction.length;
  const digits = BigInt(`${whole || '0'}${fraction}`) * (match[1] === '-' ? -1n : 1n);
  return { numerator: scale >= 0 ? digits * 10n ** BigInt(scale) : digits,
    denominator: scale < 0 ? 10n ** BigInt(-scale) : 1n, value: numeric };
}

function roundedRatio(amount, factor) {
  let numerator = amount.numerator * factor.denominator;
  let denominator = amount.denominator * factor.numerator;
  if (denominator < 0n) { numerator = -numerator; denominator = -denominator; }
  // Match the server's Decimal ROUND_HALF_UP, including negative half cents.
  if (numerator < 10n * denominator) {
    const absolute = (numerator < 0n ? -numerator : numerator) * 100n;
    const cents = absolute / denominator + (absolute % denominator * 2n >= denominator ? 1n : 0n);
    return Number(numerator < 0n ? -cents : cents) / 100;
  }
  const step = numerator >= 10000n * denominator ? 1000n
    : numerator >= 1000n * denominator ? 100n : numerator >= 100n * denominator ? 10n : 1n;
  const divisor = denominator * step;
  return Number(((numerator + divisor - 1n) / divisor) * step);
}

/** Price-flow display calculations. `visible` accepts bare price field keys. */
export function calculatePriceChangeAutoPrices(priceInfo = {}, visible = () => true, options = {}) {
  const source = priceInfo && typeof priceInfo === 'object' ? priceInfo : {};
  const cooperative = isCooperativeEquipment(options.productDomain);
  const result = Object.fromEntries(PRODUCT_AUTO_PRICE_RULES.map(([key]) => [key, '']));
  const known = new Set();
  const fallback = key => {
    result[key] = decimal(source[key])?.value ?? '';
    if (Object.hasOwn(source, key)) known.add(key);
  };
  for (const [key, sourceKey, factorKey] of PRODUCT_AUTO_PRICE_RULES) {
    const outputVisible = visible(key);
    const sourceVisible = visible(sourceKey), factorVisible = visible(factorKey);
    const sourceKnown = Object.hasOwn(result, sourceKey) ? known.has(sourceKey) : Object.hasOwn(source, sourceKey);
    const factorKnown = Object.hasOwn(source, factorKey);
    const amount = decimal(Object.hasOwn(result, sourceKey) ? result[sourceKey] : source[sourceKey]);
    const factor = decimal(source[factorKey]);
    // A known empty source or zero/empty coefficient breaks this branch even
    // if another dependency is hidden; do not revive stale server prices.
    if ((sourceKnown && !amount && (sourceVisible || Object.hasOwn(result, sourceKey)))
      || (factorVisible && factorKnown && (!factor || !factor.numerator))) {
      known.add(key); continue;
    }
    if (!outputVisible) continue;
    if (!sourceVisible || !factorVisible || !sourceKnown || !factorKnown) { fallback(key); continue; }
    result[key] = key === 'a0Auto' && cooperative && factor.value === 1
      ? amount.value : roundedRatio(amount, factor);
    known.add(key);
  }
  return result;
}
