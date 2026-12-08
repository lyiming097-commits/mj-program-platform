import assert from "node:assert/strict";
import test from "node:test";
import { normalizeVersionLabel, versionLabelBody } from "./version-label.js";

test("version labels gain one uppercase prefix without changing the body", () => {
  for (const [input, expected] of [
    ["1.0", "V1.0"], ["V1.0", "V1.0"], ["v1.0", "V1.0"],
    ["C1.0", "VC1.0"], [" VV1 ", "VV1"], ["V", "V"], ["", ""], [null, ""],
  ]) {
    assert.equal(normalizeVersionLabel(input), expected);
    assert.equal(normalizeVersionLabel(expected), expected);
    assert.equal(versionLabelBody(input), expected.slice(1));
  }
});
