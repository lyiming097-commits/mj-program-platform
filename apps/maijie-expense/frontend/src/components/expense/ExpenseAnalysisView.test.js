import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import vue from "@vitejs/plugin-vue";
import { createServer } from "vite";
import { createSSRApp } from "vue";
import { renderToString } from "vue/server-renderer";
import { buildExpenseRanking } from "../../utils/expenseRanking.js";
import { formatCurrency } from "../../utils/formatters.js";

const categories = ["办公费", "交通费", "差旅费", "餐费", "住宿费", "业务招待费", "自驾油费补贴", "通讯费"];
const today = new Date();
const date = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
const claims = categories.map((category, index) => ({
  applicantId: "one", applicant: "测试成员", department: "产品部", status: "completed", date,
  amount: 800 - index * 100,
  items: [{ category, amount: 800 - index * 100 }],
}));
let server;
let component;

before(async () => {
  server = await createServer({
    configFile: false,
    root: fileURLToPath(new URL("../../../", import.meta.url)),
    plugins: [vue()],
    resolve: { alias: { "@": fileURLToPath(new URL("../../", import.meta.url)) } },
    optimizeDeps: { noDiscovery: true, include: [] },
    server: { middlewareMode: true },
    appType: "custom",
    logLevel: "error",
  });
  component = (await server.ssrLoadModule("/src/components/expense/ExpenseAnalysisView.vue")).default;
});

after(async () => server?.close());

async function renderComposition(input, scope) {
  const html = await renderToString(createSSRApp(component, {
    claims: input, scope, session: { userId: "one" }, access: { currentDepartment: "产品部" },
  }));
  const start = html.indexOf("费用构成</h2>");
  assert.ok(start >= 0, "composition section should be rendered");
  const composition = html.slice(start, html.indexOf("</section>", start));
  return [...composition.matchAll(/<title\b[^>]*>([^<]+)<\/title>/g)].map((match) => match[1]);
}

for (const scope of ["personal", "department", "company"]) {
  test(`${scope} composition shows every real category consistently with the ranking`, async () => {
    const labels = await renderComposition(claims, scope);
    assert.equal(labels.length, categories.length);
    for (const category of categories) assert.ok(labels.some((label) => label.startsWith(`${category}：`)), category);
    assert.ok(labels.every((label) => !label.startsWith("其他费用：")));
    const ranking = buildExpenseRanking(claims, scope === "personal" ? "department" : scope);
    for (const category of ranking.categories) assert.ok(labels.some((label) => label.startsWith(`${category.name}：${formatCurrency(category.amount)}`)), category.name);
  });
}

test("a real other category remains separate and uses only its own amount", async () => {
  const labels = await renderComposition([
    ...claims,
    { ...claims[0], amount: 12.34, items: [{ category: "其他", amount: 12.34 }] },
  ], "company");
  assert.equal(labels.length, categories.length + 1);
  assert.ok(labels.some((label) => label.startsWith("其他：¥12.34")));
});
