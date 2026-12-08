export function normalizeTaskLabels(value) {
  return [...new Set((Array.isArray(value) ? value : [])
    .filter((label) => typeof label === "string").map((label) => label.trim()).filter(Boolean))];
}

export function draftTaskLabels(draft) {
  return normalizeTaskLabels([...(draft.taskLabels || []), draft.taskLabelText || ""]);
}
