import assert from "node:assert/strict";
import test from "node:test";
import { createVersionProductCache, versionProductFilters, versionProductIdentity } from "./version-product-loading.js";
import { buildVersionProductCatalogTree, buildCustomVersionProductCatalogTree } from "./version-product-catalog.js";

const archive = { productArchiveId: 1 };
const custom = { productSource: "custom", customTreeId: 7, customProductId: 1 };
const deferred = () => { let resolve; const promise = new Promise((done) => { resolve = done; }); return { promise, resolve }; };

test("product identity and request filters isolate source and custom tree", () => {
  assert.equal(versionProductIdentity(archive), "archive:1");
  assert.equal(versionProductIdentity(custom), "custom:7:1");
  assert.notEqual(versionProductIdentity(custom), versionProductIdentity({ ...custom, customTreeId: 8 }));
  assert.equal(versionProductIdentity({ productSource: "custom", customProductId: 1 }), "");
  assert.deepEqual(versionProductFilters(archive), { productSource: "archive", productArchiveId: 1, includeInactive: "true" });
  assert.deepEqual(versionProductFilters(custom), { productSource: "custom", customTreeId: 7, customProductId: 1, includeInactive: "true" });
});

test("cache coalesces requests, reuses products and refreshes after invalidation", async () => {
  const pending = deferred();
  const calls = [];
  const cache = createVersionProductCache((params) => { calls.push(params); return pending.promise; });
  const first = cache.read(archive);
  assert.equal(cache.read(archive), first);
  await Promise.resolve();
  assert.equal(calls.length, 1);
  pending.resolve({ branches: [{ id: 1 }], versions: [] });
  await first;
  await cache.read(archive);
  assert.equal(calls.length, 1);
  await cache.read(custom);
  assert.equal(calls.length, 2);
  cache.invalidateAll();
  await cache.read(archive);
  assert.equal(calls.length, 3);
});

test("older product loads cannot overwrite saved versions or a newer refresh", async () => {
  const requests = [deferred(), deferred()];
  let count = 0;
  const cache = createVersionProductCache(() => requests[count++].promise);
  const older = cache.read(archive);
  await Promise.resolve();
  cache.write(archive, { branches: [], versions: [{ id: 1, verificationRevision: 4 }] });
  requests[0].resolve({ branches: [], versions: [{ id: 1, verificationRevision: 0 }] });
  await older;
  assert.equal(cache.peek(archive).versions[0].verificationRevision, 4);
  cache.invalidateAll();
  const latest = cache.read(archive);
  await Promise.resolve();
  requests[1].resolve({ branches: [], versions: [{ id: 1, verificationRevision: 5 }] });
  await latest;
  assert.equal(cache.peek(archive).versions[0].verificationRevision, 5);
});

test("unloaded counts remain unknown, summary adds history and a completed empty summary means zero", () => {
  const products = [{ productArchiveId: 1, productDomain: "域", categoryA: "类", categoryB: "系列", name: "当前产品", isActive: true }];
  const flatten = (tree) => tree.flatMap((domain) => domain.categoriesA.flatMap((a) => a.categoriesB.flatMap((b) => b.products)));
  assert.equal(flatten(buildVersionProductCatalogTree([], products, [], { items: [], loaded: false }))[0].versionCount, null);
  const rows = flatten(buildVersionProductCatalogTree([], products, [], { loaded: true, items: [
    { productArchiveId: 1, versionCount: 5, mainBranchCount: 3 },
    { productArchiveId: 2, product: "历史产品", productDomain: "历史域", versionCount: 2, mainBranchCount: 1 },
  ] }));
  assert.equal(rows[0].versionCount, 5);
  assert.equal(rows[1].versionCount, 2);
  assert.equal(rows[1].isHistorical, true);
  assert.equal(flatten(buildVersionProductCatalogTree([], products, [], { items: [], loaded: true }))[0].versionCount, 0);
});

test("custom tree roots can expand before nodes load without reporting an empty tree", () => {
  const roots = buildCustomVersionProductCatalogTree([{ id: 7, name: "目录树", productCount: 9 }], []);
  assert.equal(roots[0].canLoad, true);
  assert.equal(roots[0].productCount, 9);
});


test("production and development caches isolate requests and retain the common product identity", async () => {
  const calls=[];
  const cache=createVersionProductCache(async params => {calls.push(params);return {branches:[{materialArea:params.materialArea}],versions:[]};});
  const production={...archive,materialArea:'production'}, development={...archive,materialArea:'development'};
  await Promise.all([cache.read(production),cache.read(development)]);
  assert.equal(calls.length,2);
  assert.equal(versionProductIdentity(production),versionProductIdentity(development));
  assert.equal(cache.peek(production).branches[0].materialArea,'production');
  assert.equal(cache.peek(development).branches[0].materialArea,'development');
  assert.equal(versionProductFilters(development).materialArea,'development');
  assert.throws(()=>cache.read({}),/请选择有效产品/);
});
