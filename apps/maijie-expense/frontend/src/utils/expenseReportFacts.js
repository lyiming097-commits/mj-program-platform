import { invoiceNetAmount, optionalInvoiceMoney } from "./invoiceTax.js";

export function reportDate(claim) {
  if (claim.submittedAt) {
    const submitted = new Date(claim.submittedAt);
    if (!Number.isNaN(submitted.getTime())) return submitted.toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
  }
  return String(claim.date || "").slice(0, 10);
}

export function invoiceTaxRate(item) {
  const net = invoiceNetAmount(item);
  const tax = optionalInvoiceMoney(item.taxAmount);
  if (net === null || tax === null || !Number.isFinite(net) || !Number.isFinite(tax) || net <= 0) return "待补充";
  return `${Number(((tax / net) * 100).toFixed(2))}%`;
}

export function paymentAmount(claim, item) {
  return claim.payment && Number(claim.payment.amount) === Number(claim.amount) ? Number(item.amount || 0) : 0;
}
