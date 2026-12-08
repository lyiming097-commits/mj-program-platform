/** The prototype prioritizes exact item history, related items, saved supplier, then other suppliers. */
export function partSupplierCandidates(item={},saved={},procurementHistory={}){
 const history=procurementHistory.part||[],name=saved.name||item.name||'',code=item.code||saved.code||'';
 const exact=history.filter(row=>code&&row.code===code||name&&row.name===name);
 const related=history.filter(row=>!exact.includes(row)&&(name&&row.name&&(row.name.includes(name)||name.includes(row.name))||code&&row.code===code));
 const fallback=saved.supplier||item.supplier?[{supplier:saved.supplier||item.supplier,name,code,unit:saved.quantityUnit||item.unit||'件',price:saved.unitPrice??item.price??''}]:[];
 const seen=new Set();return [...exact,...related,...fallback,...history].filter(row=>{if(!row.supplier||seen.has(row.supplier))return false;seen.add(row.supplier);return true;});
}
export function partCommercialDefaults(item={},saved={},procurementHistory={}){
 const candidates=partSupplierCandidates(item,saved,procurementHistory),recent=candidates.find(row=>row.code===item.code||row.name===item.name);
 const supplier=saved.supplier??recent?.supplier??item.supplier??'',matched=candidates.find(row=>row.supplier===supplier);
 return {supplier,price:saved.unitPrice??matched?.price??item.price??'',candidates:candidates.map(row=>row.code===item.code||row.name===item.name?row:{...row,price:''})};
}
export function finishedCommercialDefaults(name,saved={},procurementHistory={}){
 const history=procurementHistory.finished||[],recent=history.find(row=>name.includes(row.name))||history[0];
 return {supplier:saved.supplier||'',price:saved.unitPrice||recent?.price||'',suggestedSupplier:recent?.supplier||'',candidates:history};
}
