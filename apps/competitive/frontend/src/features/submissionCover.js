export function firstSubmissionImage(submission) {
  let firstImage = null;
  for (const file of submission?.attachments || []) {
    if (!file?.id || !/^image\//i.test(String(file.type || "").trim())) continue;
    firstImage ||= file;
    if (String(file.category || "").trim() === "产品图片") return file;
  }
  return firstImage;
}
