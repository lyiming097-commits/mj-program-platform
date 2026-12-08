// Store-only ZIP download; no package extraction or execution.
const table = new Uint32Array(256).map((_,n) => { for(let i=0;i<8;i++) n=n&1?0xedb88320^(n>>>1):n>>>1; return n>>>0; });
export async function folderZip(files, read) {
  const parts=[],central=[];let offset=0;
  for(const file of files){
    const blob=await read(file.id), name=new TextEncoder().encode(file.path);let crc=0xffffffff;
    const reader=blob.stream().getReader();try{while(true){const {done,value}=await reader.read();if(done)break;for(const b of value)crc=table[(crc^b)&255]^(crc>>>8);}}finally{reader.releaseLock();}crc=(crc^0xffffffff)>>>0;
    const head=new Uint8Array(30+name.length),v=new DataView(head.buffer);v.setUint32(0,0x04034b50,true);v.setUint16(4,20,true);v.setUint16(6,0x800,true);v.setUint32(14,crc,true);v.setUint32(18,blob.size,true);v.setUint32(22,blob.size,true);v.setUint16(26,name.length,true);head.set(name,30);
    const row=new Uint8Array(46+name.length),c=new DataView(row.buffer);c.setUint32(0,0x02014b50,true);c.setUint16(4,20,true);c.setUint16(6,20,true);c.setUint16(8,0x800,true);c.setUint32(16,crc,true);c.setUint32(20,blob.size,true);c.setUint32(24,blob.size,true);c.setUint16(28,name.length,true);c.setUint32(42,offset,true);row.set(name,46);parts.push(head,blob);central.push(row);offset+=head.length+blob.size;
  }
  const size=central.reduce((n,r)=>n+r.length,0),end=new Uint8Array(22),e=new DataView(end.buffer);e.setUint32(0,0x06054b50,true);e.setUint16(8,files.length,true);e.setUint16(10,files.length,true);e.setUint32(12,size,true);e.setUint32(16,offset,true);return new Blob([...parts,...central,end],{type:'application/zip'});
}
