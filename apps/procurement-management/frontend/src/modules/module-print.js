/** Print a record without loading another application page or an iframe. */
export function printModuleRecord(html, number) {
  const focused=document.activeElement, previousTitle=document.title;
  const sheet=document.createElement('section');sheet.className='procurement-module-print';sheet.innerHTML=html;
  const cleanup=()=>{sheet.remove();document.title=previousTitle;focused?.focus({preventScroll:true});};
  document.title=number;document.body.append(sheet);
  window.addEventListener('afterprint',cleanup,{once:true});
  try{window.print();}catch(error){cleanup();throw error;}
}
