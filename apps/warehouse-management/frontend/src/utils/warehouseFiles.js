export {printBarcodeLabel} from "./printing/labelView.js";


function csvCell(value) {
  return `"${String(value ?? "").replaceAll('"', '""')}"`;
}

export function createCsv(headers, rows) {
  return `\ufeff${[headers, ...rows].map((row) => row.map(csvCell).join(",")).join("\n")}`;
}

export function downloadCsv(filename, headers, rows) {
  const blob = new Blob([createCsv(headers, rows)], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}
