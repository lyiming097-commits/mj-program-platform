import assert from "node:assert/strict";
import test from "node:test";
import { firstSubmissionImage } from "./submissionCover.js";

test("prefers the first product image over earlier images in other categories", () => {
  const productImage = { id: "photo-2", type: "image/jpeg", category: " 产品图片 " };
  const submission = { attachments: [
    { id: "document", type: "application/pdf" },
    { id: "photo-1", type: "image/png", name: "第一张.png", category: "技术参数" },
    productImage,
    { id: "photo-3", type: "image/webp", category: "产品图片" },
  ] };
  assert.equal(firstSubmissionImage(submission), productImage);
});

test("falls back to the first image when no image belongs to product images", () => {
  const first = { id: "photo-1", type: "image/png", category: "技术参数" };
  assert.equal(firstSubmissionImage({ attachments: [
    first,
    { id: "photo-2", type: "image/jpeg", category: "价格信息" },
  ] }), first);
});

test("returns no cover when there is no image or no attachment", () => {
  assert.equal(firstSubmissionImage({ attachments: [{ id: "document", type: "application/pdf" }] }), null);
  assert.equal(firstSubmissionImage({ attachments: [] }), null);
  assert.equal(firstSubmissionImage(null), null);
});

test("recognizes image MIME types regardless of case, excluding attachments without an id", () => {
  const image = { id: "photo", type: " IMAGE/WEBP " };
  assert.equal(firstSubmissionImage({ attachments: [{ type: "image/png" }, image] }), image);
});

test("ignores non-image files even when they belong to product images", () => {
  const image = { id: "photo", type: "image/png", category: "技术参数" };
  assert.equal(firstSubmissionImage({ attachments: [
    { id: "document", type: "application/pdf", category: "产品图片" },
    image,
  ] }), image);
});
