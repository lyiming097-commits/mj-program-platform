import { splitParameterText } from "./competitorParameters";

export function productArchiveFields(product) {
  if (!product) return [];
  return [
    ["产品ID", product.id],
    ["金蝶代码", product.kingdeeCode],
    ["产品简称", product.shortName],
    ["产品名称", product.fullName],
    ["型号", product.model],
    ["品牌", product.brand],
    ["一级分类", product.productDomain],
    ["二级分类", product.levelTwo || product.categoryA],
    ["三级分类", product.category || product.categoryB],
    ["单位", product.unit],
    ["A1手工价", product.unitPrice],
    ["业务员价格", product.salespersonPrice],
    ["经销商价", product.distributorPrice],
    ["预算价", product.budgetPrice],
    ["市场参考价", product.marketReferencePrice],
    ["投标参数", product.bidPara, "parameter"],
    ["招标参数", product.tenderPara, "parameter"],
    ["方案参数", product.planPara, "parameter"],
    ["规格描述", product.specText],
    ["备注", product.comments],
    ["目录状态", product.isActive ? "有效" : "已停用"],
  ];
}

export function parameterItems(value) {
  const segments = splitParameterText(value);
  const items = [];
  for (let index = 0; index < segments.length; index += 1) {
    const segment = segments[index];
    if (/[：:]$/.test(segment) && segments[index + 1]) {
      items.push(`${segment} ${segments[index + 1]}`);
      index += 1;
    } else {
      items.push(segment);
    }
  }
  return items;
}
