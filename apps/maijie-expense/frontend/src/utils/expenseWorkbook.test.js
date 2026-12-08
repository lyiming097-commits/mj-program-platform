import assert from "node:assert/strict";
import test from "node:test";

import ExcelJS from "exceljs";

import {
  createExpenseTemplateBuffer,
  expenseItemFromWorkbookRow,
  isExpenseWorkbook,
  parseExpenseWorkbook,
  TEMPLATE_FILE_NAME,
  TEMPLATE_HEADERS,
  LEGACY_TEMPLATE_HEADERS,
  TEMPLATE_SHEET_NAME,
} from "./expenseWorkbook.js";
import { expenseRecognitionState } from "./invoiceRecognition.js";
import { evaluateInvoiceDeduction, INVOICE_TYPE_OPTIONS } from "./invoiceTax.js";
import { createExpenseClaimFormData } from "./expenseClaimPayload.js";

function workbookFile(name, bytes) {
  return {
    name,
    type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    size: bytes.byteLength,
    arrayBuffer: async () => bytes,
  };
}

test("template covers invoice fields, guidance, examples, and the actual system options", async () => {
  const allowedCategories = ["交通费", "自驾油费补贴", "通讯费", "办公费"];
  const templateCategories = allowedCategories;
  const bytes = await createExpenseTemplateBuffer({ allowedCategories });
  const workbook = new ExcelJS.Workbook();
  await workbook.xlsx.load(bytes);
  const sheet = workbook.worksheets[0];
  const instructions = workbook.getWorksheet("填写说明");

  assert.equal(TEMPLATE_FILE_NAME, "票据导入模板.xlsx");
  assert.equal(sheet.name, TEMPLATE_SHEET_NAME);
  assert.deepEqual(TEMPLATE_HEADERS, [
    "购买方名称", "费用发生日期", "报销金额", "费用类型", "费用说明", "票种", "发票号码",
    "发票价税合计", "发票不含税金额", "发票税额", "开票日期",
  ]);
  assert.deepEqual(LEGACY_TEMPLATE_HEADERS, ["购买方名称", "发生日期", "报销金额", "费用类型"]);
  assert.deepEqual(
    TEMPLATE_HEADERS.map((_, index) => sheet.getRow(1).getCell(index + 1).value),
    TEMPLATE_HEADERS,
  );
  assert.deepEqual(sheet.columns.map((column) => column.width), [34, 14, 14, 18, 28, 24, 22, 18, 20, 16, 14]);
  assert.equal(sheet.autoFilter, "A1:K1");
  assert.ok(instructions);
  assert.equal(instructions.getCell("A1").value, "票据导入模板填写说明");
  assert.match(String(instructions.getCell("B5").value), /YYYY-MM-DD/);
  assert.deepEqual(
    templateCategories.map((_, index) => instructions.getCell(index + 20, 1).value),
    templateCategories,
  );
  assert.match(String(instructions.getCell("C20").value), /增值税电子普通发票/);
  assert.match(String(instructions.getCell("C21").value), /增值税专用发票/);
  assert.equal(sheet.getCell("B2").numFmt, "yyyy-mm-dd");
  assert.match(sheet.getCell("B2").dataValidation.prompt, /YYYY-MM-DD/);
  assert.equal(sheet.getCell("C2").dataValidation.type, "decimal");
  assert.equal(sheet.getCell("D2").dataValidation.type, "list");
  assert.deepEqual(sheet.getCell("D2").dataValidation.formulae, ["ExpenseCategories"]);
  assert.equal(sheet.getCell("F2").dataValidation.type, "list");
  assert.deepEqual(sheet.getCell("F2").dataValidation.formulae, ["ExpenseInvoiceTypes"]);
  assert.equal(sheet.getCell("H2").dataValidation.type, "decimal");
  assert.equal(sheet.getCell("I2").dataValidation.type, "decimal");
  assert.equal(sheet.getCell("J2").dataValidation.type, "decimal");
  assert.deepEqual(workbook.definedNames.getRanges("ExpenseCategories").ranges, ["'填写说明'!$A$20:$A$23"]);
  assert.deepEqual(workbook.definedNames.getRanges("ExpenseInvoiceTypes").ranges, [`'填写说明'!$C$20:$C$${19 + INVOICE_TYPE_OPTIONS.length}`]);
  assert.equal(sheet.getCell("G2").numFmt, "@");
  assert.match(sheet.getCell("G2").dataValidation.prompt, /前导零/);
  assert.equal(sheet.getCell("A2").value, null, "downloaded template should not import example expenses");
  assert.equal(sheet.getCell("G2").value, null);
  assert.match(instructions.getCell("A2").value, /第 2 行/);
  assert.match(instructions.getCell("B17").value, /不会用报销金额代填/);
  assert.ok(workbook.getWorksheet("填写示例"));
  assert.deepEqual(sheet.views.map(({ xSplit, ySplit }) => [xSplit, ySplit]), [[4, 1]]);
  assert.deepEqual((await parseExpenseWorkbook(workbookFile("空白模板.xlsx", bytes), { allowedCategories })).rows, []);
  workbook.eachSheet((worksheet) => worksheet.eachRow((row) => row.eachCell((cell) => {
    assert.doesNotMatch(String(cell.value || ""), /出发地|目的地|实际里程/);
    assert.doesNotMatch(String(cell.note || ""), /出发地|目的地|实际里程/);
  })));
});

test("parser imports valid rows and reports the original Excel row numbers", async () => {
  const workbook = new ExcelJS.Workbook();
  const sheet = workbook.addWorksheet(TEMPLATE_SHEET_NAME);
  sheet.addRow(TEMPLATE_HEADERS);
  sheet.addRow(["杭州地铁", "2026年9月23日", "18.50元", "交通费", "地铁出行", "增值税电子普通发票", "INV-001", 18.5, 18, 0.5, "", "", ""]);
  sheet.addRow(["", "9/24/26", 100, "通讯费", "电话费", "", "", "", "", "", "", "", ""]);
  sheet.addRow(["", "not-a-date", 0, "不存在的类型", "", "不是合法票种", "", "", "", "", "", "", ""]);
  const bytes = await workbook.xlsx.writeBuffer();

  const result = await parseExpenseWorkbook(workbookFile("费用.xlsx", bytes), {
    allowedCategories: ["交通费", "通讯费"],
  });

  assert.equal(result.fatalError, "");
  assert.deepEqual(result.rows, [
    { rowNumber: 2, buyerName: "杭州地铁", date: "2026-09-23", invoiceDate: "", amount: 18.5, category: "交通费", description: "地铁出行", invoiceType: "增值税电子普通发票", invoiceNo: "INV-001", invoiceAmount: 18.5, amountWithoutTax: 18, taxAmount: 0.5, sheetName: TEMPLATE_SHEET_NAME },
    { rowNumber: 3, buyerName: "", date: "2026-09-24", invoiceDate: "", amount: 100, category: "通讯费", description: "电话费", invoiceType: "", invoiceNo: "", invoiceAmount: "", amountWithoutTax: "", taxAmount: "", sheetName: TEMPLATE_SHEET_NAME },
  ]);
  assert.deepEqual(result.errors, [{
    rowNumber: 4,
    message: "费用发生日期无效；报销金额必须大于 0；未知费用类型“不存在的类型”；未知票种“不是合法票种”",
  }]);
});

test("parser keeps legacy four-column files importable", async () => {
  const workbook = new ExcelJS.Workbook();
  const sheet = workbook.addWorksheet(TEMPLATE_SHEET_NAME);
  sheet.addRow(LEGACY_TEMPLATE_HEADERS);
  sheet.addRow(["杭州地铁", "2026-09-23", 18.5, "交通费"]);
  const bytes = await workbook.xlsx.writeBuffer();
  const result = await parseExpenseWorkbook(workbookFile("旧版费用.xlsx", bytes), { allowedCategories: ["交通费"] });
  assert.equal(result.fatalError, "");
  assert.deepEqual(result.rows[0], { rowNumber: 2, buyerName: "杭州地铁", date: "2026-09-23", invoiceDate: "", amount: 18.5, category: "交通费", description: "", invoiceType: "", invoiceNo: "", invoiceAmount: "", amountWithoutTax: "", taxAmount: "", sheetName: TEMPLATE_SHEET_NAME });
});

test("parser rejects unexpected populated columns", async () => {
  const workbook = new ExcelJS.Workbook();
  const sheet = workbook.addWorksheet(TEMPLATE_SHEET_NAME);
  sheet.addRow([...TEMPLATE_HEADERS, "额外列"]);
  const bytes = await workbook.xlsx.writeBuffer();

  const result = await parseExpenseWorkbook(workbookFile("错误模板.xlsx", bytes));

  assert.match(result.fatalError, /首行列名不符合模板/);
  assert.deepEqual(result.rows, []);
});

test("completed VAT fields survive template filling, parsing, editable item creation, and draft transport", async () => {
  const company = "杭州迈杰教育科技有限公司";
  const workbook = new ExcelJS.Workbook();
  await workbook.xlsx.load(await createExpenseTemplateBuffer({ allowedCategories: ["办公费"] }));
  const sheet = workbook.getWorksheet(TEMPLATE_SHEET_NAME);
  sheet.getRow(2).values = [company, new Date("2026-10-09T00:00:00Z"), 80, "办公费", "部分报销", "增值税专用发票", "00123456789012345678", 106, 100, 6, "2026-10-10"];
  const result = await parseExpenseWorkbook(workbookFile("完整发票.xlsx", await workbook.xlsx.writeBuffer()), { allowedCategories: ["办公费"] });
  assert.equal(result.fatalError, "");
  assert.deepEqual(result.errors, []);
  const item = expenseItemFromWorkbookRow(result.rows[0]);
  assert.equal(item.amount, 80);
  assert.equal(item.invoiceAmount, 106);
  assert.equal(item.amountWithoutTax, 100);
  assert.equal(item.taxAmount, 6);
  assert.equal(item.invoiceNo, "00123456789012345678");
  assert.equal(item.buyerNameFromCompany, false);
  assert.equal(expenseRecognitionState(item).value, "filled");
  assert.equal(evaluateInvoiceDeduction(item, { company }).deductibleTax, 6);
  const transport = JSON.parse(createExpenseClaimFormData({ id: "xlsx", items: [item] }).get("payload")).items[0];
  for (const field of ["amount", "invoiceAmount", "amountWithoutTax", "taxAmount", "invoiceNo", "invoiceType", "description", "date", "invoiceDate"]) assert.equal(transport[field], item[field], field);
  assert.equal(transport.hasReceipt, false, "spreadsheet data is not an original invoice attachment");
});

test("blank invoice fields stay blank rather than becoming reimbursement or invented tax values", async () => {
  const workbook = new ExcelJS.Workbook();
  const sheet = workbook.addWorksheet(TEMPLATE_SHEET_NAME);
  sheet.addRow(TEMPLATE_HEADERS);
  sheet.addRow(["", "2026-10-09", 80, "办公费", "待补充票面金额", "增值税专用发票", "12345678"]);
  const result = await parseExpenseWorkbook(workbookFile("待补充.xlsx", await workbook.xlsx.writeBuffer()));
  assert.deepEqual(result.errors, []);
  const item = expenseItemFromWorkbookRow(result.rows[0]);
  assert.equal(item.invoiceAmount, "");
  assert.equal(item.amountWithoutTax, "");
  assert.equal(item.taxAmount, "");
  assert.equal(expenseRecognitionState(item).value, "pending");
});

test("only two supplied invoice amounts may derive the third; inconsistent and invalid fields identify their rows", async () => {
  const workbook = new ExcelJS.Workbook();
  const sheet = workbook.addWorksheet(TEMPLATE_SHEET_NAME);
  sheet.addRow(TEMPLATE_HEADERS);
  sheet.addRow(["购买方", "2026-10-09", 80, "办公费", "", "增值税专用发票", "12345678", 106, "", 6]);
  sheet.addRow(["购买方", "2026-10-09", 80, "办公费", "", "增值税专用发票", "12345679", "", 100, 6]);
  sheet.addRow(["购买方", "2026-10-09", 80, "办公费", "", "增值税专用发票", "12345680", 106, 100, ""]);
  sheet.addRow(["购买方", "2026-10-09", 80, "办公费", "", "增值税专用发票", "12345681", 106, 100, 7]);
  sheet.addRow(["购买方", "2026-10-09", 80, "办公费", "", "增值税专用发票", "12345682", 106, 100, -6]);
  sheet.addRow(["购买方", "2026-10-09", 80, "办公费", "", "增值税专用发票", 12345678901234567890, 106, 100, 6]);
  const result = await parseExpenseWorkbook(workbookFile("校验.xlsx", await workbook.xlsx.writeBuffer()));
  assert.equal(result.rows.length, 3);
  for (const row of result.rows) assert.deepEqual([row.invoiceAmount, row.amountWithoutTax, row.taxAmount], [106, 100, 6]);
  assert.deepEqual(result.errors.map(({ rowNumber }) => rowNumber), [5, 6, 7]);
  assert.match(result.errors[0].message, /之和应等于/);
  assert.match(result.errors[1].message, /发票税额必须是/);
  assert.match(result.errors[2].message, /丢失精度/);
});

test("mileage categories import entered amounts without route information", async () => {
  const workbook = new ExcelJS.Workbook();
  const sheet = workbook.addWorksheet(TEMPLATE_SHEET_NAME);
  sheet.addRow(TEMPLATE_HEADERS);
  sheet.addRow(["", "2026-10-09", 80.33, "自驾油费补贴", "拜访客户"]);
  const result = await parseExpenseWorkbook(workbookFile("自驾.xlsx", await workbook.xlsx.writeBuffer()), { allowedCategories: ["自驾油费补贴"] });
  assert.equal(result.rows.length, 1);
  assert.equal(result.rows[0].amount, 80.33);
  assert.equal(result.rows[0].category, "自驾油费补贴");
  assert.deepEqual(result.errors, []);
});

test("only the xlsx template format enters the workbook parser", () => {
  assert.equal(isExpenseWorkbook({ name: "票据导入.xlsx", type: "" }), true);
  assert.equal(isExpenseWorkbook({ name: "旧版票据.xls", type: "application/vnd.ms-excel" }), false);
});


test("new template keeps occurrence and invoice dates distinct through the save payload", async () => {
  const workbook = new ExcelJS.Workbook();
  const sheet = workbook.addWorksheet(TEMPLATE_SHEET_NAME);
  sheet.addRow(TEMPLATE_HEADERS);
  sheet.addRow(["测试购买方", "2026-09-20", 100, "交通费", "", "", "INV-DATES", 100, 100, 0, "2026-09-24"]);
  const result = await parseExpenseWorkbook(workbookFile("两个日期.xlsx", await workbook.xlsx.writeBuffer()));
  assert.equal(result.fatalError, "");
  assert.deepEqual(result.errors, []);
  const item = expenseItemFromWorkbookRow(result.rows[0]);
  const saved = JSON.parse(createExpenseClaimFormData({ items: [item] }).get("payload")).items[0];
  assert.equal(saved.date, "2026-09-20");
  assert.equal(saved.invoiceDate, "2026-09-24");
});

test("previous ten-column template preserves its date without inventing an invoice date", async () => {
  const workbook = new ExcelJS.Workbook();
  const sheet = workbook.addWorksheet(TEMPLATE_SHEET_NAME);
  sheet.addRow([...LEGACY_TEMPLATE_HEADERS, "费用说明", "票种", "发票号码", "发票价税合计", "发票不含税金额", "发票税额"]);
  sheet.addRow(["测试购买方", "2026-09-20", 100, "交通费", "旧模板", "", "INV-OLD", 100, 100, 0]);
  const result = await parseExpenseWorkbook(workbookFile("旧十列.xlsx", await workbook.xlsx.writeBuffer()));
  assert.equal(result.fatalError, "");
  assert.deepEqual(result.errors, []);
  assert.equal(result.rows[0].date, "2026-09-20");
  assert.equal(result.rows[0].invoiceDate, "");
});

test("invalid invoice dates and ambiguous duplicated date columns are rejected", async () => {
  const workbook = new ExcelJS.Workbook();
  const sheet = workbook.addWorksheet(TEMPLATE_SHEET_NAME);
  sheet.addRow(TEMPLATE_HEADERS);
  sheet.addRow(["", "2026-09-20", 100, "交通费", "", "", "", "", "", "", "2026-02-30"]);
  const invalid = await parseExpenseWorkbook(workbookFile("无效开票日期.xlsx", await workbook.xlsx.writeBuffer()));
  assert.deepEqual(invalid.errors, [{ rowNumber: 2, message: "开票日期无效" }]);
  sheet.getRow(1).getCell(12).value = "发生日期";
  const ambiguous = await parseExpenseWorkbook(workbookFile("重复日期.xlsx", await workbook.xlsx.writeBuffer()));
  assert.match(ambiguous.fatalError, /首行列名不符合模板/);
});
