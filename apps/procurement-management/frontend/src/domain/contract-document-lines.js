/** Contract-only notes inherit document notes until explicitly saved (including blank). */
export function contractLineNote(order, line) {
  return order?.header?.contractLineNotes?.[line.id] ?? line.note ?? '';
}

/** Preserve every saved line while applying the current editor's latest values. */
export function contractLines(data) {
  const lines = data.contractLines?.length ? data.contractLines : data.server?.lines?.length
    ? data.server.lines.map(line => ({ id: line.id, code: line.itemCode, name: line.itemName,
      model: line.model, unit: line.unit, quantity: line.quantity, price: line.unitPrice, amount: line.lineAmount ?? line.amount,
      due: line.requiredDate || '', itemRemark: contractLineNote(data.server, line) })) : [data];
  return lines.map(line => line.id && line.id === data.server?.lineId ? { ...line,
    ...(data.quantity !== undefined || data.price !== undefined ? { amount: undefined } : {}),
    ...Object.fromEntries(['code', 'name', 'model', 'unit', 'quantity', 'price', 'due', 'itemRemark']
      .filter(key => data[key] !== undefined).map(key => [key, data[key]])),
  } : line);
}
