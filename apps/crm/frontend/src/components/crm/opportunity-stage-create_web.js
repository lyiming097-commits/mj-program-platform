export const opportunityStageCreateOptions = {
  '在跟线索': { label: '新增线索', amount: '线索金额', lead: true, next: '确认商机' },
  '确认商机': { label: '新增商机', amount: '商机金额', next: '方案渗透' },
  '方案渗透': { label: '新增方案', amount: '方案金额', total: true, next: '标前准备' },
  '标前准备': { label: '新增标前', amount: '预期金额', total: true, next: '挂网投标' },
  '挂网投标': { label: '新增挂网', amount: '目标金额', total: true, date: '投标日期', next: '中标待签' },
  '中标待签': { label: '新增中标', amount: '中标金额', total: true, date: '交付时间' },
  '失败/放弃': { label: '新增失败/放弃', amount: '原预计金额', lead: true },
};
