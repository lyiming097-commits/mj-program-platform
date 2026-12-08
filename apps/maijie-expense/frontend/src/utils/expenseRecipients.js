export function expenseRecipients(claim = {}) {
  if (Array.isArray(claim.recipients)) return claim.recipients.map(item => ({ id: String(item.id || ""), name: String(item.name || "") }));
  if (claim.recipient || claim.recipientId) return [{ id: String(claim.recipientId || ""), name: String(claim.recipient || "") }];
  return claim.applicant || claim.applicantId ? [{ id: String(claim.applicantId || ""), name: String(claim.applicant || "") }] : [];
}

export function expenseRecipientNames(claim = {}) {
  return expenseRecipients(claim).map(item => item.name).filter(Boolean).join("、") || claim.applicant || "";
}
