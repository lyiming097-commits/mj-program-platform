// Physical quantities share the warehouse's six-decimal precision.
export function scaled(value){
 const match=/^(\d+)(?:\.(\d{1,6}))?$/.exec(String(value));
 if(!match)throw new Error('数量须为最多六位小数的非负数。');
 return BigInt(match[1])*1000000n+BigInt((match[2]||'').padEnd(6,'0'));
}
export function decimal(value){
 const fraction=String(value%1000000n).padStart(6,'0').replace(/0{1,2}$/,'');
 return `${value/1000000n}.${fraction}`;
}
