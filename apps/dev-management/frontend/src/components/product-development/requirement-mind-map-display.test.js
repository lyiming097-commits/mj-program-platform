import assert from "node:assert/strict";
import test from "node:test";

import { displayedHardwareRequirementCount } from "./requirement-mind-map-display.js";

test("hardware mind map uses the largest ready hardware or linked-software count", () => {
  const counts = { requirementCount: 85, softwareRequirementCount: 82 };
  assert.equal(displayedHardwareRequirementCount(counts.requirementCount, counts.softwareRequirementCount), 85);
  assert.equal(displayedHardwareRequirementCount(82, 85), 85);
  assert.deepEqual(counts, { requirementCount: 85, softwareRequirementCount: 82 });
  assert.equal(displayedHardwareRequirementCount("4", 1), 4);
});

test("hardware mind map display count treats missing and invalid values as zero", () => {
  assert.equal(displayedHardwareRequirementCount(undefined, null), 0);
  assert.equal(displayedHardwareRequirementCount(Number.NaN, -2), 0);
  assert.equal(displayedHardwareRequirementCount(2.9, 1.8), 2);
});
