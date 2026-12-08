import { INVOICE_TYPE_OPTIONS } from "./invoiceTax.js";

const LEGACY_TEMPLATE_HEADERS = ["购买方名称", "发生日期", "报销金额", "费用类型"];
const TEMPLATE_HEADERS = [
  "购买方名称", "费用发生日期", "报销金额", "费用类型",
  "费用说明", "票种", "发票号码", "发票价税合计", "发票不含税金额", "发票税额", "开票日期",
];
const PREVIOUS_TEMPLATE_HEADERS = [...LEGACY_TEMPLATE_HEADERS, ...TEMPLATE_HEADERS.slice(4, 10)];
const TEMPLATE_SHEET_NAME = "票据导入";
const INSTRUCTIONS_SHEET_NAME = "填写说明";
const TEMPLATE_FILE_NAME = "票据导入模板.xlsx";
const TEMPLATE_LAST_ROW = 101;
const OPTIONS_START_ROW = 20;
const FIELD_GUIDANCE = [
  ["购买方名称", "按票面填写；专票必填且须与报销公司抬头一致。导入留空会带入所选公司，仍需核对票面。无需发票的费用可留空。", "杭州迈杰教育科技有限公司"],
  ["费用发生日期", "实际发生费用的日期，由用户填写，不能用开票日期代替。按 YYYY-MM-DD 填写。", "2026-09-21"],
  ["报销金额", "必填；本次向公司申请的金额，大于 0，单位元，最多两位小数，可与发票总额不同。", "80.00"],
  ["费用类型", "必填；从当前启用的费用类型下拉列表选择。", "办公费"],
  ["费用说明", "必填；填写具体消费内容，最多 255 字。导入时留空可后续补填，提交审批前须补齐。", "购买办公用品，按制度报销其中 80 元"],
  ["票种", "按票面从下拉列表选择。留空可先导入，提交审批前须补齐；系统不代选票种。", "增值税专用发票"],
  ["发票号码", "按文本填写票面号码，保留前导零及全部数字。不要填写流水号或订单号；不要使用科学计数法。", "00123456789012345678"],
  ["发票价税合计", "票面含税总额，单位元，最多两位小数；无需发票时留空。留空不会用报销金额代填。", "106.00"],
  ["发票不含税金额", "票面不含增值税的金额，单位元。已填写价税合计与税额时，留空可由系统相减得到。", "100.00"],
  ["发票税额", "票面增值税金额，单位元。已填写价税合计与不含税金额时，留空可由系统相减得到。零税额填 0。", "6.00"],
  ["开票日期", "按发票票面填写，区别于费用发生日期。按 YYYY-MM-DD 填写；无需发票时留空。", "2026-09-23"],
];

let excelJsPromise = null;

async function loadExcelJs() {
  if (!excelJsPromise) {
    excelJsPromise = import("exceljs").then((module) => module.default || module);
  }
  return excelJsPromise;
}

function normalizeText(value) {
  if (value === null || value === undefined) return "";
  if (typeof value === "object") {
    if (value instanceof Date) return value;
    if ("result" in value) return normalizeText(value.result);
    if ("text" in value) return normalizeText(value.text);
    if (Array.isArray(value.richText)) return value.richText.map((item) => item.text || "").join("").normalize("NFKC").trim();
  }
  return String(value).normalize("NFKC").trim();
}

function validDateParts(year, month, day) {
  if (![year, month, day].every(Number.isInteger)) return "";
  const date = new Date(Date.UTC(year, month - 1, day));
  if (date.getUTCFullYear() !== year || date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) return "";
  return `${String(year).padStart(4, "0")}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

function normalizeDate(value) {
  if (value instanceof Date && !Number.isNaN(value.getTime())) {
    return validDateParts(value.getUTCFullYear(), value.getUTCMonth() + 1, value.getUTCDate());
  }
  if (typeof value === "number" && Number.isFinite(value)) {
    const date = new Date(Date.UTC(1899, 11, 30) + Math.round(value) * 86_400_000);
    return validDateParts(date.getUTCFullYear(), date.getUTCMonth() + 1, date.getUTCDate());
  }
  const text = String(normalizeText(value)).replace(/[年/.]/g, "-").replace(/月/g, "-").replace(/日/g, "").replace(/\s+/g, "");
  let match = text.match(/^(20\d{2})-(\d{1,2})-(\d{1,2})$/);
  if (match) return validDateParts(Number(match[1]), Number(match[2]), Number(match[3]));
  match = text.match(/^(\d{1,2})-(\d{1,2})-(\d{2})$/);
  return match ? validDateParts(2000 + Number(match[3]), Number(match[1]), Number(match[2])) : "";
}

function normalizeAmount(value) {
  const text = String(normalizeText(value)).replace(/[￥¥元,，\s]/g, "");
  if (!text) return Number.NaN;
  const amount = Number(text);
  return Number.isFinite(amount) && amount > 0 ? Math.round(amount * 100) / 100 : Number.NaN;
}

function normalizeOptionalAmount(value) {
  const text = String(normalizeText(value)).replace(/[￥¥元,，\s]/g, "");
  if (!text) return "";
  const amount = Number(text);
  return Number.isFinite(amount) && amount >= 0 ? Math.round(amount * 100) / 100 : Number.NaN;
}

function headerError(headers) {
  const current = headers.filter(Boolean).join(" | ") || "空白";
  return `首行列名不符合模板。应为“${TEMPLATE_HEADERS.join(" | ")}”，当前为“${current}”`;
}

export function isExpenseWorkbook(file) {
  const name = String(file?.name || "").toLowerCase();
  const type = String(file?.type || "").toLowerCase();
  return /\.xlsx$/.test(name) || type.includes("openxmlformats-officedocument.spreadsheetml.sheet");
}

export async function createExpenseTemplateBuffer({ allowedCategories = [] } = {}) {
  const ExcelJS = await loadExcelJs();
  const workbook = new ExcelJS.Workbook();
  const sheet = workbook.addWorksheet(TEMPLATE_SHEET_NAME);
  const categories = [...new Set(allowedCategories.map((item) => String(item || "").trim()).filter(Boolean))];
  const invoiceTypes = [...INVOICE_TYPE_OPTIONS];
  sheet.addRow(TEMPLATE_HEADERS);
  sheet.columns = [34, 14, 14, 18, 28, 24, 22, 18, 20, 16, 14].map((width) => ({ width }));
  sheet.autoFilter = "A1:K1";
  sheet.views = [{ state: "frozen", xSplit: 4, ySplit: 1 }];

  const header = sheet.getRow(1);
  header.height = 30;
  header.eachCell((cell) => {
    cell.font = { bold: true, color: { argb: "FFFFFFFF" } };
    cell.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FF2563EB" } };
    cell.alignment = { vertical: "middle", horizontal: "center" };
  });
  TEMPLATE_HEADERS.forEach((label, index) => {
    const guidance = FIELD_GUIDANCE.find(([name]) => name === label);
    if (guidance) header.getCell(index + 1).note = guidance[1];
  });
  const instructions = workbook.addWorksheet(INSTRUCTIONS_SHEET_NAME);
  instructions.columns = [{ width: 24 }, { width: 78 }, { width: 36 }];
  instructions.mergeCells("A1:C1");
  instructions.getCell("A1").value = "票据导入模板填写说明";
  instructions.getCell("A1").font = { bold: true, size: 16, color: { argb: "FF1D4ED8" } };
  instructions.getCell("A1").alignment = { vertical: "middle" };
  instructions.getRow(1).height = 30;
  instructions.getCell("A2").value = "从“票据导入”第 2 行开始填写，每行一条费用。不要修改第 1 行列名。“填写示例”仅供参考，不会导入。原始票据须在对应费用详情中另行上传。";
  instructions.mergeCells("A2:C2");
  instructions.getCell("A2").font = { color: { argb: "FF64748B" } };
  instructions.getCell("A2").alignment = { wrapText: true, vertical: "middle" };
  instructions.getRow(2).height = 42;
  instructions.addRow(["字段", "填写要求", "示例"]);
  FIELD_GUIDANCE.forEach(([label, guidance, example]) => {
    const row = instructions.addRow([label, guidance, label === "费用类型" ? categories[0] || "" : example]);
    row.height = label === "购买方名称" ? 54 : 40;
  });
  instructions.getRow(17).values = ["金额关系", "发票不含税金额 + 发票税额 = 发票价税合计；报销金额是另一个金额。系统不会用报销金额代填票面金额。", "100.00 + 6.00 = 106.00"];
  instructions.getRow(17).height = 40;
  instructions.getRow(OPTIONS_START_ROW - 1).values = ["合法费用类型", "以下内容来自系统当前启用的费用分类。", "合法票种"];
  for (let index = 0; index < Math.max(categories.length, invoiceTypes.length); index += 1) {
    instructions.getRow(OPTIONS_START_ROW + index).values = [categories[index] || "", "", invoiceTypes[index] || ""];
  }

  for (const rowNumber of [3, OPTIONS_START_ROW - 1]) {
    const row = instructions.getRow(rowNumber);
    row.eachCell((cell) => {
      cell.font = { bold: true, color: { argb: "FF1E3A8A" } };
      cell.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FFDBEAFE" } };
      cell.alignment = { vertical: "middle" };
    });
  }
  instructions.getColumn(2).alignment = { wrapText: true, vertical: "middle" };
  instructions.getColumn(3).alignment = { wrapText: true, vertical: "middle" };
  instructions.views = [{ state: "frozen", ySplit: 3 }];

  if (categories.length) {
    const categoryLastRow = OPTIONS_START_ROW - 1 + categories.length;
    workbook.definedNames.add(`${INSTRUCTIONS_SHEET_NAME}!$A$${OPTIONS_START_ROW}:$A$${categoryLastRow}`, "ExpenseCategories");
  }
  workbook.definedNames.add(`${INSTRUCTIONS_SHEET_NAME}!$C$${OPTIONS_START_ROW}:$C$${OPTIONS_START_ROW - 1 + invoiceTypes.length}`, "ExpenseInvoiceTypes");

  for (let rowNumber = 2; rowNumber <= TEMPLATE_LAST_ROW; rowNumber += 1) {
    const buyerCell = sheet.getCell(rowNumber, 1);
    const expenseDateCell = sheet.getCell(rowNumber, 2);
    const invoiceDateCell = sheet.getCell(rowNumber, 11);
    const amountCell = sheet.getCell(rowNumber, 3);
    const categoryCell = sheet.getCell(rowNumber, 4);
    const invoiceTypeCell = sheet.getCell(rowNumber, 6);
    const invoiceAmountCell = sheet.getCell(rowNumber, 8);
    const amountWithoutTaxCell = sheet.getCell(rowNumber, 9);
    const taxAmountCell = sheet.getCell(rowNumber, 10);
    buyerCell.dataValidation = {
      type: "textLength",
      operator: "lessThanOrEqual",
      allowBlank: true,
      showInputMessage: true,
      showErrorMessage: true,
      formulae: [255],
      promptTitle: "购买方名称",
      prompt: "按票面填写；专票须与公司抬头一致，无需发票的费用可留空",
      errorTitle: "名称过长",
      error: "购买方名称不能超过 255 个字符",
    };
    for (const column of [1, 4, 5, 6, 7]) sheet.getCell(rowNumber, column).numFmt = "@";
    sheet.getCell(rowNumber, 7).dataValidation = {
      type: "textLength", operator: "lessThanOrEqual", allowBlank: true,
      showInputMessage: true, showErrorMessage: true, errorStyle: "stop", formulae: [128],
      promptTitle: "发票号码", prompt: "以文本输入，保留前导零与完整号码，避免科学计数法",
      errorTitle: "发票号码过长", error: "发票号码不能超过 128 个字符",
    };
    for (const [dateCell, label] of [[expenseDateCell, "费用发生日期"], [invoiceDateCell, "开票日期"]]) {
      dateCell.numFmt = "yyyy-mm-dd";
      dateCell.dataValidation = {
        type: "date", operator: "between", allowBlank: true,
        showInputMessage: true, showErrorMessage: true,
        formulae: [new Date(2000, 0, 1), new Date(2099, 11, 31)],
        promptTitle: label,
        prompt: `${label}请按 YYYY-MM-DD 格式填写，两个日期分别填写`,
        errorTitle: "日期格式错误",
        error: "请输入 2000-01-01 至 2099-12-31 之间的有效日期",
      };
    }
    amountCell.numFmt = "0.00";
    amountCell.dataValidation = {
      type: "decimal",
      operator: "greaterThan",
      allowBlank: true,
      showInputMessage: true,
      showErrorMessage: true,
      formulae: [0],
      promptTitle: "报销金额",
      prompt: "请输入大于 0 的数字，最多保留两位小数",
      errorTitle: "金额无效",
      error: "报销金额必须大于 0",
    };
    if (categories.length) {
      categoryCell.dataValidation = {
        type: "list",
        allowBlank: true,
        showInputMessage: true,
        showErrorMessage: true,
        formulae: ["ExpenseCategories"],
        promptTitle: "费用类型",
        prompt: "请从下拉列表中选择合法费用类型",
        errorTitle: "费用类型无效",
        error: "请选择下拉列表中的费用类型",
      };
    }
    invoiceTypeCell.dataValidation = {
      type: "list",
      allowBlank: true,
      showInputMessage: true,
      showErrorMessage: true,
      formulae: ["ExpenseInvoiceTypes"],
      promptTitle: "票种",
      prompt: "请按票面从下拉列表选择票种；不确定时选择其他票据",
      errorTitle: "票种无效",
      error: "请选择下拉列表中的合法票种",
    };
    for (const cell of [invoiceAmountCell, amountWithoutTaxCell, taxAmountCell]) {
      cell.numFmt = "0.00";
      cell.dataValidation = {
        type: "decimal",
        operator: "greaterThanOrEqual",
        allowBlank: true,
        showInputMessage: true,
        showErrorMessage: true,
        formulae: [0],
        promptTitle: "发票金额",
        prompt: "可留空；填写时请输入不小于 0 的数字，最多保留两位小数",
        errorTitle: "金额无效",
        error: "金额必须是大于或等于 0 的数字",
      };
    }
  }
  const examples = workbook.addWorksheet("填写示例");
  examples.columns = sheet.columns.map(({ width }) => ({ width }));
  examples.addRow(TEMPLATE_HEADERS);
  examples.getRow(1).height = 30;
  header.eachCell((cell, index) => { examples.getRow(1).getCell(index).style = { ...cell.style }; });
  const invoiceCategory = categories[0];
  if (invoiceCategory) {
    examples.addRow(["杭州迈杰教育科技有限公司", "2026-09-21", 80, invoiceCategory, "部分报销示例：票面总额 106 元，申请报销 80 元", "增值税专用发票", "00123456789012345678", 106, 100, 6, "2026-09-23"]);
    examples.addRow(["杭州迈杰教育科技有限公司", "2026-09-24", 100, invoiceCategory, "普通发票示例：票面金额分别填写", "增值税电子普通发票", "00123456", 100, 100, 0, "2026-09-25"]);
  }
  examples.views = [{ state: "frozen", xSplit: 4, ySplit: 1 }];
  examples.eachRow((row, rowNumber) => {
    if (rowNumber === 1) return;
    row.height = 52;
    row.eachCell((cell, column) => {
      cell.alignment = { vertical: "middle", wrapText: true };
      cell.font = { color: { argb: "FF475569" } };
      cell.numFmt = [3, 8, 9, 10].includes(column) ? "0.00" : "@";
    });
  });
  return workbook.xlsx.writeBuffer();
}

export async function downloadExpenseTemplate(options = {}) {
  const bytes = await createExpenseTemplateBuffer(options);
  const url = URL.createObjectURL(new Blob([bytes], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = TEMPLATE_FILE_NAME;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

export async function parseExpenseWorkbook(file, { allowedCategories = [] } = {}) {
  if (Number(file?.size || 0) > 10 * 1024 * 1024) {
    return { sheetName: "", rows: [], errors: [], fatalError: "Excel 文件不能超过 10MB" };
  }
  const ExcelJS = await loadExcelJs();
  const workbook = new ExcelJS.Workbook();
  try {
    await workbook.xlsx.load(await file.arrayBuffer());
  } catch {
    return { sheetName: "", rows: [], errors: [], fatalError: "无法读取 Excel 文件，请使用原始模板并保存为 .xlsx 格式" };
  }

  const sheet = workbook.getWorksheet(TEMPLATE_SHEET_NAME) || workbook.worksheets[0];
  if (!sheet) return { sheetName: "", rows: [], errors: [], fatalError: "Excel 中没有可读取的工作表" };
  if ([INSTRUCTIONS_SHEET_NAME, "填写示例"].includes(sheet.name)) return { sheetName: sheet.name, rows: [], errors: [], fatalError: "请在“票据导入”工作表填写实际费用，填写说明和示例不能用于导入" };

  const headerRow = sheet.getRow(1);
  const headers = Array.from({ length: Math.max(headerRow.cellCount, TEMPLATE_HEADERS.length) }, (_, index) => normalizeText(headerRow.getCell(index + 1).value));
  const acceptedHeaders = [TEMPLATE_HEADERS, PREVIOUS_TEMPLATE_HEADERS, LEGACY_TEMPLATE_HEADERS];
  const matchedHeaders = acceptedHeaders.find((candidate) => (
    candidate.every((header, index) => headers[index] === normalizeText(header))
    && headers.slice(candidate.length).every((header) => !header)
  ));
  if (!matchedHeaders) return { sheetName: sheet.name, rows: [], errors: [], fatalError: headerError(headers) };

  const allowed = new Set(allowedCategories);
  const indexes = new Map(matchedHeaders.map((header, index) => [header, index]));
  const occurrenceHeader = indexes.has("费用发生日期") ? "费用发生日期" : "发生日期";
  const rows = [];
  const errors = [];
  for (let rowNumber = 2; rowNumber <= sheet.rowCount; rowNumber += 1) {
    const row = sheet.getRow(rowNumber);
    const valueFor = (header) => indexes.has(header) ? row.getCell(indexes.get(header) + 1).value : "";
    const values = matchedHeaders.map((header) => valueFor(header));
    if (values.every((value) => !normalizeText(value))) continue;
    const buyerName = String(normalizeText(valueFor("购买方名称")));
    const date = normalizeDate(valueFor(occurrenceHeader));
    const rawInvoiceDate = valueFor("开票日期");
    const invoiceDate = normalizeText(rawInvoiceDate) ? normalizeDate(rawInvoiceDate) : "";
    const amount = normalizeAmount(valueFor("报销金额"));
    const category = String(normalizeText(valueFor("费用类型")));
    const description = String(normalizeText(valueFor("费用说明")));
    const invoiceType = String(normalizeText(valueFor("票种")));
    const invoiceNo = String(normalizeText(valueFor("发票号码")));
    let invoiceAmount = normalizeOptionalAmount(valueFor("发票价税合计"));
    let amountWithoutTax = normalizeOptionalAmount(valueFor("发票不含税金额"));
    let taxAmount = normalizeOptionalAmount(valueFor("发票税额"));
    const rowErrors = [];
    if (!date) rowErrors.push("费用发生日期无效");
    if (normalizeText(rawInvoiceDate) && !invoiceDate) rowErrors.push("开票日期无效");
    if (!Number.isFinite(amount)) rowErrors.push("报销金额必须大于 0");
    if (!category) rowErrors.push("费用类型不能为空");
    else if (allowed.size && !allowed.has(category)) rowErrors.push(`未知费用类型“${category}”`);
    if (invoiceType && !INVOICE_TYPE_OPTIONS.includes(invoiceType)) rowErrors.push(`未知票种“${invoiceType}”`);
    for (const [label, value, maximum] of [["购买方名称", buyerName, 255], ["费用说明", description, 255], ["发票号码", invoiceNo, 128]]) {
      if (value.length > maximum) rowErrors.push(`${label}不能超过 ${maximum} 个字符`);
    }
    const rawNumber = valueFor("发票号码");
    if ((typeof rawNumber === "number" && (!Number.isSafeInteger(rawNumber) || Math.abs(rawNumber) >= 1e15)) || /^\d+(?:\.\d+)?e[+-]?\d+$/i.test(invoiceNo)) rowErrors.push("发票号码可能已丢失精度，请按文本重新填写完整号码");
    if (invoiceAmount !== "" && !Number.isFinite(invoiceAmount)) rowErrors.push("发票价税合计必须是大于或等于 0 的数字");
    if (amountWithoutTax !== "" && !Number.isFinite(amountWithoutTax)) rowErrors.push("发票不含税金额必须是大于或等于 0 的数字");
    if (taxAmount !== "" && !Number.isFinite(taxAmount)) rowErrors.push("发票税额必须是大于或等于 0 的数字");
    if (invoiceAmount === "" && Number.isFinite(amountWithoutTax) && Number.isFinite(taxAmount)) invoiceAmount = Math.round((amountWithoutTax + taxAmount) * 100) / 100;
    if (amountWithoutTax === "" && Number.isFinite(invoiceAmount) && Number.isFinite(taxAmount)) amountWithoutTax = Math.round((invoiceAmount - taxAmount) * 100) / 100;
    if (taxAmount === "" && Number.isFinite(invoiceAmount) && Number.isFinite(amountWithoutTax)) taxAmount = Math.round((invoiceAmount - amountWithoutTax) * 100) / 100;
    if (Number.isFinite(invoiceAmount) && Number.isFinite(taxAmount) && taxAmount > invoiceAmount) rowErrors.push("发票税额不能大于发票价税合计");
    if ([invoiceAmount, amountWithoutTax, taxAmount].every(Number.isFinite) && Math.abs(invoiceAmount - amountWithoutTax - taxAmount) > 0.05) rowErrors.push("发票不含税金额与税额之和应等于发票价税合计");
    if (rowErrors.length) {
      errors.push({ rowNumber, message: rowErrors.join("；") });
      continue;
    }
    rows.push({ rowNumber, buyerName, date, invoiceDate, amount, category, description, invoiceType, invoiceNo, invoiceAmount, amountWithoutTax, taxAmount, sheetName: sheet.name });
  }
  return { sheetName: sheet.name, rows, errors, fatalError: "" };
}

export function expenseItemFromWorkbookRow(row) {
  return {
    category: row.category, date: row.date, invoiceDate: row.invoiceDate || "", description: row.description || "", buyerName: row.buyerName,
    buyerNameFromCompany: false, amount: row.amount, invoiceType: row.invoiceType, invoiceNo: row.invoiceNo,
    invoiceAmount: row.invoiceAmount, amountWithoutTax: row.amountWithoutTax, taxAmount: row.taxAmount,
    receiptFiles: [], supplementFiles: [], recognized: false, recognitionStatus: "manual",
  };
}

export { TEMPLATE_FILE_NAME, TEMPLATE_HEADERS, LEGACY_TEMPLATE_HEADERS, TEMPLATE_SHEET_NAME };
