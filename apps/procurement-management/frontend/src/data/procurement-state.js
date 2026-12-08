/** Empty runtime state. Prototype fixtures are imported only by acceptance tests. */
export function createEmptyState() {
  return {
    version: 6,
    context: { account: '', role: 'admin', procurementRole: 'admin' },
    modules: { procurement: { data: null, storage: {}, ui: {} }, workshop: { data: null, storage: {}, ui: {} } },
    tasks: [], inventory: [], purchases: [], boms: {}, stockDemands: [], table: null, sequence: 1,
  };
}
