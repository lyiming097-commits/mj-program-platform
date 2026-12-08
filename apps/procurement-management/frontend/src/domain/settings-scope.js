export const cloneSettings = value => {
  if (value == null) return value;
  const draft = JSON.parse(JSON.stringify(Object.fromEntries(Object.entries(value)
    .filter(([key]) => ['schemaVersion', 'options', 'productRules', 'workflow', 'supplier'].includes(key)))));
  if (draft.options) draft.options = Object.fromEntries(Object.entries(draft.options)
    .filter(([key]) => ['demandTypes', 'materialTypes'].includes(key)));
  if (draft.productRules && typeof draft.productRules === 'object') delete draft.productRules.seriesPurchasers;
  return draft;
};

/**
 * Procurement settings are public to the app. Keep this parser as a
 * compatibility seam so old links containing scope=ledger still open the
 * public settings page without selecting a ledger.
 */
export function settingsContext(search) {
  const query = new URLSearchParams(search || '');
  return {
    scope: 'global',
    ledgerId: '',
    legacyScope: query.get('scope') === 'ledger' || query.get('tab') === 'displayLabels',
  };
}
