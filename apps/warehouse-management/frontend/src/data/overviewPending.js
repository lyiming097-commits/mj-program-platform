import { pageRows } from './listAdapters.js';

export const PENDING_KINDS = ['inbound', 'outbound'];

// Each queue owns a query slot, not a filtered view of the entity cache.
export function createOverviewPending({ state, queries }) {
  function name(kind) {
    if (!PENDING_KINDS.includes(kind)) throw new Error('未知待处理工作类型');
    return `overview-pending-${kind}`;
  }
  const result = kind => queries.pageState(name(kind));
  const rows = kind => pageRows(state, 'overview', result(kind).items);
  async function load(kind, { page, pageSize, retry = false } = {}) {
    const saved = result(kind);
    const previous = retry ? saved.params || saved.pagination : saved.pagination;
    try {
      return await queries.page(name(kind), 'overview', {
        section: 'pending', kind,
        page: page ?? (pageSize === undefined ? previous.page : 1),
        pageSize: pageSize ?? previous.pageSize,
      }, { force: retry });
    } catch {
      // The slot keeps its last successful page and exposes an explicit retry.
      return null;
    }
  }
  return { name, result, rows, load };
}
