export const MATERIAL_PENDING_UPLOADS = new Set(["queued", "uploading", "processing"]);

export function materialUploaderName(file = {}) {
  return String(file.uploadedByName || "未知上传人");
}

export function materialUploadPreferenceKey(sessionIdentity, scope = {}) {
  let identity = sessionIdentity;
  try {
    const session = JSON.parse(sessionIdentity);
    if (Array.isArray(session) && session.length === 4) identity = [session[0], session[1], session[3]];
  } catch { /* Standalone consumers may supply their own stable identity key. */ }
  return `mj-dev-management.material-upload-view.v1:${JSON.stringify([
    identity, scope.productSource, scope.productArchiveId || scope.customProductId, scope.materialArea,
  ])}`;
}

export function temporaryMaterialUploads(tasks, history) {
  const persisted = new Set(history.map(row => String(row.uploadRecordId || row.id)));
  const operations = new Set(history.map(row => row.operationId).filter(Boolean));
  return tasks.filter(task => {
    const operationId = task.uploadOptions?.operationId || task.uploadOptions?.formFields?.operationId;
    if (operationId && operations.has(operationId)) return false;
    return !(task.status === "succeeded" && task.result?.uploadRecordId && persisted.has(String(task.result.uploadRecordId)));
  });
}
