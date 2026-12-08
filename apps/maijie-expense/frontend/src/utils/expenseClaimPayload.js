import { isScopedApprovalField } from "./approvalItemFields.js";

export function createExpenseClaimFormData(payload) {
  const formData = new FormData();
  if (isScopedApprovalField(payload.editField) && payload.editField !== "files") {
    formData.append("payload", JSON.stringify(payload));
    formData.append("attachments", "[]");
    return formData;
  }
  const attachments = [];
  let fileIndex = 0;
  const items = (payload.items || []).map((item, itemIndex) => {
    const normalized = { ...item };
    for (const [key, kind] of [["receiptFiles", "receipt"], ["supplementFiles", "supplement"], ["routeFiles", "route"]]) {
      if (payload.editField === "files" && !Object.hasOwn(item, key)) continue;
      const files = Array.isArray(item[key]) ? item[key] : [];
      normalized[key] = files.filter((entry) => entry?.id && !(entry?.file instanceof File));
      files.forEach((entry) => {
        const file = entry?.file;
        if (!(file instanceof File)) return;
        const field = `attachment_${fileIndex}`;
        fileIndex += 1;
        formData.append(field, file, file.name);
        attachments.push({ field, itemIndex, kind });
      });
    }
    if (payload.editField !== "files") normalized.hasReceipt = (item.receiptFiles || []).length > 0;
    // The backend derives this boolean from the persisted recognition status.
    delete normalized.recognized;
    return normalized;
  });
  formData.append("payload", JSON.stringify({ ...payload, items }));
  formData.append("attachments", JSON.stringify(attachments));
  return formData;
}
