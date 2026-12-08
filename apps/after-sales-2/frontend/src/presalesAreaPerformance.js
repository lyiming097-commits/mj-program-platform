import { apiGet, apiPatch, apiFetchRaw } from '@/api';
export const areaRoles = [
  { key:'spatial', label:'空间设计', coefficient:null }, { key:'modeling', label:'建模', coefficient:'0.4' },
  { key:'rendering', label:'渲染', coefficient:'0.8' }, { key:'video', label:'视频', coefficient:'0.6' },
  { key:'construction', label:'施工图', coefficient:'0.7' }, { key:'electrical', label:'强弱电', coefficient:'0.6' },
  { key:'visual', label:'视觉设计', coefficient:'0.3' },
];
const root='/api/after-sales-2/presales';
export const areaApi={
  detail:id=>apiGet(`${root}/projects/${id}/area-performance`),
  save:(id,body)=>apiPatch(`${root}/projects/${id}/area-performance`,body),
  report:params=>apiGet(`${root}/area-performance/report`,params),
  export:(params,kind)=>apiFetchRaw(`${root}/area-performance/report`,{}, {...params,export:kind}),
};
export const areaText = value => value === null || value === undefined || value === '' ? '待完善' : String(value);
export const areaHeaders = ['项目','总面积（㎡）','设计面积（㎡）','难度','难度系数','最终设计阶段','阶段系数','项目结果','结果系数','绩效面积（㎡）',...areaRoles.flatMap(r=>[r.label+'人员',r.label+'计分面积（㎡）'])];
export const personAreaHeaders = ['人员','部门',...areaRoles.map(r=>r.label+'（㎡）'),'面积合计（㎡）','部门占比','贡献项目'];
export function areaRowCells(row) {
  const fallback = row.unavailable ? '未接入' : '待完善';
  const value = (raw, missing) => raw === null || raw === undefined || raw === '' ? missing : raw;
  return [row.name, value(row.totalArea, '未填写'), value(row.designArea, '未填写'), ...['difficultyName','difficultyCoefficient','stageName','stageCoefficient','resultName','resultCoefficient','performanceArea'].map(k=>value(row[k], fallback)+(k.endsWith('Name')&&row.historicalCoefficientFields?.includes(k.slice(0,-4))?'（历史配置）':'')),
    ...areaRoles.flatMap(r=>{const role=row.roles?.find(v=>v.key===r.key);return [role?.people.map(p=>`${p.name} ${p.percent}%`).join('；') || (role?.state==='excluded'?'不参与':fallback),role?.area ?? fallback];})];
}
export const personAreaCells = p => [p.name,p.departmentNames.join(' / ') || '未匹配部门',...areaRoles.map(r=>areaText(p.roleAreas[r.key])+(p.rolePendingCounts?.[r.key]&&p.roleAreas[r.key]!==null?'（另有待完善）':'')),areaText(p.totalArea)+(p.pendingCount?`（另有${p.pendingCount}项待完善）`:''),p.sharePercent===null?'—':p.sharePercent+'%',p.contributions.map(c=>`${c.projectName} / ${c.role} / ${areaText(c.area)}㎡`).join('；')];
