import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const transport = `data:text/javascript;base64,${Buffer.from(`
  export const apiPost = (...args) => globalThis.__reviewPost(...args);
  export const apiGet = () => {}; export const apiPatch = () => {}; export const apiDelete = () => {};
  export const apiFetchRaw = () => {}; export const apiUploadWithProgress = () => {};
`).toString("base64")}`;
const source = readFileSync(new URL("./dev-management.js", import.meta.url), "utf8")
  .replace(/from "@\/api"/g, `from "${transport}"`)
  .replace(/from "@\/([^\"]+)"/g, (_, path) => `from "${new URL(`../${path.endsWith(".js") ? path : `${path}.js`}`, import.meta.url).href}"`);
const { reviewMallRequirement } = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);

test("quick approval sends no blank defaults that could erase saved data", async () => {
  let call;
  globalThis.__reviewPost = async (...args) => { call = args; return { id: 101, stage: "未排期" }; };
  try {
    await reviewMallRequirement(101, { decision: "approve", approvalMode: "approveOnly" });
    assert.deepEqual(call, ["/api/dev-management/requirements/101/review", { decision: "approve", approvalMode: "approveOnly" }]);
  } finally { delete globalThis.__reviewPost; }
});

test("scheduled approval sends the mode and complete edits in one review request", async () => {
  let call;
  globalThis.__reviewPost = async (...args) => { call = args; return { id: 101, stage: "排期中" }; };
  try {
    await reviewMallRequirement(101, { decision: "approve", approvalMode: "schedule", title: "修改的标题", requirementType: "产品优化", priority: "P1", targetMonth: "__unplanned__", description: "说明", expectedOutcome: "预期" });
    assert.equal(call[1].approvalMode, "schedule");
    assert.equal(call[1].title, "修改的标题");
    assert.equal(call[1].requirementType, "产品优化");
    assert.equal(call[1].priority, "P1");
    assert.equal(call[1].devYear, null);
    assert.equal(call[1].devMonth, null);
    assert.equal(call[1].summary, "说明");
    assert.equal(call[1].acceptance, "预期");
  } finally { delete globalThis.__reviewPost; }
});
