const PRODUCT_AUTO_PRICE_RULES = [
  ["a0Auto", "bomPrice", "a0Factor"],
  ["a1Auto", "a0Auto", "a1Factor"],
  ["salespersonAuto", "a1Approved", "salespersonFactor"],
  ["dealerAuto", "salespersonAuto", "dealerFactor"],
  ["budgetAuto", "dealerAuto", "budgetFactor"],
  ["marketAuto", "budgetAuto", "marketFactor"],
];

export const isCooperativeEquipment = productDomain => String(productDomain || '').trim() === '合作设备';

export function productPriceFactorDefaults(factors = {}, productDomain = '') {
  return { ...factors, ...(isCooperativeEquipment(productDomain) ? { a0Factor: 1 } : {}) };
}

function finiteNumber(value) {
  if (value === null || value === undefined || value === "" || typeof value === "boolean") return null;
  const raw = String(value).replace(/,/g, "").trim();
  if (!raw) return null;
  const number = Number(raw);
  return Number.isFinite(number) ? number : null;
}

export function calculateProductGrossMarginRate(priceInfo = {}) {
  const source = priceInfo && typeof priceInfo === "object" ? priceInfo : {};
  const bomPrice = finiteNumber(source.bomPrice);
  const a1Approved = finiteNumber(source.a1Approved);
  if (bomPrice === null || a1Approved === null || a1Approved === 0) return null;
  return 1 - (bomPrice / a1Approved);
}

export function formatProductGrossMarginRate(priceInfo = {}) {
  const rate = calculateProductGrossMarginRate(priceInfo);
  if (rate === null) return "";
  const percentage = rate * 100;
  const normalized = Math.abs(percentage) < 0.005 ? 0 : percentage;
  return `${normalized.toFixed(2)}%`;
}

function roundPrice(value) {
  return Number((value + Number.EPSILON).toFixed(2));
}

function roundAutomaticPrice(value) {
  if (value < 10) return roundPrice(value);
  let step = 1;
  if (value >= 10000) step = 1000;
  else if (value >= 1000) step = 100;
  else if (value >= 100) step = 10;
  const scaled = value / step;
  const floatingPointTolerance = Number.EPSILON * Math.max(1, Math.abs(scaled)) * 8;
  return Math.ceil(scaled - floatingPointTolerance) * step;
}

export function calculateProductAutoPrices(priceInfo = {}, options = {}) {
  const source = priceInfo && typeof priceInfo === "object" ? priceInfo : {};
  const cooperativeBom = isCooperativeEquipment(options?.productDomain) && finiteNumber(source.bomPrice) !== null;
  const visible = typeof options?.visible === 'function' ? options.visible : () => true;
  const fallbackAutomaticKeys = options?.fallbackAutomaticKeys instanceof Set
    ? options.fallbackAutomaticKeys
    : new Set();
  const result = Object.fromEntries(PRODUCT_AUTO_PRICE_RULES.map(([automaticKey]) => [automaticKey, ""]));
  for (const [automaticKey, sourceKey, factorKey] of PRODUCT_AUTO_PRICE_RULES) {
    if (automaticKey === "a0Auto") {
      if (isCooperativeEquipment(options?.productDomain) && (!visible('bomPrice') || (cooperativeBom && !visible('a0Factor')))) {
        result[automaticKey] = source[automaticKey] ?? '';
        continue;
      }
    }
    const amount = finiteNumber(Object.hasOwn(result, sourceKey) ? result[sourceKey] : source[sourceKey]);
    const factor = finiteNumber(source[factorKey]);
    if (amount !== null && factor !== null && factor !== 0) {
      result[automaticKey] = automaticKey === 'a0Auto' && cooperativeBom && factor === 1
        ? amount : roundAutomaticPrice(amount / factor);
    } else if (fallbackAutomaticKeys.has(automaticKey)) {
      result[automaticKey] = source[automaticKey] ?? "";
    }
  }
  return result;
}

export { PRODUCT_AUTO_PRICE_RULES };
