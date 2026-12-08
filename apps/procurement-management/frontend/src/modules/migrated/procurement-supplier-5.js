// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.updatePurchaseOrderSupplierPreview = function updatePurchaseOrderSupplierPreview(row) {
      if (!row) return;
      const [, indexText] = String(row.dataset.purchaseLineRow || "").split("|");
      const index = Number(indexText);
      const hint = row.querySelector(`[data-purchase-line-supplier-hint="${index}"]`);
      if (!hint) return;
      const supplier = ctx.purchaseOrderLineFieldValue(row, "supplier");
      const name = ctx.purchaseOrderLineFieldValue(row, "name");
      const match = ctx.purchaseOrderSupplierHistory(name, supplier).find(item => item.supplier === supplier)
        || ctx.purchaseOrderSupplierHistory(name, supplier)[0];
      if (supplier && match?.supplier) {
        hint.textContent = `提示：${match.supplier}${match.price ? `，最近采购价 ${ctx.formatPaymentAmount(match.price)}` : ""}。可直接修改采购单位和单价。`;
      } else if (supplier) {
        hint.textContent = `新增采购单位：${supplier}，暂无历史价格提示。`;
      } else if (match?.supplier) {
        hint.textContent = `提示：${match.supplier}${match.price ? `，最近采购价 ${ctx.formatPaymentAmount(match.price)}` : ""}。可选择历史采购单位，也可新增。`;
      } else {
        hint.textContent = "可选择历史采购单位，也可直接输入新增单位。";
      }
    };

ctx.applyPurchaseOrderSupplierSuggestion = function applyPurchaseOrderSupplierSuggestion(row, changedInput) {
      if (!row || !changedInput) return;
      const field = String(changedInput.dataset.purchaseLineField || "").split("|")[2];
      if (!["name", "supplier"].includes(field)) return;
      const supplier = ctx.purchaseOrderLineFieldValue(row, "supplier");
      const name = ctx.purchaseOrderLineFieldValue(row, "name");
      const match = ctx.purchaseOrderSupplierHistory(name, supplier).find(item => item.supplier === supplier)
        || ctx.purchaseOrderSupplierHistory(name, supplier)[0];
      const priceInput = ctx.purchaseOrderLineField(row, "unitPrice");
      const unitInput = ctx.purchaseOrderLineField(row, "unit");
      if (match?.price && priceInput && !priceInput.value.trim()) priceInput.value = match.price;
      if (match?.unit && unitInput && !unitInput.value.trim()) unitInput.value = match.unit;
      ctx.updatePurchaseOrderSupplierPreview(row);
    };

ctx.renderPurchaseOrderSupplierHint = function renderPurchaseOrderSupplierHint(line, index) {
      const history = ctx.purchaseOrderSupplierHistory(line.name, line.supplier);
      const selected = history.find(item => item.supplier === line.supplier) || history[0] || {};
      const priceText = selected.price ? `，最近采购价 ${ctx.formatPaymentAmount(selected.price)}` : "";
      return `
        <small data-purchase-line-supplier-hint="${index}">${selected.supplier ? `提示：${ctx.escapeHtml(selected.supplier)}${ctx.escapeHtml(priceText)}。可直接修改采购单位和单价。` : "可选择历史采购单位，也可直接输入新增单位。"}</small>
      `;
    };

ctx.purchaseOrderSupplierHistory = function purchaseOrderSupplierHistory(lineName = "", supplier = "") {
      const target = ctx.normalizeSearchText(lineName);
      const related = ctx.purchaseOrderHistory.filter(item => {
        const name = ctx.normalizeSearchText(item.name);
        return target && name && (name.includes(target) || target.includes(name));
      });
      const supplierRows = supplier
        ? ctx.purchaseOrderHistory.filter(item => item.supplier === supplier)
        : [];
      const fallback = supplier ? [{ supplier, name: lineName, price: "", unit: "" }] : [];
      const seen = new Set();
      return [...related, ...supplierRows, ...fallback, ...ctx.purchaseOrderHistory].filter(item => {
        const key = `${item.supplier || ""}|${item.price || ""}|${item.name || ""}`;
        if (!item.supplier || seen.has(key)) return false;
        seen.add(key);
        return true;
      }).slice(0, 8);
    };

ctx.purchaseOrderSupplierNames = function purchaseOrderSupplierNames() {
      return [...new Set([
        ...ctx.purchaseOrderHistory.map(item => item.supplier),
        ...ctx.accountScopedOrders().map(order => order.supplier),
        ...ctx.accountScopedOrders().flatMap(order => (order.lines || []).map(line => ctx.normalizePurchaseOrderLine(order, line, 0).supplier)),
      ].filter(Boolean))];
    };
}
