import assert from "node:assert/strict";
import test from "node:test";

import { createHorizontalScrollSync } from "./horizontalScrollSync.js";

function scrollElement({ round = false, max = 900 } = {}) {
  let position = 0;
  const listeners = new Set();
  let writes = 0;
  return {
    get scrollLeft() { return position; },
    set scrollLeft(value) { writes += 1; position = Math.min(max, Math.max(0, round ? Math.round(value) : value)); },
    get writes() { return writes; },
    addEventListener(name, handler) { if (name === "scroll") listeners.add(handler); },
    removeEventListener(name, handler) { if (name === "scroll") listeners.delete(handler); },
    userScroll(value) { position = value; },
    fireScroll() { for (const handler of listeners) handler(); },
  };
}

function setup(options = {}) {
  const table = scrollElement(options);
  const bar = scrollElement();
  const frames = new Map();
  let frameId = 0;
  const sync = createHorizontalScrollSync(table, bar, {
    requestFrame: (callback) => { frames.set(++frameId, callback); return frameId; },
    cancelFrame: (id) => frames.delete(id),
  });
  function flush() {
    const callbacks = [...frames.values()];
    frames.clear();
    for (const callback of callbacks) callback();
  }
  return { table, bar, frames, flush, sync };
}

test("a delayed table event cannot pull a dragged scrollbar back to its previous position", () => {
  const { table, bar, flush, frames } = setup();
  bar.userScroll(80);
  bar.fireScroll();
  flush();
  assert.equal(table.scrollLeft, 80);
  bar.userScroll(110);
  table.fireScroll();
  assert.equal(bar.scrollLeft, 110, "programmatic table scroll is feedback, not new user input");
  assert.equal(frames.size, 0);
  bar.fireScroll();
  flush();
  assert.equal(table.scrollLeft, 110);
  assert.equal(bar.writes, 0, "do not write to the native scrollbar while the user is dragging it");
});

test("fast drag updates are combined into one write with the latest position per frame", () => {
  const { table, bar, flush, frames } = setup();
  for (const position of [20, 50, 90, 110, 160]) {
    bar.userScroll(position);
    bar.fireScroll();
  }
  assert.equal(frames.size, 1);
  flush();
  assert.equal(table.scrollLeft, 160);
  assert.equal(table.writes, 1);
  table.fireScroll();
  assert.equal(frames.size, 0);
});

test("touchpad table scrolling synchronizes the bar without bouncing feedback to the table", () => {
  const { table, bar, flush, frames } = setup();
  table.userScroll(205.5);
  table.fireScroll();
  flush();
  assert.equal(bar.scrollLeft, 205.5);
  table.userScroll(245.5);
  bar.fireScroll();
  assert.equal(table.scrollLeft, 245.5);
  assert.equal(frames.size, 0);
  table.fireScroll();
  flush();
  assert.equal(bar.scrollLeft, 245.5);
});

test("fractional rounding and right-edge clamping do not create feedback frames", () => {
  const { table, bar, frames, flush } = setup({ round: true, max: 600 });
  for (const position of [81.25, 900]) {
    bar.userScroll(position);
    bar.fireScroll();
    flush();
    table.fireScroll();
    assert.equal(frames.size, 0);
    assert.equal(bar.scrollLeft, position);
  }
});

test("vertical-only events do not schedule horizontal work", () => {
  const { table, bar, frames } = setup();
  table.fireScroll();
  bar.fireScroll();
  assert.equal(frames.size, 0);
});

test("resize synchronization preserves newer pending user input", () => {
  const { table, bar, frames, flush, sync } = setup();
  bar.userScroll(170);
  bar.fireScroll();
  sync.refresh();
  assert.equal(frames.size, 1);
  flush();
  assert.equal(table.scrollLeft, 170);
  sync.refresh();
  flush();
  assert.equal(bar.scrollLeft, 170);
});

test("unmount removes listeners and cancels scheduled scrolling", () => {
  const { table, bar, frames, flush, sync } = setup();
  bar.userScroll(200);
  bar.fireScroll();
  sync.dispose();
  assert.equal(frames.size, 0);
  flush();
  bar.fireScroll();
  table.fireScroll();
  assert.equal(frames.size, 0);
  assert.equal(table.scrollLeft, 0);
});
