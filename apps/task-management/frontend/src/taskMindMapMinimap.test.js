import assert from "node:assert/strict";
import test from "node:test";

import {
  shouldShowMindMapMinimap,
  viewportCoversBounds,
} from "./taskMindMapMinimap.js";

const bounds = { minX: 40, minY: 20, maxX: 440, maxY: 260 };

test("hides the minimap when the viewport contains every node", () => {
  const viewport = { x: 0, y: 0, width: 800, height: 600 };

  assert.equal(viewportCoversBounds(viewport, bounds), true);
  assert.equal(shouldShowMindMapMinimap(viewport, bounds), false);
});

test("shows the minimap when either edge of the tree is outside the viewport", () => {
  assert.equal(
    shouldShowMindMapMinimap({ x: 60, y: 0, width: 800, height: 600 }, bounds),
    true,
  );
  assert.equal(
    shouldShowMindMapMinimap({ x: 0, y: 0, width: 800, height: 180 }, bounds),
    true,
  );
});

test("tolerates a one-pixel fit rounding edge but not a real clipped edge", () => {
  assert.equal(
    viewportCoversBounds({ x: 40.5, y: 20, width: 400, height: 240 }, bounds),
    true,
  );
  assert.equal(
    viewportCoversBounds({ x: 41.1, y: 20, width: 400, height: 240 }, bounds),
    false,
  );
});

test("treats incomplete geometry as not covered", () => {
  assert.equal(viewportCoversBounds(null, bounds), false);
  assert.equal(viewportCoversBounds({ x: 0, y: 0, width: 100, height: 100 }, null), false);
  assert.equal(shouldShowMindMapMinimap({ x: 0, y: 0, width: 0, height: 0 }, bounds), true);
});
