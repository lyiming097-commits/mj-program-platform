import assert from "node:assert/strict";
import test from "node:test";
import { createMindMapWheelGesture } from "./mindMapWheelGesture.js";

const input = (values = {}) => ({ deltaX: 0, deltaY: 0, deltaMode: 0, timeStamp: 0, ...values });

test("mouse notches zoom with browser tick signals, pixel fallbacks and line/page units", () => {
  for (const deltaY of [24, 36, 40, 53, 100, 120, 240, -100]) {
    const classify = createMindMapWheelGesture();
    assert.equal(classify(input({ deltaY, wheelDeltaY: -Math.sign(deltaY) * 120 })), "zoom");
  }
  for (const deltaY of [40, 53, 100, 120, -100]) {
    assert.equal(createMindMapWheelGesture()(input({ deltaY })), "zoom");
  }
  for (const deltaMode of [1, 2]) {
    assert.equal(createMindMapWheelGesture()(input({ deltaY: 3, deltaMode })), "zoom");
  }
});

test("touchpad pan stays pan through acceleration, reversal and momentum", () => {
  const classify = createMindMapWheelGesture();
  for (const [index, deltaY] of [1.25, 8, 40, 100, 120, 240, 80, 16, -3, -.5].entries()) {
    assert.equal(classify(input({ deltaY, wheelDeltaY: -deltaY * 3, timeStamp: index * 16 })), "pan");
  }
  assert.equal(createMindMapWheelGesture()(input({ deltaY: 91, wheelDeltaY: -273 })), "pan",
    "a large first touchpad event with non-tick data still pans");
  const withoutLegacy = createMindMapWheelGesture();
  for (const [index, deltaY] of [2, 20, 100, 120, -10].entries()) {
    assert.equal(withoutLegacy(input({ deltaY, timeStamp: index * 16 })), "pan");
  }
});

test("device switches are not locked to a past gesture and split canvases are independent", () => {
  const left = createMindMapWheelGesture(), right = createMindMapWheelGesture();
  assert.equal(left(input({ deltaY: 2 })), "pan");
  assert.equal(right(input({ deltaY: 120, timeStamp: 16 })), "zoom");
  assert.equal(left(input({ deltaY: 100, wheelDeltaY: -120, timeStamp: 16 })), "zoom");
  assert.equal(left(input({ deltaY: 1.25, timeStamp: 32 })), "pan");
  assert.equal(left(input({ deltaY: 120, timeStamp: 400 })), "zoom");
});

test("pinch and Ctrl override pan while Shift and horizontal motion keep panning", () => {
  const classify = createMindMapWheelGesture();
  assert.equal(classify(input({ deltaX: 12, deltaY: 100 })), "pan");
  assert.equal(classify(input({ deltaX: 2, deltaY: -2, ctrlKey: true })), "zoom");
  assert.equal(classify(input({ deltaY: 100, shiftKey: true, wheelDeltaY: -120 })), "pan");
  assert.equal(classify(input({ deltaY: 0 })), "pan");
});
