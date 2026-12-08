// Warehouse quantities are decimal(20, 6). Keep their sum out of binary floats.
const SCALE = 1_000_000n;

export function quantityUnits(value = "0") {
  const text = String(value ?? "0").trim();
  const match = /^(-?)(\d+)(?:\.(\d{0,6}))?$/.exec(text);
  if (!match) throw new Error(`无效数量：${text}`);
  return (match[1] ? -1n : 1n) * (BigInt(match[2]) * SCALE + BigInt((match[3] || "").padEnd(6, "0")));
}

export function quantityText(value) {
  const negative = value < 0n;
  const absolute = negative ? -value : value;
  const fraction = String(absolute % SCALE).padStart(6, "0").replace(/0+$/, "");
  return `${negative ? "-" : ""}${absolute / SCALE}${fraction ? `.${fraction}` : ""}`;
}

export function sumQuantities(values) {
  return quantityText(values.reduce((sum, value) => sum + quantityUnits(value), 0n));
}

export function quantityGroups(lines = [], value = line => line.quantity) {
  const groups = new Map();
  for (const line of lines) {
    const unit = String(line.unit || "").trim() || "未标注单位";
    groups.set(unit, (groups.get(unit) || 0n) + quantityUnits(value(line) ?? "0"));
  }
  return [...groups].map(([unit, quantity]) => ({unit, quantity: quantityText(quantity)}));
}

export function formatQuantity(value) {
  const text = quantityText(quantityUnits(value));
  const [whole, fraction] = text.split(".");
  return `${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",")}${fraction ? `.${fraction}` : ""}`;
}

export function describeQuantities(lines = [], value) {
  const groups = quantityGroups(lines, value);
  return groups.length ? groups.map(row => `${formatQuantity(row.quantity)} ${row.unit}`).join(" / ") : "0";
}
