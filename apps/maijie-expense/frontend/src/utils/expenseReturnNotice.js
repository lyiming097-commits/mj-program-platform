// returnNote/returnItems describe only the currently pending return, as supplied
// by the server. Historical comments must not turn a resolved claim into a notice.
export function claimReturnNotice(claim) {
  if (!claim) return null;
  const needsApplicant = claim.status === "returned";
  const note = String(claim.returnNote || "").trim();
  const issues = (Array.isArray(claim.returnItems) ? claim.returnItems : [])
    .map(issue => String(issue.note || "").trim()).filter(Boolean);
  if (!needsApplicant && !(["approving", "finance", "payment"].includes(claim.status) && (note || issues.length))) return null;
  return {
    needsApplicant,
    label: needsApplicant ? "退回待修改" : "退回重审中",
    message: note || issues.join("；") || String(claim.nodeHint || "").trim() || "请查看审批记录中的退回意见",
  };
}
