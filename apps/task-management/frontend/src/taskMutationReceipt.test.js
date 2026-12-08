import assert from "node:assert/strict";
import { register } from "node:module";
import test from "node:test";

const sourceRoot = new URL("./", import.meta.url).href;
const apiStubUrl = `data:text/javascript,${encodeURIComponent(`
  const capture = method => async (url, body) => ({ method, url, body });
  export const apiDelete = capture("DELETE");
  export const apiFetchRaw = capture("RAW");
  export const apiGet = capture("GET");
  export const apiPatch = capture("PATCH");
  export const apiPost = capture("POST");
  export const apiUpload = capture("UPLOAD");
`)}`;
const loaderUrl = `data:text/javascript,${encodeURIComponent(`
  export async function resolve(specifier, context, nextResolve) {
    if (specifier === "@/api") return { url: ${JSON.stringify(apiStubUrl)}, shortCircuit: true };
    if (specifier.startsWith("@/")) return { url: new URL(specifier.slice(2) + ".js", ${JSON.stringify(sourceRoot)}).href, shortCircuit: true };
    return nextResolve(specifier, context);
  }
`)}`;
register(loaderUrl, import.meta.url);
const { taskApi } = await import("./taskApi.js");

test("task edit receipt identity reaches PATCH and the matching GET recovery query", async () => {
  const operationId = crypto.randomUUID();
  const mutation = await taskApi.updateTask("42", { content: "新标题" }, { operationId, version: 1, orgRevision: 2 });
  assert.equal(mutation.method, "PATCH");
  assert.equal(mutation.body.operationId, operationId);
  assert.equal(mutation.body.version, 1);
  assert.equal(mutation.body.content, "新标题");
  const recovery = await taskApi.getTaskMutationReceipt("42", operationId);
  const url = new URL(recovery.url, "http://localhost");
  assert.equal(recovery.method, "GET");
  assert.match(url.pathname, /\/tasks\/42$/);
  assert.equal(url.searchParams.get("operationId"), operationId);
});

test("text map edits do not use the numeric task recovery endpoint", async () => {
  const mapId = "11111111-1111-4111-8111-111111111111";
  for (const id of [`map:${mapId}:node`, `text:${mapId}:node`]) {
    assert.equal(await taskApi.getTaskMutationReceipt(id, crypto.randomUUID()), null);
  }
});
