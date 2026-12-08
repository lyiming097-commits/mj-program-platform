import { renderStandardContract } from './standard-contract-document.js';

export async function renderContract(data) {
  return renderStandardContract({ ...data, number: data.contractNumber || (data.server && data.server.documentOrigin !== 'legacy' ? '待生成' : data.number) });
}

// Raster A4 pages share one PDF page tree; preview and export use identical canvases.
export async function contractPdf(value) {
  const pages=Array.isArray(value)?value:[value];
  const encode=s=>new TextEncoder().encode(s),chunks=[encode('%PDF-1.4\n')],offsets=[0];let length=chunks[0].length;
  const add=bytes=>{chunks.push(bytes);length+=bytes.length;};
  const object=(id,parts)=>{offsets[id]=length;add(encode(`${id} 0 obj\n`));for(const part of parts)add(typeof part==='string'?encode(part):part);add(encode('\nendobj\n'));};
  object(1,['<< /Type /Catalog /Pages 2 0 R >>']);
  object(2,[`<< /Type /Pages /Kids [${pages.map((_,i)=>`${3+i*3} 0 R`).join(' ')}] /Count ${pages.length} >>`]);
  for(const [index,canvas] of pages.entries()) {
    const id=3+index*3,jpeg=new Uint8Array(await (await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.95))).arrayBuffer());
    object(id,[`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595.276 841.89] /Resources << /XObject << /Image ${id+1} 0 R >> >> /Contents ${id+2} 0 R >>`]);
    object(id+1,[`<< /Type /XObject /Subtype /Image /Width ${canvas.width} /Height ${canvas.height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpeg.length} >>\nstream\n`,jpeg,'\nendstream']);
    const content='q 595.276 0 0 841.89 0 0 cm /Image Do Q\n';
    object(id+2,[`<< /Length ${encode(content).length} >>\nstream\n${content}endstream`]);
  }
  const xref=length,count=3+pages.length*3;
  add(encode(`xref\n0 ${count}\n0000000000 65535 f \n`+offsets.slice(1).map(o=>String(o).padStart(10,'0')+' 00000 n \n').join('')+`trailer\n<< /Size ${count} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`));
  return new Blob(chunks,{type:'application/pdf'});
}
export function downloadContract(blob,number) {
  const url=URL.createObjectURL(blob), a=document.createElement('a');
  a.href=url;a.download=String(number).replace(/[<>:"/\\|?*\x00-\x1f]/g,'_')+'.pdf';a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}

export async function printDocumentPages(pages, target, title) {
  if(!target || target.closed)throw new Error('打印窗口未打开，请允许浏览器打开打印窗口后重试。');
  target.document.title=title;
  const style=target.document.createElement('style');
  style.textContent='@page{size:A4;margin:0}body{margin:0}img{display:block;width:210mm;height:297mm;break-after:page}img:last-child{break-after:auto}';
  target.document.head.append(style);
  for(const page of (Array.isArray(pages)?pages:[pages])){const image=target.document.createElement('img');image.alt=title;image.src=page.toDataURL('image/png');target.document.body.append(image);await image.decode();}
  target.focus();target.print();
}
