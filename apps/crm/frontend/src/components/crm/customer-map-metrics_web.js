export const MAP_METRIC_OPTIONS = ['客户数量', '历史成交', '现有商机'];

export function mapMetricValue(row, metric) {
  const value = Number(metric === '商机金额' || metric === '现有商机' ? row.opportunityAmount
    : metric === '成交金额' || metric === '历史成交' ? row.dealAmount : row.customerCount);
  return Number.isFinite(value) ? value : 0;
}

export function formatMapMetric(value, metric, compact = false) {
  const numeric = Number(value);
  const amount = Number.isFinite(numeric) ? numeric : 0;
  if (metric === '客户数量') return `${amount.toLocaleString('zh-CN')}${compact ? '' : ' 家'}`;
  if (compact) {
    const inWan = Math.abs(amount) >= 10000;
    return `¥${(inWan ? amount / 10000 : amount).toLocaleString('zh-CN', { maximumFractionDigits: 2 })}${inWan ? '万' : ''}`;
  }
  return `¥${amount.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
