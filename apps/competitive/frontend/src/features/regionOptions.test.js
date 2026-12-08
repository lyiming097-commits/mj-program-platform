import assert from "node:assert/strict";
import test from "node:test";

import { regionOptionsWithLegacy, selectedProvince } from "./regionOptions.js";

const provinces = [{ id: "province-1", label: "北京市" }, { id: "province-2", label: "湖北省" }];

test("new and current province records show the canonical list", () => {
  assert.deepEqual(regionOptionsWithLegacy(provinces, ""), provinces);
  assert.deepEqual(regionOptionsWithLegacy(provinces, "湖北省"), provinces);
});

test("historical area and city remain readable until another province is selected", () => {
  assert.deepEqual(regionOptionsWithLegacy(provinces, "华中", "武汉")[0], {
    id: "legacy-region", label: "华中 / 武汉", value: "华中",
  });
  assert.deepEqual(regionOptionsWithLegacy(provinces, "湖北省", "武汉")[0], {
    id: "legacy-region", label: "湖北省 / 武汉", value: "湖北省",
  });
  assert.deepEqual(selectedProvince("湖北省"), { region: "湖北省", city: "" });
});
