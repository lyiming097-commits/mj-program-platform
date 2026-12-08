import assert from "node:assert/strict";
import test from "node:test";

import { canvasWheelViewport, canvasWheelZoomDelta } from "./canvas-viewport.js";
import {
  normalizeRequirementMindMapZoom,
  requirementMindMapWheelViewport,
} from "./requirement-mind-map-zoom.js";

test("requirement mind map zoom rejects invalid values and clamps its supported range", () => {
  assert.equal(normalizeRequirementMindMapZoom(Number.NaN), null);
  assert.equal(normalizeRequirementMindMapZoom("1.2"), null);
  assert.equal(normalizeRequirementMindMapZoom(Number.POSITIVE_INFINITY), null);
  assert.equal(normalizeRequirementMindMapZoom(0.1), 0.3);
  assert.equal(normalizeRequirementMindMapZoom(3), 2);
});

test("control-wheel zoom keeps its canvas anchor fixed and honors zoom limits", () => {
  const viewport = { x: 100, y: 50, zoom: 1 };
  const anchor = { x: 400, y: 300 };
  const next = requirementMindMapWheelViewport(viewport, 0.5, anchor);
  const worldBefore = {
    x: (anchor.x - viewport.x) / viewport.zoom,
    y: (anchor.y - viewport.y) / viewport.zoom,
  };
  const worldAfter = {
    x: (anchor.x - next.x) / next.zoom,
    y: (anchor.y - next.y) / next.zoom,
  };

  assert.ok(Math.abs(worldBefore.x - worldAfter.x) < 1e-9);
  assert.ok(Math.abs(worldBefore.y - worldAfter.y) < 1e-9);
  assert.equal(requirementMindMapWheelViewport(viewport, 20, anchor).zoom, 2);
  assert.equal(requirementMindMapWheelViewport(viewport, -20, anchor).zoom, 0.3);
  assert.equal(requirementMindMapWheelViewport(viewport, 0, anchor), null);
});

test("shared canvas wheel math supports version tree bounds and platform deltas", () => {
  const viewport = { x: 0, y: 0, zoom: 1 };
  const anchor = { x: 200, y: 100 };

  assert.equal(canvasWheelZoomDelta({ ctrlKey: true, deltaMode: 0, deltaY: -100 }, "Win32"), 0.2);
  assert.equal(canvasWheelZoomDelta({ ctrlKey: true, deltaMode: 0, deltaY: -100 }, "MacIntel"), 2);
  assert.equal(canvasWheelViewport(viewport, 20, anchor, { minZoom: 0.35, maxZoom: 1.5 }).zoom, 1.5);
  assert.equal(canvasWheelViewport(viewport, -20, anchor, { minZoom: 0.35, maxZoom: 1.5 }).zoom, 0.35);
});
