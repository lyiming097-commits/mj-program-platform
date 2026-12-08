import assert from "node:assert/strict";
import test from "node:test";
import { ref } from "vue";
import { useExpenseLeaveGuard } from "./useExpenseLeaveGuard.js";

test("dirty settings retain changes on cancel and invoke the intended action only on discard", () => {
  const dirty = ref(true), busy = ref(false);
  const guard = useExpenseLeaveGuard(dirty, busy);
  let tab = "workflow";
  guard.requestLeave(() => { tab = "roles"; });
  assert.equal(guard.confirmOpen.value, true);
  guard.cancelLeave();
  assert.equal(tab, "workflow");
  assert.equal(dirty.value, true);
  guard.discardLeave();
  assert.equal(tab, "workflow");
  guard.requestLeave(() => { tab = "invoices"; });
  guard.discardLeave();
  assert.equal(tab, "invoices");
});

test("busy state blocks clean navigation and confirmation of a pending dirty navigation", () => {
  const dirty = ref(false), busy = ref(true);
  let calls = 0, blocked = 0;
  const guard = useExpenseLeaveGuard(dirty, busy, () => blocked++);
  guard.requestLeave(() => calls++);
  assert.equal(calls, 0);
  assert.equal(guard.confirmOpen.value, false);
  busy.value = false; dirty.value = true;
  guard.requestLeave(() => calls++);
  busy.value = true;
  guard.discardLeave();
  assert.equal(calls, 0);
  assert.equal(guard.confirmOpen.value, true);
  busy.value = false;
  guard.discardLeave();
  assert.equal(calls, 1);
  assert.equal(blocked, 2);
});
