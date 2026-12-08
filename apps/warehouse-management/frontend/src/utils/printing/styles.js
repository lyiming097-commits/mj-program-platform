const COMMON = `
*{box-sizing:border-box}body{margin:0;color:#0f172a;background:#f1f5f9;font:10pt/1.5 system-ui,"Noto Sans CJK SC","Microsoft YaHei",sans-serif}
.controls{max-width:1080px;margin:16px auto;padding:16px;background:#fff;border:1px solid #cbd5e1;white-space:pre-wrap}
.controls button{padding:8px 16px;cursor:pointer}.controls button:disabled{cursor:wait}.controls button:focus-visible{outline:2px solid #2563eb;outline-offset:2px}
.controls [role=alert]{color:#b91c1c}.sheet{background:white}h1{font-size:18pt;margin:0 0 5mm}p{white-space:pre-wrap;overflow-wrap:anywhere}
@media print{html,body{background:white}.controls{display:none!important}.sheet{margin:0!important;box-shadow:none!important}}
`;
export function documentPrintStyle(orientation) {
  return `${COMMON}
@page{size:A4 ${orientation};margin:10mm}
.sheet{width:${orientation === 'landscape' ? 277 : 190}mm;margin:16px auto;padding:0}
.document-meta{break-inside:avoid}.document-meta p{margin:2mm 0}
table{border-collapse:collapse;width:100%;table-layout:fixed;margin:5mm 0;font-size:8.5pt}
th,td{border:0.2mm solid #94a3b8;padding:1.5mm;text-align:left;vertical-align:top;overflow-wrap:anywhere;white-space:pre-wrap}
thead{display:table-header-group}tbody{display:table-row-group}tr{break-inside:avoid;page-break-inside:avoid}th{background:#f8fafc}
.totals{break-inside:avoid}.signatures{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:4mm;margin-top:10mm;padding:3mm 0 10mm;break-inside:avoid;page-break-inside:avoid;font-size:9pt}
@media print{.sheet{width:auto}h1{break-after:avoid}}
`;
}
export function labelPrintStyle({width, height}) {
  return `${COMMON}
@page{size:${width}mm ${height}mm;margin:0}
.label-sheet{width:${width}mm;height:${height}mm;padding:2mm;margin:16px auto;display:flex;flex-direction:column;gap:1mm}
.label-company{font-size:8pt;font-weight:600;line-height:1.15;overflow-wrap:anywhere}
.label-target{font-size:7pt;line-height:1.15;overflow-wrap:anywhere}
.barcode{flex:1;min-height:0;display:flex;align-items:center;justify-content:center}
.barcode svg{display:block;width:100%;height:100%;max-width:100%;max-height:100%}
@media print{.label-sheet{break-inside:avoid;page-break-inside:avoid}}
`;
}
