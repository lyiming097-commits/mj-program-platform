export function canEditApprovalContent(claim) {
  if (!["approving", "finance", "payment"].includes(claim?.status)) return false;
  // The backend grants administrators content editing independently of signing.
  if (typeof claim.canAmend === "boolean") return claim.canAmend;
  if (!claim.canApprove || claim.alreadyHandledByMe) return false;
  // Older APIs have no separate edit capability. A previous submission or
  // approval must not regain editing through administrator approval privileges.
  return !claim.canWithdraw && !(claim.withdrawTargets?.length);
}
