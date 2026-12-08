import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const stub = `export const apiGet = (...args) => globalThis.__statisticsGet(...args);
export const apiFetchRaw = (...args) => globalThis.__statisticsRaw(...args);
export const apiDelete = (...args) => globalThis.__statisticsDelete(...args); export const apiPatch = () => {}; export const apiPost = () => {}; export const apiUploadWithProgress = () => {};`;
const transport = `data:text/javascript;base64,${Buffer.from(stub).toString("base64")}`;
const source = readFileSync(new URL("./dev-management.js", import.meta.url), "utf8")
  .replace(/from "@\/api"/g, `from "${transport}"`)
  .replace(/from "@\/([^\"]+)"/g, (_, path) => `from "${new URL(`../${path.endsWith(".js") ? path : `${path}.js`}`, import.meta.url).href}"`);
const { deleteMallStatistics, exportMallStatistics, listMallStatistics } = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);

test("statistics deletion uses its independent authenticated endpoint", async () => {
  let called;
  globalThis.__statisticsDelete = async (...args) => { called = args; return { ok: true, id: 99, excluded: true }; };
  try {
    assert.deepEqual(await deleteMallStatistics(99), { ok: true, id: 99, excluded: true });
    assert.deepEqual(called, ["/api/dev-management/requirements/mall-statistics/99"]);
  } finally { delete globalThis.__statisticsDelete; }
});

test("statistics Excel request preserves multi-value filters, omits pagination and uses authenticated raw download", async () => {
  const filters = { submitterId: ["员工/a&b", "other"], handlerId: ["reviewer"], reviewResult: ["通过", "驳回"],
    currentStage: ["开发中", "已完成"], submittedFrom: "2026-10-01", handledTo: "2026-10-15", page: 3, pageSize: 20 };
  let listed, exported;
  const response = new Response("mock spreadsheet");
  globalThis.__statisticsGet = async path => { listed = path; return { items: [] }; };
  globalThis.__statisticsRaw = async (...args) => { exported = args; return response; };
  try {
    await listMallStatistics(filters);
    assert.equal(await exportMallStatistics(filters), response);
    const listUrl = new URL(listed, "https://example.com");
    const exportUrl = new URL(exported[0], "https://example.com");
    assert.equal(exportUrl.pathname, "/api/dev-management/requirements/mall-statistics/export");
    for (const key of ["submitterId", "handlerId", "reviewResult", "currentStage", "submittedFrom", "handledTo"]) {
      assert.deepEqual(exportUrl.searchParams.getAll(key), listUrl.searchParams.getAll(key));
    }
    assert.deepEqual(exportUrl.searchParams.getAll("submitterId"), ["员工/a&b", "other"]);
    assert.equal(exportUrl.searchParams.has("page"), false);
    assert.equal(exportUrl.searchParams.has("pageSize"), false);
    assert.equal(listUrl.searchParams.get("page"), "3");
    assert.deepEqual(exported.slice(1), [{}, null, { timeoutMs: 60000 }]);
    assert.equal(filters.page, 3);
  } finally { delete globalThis.__statisticsGet; delete globalThis.__statisticsRaw; }
});
