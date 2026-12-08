const headers=['调出公司编码','调出公司名称','调入公司编码','调入公司名称','调出物料编码','调出物料名称','调出批次','调出仓库','调出库位','调入物料编码','调入物料名称','调入规格','调入单位','调入批次','调入仓库','调入库位'];

export function withTransferExport(data,records) {
  if(!records.some(row=>row.kind==='transfer'||row.sourceType==='transfer'||row.toCompanyId))return data;
  let index=0;
  return {headers:[...data.headers,...headers],rows:records.flatMap(record=>(record.items?.length?record.items:[{}]).map(line=>{
    const transfer=record.kind==='transfer'||record.sourceType==='transfer'||record.toCompanyId;
    const values=transfer?[record.fromCompanyCode||record.companyCode,record.fromCompanyName||record.companyName,
      record.toCompanyCode||record.companyCode,record.toCompanyName||record.companyName,line.materialCode||line.code,line.materialName||line.name,
      line.batchNo||line.batch,record.from,line.fromLocation||line.fromLocationCode,line.toMaterialCode||line.code,line.toMaterialName||line.name,
      line.toSpecification??line.spec,line.toUnit||line.unit,line.toBatchNo||'',record.to,line.toLocation||line.toLocationCode]:headers.map(()=>'');
    return [...data.rows[index++],...values];
  }))};
}
