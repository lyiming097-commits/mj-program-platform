import { subtractMoney, sumMoney } from '../domain/money.js';
/** Selected invoice allocations remain applicable when search hides their rows. */
export function expenseInvoiceRules(form, draft) {
  if (form?.type !== 'expenseInvoices') return [];
  return (draft?.items || []).map((item, index) => {
    const invoice = form.invoices.find(invoice => invoice.id === item.invoiceId);
    const remaining = invoice && subtractMoney(invoice.totalAmount, sumMoney((invoice.allocations || []).filter(link => link.expenseId !== form.target.id).map(link => link.amount)));
    return { key: `items.${index}.amount`, value: item.amount, label: '发票分摊至本辅费金额', required: true,
      applicable: !invoice?.usedForPayment, min: '0.000001', max: remaining };
  });
}

/** Invoice search changes visibility, never which selected allocations are submitted. */
export function invoiceAllocationRules(form, draft) {
  if (form?.type !== 'invoice' || form.evidenceLocked) return [];
  return (draft?.invoiceLinks || []).map((link, index) => {
    const target = link.expenseId ? (form.expenses || []).find(row => row.id === link.expenseId)
      : (form.purchases || []).find(row => row.id === link.purchaseOrderId);
    return { key: `allocations.${index}.amount`, value: link.amount, label: '分摊金额',
      required: true, min: '0.000001', max: target?.missingInvoice };
  });
}
