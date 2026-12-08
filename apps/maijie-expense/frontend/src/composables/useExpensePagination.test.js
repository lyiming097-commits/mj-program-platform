import assert from "node:assert/strict";
import test from "node:test";
import { computed, effectScope, ref, shallowRef } from "vue";
import { useExpensePagination } from "./useExpensePagination.js";

test("pagination shows disjoint pages and reaches every item", () => {
  const scope = effectScope();
  const source = ref(Array.from({ length: 45 }, (_, index) => ({ id: index + 1 })));
  const paging = scope.run(() => useExpensePagination(source));
  assert.equal(paging.total.value, 45);
  assert.equal(paging.pages.value, 3);
  const seen = [];
  for (let page = 1; page <= paging.pages.value; page += 1) {
    paging.setPage(page);
    seen.push(...paging.rows.value.map((item) => item.id));
    assert.equal(paging.rows.value.length, page === 3 ? 5 : 20);
  }
  assert.deepEqual(seen, source.value.map((item) => item.id));
  scope.stop();
});

test("filters reset to page one and deletions clamp the current page", () => {
  const scope = effectScope();
  const source = ref(Array.from({ length: 61 }, (_, index) => index + 1));
  const keyword = shallowRef("");
  const filtered = computed(() => source.value.filter((item) => !keyword.value || item % 2 === 0));
  const paging = scope.run(() => useExpensePagination(filtered, { resetSources: [keyword] }));
  paging.setPage(4);
  keyword.value = "even";
  assert.equal(paging.page.value, 1);
  assert.equal(paging.total.value, 30);
  paging.setPage(2);
  source.value = source.value.slice(0, 20);
  assert.equal(paging.page.value, 1);
  assert.equal(paging.rows.value.length, 10);
  scope.stop();
});

test("empty datasets and invalid page requests stay in range", () => {
  const scope = effectScope();
  const source = ref([]);
  const paging = scope.run(() => useExpensePagination(source));
  paging.setPage(100);
  assert.equal(paging.page.value, 1);
  assert.equal(paging.pages.value, 1);
  assert.deepEqual(paging.rows.value, []);
  source.value = Array.from({ length: 42 }, (_, index) => index);
  paging.setPage(100);
  assert.equal(paging.page.value, 3);
  paging.setPage(-2);
  assert.equal(paging.page.value, 1);
  scope.stop();
});

test("saving or refreshing the same claim preserves the page with shallow filter sources", () => {
  const scope = effectScope();
  const claim = shallowRef({ recordId: 991, revision: 1,
    items: Array.from({ length: 39 }, (_, index) => ({ id: index + 1, amount: 10 })) });
  const category = shallowRef("");
  const items = computed(() => claim.value.items);
  const paging = scope.run(() => useExpensePagination(items, {
    resetSources: [() => claim.value.recordId, category],
  }));
  paging.setPage(2);
  claim.value = { ...claim.value, revision: 2,
    items: claim.value.items.map(item => item.id === 26 ? { ...item, amount: 145.54 } : item) };
  assert.equal(paging.page.value, 2);
  assert.equal(paging.rows.value[0].id, 21);
  assert.equal(paging.rows.value.find(item => item.id === 26).amount, 145.54);

  claim.value = { ...claim.value, items: claim.value.items.map(item => ({ ...item })) };
  assert.equal(paging.page.value, 2, "a subsequent refresh also keeps the page");
  category.value = "住宿费";
  assert.equal(paging.page.value, 1, "changing filters resets the page");
  paging.setPage(2);
  claim.value = { ...claim.value, recordId: 992 };
  assert.equal(paging.page.value, 1, "opening a different claim resets the page");
  scope.stop();
});

test("paginating expense entries retains the original index and original editable object", () => {
  const scope = effectScope();
  const items = ref(Array.from({ length: 45 }, (_, index) => ({ id: `item-${index}`, amount: index })));
  const entries = computed(() => items.value.map((item, index) => ({ item, index })));
  const paging = scope.run(() => useExpensePagination(entries));
  paging.setPage(2);
  const entry = paging.rows.value[0];
  assert.equal(entry.index, 20);
  entry.item.amount = 500;
  assert.equal(items.value[20].amount, 500);
  assert.equal(items.value[0].amount, 0);
  assert.equal(items.value.length, 45);
  scope.stop();
});
