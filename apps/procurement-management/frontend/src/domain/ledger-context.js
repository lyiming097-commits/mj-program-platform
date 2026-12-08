/** Ledger scopes always come from the maintained server catalog. */
export function enabledLedgers(ledgers) {
  return Array.isArray(ledgers)
    ? ledgers.filter(ledger => ledger.id && ledger.enabled !== false)
    : [];
}

export function validLedgerScope(ledgers, value) {
  const available = enabledLedgers(ledgers);
  return available.length > 0 && (value === 'all' || available.some(ledger => ledger.id === value));
}

export function resolveLedgerScope(ledgers, ...candidates) {
  return candidates.find(value => validLedgerScope(ledgers, value))
    || (enabledLedgers(ledgers).length ? 'all' : '');
}
