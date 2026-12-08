import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const stub = `export const calls = []; const record = method => (...args) => { calls.push({method,args}); return {}; }; export const apiGet = record('GET'); export const apiDelete = record('DELETE'); export const apiFetchRaw = record('RAW'); export const apiPatch = record('PATCH'); export const apiPost = record('POST'); export const apiUploadWithProgress = record('UPLOAD');`;
const transport = `data:text/javascript;base64,${Buffer.from(stub).toString("base64")}`;
const source = readFileSync(new URL("./dev-management.js", import.meta.url), "utf8")
  .replace(/from "@\/api"/g, `from "${transport}"`)
  .replace(/from "@\/([^"]+)"/g, (_, path) => `from "${new URL(`../${path}${path.endsWith('.js') ? '' : '.js'}`, import.meta.url).href}"`);
const api = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);
const { mapVersion, mapVersionBranch, versionPayload } = api;

test("version mapping and writes omit the retired version record status", () => {
  const version = mapVersion({ id: 1, version: "V1", status: "规划中" });
  assert.equal(Object.hasOwn(version, "status"), false);

  const payload = versionPayload({ version: "V2", title: "主题", status: "已发布" });
  assert.equal(Object.hasOwn(payload, "status"), false);
  assert.equal(payload.version, "V2");
});

test("legacy versions and branch sources display and submit canonical labels without mutating responses", () => {
  for (const label of ["1.0", "V1.0", "v1.0", "C1.0"]) {
    const expected = label === "C1.0" ? "VC1.0" : "V1.0";
    const rawVersion = { id: 9, version: label };
    const rawBranch = { id: 2, baseVersion: rawVersion };
    assert.equal(mapVersion(rawVersion).version, expected);
    assert.equal(mapVersionBranch(rawBranch).baseVersion.version, expected);
    assert.equal(versionPayload({ version: label }).version, expected);
    assert.equal(rawVersion.version, label);
    assert.equal(mapVersionBranch({ id: 1 }).baseVersion, undefined);
  }
});


test("version detail, verification and branch lifecycle carry explicit optional material area", async () => {
  const { calls } = await import(transport);
  calls.length = 0;
  const scope = { materialArea: 'development' };
  assert.equal(versionPayload({version:'V1', ...scope}).materialArea, 'development');
  assert.equal(Object.hasOwn(versionPayload({version:'V1'}), 'materialArea'), false);
  await api.getVersion(1, [], scope);
  await api.verifyVersion(1, {kind:'test',verified:true,expectedRevision:0,...scope});
  await api.renameBranch(2, '改名', scope);
  await api.reactivateBranch(2, scope);
  await api.deleteMainBranch(2, scope);
  await api.deleteVersionBranch(3, scope);
  await api.deleteBranch(3, scope);
  await api.deleteVersion(1, scope);
  for (const call of calls) assert.equal((call.method === 'DELETE' ? call.args[1].body : call.args[1]).materialArea, 'development');
});
