export function tableKey(event) {
  if(event.target!==event.currentTarget || !['ArrowLeft','ArrowRight'].includes(event.key))return;
  event.preventDefault();event.currentTarget.scrollLeft+=event.key==='ArrowRight'?160:-160;
}
export function tableDown(event){
  const el=event.currentTarget;el.dataset.dragged='false';
  if(event.button!==0 || event.target.closest('button,input,textarea,select,a,summary,[contenteditable],[role="option"]'))return;
  el.dataset.isDown='true';el.dataset.startX=String(event.pageX);el.dataset.startScroll=String(el.scrollLeft);
}
export function tableMove(event){
  const el=event.currentTarget;if(el.dataset.isDown!=='true')return;
  const distance=event.pageX-Number(el.dataset.startX);if(Math.abs(distance)<=5)return;
  el.dataset.dragged='true';event.preventDefault();el.scrollLeft=Number(el.dataset.startScroll)-distance;
}
export function tableUp(event){event.currentTarget.dataset.isDown='false';}
export function tableClick(event){if(event.currentTarget.dataset.dragged==='true'){event.preventDefault();event.stopPropagation();event.currentTarget.dataset.dragged='false';}}
export const tableScrollEvents={keydown:tableKey,mousedown:tableDown,mousemove:tableMove,mouseup:tableUp,mouseleave:tableUp};
export function downloadCsv(filename,headers,rows){
  const cell=value=>{let text=String(value??'');if(/^[\s]*[=+@\-]/.test(text)&&! /^-?\d+(?:\.\d+)?$/.test(text))text="'"+text;return '"'+text.replaceAll('"','""')+'"';};
  const blob=new Blob(['\ufeff'+[headers,...rows].map(row=>row.map(cell).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'});
  const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
