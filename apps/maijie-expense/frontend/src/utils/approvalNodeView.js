import { isFinanceSummary, isFinanceSummaryNode } from "./financeReviewGroups.js";
import { canEditApprovalContent } from "./approvalEditAccess.js";

export function approvalViewNodes(claim) {
  if (claim?.canManageWorkflow !== true || !Array.isArray(claim.timeline)) return [];
  return claim.timeline.filter(node => node?.type === "approval" && typeof node.id === "string" && node.id.trim());
}

// A view selection never substitutes the actual claim or its workflow context.
export function resolveApprovalNodeView(claim, requestedId) {
  const node = approvalViewNodes(claim).find(node => node.id === requestedId) || null;
  const preview = Boolean(node && (node.id !== claim.currentNodeId || !["approving", "finance", "payment"].includes(claim.status)));
  return {
    node,
    preview,
    // Switching layouts uses the same server-authorized claim edit capability.
    // Older APIs cannot grant cross-node editing through approval privileges.
    editable: canEditApprovalContent(claim) && (!preview || claim.canManageWorkflow === true && claim.canAmend === true),
    financeGrouped: node ? isFinanceSummaryNode(node.id) : isFinanceSummary(claim),
  };
}
