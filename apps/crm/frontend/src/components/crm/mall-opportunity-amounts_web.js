function nullableNumber(value) {
  if (value === null || value === undefined || value === '') return null;
  const number = Number(value);
  if (!Number.isFinite(number)) throw new Error('商城金额返回格式异常');
  return number;
}

function nullableBoolean(value) {
  if (value === null || value === undefined || value === '') return null;
  if (typeof value !== 'boolean') throw new Error('商城金额返回格式异常');
  return value;
}

function anomalyTextList(value) {
  if (value === null || value === undefined) return [];
  if (!Array.isArray(value) || value.some(item => typeof item !== 'string')) {
    throw new Error('商城异常信息返回格式异常');
  }
  return [...new Set(value.map(item => item.trim()).filter(Boolean))];
}

export const anomalyNoteRoles = [
  { key: 'sales_manager', label: '销售经理' },
  { key: 'sales_supervisor', label: '销售主管' },
  { key: 'business', label: '商务' },
  { key: 'finance', label: '财务' },
];
export const anomalyNoteFilterOptions = [
  { value: '', label: '不限' },
  { value: 'filled', label: '已填写' },
  { value: 'unfilled', label: '未填写' },
];
const isActiveNoteFilter = value => value === 'filled' || value === 'unfilled';

export function anomalyNoteFilterCount(filters = {}) {
  return anomalyNoteRoles.filter(role => isActiveNoteFilter(filters[role.key])).length;
}

export function matchesMallAnomalyNoteFilters(metrics, filters = {}) {
  const activeRoles = anomalyNoteRoles.filter(role => isActiveNoteFilter(filters[role.key]));
  if (!activeRoles.length) return true;
  // Use the same current-version notes as the card, but revoked/invalidated
  // explanations remain display-only. Historical notes never satisfy a filter.
  const filledRoles = new Set(mallAnomalyExplanationEntries(metrics)
    .filter(note => note.status === 'pending' || note.status === 'confirmed_normal')
    .map(note => note.role));
  // A role is filled when any current linked solution has its effective note.
  // The caller must wait for the batch to load before treating missing data as unfilled.
  return activeRoles.every(role => filledRoles.has(role.key) === (filters[role.key] === 'filled'));
}

const hasExplanation = review => Boolean(review?.reason?.trim() || anomalyNoteRoles.some(role => review?.roleNotes?.[role.key]?.content?.trim()));

export function mallAnomalyExplanationEntries(metrics) {
  const entries = [];
  const reviews = metrics?.pricingAnomalyReviews || [];
  for (const review of reviews) {
    const notes = review.roleNotes && Object.keys(review.roleNotes).length ? review.roleNotes
      : review.reason?.trim() ? { finance: { content: review.reason.trim() } } : {};
    for (const role of anomalyNoteRoles) {
      const note = notes[role.key];
      if (!note?.content?.trim()) continue;
      entries.push({ ...note, role: role.key, roleLabel: role.label, solutionId: review.solutionId,
        solutionName: review.solutionName || review.projectName, showSource: reviews.length > 1, status: review.status,
        key: `current-${review.solutionId}-${role.key}` });
    }
  }
  return entries;
}

export async function collectMallOpportunityAmounts(loadAmounts) {
  const data = await loadAmounts();
  const rows = data?.items;
  if (!Array.isArray(rows)) throw new Error('商城金额返回格式异常');
  const amounts = new Map();
  for (const row of rows) {
    const opportunityId = String(row?.opportunityId || '').trim();
    if (!opportunityId) throw new Error('商城金额返回格式异常');
    const salespersonQuoteTotal = nullableNumber(row.salespersonQuoteTotal);
    const expectedOrderTotal = nullableNumber(
      row.expectedOrderTotal ?? row.salespersonQuoteTotal,
    );
    amounts.set(opportunityId, {
      opportunityId,
      ...(typeof row.projectDetailUrl === 'string' && row.projectDetailUrl.trim()
        ? { projectDetailUrl: row.projectDetailUrl.trim() } : {}),
      hasPricingAnomaly: nullableBoolean(row.hasPricingAnomaly),
      pricingAnomalyCodes: anomalyTextList(row.pricingAnomalyCodes),
      pricingAnomalyReasons: anomalyTextList(row.pricingAnomalyReasons),
      pricingAnomalyReviews: Array.isArray(row.pricingAnomalyReviews)
        ? row.pricingAnomalyReviews.filter(hasExplanation)
        : [],
      ...(Array.isArray(row.pricingAnomalyReviewHistory) && row.pricingAnomalyReviewHistory.length
        ? { pricingAnomalyReviewHistory: row.pricingAnomalyReviewHistory.filter(hasExplanation) }
        : {}),
      orderType: String(row.orderType || '').trim(),
      breakdownComplete: nullableBoolean(row.breakdownComplete),
      expectedOrderTotal,
      salespersonQuoteTotal,
      ownProductAmount: nullableNumber(row.ownProductAmount),
      cooperativeProductAmount: nullableNumber(row.cooperativeProductAmount),
      a1Total: nullableNumber(row.a1Total),
      auxiliaryFeeApplicable: nullableBoolean(row.auxiliaryFeeApplicable),
      auxiliaryFeeTotal: nullableNumber(row.auxiliaryFeeTotal),
      grossProfit: nullableNumber(row.grossProfit),
      grossMarginRate: nullableNumber(row.grossMarginRate),
      ownProductA1Total: nullableNumber(row.ownProductA1Total),
      ...(row.specialPricing ? { specialPricing: row.specialPricing } : {}),
    });
  }
  return amounts;
}

export function mallAnomalyExplanation(metrics) {
  const reasonText = review => review.reason?.trim() || anomalyNoteRoles
    .filter(role => review.roleNotes?.[role.key]?.content?.trim())
    .map(role => `${role.label}：${review.roleNotes[role.key].content.trim()}`).join('；');
  const reviews = metrics?.pricingAnomalyReviews || [];
  const explanation = reviews.map(review => {
    const state = review.status === 'revoked' ? '【已撤销】'
      : review.status === 'invalidated' ? '【已失效】' : '';
    const source = reviews.length > 1
      ? `${review.projectName || review.solutionName || `方案${review.solutionId}`}：` : '';
    return `${source}${state}${reasonText(review)}`;
  }).join('；');
  const current = explanation || (metrics?.hasPricingAnomaly === true
    ? metrics.pricingAnomalyReasons?.join(' · ') || '暂无具体说明' : '');
  return current;
}

export const mallSolutionStatusOptions = [
  { value: 'normal', label: '无异常' },
  { value: 'anomalous', label: '异常' },
  { value: 'reviewed', label: '异常已人工标记' },
];

export function mallOpportunityQuotationAmount(metrics) {
  return [metrics?.expectedOrderTotal, metrics?.salespersonQuoteTotal].find(amount => Number.isFinite(amount) && amount > 0) ?? null;
}

export function mallSolutionStatus(metrics) {
  // A still-anomalous linked solution takes precedence over another reviewed one.
  if (metrics?.hasPricingAnomaly === true) return 'anomalous';
  if (metrics?.hasPricingAnomaly !== false) return '';
  if (metrics.pricingAnomalyReviews?.some(review => review.status === 'confirmed_normal')) return 'reviewed';
  return 'normal';
}
