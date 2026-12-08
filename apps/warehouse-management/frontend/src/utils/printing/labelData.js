const DEFAULTS = {'物料条码':[50,30], '批次条码':[60,40], '库位条码':[70,35], '仓库条码':[70,35], '单据条码':[80,40]};
export function labelPrintLayout(label, {rules = [], rule} = {}) {
  const matches = candidate => candidate && String(candidate.companyId) === String(label.companyId) && candidate.type === label.type;
  const selected = rule ? (matches(rule) ? rule : null) : rules.find(candidate => matches(candidate) && candidate.status === '启用');
  const match = String(selected?.template || '').match(/(?:^|\s)(\d+(?:\.\d+)?)\s*[x×X]\s*(\d+(?:\.\d+)?)\s*mm\b/i);
  if (match && Number(match[1]) > 4 && Number(match[2]) > 4) return {width:Number(match[1]),height:Number(match[2]),warning:''};
  const [width,height] = DEFAULTS[label.type] || [60,40];
  return {width,height,warning:`${selected ? '标签模板无法解析' : '没有匹配的启用标签规则'}，本次使用 ${width}×${height}mm 默认尺寸；未修改公司配置。`};
}
