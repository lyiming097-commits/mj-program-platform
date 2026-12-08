function escapeCsvValue(value) {
  if (value === null || value === undefined) return "";
  const text = String(value).replace(/\r?\n/g, " ");
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

/**
 * Keep CSV shaping pure so exports can be verified without a browser and so
 * every module can use the same escaping/line-ending rules.
 */
export function createCsvDocument(payload = {}, options = {}, fallbackType = "") {
  const type = payload.type || fallbackType || "generic";
  const variant = payload.variant || options.variant || "";
  const rows = Array.isArray(payload.rows) ? payload.rows : [];
  const columns = Array.isArray(options.columns) && options.columns.length
    ? options.columns
    : defaultColumns(type, variant);
  return { type, variant, columns, rows };
}

export function serializeCsv(document = {}) {
  const columns = Array.isArray(document.columns) ? document.columns : [];
  const rows = Array.isArray(document.rows) ? document.rows : [];
  const header = columns.map((column) => escapeCsvValue(column.label));
  const body = rows.map((row) => columns.map((column) => escapeCsvValue(
    typeof column.value === "function" ? column.value(row) : row?.[column.key],
  )));
  return `\ufeff${[header, ...body].map((line) => line.join(",")).join("\r\n")}`;
}

/** Export the visible, already-filtered rows without adding a server-side job. */
export function exportCsv(filename, columns, rows) {
  const csv = serializeCsv(createCsvDocument({ rows }, { columns }));
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename || "export.csv";
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

function defaultColumns(type, variant = "") {
  const definitions = {
    "order:export": [
      { label: "订单编号", key: "id", fallback: "orderNo" },
      { label: "订单名称", key: "name", fallback: "title" },
      { label: "客户", key: "customer" },
    ],
    "shipping:export": [
      { label: "物流单号", key: "id", fallback: "trackingNo" },
      { label: "货物", key: "goods", fallback: "productName" },
      { label: "状态", key: "status" },
    ],
    "invoice:export": [
      { label: "发票号码", key: "id", fallback: "invoiceNo" },
      { label: "客户", key: "customer" },
      { label: "金额", key: "amount" },
    ],
    "payment:export": [
      { label: "收款凭证", key: "id", fallback: "voucherNo" },
      { label: "客户", key: "customer" },
      { label: "金额", key: "amount" },
    ],
    "expense:export": [
      { label: "费用类别", key: "category" },
      { label: "费用编号", key: "id", fallback: "expenseNo" },
      { label: "金额", key: "amount" },
    ],
    "workshop:export": [
      { label: "生产任务", key: "product", fallback: "taskNo" },
      { label: "任务编号", key: "id", fallback: "taskNo" },
      { label: "数量", key: "quantity" },
    ],
    "task:export": [
      { label: "催办内容", key: "content", fallback: "title" },
      { label: "任务编号", key: "id", fallback: "ticketNo" },
      { label: "状态", key: "status" },
    ],
    "bonus:export": variant === "history"
      ? [
          { label: "结算编号", key: "id", fallback: "settlementNo" },
          { label: "业务员", key: "sales" },
          { label: "奖金合计", key: "totalBonus" },
        ]
      : [
          { label: "订单编号", key: "id", fallback: "orderNo" },
          { label: "业务员", key: "sales" },
          { label: "奖金合计", key: "totalBonus" },
        ],
    "customer-relation:export": variant === "relations"
      ? [
          { label: "往来日期", key: "date" },
          { label: "往来类型", key: "type" },
          { label: "主题", key: "subject" },
          { label: "说明", key: "content" },
        ]
      : [
          { label: "订单编号", key: "orderNo", fallback: "id" },
          { label: "客户", key: "customer" },
          { label: "说明", key: "content" },
        ],
  };
  const source = definitions[`${type}:${variant}`]
    || definitions[type]
    || definitions[`${type}:export`]
    || [
    { label: "编号", key: "id" },
    { label: "名称", key: "name" },
  ];
  return source.map((column) => ({
    ...column,
    value: column.value || ((row) => row?.[column.key] ?? (column.fallback ? row?.[column.fallback] : "")),
  }));
}
