// Keep server failures attached to real document/line identities in the draft.
export function outboundBatchFailure(result,groups,type,stage) {
  const details=result.details;
  if(!details)return [];
  const references=Array.isArray(details.items)?details.items:[details];
  return references.flatMap(reference=>{
    const group=Number.isInteger(reference.index)?groups[reference.index]:groups.find(row=>
      reference.clientKey&&row.clientKey===reference.clientKey||reference.id&&row.id===String(reference.id));
    if(!group)return [];
    const line=Number.isInteger(reference.lineIndex)?group.lines[reference.lineIndex]:group.lines.find(row=>
      reference.lineId&&[row.id,row.feedingLineId].includes(String(reference.lineId)));
    const field=type==='production'?(stage==='post'?'actualQuantity':'preparedQuantity')
      :stage==='prepare'?'balanceId':'quantity';
    return [{clientKey:group.clientKey,lineKey:line?.clientKey,field:line?field:'items',
      message:`${group.number}${line?` · 第${group.lines.indexOf(line)+1}行`:''}：${result.message}`}];
  });
}
