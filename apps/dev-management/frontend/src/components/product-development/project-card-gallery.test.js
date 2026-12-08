import assert from "node:assert/strict";
import test from "node:test";

import {
  PROJECT_CARD_GALLERY_FIXED_MORE_WIDTH,
  PROJECT_CARD_GALLERY_PROGRESS_GAP,
  PROJECT_CARD_GALLERY_SLOT_WIDTH,
  projectCardGalleryVisibleCount,
} from "./project-card-gallery.js";

test("project card gallery reserves a fixed four-slot image area", () => {
  assert.equal(PROJECT_CARD_GALLERY_SLOT_WIDTH, 167);
  assert.equal(PROJECT_CARD_GALLERY_FIXED_MORE_WIDTH, 38);
  assert.equal(PROJECT_CARD_GALLERY_PROGRESS_GAP, 8.4);
});

test("project card gallery shows up to four products within the fixed slot", () => {
  assert.equal(projectCardGalleryVisibleCount(0, 0), 0);
  assert.equal(projectCardGalleryVisibleCount(PROJECT_CARD_GALLERY_SLOT_WIDTH, 1), 1);
  assert.equal(projectCardGalleryVisibleCount(PROJECT_CARD_GALLERY_SLOT_WIDTH, 3), 3);
  assert.equal(projectCardGalleryVisibleCount(PROJECT_CARD_GALLERY_SLOT_WIDTH, 4), 4);
  assert.equal(projectCardGalleryVisibleCount(PROJECT_CARD_GALLERY_SLOT_WIDTH, 5, PROJECT_CARD_GALLERY_FIXED_MORE_WIDTH), 3);
  assert.equal(projectCardGalleryVisibleCount(PROJECT_CARD_GALLERY_SLOT_WIDTH, 8, PROJECT_CARD_GALLERY_FIXED_MORE_WIDTH), 3);
});

test("adaptive gallery callers still show as many product tiles as fit", () => {
  assert.equal(projectCardGalleryVisibleCount(220, 7), 4);
  assert.equal(projectCardGalleryVisibleCount(219, 7), 3);
  assert.equal(projectCardGalleryVisibleCount(134, 7), 2);
  assert.equal(projectCardGalleryVisibleCount(91, 7), 1);
  assert.equal(projectCardGalleryVisibleCount(48, 7), 0);
});
