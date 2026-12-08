const identity = row => [row?.product_id ?? '', row?.snapshot_json?.temp_product_id ?? '',
  Boolean(row?.snapshot_json?.custom_option_product)].join('|')
const value = input => input == null || input === '' ? null : Number(input)
const key = row => String(row?.id ?? row?.lineage_key ?? '')

// A response to an older autosave must not overwrite a replacement product
// selected while that request was in flight.
export function applyA1PriceUpdates(rows, submittedRows, updates) {
  const submitted = new Map(submittedRows.map(row => [key(row), row]))
  const current = new Map(rows.map(row => [key(row), row]))
  for (const update of updates || []) {
    const row = current.get(key(update)), sent = submitted.get(key(update))
    if (!row || !sent || identity(row) !== identity(sent)) continue
    if (['a1_unit_price', 'cost_price'].some(field => value(row[field]) !== value(sent[field]))) continue
    for (const field of ['a1_unit_price', 'cost_price']) row[field] = value(update[field])
  }
}
