export const AUXILIARY_FEE_DEFINITIONS = [
  { key: 'freight', label: '运费', hint: '总体积 × 运费单价 × 运输距离' },
  { key: 'unloading', label: '卸货费', hint: '按重量或体积自动核算' },
  { key: 'upstairs', label: '搬楼费', hint: '按重量或体积 × 楼层数自动核算' },
  { key: 'installation', label: '安装费', hint: '现场安装、组装费用' },
  { key: 'debugging', label: '调试费', hint: '现场调试、培训费用' },
  { key: 'cooperation', label: '合作费', manualOnly: true },
]

function numericOrNull(value) {
  if (value === null || value === undefined || value === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? Math.max(parsed, 0) : null
}

export function emptyAuxiliaryFees() {
  return { mode: 'manual', items: [] }
}

function emptyLegacyAuxiliaryFees() {
  return {
    distanceKm: null,
    freightUnitPrice: null,
    pricing: {
      unloading: {
        basis: 'volume',
        weightUnitPrice: null,
        volumeUnitPrice: null,
      },
      upstairs: {
        basis: 'volume',
        weightUnitPrice: null,
        volumeUnitPrice: null,
        floors: 1,
      },
    },
    items: AUXILIARY_FEE_DEFINITIONS.filter(item => !item.manualOnly).map(({ key }) => ({
      key,
      // All five fee types are always part of the calculation. Responsibility
      // and amount remain editable, but there is no longer a per-fee switch.
      enabled: true,
      responsibility: 'customer',
      amount: 0,
      note: '',
    })),
    // Product-sales service fees are selected per solution line.  Each entry
    // also stores the unit amount captured at selection time so archive price
    // changes cannot rewrite an existing draft/version.
    serviceSelections: {},
  }
}

export function normalizeAuxiliaryFees(value) {
  if (!value || typeof value !== 'object' || !Object.keys(value).length) return emptyAuxiliaryFees()
  if (value.mode === 'manual') {
    const ids = new Set()
    return {
      mode: 'manual',
      items: (Array.isArray(value.items) ? value.items : []).filter(row => row && typeof row === 'object').map((row, index) => {
        let id = String(row.id || `fee-${index + 1}`).slice(0, 64)
        let suffix = 1
        while (ids.has(id)) id = `fee-${index + 1}-${suffix++}`
        ids.add(id)
        const definition = AUXILIARY_FEE_DEFINITIONS.find(item => item.key === row.key)
        const amount = numericOrNull(row.amount)
        return {
          id,
          key: definition?.key || 'other',
          name: definition?.label || String(row.name ?? '').slice(0, 100),
          amount: amount === null ? null : Math.round((amount + Number.EPSILON) * 100) / 100,
          enabled: true,
          responsibility: 'solution',
        }
      }),
    }
  }
  const defaults = emptyLegacyAuxiliaryFees()
  defaults.distanceKm = numericOrNull(value.distanceKm ?? value.distance_km)
  defaults.freightUnitPrice = numericOrNull(value.freightUnitPrice ?? value.freight_unit_price)
  const sourcePricing = value.pricing && typeof value.pricing === 'object' ? value.pricing : {}
  for (const key of ['unloading', 'upstairs']) {
    const source = sourcePricing[key] && typeof sourcePricing[key] === 'object' ? sourcePricing[key] : {}
    const fallback = value[key] && typeof value[key] === 'object' ? value[key] : {}
    const pricing = defaults.pricing[key]
    const basis = String(source.basis ?? source.mode ?? fallback.basis ?? fallback.mode ?? '').trim().toLowerCase()
    pricing.basis = basis === 'weight' || basis === 'volume' ? basis : pricing.basis
    pricing.weightUnitPrice = numericOrNull(
      source.weightUnitPrice ?? source.weight_unit_price ?? fallback.weightUnitPrice ?? fallback.weight_unit_price,
    )
    pricing.volumeUnitPrice = numericOrNull(
      source.volumeUnitPrice ?? source.volume_unit_price ?? fallback.volumeUnitPrice ?? fallback.volume_unit_price,
    )
    if (key === 'upstairs') {
      const floors = numericOrNull(source.floors ?? fallback.floors)
      pricing.floors = floors === null ? 1 : Math.max(1, Math.round(floors))
    }
  }
  const sourceItems = Array.isArray(value.items) ? value.items : []
  defaults.items = defaults.items.map((item) => {
    const source = sourceItems.find(row => row && row.key === item.key) || value[item.key]
    if (!source || typeof source !== 'object') return item
    return {
      ...item,
      // Keep this field for backwards-compatible payloads, while treating all
      // fee types as enabled now that the UI no longer exposes checkboxes.
      enabled: true,
      responsibility: source.responsibility === 'solution' ? 'solution' : 'customer',
      amount: numericOrNull(source.amount) ?? 0,
      note: String(source.note ?? '').trim(),
    }
  })
  const sourceSelections = value.serviceSelections ?? value.service_selections
  if (sourceSelections && typeof sourceSelections === 'object' && !Array.isArray(sourceSelections)) {
    defaults.serviceSelections = Object.fromEntries(
      Object.entries(sourceSelections).flatMap(([identity, source]) => {
        if (!source || typeof source !== 'object' || Array.isArray(source)) return []
        const selection = {}
        for (const key of ['installation', 'debugging']) {
          const entry = source[key]
          if (!entry || typeof entry !== 'object') continue
          selection[key] = {
            selected: Boolean(entry.selected ?? entry.enabled),
            unitAmount: numericOrNull(entry.unitAmount ?? entry.unit_amount),
            totalAmount: numericOrNull(entry.totalAmount ?? entry.total_amount),
            productId: entry.productId ?? entry.product_id ?? null,
            productName: String(entry.productName ?? entry.product_name ?? '').trim(),
          }
        }
        return Object.keys(selection).length ? [[String(identity), selection]] : []
      }),
    )
  } else {
    // A missing key identifies a legacy scheme-level installation/debugging
    // payload. Keep its stored totals instead of silently replacing them with
    // an empty per-line selection map.
    defaults.serviceSelections = null
  }
  return defaults
}

const SERVICE_FEE_KEYS = Object.freeze(['installation', 'debugging'])

function booleanLike(value) {
  if (typeof value === 'boolean') return value
  if (typeof value === 'number') return value !== 0
  return ['1', 'true', 'yes', 'y', '是', '有', 'on'].includes(String(value ?? '').trim().toLowerCase())
}

function serviceRowIdentity(row) {
  return String(row?.lineage_key || row?.id || `${row?.product_id || ''}-${row?.classroom_type || ''}`)
}

function serviceFeeSnapshot(row, key, storedSelection) {
  const snapshot = row?.snapshot_json || {}
  const rawAmount = snapshot[`${key}_fee`] ?? snapshot[`${key}Fee`] ?? row?.[`${key}_fee`] ?? row?.[`${key}Fee`]
  const capturedAmount = Number(storedSelection?.unitAmount ?? storedSelection?.unit_amount)
  const currentAmount = Number(rawAmount)
  const unitAmount = Number.isFinite(capturedAmount) && capturedAmount >= 0
    ? capturedAmount
    : (Number.isFinite(currentAmount) && currentAmount >= 0 ? currentAmount : 0)
  const hasKey = key === 'installation' ? 'has_installation_fee' : 'has_debugging_fee'
  const hasCamelKey = key === 'installation' ? 'hasInstallationFee' : 'hasDebuggingFee'
  const hasFee = booleanLike(snapshot[hasKey] ?? snapshot[hasCamelKey] ?? row?.[hasKey] ?? row?.[hasCamelKey])
    || unitAmount > 0
    || Boolean(storedSelection)
  return { hasFee, unitAmount }
}

export function withAutomaticServiceSelections(value, items, quantityForRow = row => Number(row?.quantity) || 0) {
  const normalized = normalizeAuxiliaryFees(value)
  if (normalized.mode === 'manual') return normalized
  const previousSelections = normalized.serviceSelections && typeof normalized.serviceSelections === 'object'
    ? normalized.serviceSelections
    : {}
  const serviceSelections = {}

  for (const row of Array.isArray(items) ? items : []) {
    const identity = serviceRowIdentity(row)
    const previous = previousSelections[identity] && typeof previousSelections[identity] === 'object'
      ? previousSelections[identity]
      : {}
    const next = {}
    for (const key of SERVICE_FEE_KEYS) {
      const details = serviceFeeSnapshot(row, key, previous[key])
      if (!details.hasFee) continue
      next[key] = {
        selected: true,
        unitAmount: details.unitAmount,
        totalAmount: details.unitAmount * Math.max(Number(quantityForRow(row)) || 0, 0),
        productId: row?.product_id ?? null,
        productName: String(row?.snapshot_json?.name || row?.product_name || '').trim(),
      }
    }
    if (Object.keys(next).length) serviceSelections[identity] = next
  }

  return { ...normalized, serviceSelections }
}

function numberFrom(value) {
  if (value === null || value === undefined || value === '') return 0
  if (typeof value === 'number') return Number.isFinite(value) ? value : 0
  const match = String(value).replace(/,/g, '').match(/-?\d+(?:\.\d+)?/)
  return match ? Number(match[0]) || 0 : 0
}

function measurementFromSnapshot(snapshot, kind) {
  const names = kind === 'weight'
    ? ['weight_kg', 'gross_weight_kg', 'net_weight_kg', 'weight', 'gross_weight', 'grossWeight', 'netWeight']
    : ['volume_m3', 'package_volume_m3', 'volume', 'package_volume', 'volumeM3']
  const normalizedNames = names.map(name => String(name).replace(/[^a-z0-9]/gi, '').toLowerCase())
  const containers = [
    snapshot,
    snapshot?.archive_parameters,
    snapshot?.archiveParameters,
    snapshot?.parameters,
    snapshot?.product_parameters,
    snapshot?.productParameters,
    snapshot?.product_archive,
    snapshot?.productArchive,
    snapshot?.attrs,
    snapshot?.attributes,
    snapshot?.base_info,
    snapshot?.baseInfo,
  ]
  for (const container of containers) {
    if (!container || typeof container !== 'object') continue
    if (!Array.isArray(container)) {
      for (const name of names) {
        if (container[name] !== undefined && container[name] !== null && container[name] !== '') return numberFrom(container[name])
      }
    }
    const rows = Array.isArray(container) ? container : Object.values(container)
    const match = rows.find(row => {
      if (!row || typeof row !== 'object') return false
      const key = String(row.key || row.name || row.label || row.field || '').replace(/[^a-z0-9]/gi, '').toLowerCase()
      return normalizedNames.includes(key)
    })
    if (match) return numberFrom(match.value ?? match.text ?? match.content ?? match.val)
  }
  if (kind === 'volume') {
    for (const container of containers) {
      const packageSize = container?.packageSize || container?.package_size
      if (!packageSize || typeof packageSize !== 'object') continue
      const value = packageSize.volumeM3 ?? packageSize.volume_m3 ?? packageSize.volume
      if (value !== undefined && value !== null && value !== '') return numberFrom(value)
    }
  }
  return 0
}

export function withAutomaticAuxiliaryAmounts(value, items, quantityForRow = row => Number(row?.quantity) || 0) {
  const normalized = withAutomaticServiceSelections(value, items, quantityForRow)
  if (normalized.mode === 'manual') return normalized
  const rows = Array.isArray(items) ? items : []
  const totals = rows.reduce((result, row) => {
    const quantity = Math.max(Number(quantityForRow(row)) || 0, 0)
    const snapshot = row?.snapshot_json || {}
    result.weight += measurementFromSnapshot(snapshot, 'weight') * quantity
    result.volume += measurementFromSnapshot(snapshot, 'volume') * quantity
    return result
  }, { weight: 0, volume: 0 })

  const logisticsAmount = (key) => {
    if (key === 'freight') {
      const unitPrice = numericOrNull(normalized.freightUnitPrice)
      if (unitPrice === null) return 0
      return totals.volume * unitPrice * (numericOrNull(normalized.distanceKm) ?? 0)
    }
    const pricing = normalized.pricing?.[key] || {}
    const basis = pricing.basis === 'weight' ? 'weight' : 'volume'
    const unitPrice = numericOrNull(basis === 'weight' ? pricing.weightUnitPrice : pricing.volumeUnitPrice)
    if (unitPrice === null) return 0
    const floors = key === 'upstairs' ? Math.max(Number(pricing.floors) || 1, 1) : 1
    return totals[basis] * unitPrice * floors
  }

  return {
    ...normalized,
    items: normalized.items.map(item => {
      if (['freight', 'unloading', 'upstairs'].includes(item.key)) {
        return { ...item, amount: Math.max(logisticsAmount(item.key), 0) }
      }
      if (SERVICE_FEE_KEYS.includes(item.key)) {
        const amount = rows.reduce((total, row) => {
          const selection = normalized.serviceSelections[serviceRowIdentity(row)]?.[item.key]
          if (!selection?.selected) return total
          const unitAmount = Number(selection.unitAmount ?? selection.unit_amount) || 0
          return total + Math.max(unitAmount, 0) * Math.max(Number(quantityForRow(row)) || 0, 0)
        }, 0)
        return { ...item, amount }
      }
      return { ...item, amount: 0 }
    }),
  }
}

export function auxiliaryFeeTotal(value, responsibility = 'solution') {
  const normalized = normalizeAuxiliaryFees(value)
  const total = normalized.items.reduce((total, item) => (
    total + (item.enabled && item.responsibility === responsibility ? Number(item.amount) || 0 : 0)
  ), 0)
  return normalized.mode === 'manual' ? Math.round((total + Number.EPSILON) * 100) / 100 : total
}

// Convert only the amounts already borne by the scheme. Legacy customer fees
// never contributed to its cost/quote and must not become new scheme costs.
export function toManualAuxiliaryFees(value, items = [], quantityForRow) {
  const normalized = normalizeAuxiliaryFees(value)
  if (normalized.mode === 'manual') return normalized
  const calculated = withAutomaticAuxiliaryAmounts(normalized, items, quantityForRow)
  return normalizeAuxiliaryFees({
    mode: 'manual',
    items: calculated.items.filter(row => row.responsibility === 'solution' && row.amount > 0)
      .map(row => ({ ...row, id: `legacy-${row.key}` })),
  })
}

export function auxiliaryFeeValidationMessage(value) {
  if (value?.mode !== 'manual') return ''
  const index = value.items.findIndex(row => row.key === 'other' && !String(row.name || '').trim())
  return index >= 0 ? `请填写第 ${index + 1} 项辅助费用的名称` : ''
}
