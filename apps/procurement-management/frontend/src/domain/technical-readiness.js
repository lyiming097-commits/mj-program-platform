export function technicalReadiness(task,product,split,kind){
 const value=[split?.[kind+'Status'],split?.[kind],product[kind+'Status'],product[kind],task[kind+'Status'],task[kind]].find(value=>value!==undefined&&value!==null&&value!=='');
 const status=value&&typeof value==='object'?value.status:value;
 const done=status===true||(kind==='drawing'?['已出图','已完成','完成','done','completed']:['已完成','完成','done','completed']).includes(String(status??'').trim().toLowerCase());
 return {done,label:kind==='drawing'?(done?'已出图':'未出图'):(done?'已完成':'未完成'),next:kind==='drawing'?(done?'未出图':'已出图'):(done?'未完成':'已完成'),field:kind==='drawing'?'图纸情况':'BOM情况'};
}
