/**
 * Contract auxiliary-fee calculations shared by the new-order and contract
 * workspaces.  The calculator is intentionally pure: settings are inputs and
 * the returned estimate is copied into the contract fee's budgetDetail so a
 * saved contract keeps the exact values/formula that were used at that time.
 */

export const CONTRACT_FEE_NAMES = [
  "运输费用",
  "卸货费用",
  "搬楼费用",
  "安装费用",
  "上门调试费用",
];

export const CONTRACT_FEE_MODES = {
  transport: "运输费用",
  unload: "卸货费用",
  stairs: "搬楼费用",
  install: "安装费用",
  debug: "上门调试费用",
};

export const FALLBACK_CONTRACT_FEE_DEFAULTS = {
  transportKmPrice: 4.5,
  unloadUnitPrice: 120,
  stairsUnitPrice: 180,
  installUnitPrice: 30,
  debugUnitPrice: 20,
  debugTravelFee: 0,
};

function finiteNumber(value, fallback = 0) {
  if (value === "" || value === null || value === undefined) return fallback;
  const number = Number(value);
  return Number.isFinite(number) ? number : fallback;
}

function nonNegativeNumber(value, fallback = 0) {
  return Math.max(0, finiteNumber(value, fallback));
}

function round(value, digits = 2) {
  const factor = 10 ** digits;
  return Math.round((finiteNumber(value) + Number.EPSILON) * factor) / factor;
}

function numberText(value, digits = 2) {
  const number = round(value, digits);
  return number.toLocaleString("zh-CN", { maximumFractionDigits: digits });
}

function moneyText(value) {
  return `¥${numberText(value, 2)}`;
}

function objectValue(source, keys = []) {
  if (!source || typeof source !== "object") return undefined;
  for (const key of keys) {
    const value = source[key];
    if (value !== undefined && value !== null && value !== "") return value;
  }
  return undefined;
}

export function feeMode(name) {
  const text = String(name || "").trim();
  if (text === "运输费用") return "transport";
  if (text === "卸货费用") return "unload";
  if (text === "搬楼费用" || text === "搬运费用") return "stairs";
  if (text === "安装费用") return "install";
  if (text === "上门调试费用" || text === "调试费用") return "debug";
  return "manual";
}

export function feeDefaultKey(mode) {
  return {
    transport: "transportKmPrice",
    unload: "unloadUnitPrice",
    stairs: "stairsUnitPrice",
    install: "installUnitPrice",
    debug: "debugUnitPrice",
  }[mode] || "";
}

export function normalizedFeeDefaults(value = {}) {
  const source = value && typeof value === "object" ? value : {};
  return Object.fromEntries(Object.entries(FALLBACK_CONTRACT_FEE_DEFAULTS).map(([key, fallback]) => [
    key,
    nonNegativeNumber(source[key], fallback),
  ]));
}

export function productSnapshots(line = {}) {
  const custom = line.customRequirements && typeof line.customRequirements === "object"
    ? line.customRequirements
    : {};
  return [
    line,
    custom,
    custom.catalogSnapshot,
    custom.crmSolutionProduct,
    custom.crmProjectProduct,
    custom.crmProductSnapshot,
    custom.crmProduct,
    custom.productCatalogProduct,
    custom.catalog,
  ].filter((item) => item && typeof item === "object");
}

export function productName(line = {}) {
  return String(objectValue(line, ["productName", "name"]) || "").trim();
}

export function productQuantity(line = {}) {
  return nonNegativeNumber(objectValue(line, ["quantity", "orderedQuantity"]), 0);
}

export function productUnit(line = {}) {
  return String(objectValue(line, ["unit", "quantityUnit"]) || "件").trim() || "件";
}

export function productMetric(line, key) {
  for (const source of productSnapshots(line)) {
    const value = objectValue(source, [key, key === "volume" ? "packageVolume" : "packageWeight"]);
    if (value !== undefined) {
      const number = Number(value);
      if (Number.isFinite(number) && number >= 0) return number;
    }
  }
  return null;
}

function matchingProductDefaults(name, defaults) {
  if (!defaults || typeof defaults !== "object") return {};
  const term = String(name || "").trim();
  if (!term) return {};
  if (defaults[term] && typeof defaults[term] === "object") return defaults[term];
  const normalized = term.toLocaleLowerCase();
  const entry = Object.entries(defaults).find(([key, value]) => (
    value && typeof value === "object"
      && (String(key).trim().toLocaleLowerCase() === normalized
        || String(key).includes(term)
        || term.includes(String(key)))
  ));
  return entry?.[1] || {};
}

export function productServiceUnit(line, key, globalDefaults = {}, serviceDefaults = {}, estimateTemp = {}) {
  const temp = estimateTemp && typeof estimateTemp === "object" ? estimateTemp : {};
  const tempValue = temp[key];
  if (tempValue !== "" && tempValue !== null && tempValue !== undefined && Number.isFinite(Number(tempValue))) {
    return { value: nonNegativeNumber(tempValue), source: "当前订单临时记录", sourceType: "temporary", missing: false };
  }
  for (const source of productSnapshots(line)) {
    const value = objectValue(source, [key, key === "installUnitPrice" ? "installationUnitPrice" : "onsiteDebugUnitPrice", key === "installUnitPrice" ? "installPrice" : "debugPrice"]);
    if (value !== undefined && Number.isFinite(Number(value)) && Number(value) >= 0) {
      return { value: Number(value), source: productName(line) || "产品资料", sourceType: "product", missing: false };
    }
  }
  const configured = matchingProductDefaults(productName(line), serviceDefaults);
  if (configured && configured[key] !== undefined && configured[key] !== "" && Number.isFinite(Number(configured[key]))) {
    return { value: nonNegativeNumber(configured[key]), source: "产品服务单价设置", sourceType: "settings-product", missing: false };
  }
  const fallback = globalDefaults?.[key];
  if (fallback !== undefined && fallback !== "" && Number.isFinite(Number(fallback))) {
    return { value: nonNegativeNumber(fallback), source: "合同费用预算设置", sourceType: "settings", missing: false };
  }
  return { value: 0, source: "", sourceType: "", missing: true };
}

function lineIdentity(line, index) {
  return String(line?.id || line?.productNo || line?.productCode || `line-${index + 1}`);
}

function estimateTempForLine(estimate, line, index) {
  const temp = estimate?.temp && typeof estimate.temp === "object" ? estimate.temp : {};
  return temp[lineIdentity(line, index)] || temp[String(line?.productNo || "")] || {};
}

function readLineVolume(line, temp) {
  if (temp.volume !== undefined && temp.volume !== "" && Number.isFinite(Number(temp.volume))) return nonNegativeNumber(temp.volume);
  return nonNegativeNumber(productMetric(line, "volume"), 0);
}

function readLineWeight(line, temp) {
  if (temp.weight !== undefined && temp.weight !== "" && Number.isFinite(Number(temp.weight))) return nonNegativeNumber(temp.weight);
  return nonNegativeNumber(productMetric(line, "weight"), 0);
}

export function calculateContractFee({
  fee = {},
  lines = [],
  estimate = {},
  defaults = {},
  productServiceDefaults = {},
  deliveryInfo = {},
} = {}) {
  const mode = feeMode(fee.name);
  const normalizedDefaults = normalizedFeeDefaults(defaults);
  const sourceEstimate = estimate && typeof estimate === "object" ? estimate : {};
  const rows = (Array.isArray(lines) ? lines : []).map((line, index) => {
    const temp = estimateTempForLine(sourceEstimate, line, index);
    const quantity = productQuantity(line);
    const volume = readLineVolume(line, temp);
    const weight = readLineWeight(line, temp);
    const serviceKey = mode === "debug" ? "debugUnitPrice" : "installUnitPrice";
    const service = mode === "install" || mode === "debug"
      ? productServiceUnit(line, serviceKey, normalizedDefaults, productServiceDefaults, temp)
      : { value: 0, source: "", sourceType: "", missing: false };
    return {
      line,
      lineId: lineIdentity(line, index),
      quantity,
      unit: productUnit(line),
      volume,
      weight,
      volumeSubtotal: volume * quantity,
      weightSubtotal: weight * quantity,
      serviceUnitPrice: service.value,
      serviceSubtotal: service.value * quantity,
      serviceSource: service.source,
      serviceSourceType: service.sourceType,
      missingVolume: productMetric(line, "volume") === null && temp.volume === undefined,
      missingWeight: productMetric(line, "weight") === null && temp.weight === undefined,
      missingServiceUnitPrice: service.missing,
    };
  });
  const totalVolume = rows.reduce((sum, row) => sum + row.volumeSubtotal, 0);
  const totalWeight = rows.reduce((sum, row) => sum + row.weightSubtotal, 0);
  const serviceSubtotal = rows.reduce((sum, row) => sum + row.serviceSubtotal, 0);
  const distance = nonNegativeNumber(
    sourceEstimate.distance
      ?? sourceEstimate.distanceKm
      ?? deliveryInfo.distance
      ?? deliveryInfo.distanceKm
      ?? deliveryInfo.transportDistance,
    0,
  );
  const kmPrice = nonNegativeNumber(sourceEstimate.kmPrice, normalizedDefaults.transportKmPrice);
  const unitPrice = nonNegativeNumber(
    sourceEstimate.unitPrice,
    mode === "unload" ? normalizedDefaults.unloadUnitPrice : normalizedDefaults.stairsUnitPrice,
  );
  const travelFee = nonNegativeNumber(sourceEstimate.travelFee, normalizedDefaults.debugTravelFee);
  const manualAmount = nonNegativeNumber(sourceEstimate.manualAmount, fee.amount);
  const amount = mode === "transport"
    ? distance * kmPrice
    : mode === "unload" || mode === "stairs"
      ? totalVolume * unitPrice
      : mode === "install"
        ? serviceSubtotal
        : mode === "debug"
          ? serviceSubtotal + travelFee
          : manualAmount;
  const roundedAmount = round(amount, 2);
  const serviceParts = rows
    .filter((row) => row.quantity > 0)
    .map((row) => `${numberText(row.serviceUnitPrice)}元/${row.unit} × ${numberText(row.quantity)}${row.unit} = ${moneyText(row.serviceSubtotal)}`);
  const formulaDetail = mode === "transport"
    ? `${numberText(kmPrice)}元/公里 × ${numberText(distance)}公里 = ${moneyText(roundedAmount)}`
    : mode === "unload" || mode === "stairs"
      ? `${numberText(unitPrice)}元/m³ × ${numberText(totalVolume, 3)}m³ = ${moneyText(roundedAmount)}`
      : mode === "install"
        ? serviceParts.join("；") || `安装单价 × 数量 = ${moneyText(roundedAmount)}`
        : mode === "debug"
          ? `${serviceParts.join("；") || "调试单价 × 数量"}${travelFee ? `；差旅费 ${moneyText(travelFee)}` : ""}；合计 ${moneyText(roundedAmount)}`
          : `手工输入预算金额 = ${moneyText(roundedAmount)}`;
  const temp = {};
  rows.forEach((row) => {
    temp[row.lineId] = {
      volume: row.volume,
      weight: row.weight,
      installUnitPrice: mode === "install" ? row.serviceUnitPrice : undefined,
      debugUnitPrice: mode === "debug" ? row.serviceUnitPrice : undefined,
    };
  });
  return {
    mode,
    amount: roundedAmount,
    totalVolume: round(totalVolume, 3),
    totalWeight: round(totalWeight, 2),
    serviceSubtotal: round(serviceSubtotal, 2),
    distance: round(distance, 2),
    kmPrice: round(kmPrice, 2),
    unitPrice: round(unitPrice, 2),
    travelFee: round(travelFee, 2),
    manualAmount: round(manualAmount, 2),
    rows,
    temp,
    formulaDetail,
  };
}

export function budgetDetailFromCalculation(calculation, previous = {}) {
  const prior = previous && typeof previous === "object" ? previous : {};
  return {
    ...prior,
    mode: calculation.mode,
    amount: calculation.amount,
    totalVolume: calculation.totalVolume,
    totalWeight: calculation.totalWeight,
    serviceSubtotal: calculation.serviceSubtotal,
    distance: calculation.distance,
    kmPrice: calculation.kmPrice,
    unitPrice: calculation.unitPrice,
    travelFee: calculation.travelFee,
    manualAmount: calculation.manualAmount,
    temp: calculation.temp,
    formulaDetail: calculation.formulaDetail,
    calculatedAt: new Date().toISOString(),
  };
}
