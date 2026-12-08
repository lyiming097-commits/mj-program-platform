import { EXPENSE_CATEGORIES } from "../data/expenseSeed.js";

const CATEGORY_COLORS = [
  "#2563eb", "#0f766e", "#d97706", "#0891b2", "#7c3aed", "#be123c", "#65a30d",
  "#4f46e5", "#64748b", "#0284c7", "#a16207", "#059669", "#c026d3",
];
const defaultColors = new Map(EXPENSE_CATEGORIES.map((name, index) => [name, CATEGORY_COLORS[index]]));

export function expenseCategoryColor(name) {
  if (defaultColors.has(name)) return defaultColors.get(name);
  const hash = [...String(name)].reduce((value, char) => (value * 31 + char.codePointAt(0)) >>> 0, 0);
  return `hsl(${hash % 360} 55% 43%)`;
}

function cents(value) {
  const amount = Number(value);
  return Number.isFinite(amount) && amount > 0 ? Math.round(amount * 100) : 0;
}

export function buildExpenseRanking(claims, scope) {
  const groups = new Map();
  const categoryTotals = new Map();
  for (const claim of claims) {
    const label = scope === "company" ? claim.department || "未设置部门" : claim.applicant || "未填写申请人";
    const key = scope === "company" ? label : claim.applicantId || label;
    const row = groups.get(key) || { key, label, amount: 0, count: 0, categories: new Map() };
    row.amount += cents(claim.amount);
    row.count += 1;
    const items = claim.items?.length ? claim.items : [{ category: "其他", amount: claim.amount }];
    for (const item of items) {
      const amount = cents(item.amount);
      if (!amount) continue;
      const name = item.category || "其他";
      row.categories.set(name, (row.categories.get(name) || 0) + amount);
      categoryTotals.set(name, (categoryTotals.get(name) || 0) + amount);
    }
    groups.set(key, row);
  }
  const categories = [...categoryTotals].sort((left, right) => right[1] - left[1] || left[0].localeCompare(right[0], "zh-CN"))
    .map(([name, amount]) => ({ name, amount: amount / 100, color: expenseCategoryColor(name) }));
  if (scope === "personal") return { rows: [], categories };
  const maximum = Math.max(...[...groups.values()].map((row) => row.amount), 1);
  const rows = [...groups.values()].sort((left, right) => right.amount - left.amount).map((row) => {
    const categoryTotal = [...row.categories.values()].reduce((total, amount) => total + amount, 0);
    return {
      key: row.key,
      label: row.label,
      amount: row.amount / 100,
      count: row.count,
      percent: row.amount / maximum * 100,
      segments: categories.filter(({ name }) => row.categories.has(name)).map(({ name, color }) => ({
        name, color, amount: row.categories.get(name) / 100,
        percent: categoryTotal ? row.categories.get(name) / categoryTotal * 100 : 0,
      })),
    };
  });
  return { rows, categories };
}
