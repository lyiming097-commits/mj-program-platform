import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { formatProjectCreationTime, projectAttributeSections } from "./project-attributes.js";

test("desktop project attributes follow the six approved groups and field reading order", () => {
  const sections = projectAttributeSections(true);
  assert.deepEqual(sections.map((section) => section.id), ["basic", "execution", "schedule", "product", "hardware", "software"]);
  assert.deepEqual(sections[0].fields, ["number", "creator", "createdAt", "name", "type", "customer", "priority", "cycle", "summary"]);
  assert.deepEqual(sections[1].fields, ["owner", "stage", "stageOwner", "risk", "start", "due"]);
  assert.equal(sections[1].participants, true);
  assert.deepEqual(sections[3].fields, ["productPicker"]);
});

test("project attributes expose one desktop schema", () => {
  assert.equal(projectAttributeSections.length, 0);
  assert.deepEqual(projectAttributeSections().map(section => section.id), ["basic", "execution", "schedule", "product", "hardware", "software"]);
});

test("creation time displays Shanghai time independently of the browser time zone", () => {
  assert.equal(formatProjectCreationTime("2026-09-01T03:04:59Z"), "2026-09-01 11:04");
  assert.equal(formatProjectCreationTime("2026-09-01T16:00:00Z"), "2026-09-02 00:00");
  assert.equal(formatProjectCreationTime("2026-12-31T20:59:00Z"), "2027-01-01 04:59");
  assert.equal(formatProjectCreationTime("2026-09-02T00:00:00+08:00"), "2026-09-02 00:00");
  assert.equal(formatProjectCreationTime("2026-09-02 00:00:00"), "2026-09-02 00:00");
  for (const value of [null, undefined, "", " ", "invalid", "2026-99-99T12:00:00Z", "2026-02-30T12:00:00Z", 0]) {
    assert.equal(formatProjectCreationTime(value), "未记录");
  }
});

test("responsive regrouping preserves one set of editors and independent member permissions", () => {
  const source = readFileSync(new URL("./ProjectsBoard.vue", import.meta.url), "utf8");

  assert.match(source, /v-for="attributeSection in attributeSections"/);
  assert.equal(source.match(/v-model="selectedProject\.summary"/g)?.length, 1);
  assert.equal(source.match(/@change="changeProjectProductSelection"/g)?.length, 1);
  assert.match(source, /<\/fieldset>\s*<section v-if="attributeSection\.participants"/);
  assert.match(source, /v-if="canManageSelectedParticipants"[^>]*:disabled="saving"/);
  assert.match(source, /\.pd-attribute-detail \.pd-form-field--wide \{ grid-column: 1 \/ -1; }/);
  assert.match(source, /formatProjectCreationTime\(selectedProject\.createdAt\)/);
  assert.doesNotMatch(source, /v-model="selectedProject\.(createdAt|createdBy|projectNo)"/);
});
