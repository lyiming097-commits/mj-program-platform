import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { VERSION_VERIFICATION_LABELS, verificationTime } from "./version-verification.js";

const source = (file) => readFileSync(new URL(file, import.meta.url), "utf8");

test("verification items and timestamps use Beijing time down to seconds", () => {
  assert.deepEqual(Object.keys(VERSION_VERIFICATION_LABELS), ["procurement", "production", "test"]);
  assert.equal(verificationTime("2026-10-12T16:03:04Z"), "2026-10-13 00:03:04");
  assert.equal(verificationTime(null), "核验时间未记录");
  assert.equal(verificationTime("invalid"), "核验时间未记录");
});

test("verification card has native controls, business locators and desktop-only layout", () => {
  const card = source("VersionVerificationCard.vue");
  assert.match(card, /type="checkbox"/);
  assert.match(card, /:aria-label="row.label"/);
  assert.match(card, /version\.detail\.verification\.\$\{row.kind\}/);
  assert.match(card, /event.target.checked = row.verified === true/);

  assert.match(card, /\.pd-version-verification \{ display: none/);
  assert.match(card, /修改版本内容、关联需求或附件后，核验会自动重置/);
  const canvas = source("VersionTreeCanvas.vue");
  assert.ok(canvas.indexOf("<VersionVerificationCard") > canvas.indexOf("<h4>版本内容</h4>"));
  assert.ok(canvas.indexOf("<VersionVerificationCard") > canvas.indexOf("<h4>版本附件</h4>"));
  assert.match(canvas, /<VersionVerificationCard[\s\S]*?\/>\s*<\/template>/);
  assert.match(canvas, /props.versions.find/);
  assert.match(canvas, /:close-on-escape="!verificationBusy"/);
});

test("writes use a separate revision-protected endpoint and a suspended revoke dialog", () => {
  const api = source("../../api/dev-management.js");
  assert.match(api, /versions\/\$\{id\}\/verification/);
  const ordinaryPayload = api.slice(api.indexOf("export function versionPayload"), api.indexOf("export function mapTemplate"));
  assert.doesNotMatch(ordinaryPayload, /verifications|verificationRevision/);
  const board = source("VersionsBoard.vue");
  assert.match(board, /expectedRevision: payload.version.verificationRevision/);
  assert.match(board, /VERSION_VERIFICATION_CONFLICT/);
  assert.match(board, /version.detail.verification.confirm-revoke/);
  assert.match(board, /:verification-suspended="Boolean\(pendingVerificationRevoke\)"/);
  assert.match(board, /await refreshVersion\(version.id\)/);
});
