import { formatDecimal } from './stock-quantity.js';
import { moneyText, sumMoney } from './money.js';
import { contractAmount } from './contracts.js';
import { warehouseSum } from '../data/server/warehouse-decimals.js';

/** Curated purchasing facts; contract terms and approval fields never enter this document. */
export function orderDocument(purchase, taskId = '') {
  const order = purchase.server;
  const sources = (order?.allocations || []).filter(row => !taskId || row.taskId === taskId);
  const rows = order?.lines?.length ? order.lines : [{id:purchase.id,itemName:purchase.name,
    itemCode:purchase.code,model:purchase.model,unit:purchase.unit,quantity:purchase.quantity,
    unitPrice:purchase.price,requiredDate:purchase.due,note:purchase.itemRemark}];
  const lines = rows.map(row => {
    const allocations = sources.filter(source => source.orderLineId === row.id);
    const quantity = taskId ? warehouseSum(allocations.map(source => source.quantity)) : row.quantity;
    return {code:row.itemCode || '',name:row.itemName || '',model:row.model || '',unit:row.unit || '',
      quantity,price:row.unitPrice,amount:taskId && allocations.every(source=>source.amount!=null) ? sumMoney(allocations.map(source=>source.amount)) : !taskId && row.lineAmount != null ? row.lineAmount : contractAmount(quantity,row.unitPrice),due:row.requiredDate || order?.requiredDate || '',
      note:row.note || '',sources:allocations.map(source => [source.orderNumber || source.taskId,
        source.productName,source.sourcePath,`${formatDecimal(source.quantity)} ${row.unit}`,
        source.allocationKind==='extra_stock'?'额外备库':'任务需求'].filter(Boolean).join(' · '))};
  }).filter(row => !taskId || Number(row.quantity)>0);
  return {title:purchase.contractKind==='outsourcing'?'委外单':'采购单',
    number:purchase.purchaseOrderNumber || purchase.number || '',company:purchase.buyerCompany || '',
    supplier:purchase.supplier || '',buyer:purchase.buyer || '',scope:taskId?'当前来源订单':'整张单据',
    lines,total:sumMoney(lines.map(row=>row.amount)),note:purchase.note || ''};
}

const PAGE = {width:1240,height:1754,margin:64,font:22,line:30,padding:12};
const widths = [290,190,120,72,140,140,160];
const text = value => String(value ?? '');
function wrap(ctx,value,width) {
  const lines=[];
  for(const paragraph of text(value).split('\n')) {
    let line='';
    for(const char of paragraph) {
      if(line && ctx.measureText(line+char).width>width){lines.push(line);line='';}
      line+=char;
    }
    lines.push(line);
  }
  return lines;
}

/** Paginated A4 canvases, shared by printing and PDF export. Long cells continue on the next page. */
export async function renderOrderDocument(data) {
  await document.fonts.ready;
  const pages=[];let ctx,y;
  const newPage=()=>{
    const canvas=document.createElement('canvas');canvas.width=PAGE.width;canvas.height=PAGE.height;
    ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height);
    ctx.fillStyle='#111';ctx.textBaseline='top';ctx.font='bold 36px sans-serif';
    ctx.fillText(data.title,PAGE.margin,PAGE.margin);
    ctx.font=`${PAGE.font}px sans-serif`;y=124;
    for(const value of [`单号：${data.number}`,`公司账套：${data.company}`,`供方：${data.supplier}`,
      `负责人：${data.buyer}　范围：${data.scope}`]) {
      for(const line of wrap(ctx,value,PAGE.width-PAGE.margin*2)){ctx.fillText(line,PAGE.margin,y);y+=PAGE.line;}
    }
    y+=16;pages.push(canvas);
  };
  const tableRow=(cells,header=false)=>{
    ctx.font=`${header?'bold ':''}${PAGE.font}px sans-serif`;
    const wrapped=cells.map((value,index)=>wrap(ctx,value,widths[index]-PAGE.padding*2));
    let offset=0,total=Math.max(...wrapped.map(lines=>lines.length));
    while(offset<total) {
      let available=Math.floor((PAGE.height-PAGE.margin-y-PAGE.padding*2)/PAGE.line);
      if(available<1){newPage();tableRow(['物料 / 来源','规格型号','数量','单位','含税单价','金额','交期'],true);available=Math.floor((PAGE.height-PAGE.margin-y-PAGE.padding*2)/PAGE.line);}
      const count=Math.min(total-offset,available),height=count*PAGE.line+PAGE.padding*2;let x=PAGE.margin;
      ctx.font=`${header?'bold ':''}${PAGE.font}px sans-serif`;ctx.strokeStyle='#777';
      cells.forEach((_,index)=>{
        ctx.strokeRect(x,y,widths[index],height);
        wrapped[index].slice(offset,offset+count).forEach((line,n)=>ctx.fillText(line,x+PAGE.padding,y+PAGE.padding+n*PAGE.line));
        x+=widths[index];
      });
      y+=height;offset+=count;
    }
  };
  newPage();tableRow(['物料 / 来源','规格型号','数量','单位','含税单价','金额','交期'],true);
  for(const row of data.lines)tableRow([[row.name,row.code,...row.sources,row.note].filter(Boolean).join('\n'),
    row.model,formatDecimal(row.quantity),row.unit,moneyText(row.price),moneyText(row.amount),row.due]);
  ctx.font=`${PAGE.font}px sans-serif`;
  for(const value of [`金额合计：${moneyText(data.total)}`,`备注：${data.note}`]) {
    for(const line of wrap(ctx,value,PAGE.width-PAGE.margin*2)) {
      if(y+PAGE.line>PAGE.height-PAGE.margin)newPage();
      ctx.fillText(line,PAGE.margin,y+8);y+=PAGE.line;
    }
  }
  return pages;
}
