import assert from "node:assert/strict";
import test from "node:test";

import {
  activeProductCatalogSnapshot,
  createProductCatalogSnapshotLoader,
} from "./useProductCatalogSnapshot.js";

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((onResolve, onReject) => {
    resolve = onResolve;
    reject = onReject;
  });
  return { promise, reject, resolve };
}

test("classification changes reload the shared snapshot even when archive generation is unchanged", async () => {
  let calls = 0;
  const scopes = [{ productScopeLevel: "product", productArchiveId: 8 }];
  const loader = createProductCatalogSnapshotLoader(async () => ({ items: [], taxonomy: [], generation: "g1", classificationRevision: `c${++calls}`, softwareRequirementScopes: calls === 1 ? [] : scopes }));
  await loader.load();
  await loader.ensureGeneration("g1", { generation: "g1", classificationRevision: "c2" });
  assert.equal(calls, 2);
  assert.deepEqual(loader.meta.softwareRequirementScopes, scopes);
  assert.equal(loader.meta.classificationRevision, "c2");
});

function catalog(items, taxonomy = [], generation = "g1") {
  return {
    source: "product-archive",
    fetchedAt: "2026-09-09T08:00:00Z",
    generation,
    refreshStatus: { status: "ready" },
    items,
    taxonomy,
  };
}

test("full catalog snapshot keeps active products and recomputes taxonomy counts", () => {
  const result = activeProductCatalogSnapshot(catalog([
    { productArchiveId: 1, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", isActive: true },
    { productArchiveId: 2, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", isActive: false },
    { productArchiveId: 3, productDomain: "域乙", categoryA: "二级乙", categoryB: "分类乙", isActive: true },
  ], [
    { productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", productCount: 99 },
    { productDomain: "域乙", categoryA: "二级乙", categoryB: "分类乙", productCount: 99 },
    { productDomain: "失效域", categoryA: "失效二级", categoryB: "失效分类", productCount: 99 },
  ]));

  assert.deepEqual(result.items.map((item) => item.productArchiveId), [1, 3]);
  assert.deepEqual(result.taxonomy.map((item) => item.productCount), [1, 1]);
  assert.equal(result.total, 2);
  assert.deepEqual(result.allItems.map((item) => item.productArchiveId), [1, 2, 3]);
  assert.equal(result.allTaxonomy.length, 3);
});

test("full catalog request is coalesced and publishes only after the complete response", async () => {
  const pending = deferred();
  let calls = 0;
  const loader = createProductCatalogSnapshotLoader(() => {
    calls += 1;
    return pending.promise;
  });

  const first = loader.load();
  const duplicate = loader.load();
  assert.equal(first, duplicate);
  assert.equal(loader.items.value.length, 0);
  assert.equal(loader.loading.value, true);

  pending.resolve(catalog([
    { productArchiveId: 1, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", isActive: true },
    { productArchiveId: 2, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", isActive: false },
  ]));
  await first;
  assert.equal(calls, 1);
  assert.deepEqual(loader.items.value.map((item) => item.productArchiveId), [1]);
  assert.deepEqual(loader.allItems.value.map((item) => item.productArchiveId), [1, 2]);
  assert.equal(loader.loaded.value, true);
});

test("failed reload keeps the previous complete snapshot", async () => {
  let calls = 0;
  const loader = createProductCatalogSnapshotLoader(async () => {
    calls += 1;
    if (calls === 2) throw new Error("目录刷新失败");
    return catalog([
      { productArchiveId: 1, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", isActive: true },
    ]);
  });

  await loader.load();
  await assert.rejects(loader.reload(), /目录刷新失败/);
  assert.deepEqual(loader.items.value.map((item) => item.productArchiveId), [1]);
  assert.equal(loader.error.value, "");
  assert.equal(loader.refreshError.value, "目录刷新失败");
});

test("generation synchronization coalesces a changed catalog reload", async () => {
  const nextRequest = deferred();
  let calls = 0;
  const loader = createProductCatalogSnapshotLoader(() => {
    calls += 1;
    if (calls === 1) {
      return Promise.resolve(catalog([
        { productArchiveId: 1, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", isActive: true },
      ]));
    }
    return nextRequest.promise;
  });

  await loader.load();
  const first = loader.ensureGeneration("g2");
  const duplicate = loader.ensureGeneration("g2");
  assert.equal(first, duplicate);

  nextRequest.resolve(catalog([
    { productArchiveId: 2, productDomain: "域乙", categoryA: "二级乙", categoryB: "分类乙", isActive: true },
  ], [], "g2"));
  await first;
  assert.equal(calls, 2);
  assert.equal(loader.meta.generation, "g2");
  assert.deepEqual(loader.items.value.map((item) => item.productArchiveId), [2]);

  await loader.ensureGeneration("g2", {
    generation: "g2",
    refreshStatus: { status: "ready", lastSuccessAt: "later" },
  });
  assert.equal(calls, 2);
  assert.equal(loader.meta.refreshStatus.lastSuccessAt, "later");
});

test("generation synchronization loads an uninitialized shared snapshot", async () => {
  let calls = 0;
  const loader = createProductCatalogSnapshotLoader(async () => {
    calls += 1;
    return catalog([
      { productArchiveId: 3, productDomain: "域丙", categoryA: "二级丙", categoryB: "分类丙", isActive: true },
    ], [], "g3");
  });

  await loader.ensureGeneration("g3");
  assert.equal(calls, 1);
  assert.equal(loader.loaded.value, true);
  assert.equal(loader.meta.generation, "g3");
});

test("generation synchronization reuses an active manual reload", async () => {
  const nextRequest = deferred();
  let calls = 0;
  const loader = createProductCatalogSnapshotLoader(() => {
    calls += 1;
    return calls === 1
      ? Promise.resolve(catalog([], [], "g1"))
      : nextRequest.promise;
  });

  await loader.load();
  const manualReload = loader.reload();
  const generationSync = loader.ensureGeneration("g2");
  nextRequest.resolve(catalog([], [], "g2"));
  await Promise.all([manualReload, generationSync]);

  assert.equal(calls, 2);
  assert.equal(loader.meta.generation, "g2");
});

test("a superseded full response cannot overwrite the latest snapshot", async () => {
  const oldRequest = deferred();
  const newRequest = deferred();
  let calls = 0;
  const loader = createProductCatalogSnapshotLoader(() => {
    calls += 1;
    return calls === 1 ? oldRequest.promise : newRequest.promise;
  });

  const oldLoad = loader.load();
  const freshLoad = loader.reload();
  newRequest.resolve(catalog([
    { productArchiveId: 2, productDomain: "域乙", categoryA: "二级乙", categoryB: "分类乙", isActive: true },
  ]));
  await freshLoad;
  oldRequest.resolve(catalog([
    { productArchiveId: 1, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", isActive: true },
  ]));
  await oldLoad;

  assert.deepEqual(loader.items.value.map((item) => item.productArchiveId), [2]);
  assert.equal(loader.loading.value, false);
  assert.equal(loader.refreshing.value, false);
});
