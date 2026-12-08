// Quoting alone does not prevent spreadsheet formula evaluation. Only actual
// numeric values bypass text neutralization; numeric-looking identifiers remain text.
export function csvCell(value) {
  let text = String(value ?? "");
  if (typeof value !== "number" && /^[\s\u0000-\u001f\u007f-\u009f]*[=+\-@]/u.test(text)) text = `'${text}`;
  return `"${text.replaceAll('"', '""')}"`;
}

export function expenseCsv(headers, rows) {
  return [headers, ...rows].map((row) => row.map(csvCell).join(",")).join("\r\n");
}
