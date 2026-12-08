import assert from "node:assert/strict";
import test from "node:test";

import { MAX_UPLOAD_FILE_BYTES, UPLOAD_TIMEOUT_MS, validateUploadFiles } from "./uploadLimits.js";

test("upload limit reserves room for multipart data under the 201m route limit", () => {
  assert.equal(MAX_UPLOAD_FILE_BYTES, 200 * 1024 * 1024);
  assert.equal(UPLOAD_TIMEOUT_MS, 15 * 60 * 1000);
  assert.doesNotThrow(() => validateUploadFiles([{ size: MAX_UPLOAD_FILE_BYTES }]));
  assert.throws(
    () => validateUploadFiles([{ size: MAX_UPLOAD_FILE_BYTES + 1 }]),
    /单个附件不能超过200MB/,
  );
  assert.throws(
    () => validateUploadFiles([{ size: 150 * 1024 * 1024 }, { size: 51 * 1024 * 1024 }]),
    /单次上传的附件总大小不能超过200MB/,
  );
});
