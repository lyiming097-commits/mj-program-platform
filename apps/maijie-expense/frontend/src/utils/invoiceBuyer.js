import { invoiceDetailsRequired } from "./expenseCashSubject.js";
const COMPANY_INVOICE_TYPES = new Set(["增值税电子普通发票", "增值税专用发票", "通行费电子普通发票"]);
const companyKey = value => String(value || "").normalize("NFKC").replace(/\s/g, "").toUpperCase();

// A company default is an expectation, never evidence of the buyer printed on a receipt.
export function invoiceBuyerCheck(item = {}, company = "") {
  const required = invoiceDetailsRequired(item) && COMPANY_INVOICE_TYPES.has(item.invoiceType);
  const buyer = item.buyerNameFromCompany === true ? "" : String(item.buyerName || "").trim();
  if (!invoiceDetailsRequired(item)) return { required: false, error: false, code: "not_required", message: "" };
  if (buyer && companyKey(buyer) !== companyKey(company)) return { required, error: true, code: "mismatch", message: `购买方名称与报销公司抬头不一致，请上传抬头为“${company}”的票据。` };
  if (!buyer && required) return { required, error: true, code: "missing", message: "未识别到票面购买方，请核对原始票据并重新识别后再提交。" };
  return { required, error: false, code: buyer ? "matched" : "optional", message: buyer ? "票面购买方与报销公司一致" : "此类票据无购买方栏时可留空；有购买方时须与报销公司一致。" };
}
