export const today=()=>{const d=new Date();return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,10);};
export function addDays(date,amount){const d=new Date(`${date}T12:00:00`);d.setDate(d.getDate()+amount);return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;}
export function daysBetween(start,end){const result=[];for(let d=start;d&&d<=end&&result.length<366;d=addDays(d,1))result.push(d);return result;}
