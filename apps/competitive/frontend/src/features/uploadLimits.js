export const MAX_UPLOAD_FILE_BYTES = 200 * 1024 * 1024;
export const UPLOAD_TIMEOUT_MS = 15 * 60 * 1000;

export function validateUploadFiles(files) {
  if (files.some((file) => file.size > MAX_UPLOAD_FILE_BYTES)) {
    throw new Error("单个附件不能超过200MB");
  }
  if (files.reduce((size, file) => size + file.size, 0) > MAX_UPLOAD_FILE_BYTES) {
    throw new Error("单次上传的附件总大小不能超过200MB");
  }
}
