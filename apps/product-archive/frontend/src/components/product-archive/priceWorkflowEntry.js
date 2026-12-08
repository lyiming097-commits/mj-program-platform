// Only known stages are accepted; notification links never grant permissions.
export function priceWorkflowEntry(search = window.location.search) {
  const stage = new URLSearchParams(search).get("priceStage");
  return ["modification", "validation", "approval"].includes(stage) ? stage : "";
}
