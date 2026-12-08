import assert from "node:assert/strict";
import test from "node:test";

import { formatDateTime } from "./formatters.js";

test("formatDateTime renders API timestamps in the local business timezone", () => {
  assert.equal(formatDateTime("2026-09-24T07:47:07.579508+00:00"), "2026-09-24 15:47");
  assert.equal(formatDateTime(""), "-");
});
