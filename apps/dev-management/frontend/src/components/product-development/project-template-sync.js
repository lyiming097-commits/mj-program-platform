export function templateSyncCandidates(projects, templateType) {
  return projects.filter((project) => project.type === templateType);
}

const matchingFields = new Set(["stage_key", "template_key", "output_key"]);

export function templateSyncPreviewForDisplay(preview) {
  const changes = (preview.changes || []).flatMap((change) => {
    const fields = (change.fields || []).filter((field) => !matchingFields.has(field));
    return change.action === "update" && !fields.length ? [] : [{ ...change, fields }];
  });
  const counts = changes.reduce((result, change) => {
    result[change.action] = (result[change.action] || 0) + 1;
    return result;
  }, {});
  // Keep the server's noChanges and token: invisible matching updates still need saving.
  const skippedChanges = preview.skippedChanges || [];
  return { ...preview, changes, counts: { ...counts, completedSkip: counts.skip || 0, conflictSkip: skippedChanges.length },
    skippedChanges, conflicts: preview.conflicts || [],
    contentUnchanged: !skippedChanges.length && !(preview.conflicts || []).length && !changes.some((change) => change.action !== "skip") };
}

export function templateSyncReady(entry) {
  return Boolean(entry?.preview?.canSync && !entry.preview.noChanges && !entry.loading && !entry.stale
    && !["success", "partial", "saving", "noop"].includes(entry.status));
}

// Use the selection captured before submitting: successful saves remove checkmarks.
export function templateSyncBatchCompletion(entries, result) {
  if (result.sourceChanged || !result.results.length) return null;
  const saved = new Map(result.results.map((item) => [String(item.id), item]));
  if (saved.size !== result.results.length) return null;
  let syncedCount = 0;
  let unchangedCount = 0;
  for (const entry of entries) {
    const outcome = saved.get(String(entry.id));
    if (outcome) {
      if (!templateSyncReady(entry) || !outcome.success || outcome.outcome !== "complete") return null;
      syncedCount += 1;
    } else {
      if (!entry.preview?.noChanges || entry.loading || entry.stale || entry.error
        || entry.preview.conflicts?.length || entry.preview.skippedChanges?.length) return null;
      unchangedCount += 1;
    }
  }
  return syncedCount && syncedCount === saved.size ? { syncedCount, unchangedCount } : null;
}

// Each request is a transaction for one project. A failure cannot undo earlier results.
export async function syncTemplateProjects(entries, { submit, onUpdate, onSaved }) {
  const results = [];
  let sourceChanged = false;
  for (const entry of entries) {
    if (sourceChanged) {
      onUpdate(entry.id, { status: "pending", stale: true, error: "来源模板已变化，请刷新全部预览后重试。" });
      continue;
    }
    onUpdate(entry.id, { status: "saving", error: "" });
    let saved;
    try {
      saved = await submit(entry);
    } catch (error) {
      sourceChanged = error?.code === "TEMPLATE_SYNC_SOURCE_CHANGED";
      results.push({ id: entry.id, success: false, error });
      onUpdate(entry.id, { status: "failed", stale: true, error });
      continue;
    }
    const outcome = saved.outcome || "complete";
    results.push({ id: entry.id, success: true, outcome });
    const status = outcome === "partial" ? "partial" : outcome === "no_changes" ? "noop" : "success";
    onUpdate(entry.id, { status, stale: outcome !== "complete", error: "", result: templateSyncPreviewForDisplay(saved) });
    if (outcome !== "no_changes") onSaved(saved.project, outcome);
  }
  return { results, sourceChanged };
}
