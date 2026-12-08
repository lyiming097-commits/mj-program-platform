function numericPrice(value) {
  if (value === null || value === undefined || value === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

function firstPrice(...values) {
  for (const value of values) {
    const parsed = numericPrice(value)
    if (parsed !== null) return parsed
  }
  return null
}

export function importedSalespersonQuote(row) {
  const snapshot = row?.snapshot_json
  if (!snapshot || snapshot.import_source !== 'excel') return null
  const providedFields = snapshot._excel_import?.provided_fields
  if (!Array.isArray(providedFields) || !providedFields.includes('actual')) return null
  return numericPrice(row?.actual_factory_unit_price)
}

export function resolveTemporaryMatchPrices(row, source = {}, snapshot = {}) {
  const importedQuote = importedSalespersonQuote(row)
  const guidePrice = firstPrice(source.guide_price, source.dealer_price, snapshot.guide_price, importedQuote)
  const a1Price = firstPrice(source.a1_price, source.cost_price, snapshot.a1_price)
  return {
    guidePrice,
    a1Price,
    costPrice: firstPrice(source.cost_price, a1Price),
    dealerPrice: firstPrice(source.dealer_price, guidePrice),
    actualPrice: importedQuote ?? firstPrice(source.salesperson_price, snapshot.salesperson_price, a1Price),
    preservesImportedQuote: importedQuote !== null,
  }
}

export function matchedTemporaryImportMetadata(row, source, preservesImportedQuote) {
  const previous = row?.snapshot_json
  if (!previous || previous.import_source !== 'excel') return null
  return {
    import_source: 'excel',
    import_match_status: 'matched',
    import_unmatched: false,
    _excel_import: {
      ...(previous._excel_import || {}),
      matched: true,
      catalogue_price_source: 'temp_product',
    },
    manual_match_resolution: {
      version: 1,
      temp_product_id: Number(source?.id) || source?.id || null,
      retained_fields: preservesImportedQuote ? ['actual'] : [],
    },
  }
}
