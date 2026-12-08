/** Typed record URLs preserve the list's filters and remain independent of DOM IDs. */
export function installRecordNavigation(ctx, { route, navigate, applying }) {
  const entries = new Map();
  let current = null;
  function register(type, name, argsFromId = id => [id], idFromArgs = args => args[0]) {
    const original = ctx[name];
    if (!original) return;
    entries.set(type, id => original(...argsFromId(id)));
    ctx[name] = (...args) => {
      const result = original(...args), id = idFromArgs(args);
      if (id && !applying()) { current = `${type}:${id}`; route({ record: current }); }
      return result;
    };
  }
  register('supplier-order', 'openSupplierOrderDetailModal');
  register('agreement', 'openSupplierAgreementDetail');
  register('request', 'scOpenRequest');
  register('settlement-order', 'scOpenRow');
  register('invoice', 'fmOpenInvoiceEditor', id => [{id}], args => args[0]?.id);
  register('expense', 'fmOpenExpenseEditor');
  register('urge', 'openProcurementTaskModal', id => [{mode:'complete',ticketId:id}], args => args[0]?.ticketId);
  ctx.selectOrderAndShowDetail = id => navigate(`/procurement-management/?view=workflow&task=${encodeURIComponent(id)}&node=purchase`);
  return { get current() { return current; }, open(record) { current=record; const [type,...parts]=record.split(':'); entries.get(type)?.(parts.join(':')); } };
}
