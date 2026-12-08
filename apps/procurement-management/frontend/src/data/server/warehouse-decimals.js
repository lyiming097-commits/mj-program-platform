// External warehouse facts use six decimals independently of purchase planning.
export function warehouseScaled(value){
 const match=/^(\d+)(?:\.(\d{1,6}))?$/.exec(String(value??0));
 if(!match)throw new Error('仓储数量格式无效');
 return BigInt(match[1])*1000000n+BigInt((match[2]||'').padEnd(6,'0'));
}
export function warehouseDecimal(value){return `${value/1000000n}.${String(value%1000000n).padStart(6,'0')}`;}
export const warehouseSum=values=>warehouseDecimal(values.reduce((sum,value)=>sum+warehouseScaled(value),0n));
export function warehouseDifference(left,right){const value=warehouseScaled(left)-warehouseScaled(right);return warehouseDecimal(value<0n?0n:value);}
