// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.renderSettingsView = function renderSettingsView() {
      if (!ctx.settingsBoard) return;
      ctx.settingsBoard.innerHTML = ctx.renderProcurementSettingsBoard();
      ctx.bindProcurementSettingsBoard();
    };

ctx.saveProcurementSettings = function saveProcurementSettings() {
      if (ctx.guardAccountOperation("settings-save", ctx.saveProcurementSettings)) return;
      try { ctx.window.mjProductLibrary.validate(); }
      catch (error) { ctx.showToast(error.message); return; }
      ctx.requestDetailMode = ctx.appSettings.defaultDetailMode === "table" ? "table" : "remark";
      if (!ctx.saveAppSettings()) { ctx.showToast("设置保存失败，请检查浏览器存储后重试。"); return; }
      ctx.window.mjProductLibrary.commit();
      ctx.settingsDirty = false;
      ctx.renderFilters();
      ctx.showToast("采购设置已保存，新增和后续业务将使用最新配置。");
      ctx.render();
    };

ctx.exportProcurementSettings = function exportProcurementSettings() {
      const payload = {
        name: "迈杰采购订单管理系统设置",
        exportedAt: ctx.currentTimeText(),
        settings: ctx.appSettings,
      };
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = ctx.document.createElement("a");
      link.href = url;
      link.download = "迈杰采购系统设置.json";
      link.click();
      URL.revokeObjectURL(url);
      ctx.showToast("已导出采购系统设置。");
    };

ctx.settingsActiveMatches = function settingsActiveMatches(section) {
      return ctx.settingsActiveSection === "all" || ctx.settingsActiveSection === section;
    };

ctx.markSettingsDirty = function markSettingsDirty() {
      ctx.settingsDirty = true;
    };

ctx.renderProcurementSettingsBoard = function renderProcurementSettingsBoard() {
      const active = ctx.settingsSectionDefinitions().find(section => section.id === ctx.settingsActiveSection)
        || ctx.settingsSectionDefinitions()[0];
      const body = [
        ctx.window.mjProductLibrary.render(),
        ctx.renderSettingsOptionSection("basic", "采购基础资料", "维护采购需求、提出部门和采购订单的公共选择项。"),
        ctx.renderProcurementSettingsFlowSection(),
        ctx.renderSettingsOptionSection("finance", "费用、付款与进项发票", "维护费用登记、付款申请和进项发票所使用的选择项。"),
        ctx.renderProcurementSettingsOrderSection(),
        ctx.renderSettingsOptionSection("warehouse", "到货、验收与入库", "维护到货状态、验收结果和入库仓库选项。"),
        ctx.renderSettingsOptionSection("supplier", "供应商基础与匹配规则", "维护供应商合作状态，并控制发票和费用的匹配规则。"),
        ctx.renderProcurementSettingsRuleSection(),
      ].filter(Boolean).join("");
      return `
        <div class="settings-board-v2 ${ctx.settingsDirectoryCollapsed ? "settings-directory-collapsed" : ""}">
          <aside class="settings-side">
            <div class="settings-side-title">
              <div class="settings-side-heading">
                <strong>设置目录</strong>
                <span class="muted">当前：${ctx.escapeHtml(active.label)}</span>
              </div>
              <button class="settings-directory-toggle" type="button" data-settings-directory-toggle
                aria-expanded="${!ctx.settingsDirectoryCollapsed}" aria-controls="settingsDirectoryItems settingsDirectorySummary"
                aria-label="${ctx.settingsDirectoryCollapsed ? "展开设置目录" : "向左收起设置目录"}"
                title="${ctx.settingsDirectoryCollapsed ? "展开设置目录" : "向左收起设置目录"}">
                <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 5l-5 5 5 5"/></svg>
              </button>
            </div>
            <div class="settings-nav-list" id="settingsDirectoryItems" ${ctx.settingsDirectoryCollapsed ? "hidden" : ""}>
              ${ctx.settingsSectionDefinitions().map(section => `
                <button class="settings-nav-button ${ctx.settingsActiveSection === section.id ? "active" : ""}" type="button" data-settings-section="${ctx.escapeHtml(section.id)}">
                  <div>
                    <strong>${ctx.escapeHtml(section.label)}</strong>
                    <span>${ctx.escapeHtml(section.desc)}</span>
                  </div>
                </button>
              `).join("")}
            </div>
            <div class="settings-empty" id="settingsDirectorySummary" ${ctx.settingsDirectoryCollapsed ? "hidden" : ""}>
              ${ctx.settingsManagedSummary().map(item => `<div>${ctx.escapeHtml(item)}</div>`).join("")}
            </div>
          </aside>
          <div class="settings-main">
            <div class="settings-hero">
              <div>
                <h3>采购系统设置</h3>
                <p>集中维护采购流程的公共选项、时间参数、明细模板和匹配规则。修改后影响新增和后续业务选择，历史记录按登记时内容保留。</p>
                ${ctx.settingsDirty ? `<div class="settings-dirty">有未保存的设置修改</div>` : ""}
              </div>
              <div class="settings-summary-pills">
                ${ctx.settingsManagedSummary().map(item => `<span class="tag shipping">${ctx.escapeHtml(item)}</span>`).join("")}
              </div>
            </div>
            ${body || `<div class="settings-empty">当前搜索或分组下没有匹配设置项。</div>`}
          </div>
        </div>
      `;
    };

ctx.bindProcurementSettingsBoard = function bindProcurementSettingsBoard() {
      if (!ctx.settingsBoard) return;
      ctx.window.mjProductLibrary.bind();
      ctx.listen(ctx.settingsBoard.querySelector("[data-settings-directory-toggle]"), "click", event => {
        ctx.settingsDirectoryCollapsed = !ctx.settingsDirectoryCollapsed;
        ctx.settingsBoard.querySelector(".settings-board-v2").classList.toggle("settings-directory-collapsed", ctx.settingsDirectoryCollapsed);
        ctx.document.getElementById("settingsDirectoryItems").hidden = ctx.settingsDirectoryCollapsed;
        ctx.document.getElementById("settingsDirectorySummary").hidden = ctx.settingsDirectoryCollapsed;
        const button = event.currentTarget;
        const label = ctx.settingsDirectoryCollapsed ? "展开设置目录" : "向左收起设置目录";
        button.setAttribute("aria-expanded", String(!ctx.settingsDirectoryCollapsed));
        button.setAttribute("aria-label", label);
        button.title = label;
        try { ctx.localStorage.setItem("mj-purchase-settings-directory-collapsed", String(ctx.settingsDirectoryCollapsed)); }
        catch (error) { /* The directory remains usable without browser storage. */ }
      });
      ctx.settingsBoard.querySelectorAll("[data-settings-section]").forEach(button => {
        ctx.listen(button, "click", () => {
          ctx.settingsActiveSection = button.dataset.settingsSection || "all";
          ctx.renderSettingsView();
        });
      });
      ctx.settingsBoard.querySelectorAll("[data-settings-option-add]").forEach(button => {
        ctx.listen(button, "click", () => {
          const key = button.dataset.settingsOptionAdd;
          const meta = ctx.settingsOptionDefinition(key);
          const input = ctx.settingsBoard.querySelector(`[data-settings-option-new="${key}"]`);
          const value = input?.value.trim() || "";
          if (!meta) return;
          if (!value) {
            ctx.showToast(`请填写要新增的${meta.title}。`);
            input?.focus();
            return;
          }
          if (meta.get().some(item => item === value)) {
            ctx.showToast(`${meta.title}中已经存在“${value}”。`);
            return;
          }
          meta.set(ctx.settingsSortedUnique([...meta.get(), value]));
          ctx.markSettingsDirty();
          ctx.renderSettingsView();
          ctx.showToast(`${meta.title}已新增，请保存设置。`);
        });
      });
      ctx.settingsBoard.querySelectorAll("[data-settings-option-remove]").forEach(button => {
        ctx.listen(button, "click", () => {
          const key = button.dataset.settingsOptionRemove;
          const value = button.dataset.settingsOptionValue;
          const meta = ctx.settingsOptionDefinition(key);
          if (!meta) return;
          const items = meta.get();
          if (items.length <= 1) {
            ctx.showToast(`${meta.title}至少保留一项。`);
            return;
          }
          meta.set(items.filter(item => item !== value));
          ctx.markSettingsDirty();
          ctx.renderSettingsView();
          ctx.showToast(`${meta.title}已删除，请保存设置。`);
        });
      });
      ctx.settingsBoard.querySelectorAll("[data-settings-flow-day]").forEach(input => {
        ctx.listen(input, "change", () => {
          ctx.appSettings.workflowDays[input.dataset.settingsFlowDay] = Math.max(0, Number(input.value || 0));
          ctx.markSettingsDirty();
          ctx.renderSettingsView();
        });
      });
      ctx.settingsBoard.querySelectorAll("[data-settings-reminder]").forEach(input => {
        ctx.listen(input, "change", () => {
          ctx.appSettings.reminderRules[input.dataset.settingsReminder] = Math.max(0, Number(input.value || 0));
          ctx.markSettingsDirty();
          ctx.renderSettingsView();
        });
      });
      ctx.settingsBoard.querySelectorAll("[data-settings-target-date]").forEach(input => {
        ctx.listen(input, "change", () => {
          ctx.appSettings.targetDateRules[input.dataset.settingsTargetDate] = Math.max(0, Number(input.value || 0));
          ctx.markSettingsDirty();
          ctx.renderSettingsView();
        });
      });
      ctx.settingsBoard.querySelectorAll("[data-settings-rule]").forEach(input => {
        ctx.listen(input, "change", () => {
          ctx.appSettings.businessRules[input.dataset.settingsRule] = input.checked;
          ctx.markSettingsDirty();
          ctx.renderSettingsView();
        });
      });
      ctx.listen(ctx.settingsBoard.querySelector("[data-settings-default-detail-mode]"), "change", event => {
        ctx.appSettings.defaultDetailMode = event.target.value === "table" ? "table" : "remark";
        ctx.markSettingsDirty();
      });
      ctx.listen(ctx.settingsBoard.querySelector("[data-settings-template-select]"), "change", event => {
        ctx.settingsPageTemplateId = event.target.value;
        ctx.renderSettingsView();
      });
      ctx.listen(ctx.settingsBoard.querySelector("[data-settings-template-save]"), "click", () => {
        const template = ctx.selectedSettingsPageTemplate();
        if (!template) return;
        const name = ctx.settingsBoard.querySelector("[data-settings-template-name]")?.value.trim() || "";
        const columns = [...ctx.settingsBoard.querySelectorAll("[data-settings-template-column]:checked")].map(input => input.value);
        if (!name || !columns.length) {
          ctx.showToast("模板名称和字段至少各填写一项。");
          return;
        }
        template.name = name;
        template.columns = ctx.normalizeTemplateColumns(columns);
        ctx.markSettingsDirty();
        ctx.renderSettingsView();
        ctx.showToast("采购明细模板已更新，请保存设置。");
      });
      ctx.listen(ctx.settingsBoard.querySelector("[data-settings-template-add]"), "click", () => {
        const input = ctx.settingsBoard.querySelector("[data-settings-template-new]");
        const name = input?.value.trim() || "";
        if (!name) {
          ctx.showToast("请填写新模板名称。");
          input?.focus();
          return;
        }
        if (ctx.appSettings.templates.some(template => template.name === name)) {
          ctx.showToast("该模板名称已经存在。");
          return;
        }
        const template = {
          id: ctx.makeTemplateId(),
          name,
          columns: ctx.lineColumnCatalog.map(column => column.key),
        };
        ctx.appSettings.templates.push(template);
        ctx.settingsPageTemplateId = template.id;
        ctx.markSettingsDirty();
        ctx.renderSettingsView();
        ctx.showToast("新采购明细模板已创建，请继续调整字段并保存。");
      });
      ctx.listen(ctx.settingsBoard.querySelector("[data-settings-template-upload]"), "change", ctx.handleProcurementSettingsTemplateUpload);
    };

ctx.saveAppSettings = function saveAppSettings() {
      try {
        ctx.localStorage.setItem(ctx.appSettingsStorageKey, JSON.stringify(ctx.appSettings));
        return true;
      } catch (error) {
        return false;
      }
    };

ctx.getComboboxValue = function getComboboxValue(input, fallback = "") {
      return input?.dataset.value || input?.value?.trim() || fallback;
    };

ctx.loadAppSettings = function loadAppSettings() {
      try {
        const saved = JSON.parse(ctx.localStorage.getItem(ctx.appSettingsStorageKey) || "null");
        if (!saved) return ctx.cloneSettings(ctx.defaultAppSettings);
        const defaults = ctx.cloneSettings(ctx.defaultAppSettings);
        const list = (key, fallback) => Array.isArray(saved[key]) && saved[key].length
          ? [...new Set(saved[key].filter(Boolean).map(String))]
          : fallback;
        const demandTypes = list("demandTypes", defaults.demandTypes);
        const departments = list("departments", defaults.departments);
        const orderTypes = list("orderTypes", defaults.orderTypes);
        const purchaseExpenseCategories = list("purchaseExpenseCategories", defaults.purchaseExpenseCategories)
          .map(item => item.replaceAll("采购费用", "采购辅助费用"));
        const paymentMethods = list("paymentMethods", defaults.paymentMethods);
        const paymentTerms = list("paymentTerms", defaults.paymentTerms);
        const invoiceTypes = list("invoiceTypes", defaults.invoiceTypes);
        const arrivalStatuses = list("arrivalStatuses", defaults.arrivalStatuses);
        const inspectionResults = list("inspectionResults", defaults.inspectionResults);
        const warehouseLocations = list("warehouseLocations", defaults.warehouseLocations);
        const supplierStatuses = list("supplierStatuses", defaults.supplierStatuses);
        const templates = Array.isArray(saved.templates) && saved.templates.length
          ? saved.templates.map(template => ({
            id: String(template.id || `template-${Date.now()}-${Math.random().toString(16).slice(2)}`),
            name: String(template.name || "未命名模板"),
            columns: ctx.normalizeTemplateColumns(template.columns),
          })).filter(template => template.columns.length).map(template => ({
            ...template,
            columns: template.id === "standard" && !template.columns.includes("productCode")
              ? ["productCode", ...template.columns]
              : template.columns,
          }))
          : defaults.templates;
        const workflowDays = { ...defaults.workflowDays, ...(saved.workflowDays || {}) };
        const reminderRules = { ...defaults.reminderRules, ...(saved.reminderRules || {}) };
        const targetDateRules = { ...defaults.targetDateRules, ...(saved.targetDateRules || {}) };
        const businessRules = { ...defaults.businessRules, ...(saved.businessRules || {}) };
        return {
          ...defaults,
          productLibrary: ctx.window.mjProductLibrary.normalize(saved.productLibrary),
          demandTypes,
          departments,
          orderTypes,
          purchaseExpenseCategories,
          paymentMethods,
          paymentTerms,
          invoiceTypes,
          arrivalStatuses,
          inspectionResults,
          warehouseLocations,
          supplierStatuses,
          workflowDays,
          reminderRules,
          targetDateRules,
          businessRules,
          defaultDetailMode: saved.defaultDetailMode === "table" ? "table" : "remark",
          templates,
        };
      } catch (error) {
        return ctx.cloneSettings(ctx.defaultAppSettings);
      }
    };

ctx.settingsSectionDefinitions = function settingsSectionDefinitions() {
      return [
        { id: "all", label: "全部设置", desc: "查看所有可维护参数" },
        { id: "basic", label: "采购基础资料", desc: "需求类型、部门和订单类型" },
        { id: "product_library", label: "产品库", desc: "产品系列、型号和采购负责人" },
        { id: "flow", label: "流程与时间", desc: "节点工期和提醒规则" },
        { id: "finance", label: "费用/付款/发票", desc: "费用类别、付款和发票" },
        { id: "order", label: "采购订单", desc: "明细模式和标准模板" },
        { id: "warehouse", label: "到货与入库", desc: "到货、验收和仓库选项" },
        { id: "supplier", label: "供应商与匹配", desc: "供应商状态和匹配规则" },
      ];
    };

ctx.renderSettingsOptionSection = function renderSettingsOptionSection(section, title, desc) {
      if (!ctx.settingsActiveMatches(section)) return "";
      const cards = ctx.settingsOptionDefinitions()
        .filter(meta => meta.section === section)
        .map(ctx.renderSettingsOptionCard)
        .filter(Boolean)
        .join("");
      if (!cards) return "";
      return `
        <section class="settings-section">
          <div class="settings-section-head">
            <div>
              <h4>${ctx.escapeHtml(title)}</h4>
              <div class="muted">${ctx.escapeHtml(desc)}</div>
            </div>
          </div>
          <div class="settings-card-grid">
            ${cards}
          </div>
        </section>
      `;
    };

ctx.renderProcurementSettingsFlowSection = function renderProcurementSettingsFlowSection() {
      if (!ctx.settingsActiveMatches("flow")) return "";
      const visibleNodes = ctx.procurementNodes.filter(node => ctx.settingsSearchMatches([
        "流程与时间",
        "节点标准工期",
        node.name,
        node.role,
        node.requirement,
      ]));
      if (!visibleNodes.length && !ctx.settingsSearchMatches(["流程与时间", "节点标准工期"])) return "";
      const totalDays = visibleNodes.reduce((sum, node) => sum + Number(ctx.appSettings.workflowDays[node.id] || 0), 0);
      return `
        <section class="settings-section">
          <div class="settings-section-head">
            <div>
              <h4>采购节点标准工期</h4>
              <div class="muted">用于采购节点的计划时间、到期提醒和任务催办；实际业务可按订单情况调整。</div>
            </div>
            <span class="tag shipping">当前合计 ${ctx.escapeHtml(String(totalDays))} 天</span>
          </div>
          <div class="settings-config-card accent-blue">
            <div class="settings-stage-grid">
              ${visibleNodes.map(node => `
                <div class="settings-stage-row">
                  <strong>${ctx.escapeHtml(node.name)}</strong>
                  <span class="muted">${ctx.escapeHtml(node.role)} · ${ctx.escapeHtml(node.requirement)}</span>
                  <label>预留天数
                    <input type="number" min="0" step="0.5" value="${ctx.escapeHtml(String(ctx.appSettings.workflowDays[node.id] ?? 0))}" data-settings-flow-day="${ctx.escapeHtml(node.id)}">
                  </label>
                </div>
              `).join("")}
            </div>
          </div>
          <div class="settings-config-card accent-amber">
            <div class="settings-rate-grid">
              <div class="settings-rate-item">
                <label>到期前提醒天数
                  <input type="number" min="0" step="1" value="${ctx.escapeHtml(String(ctx.appSettings.reminderRules.dueSoonDays ?? 0))}" data-settings-reminder="dueSoonDays">
                </label>
                <span class="muted">计划到货或节点截止日前提前提醒负责人。</span>
              </div>
              <div class="settings-rate-item">
                <label>逾期宽限天数
                  <input type="number" min="0" step="1" value="${ctx.escapeHtml(String(ctx.appSettings.reminderRules.overdueGraceDays ?? 0))}" data-settings-reminder="overdueGraceDays">
                </label>
                <span class="muted">超过宽限期后进入重点催办列表。</span>
              </div>
            </div>
          </div>
          <div class="settings-config-card accent-green">
            <div class="settings-section-head" style="margin-bottom:12px;">
              <div>
                <h4>采购目标到货倒排规则</h4>
                <div class="muted">用于采购单 B 区显示目标到货时间；后续可接产品 BOM 的生产加工停留时间。</div>
              </div>
            </div>
            <div class="settings-rate-grid">
              <div class="settings-rate-item">
                <label>销售任务单生产天数
                  <input type="number" min="0" step="1" value="${ctx.escapeHtml(String(ctx.appSettings.targetDateRules.salesProductionDays ?? 0))}" data-settings-target-date="salesProductionDays">
                </label>
                <span class="muted">销售任务单采购：目标到货 = 任务交付日期 - 生产天数 - 预留天数。</span>
              </div>
              <div class="settings-rate-item">
                <label>销售任务单预留天数
                  <input type="number" min="0" step="1" value="${ctx.escapeHtml(String(ctx.appSettings.targetDateRules.salesReserveDays ?? 0))}" data-settings-target-date="salesReserveDays">
                </label>
                <span class="muted">用于供应商延期、物流和入库缓冲。</span>
              </div>
              <div class="settings-rate-item">
                <label>备库需求预留天数
                  <input type="number" min="0" step="1" value="${ctx.escapeHtml(String(ctx.appSettings.targetDateRules.stockReserveDays ?? 0))}" data-settings-target-date="stockReserveDays">
                </label>
                <span class="muted">备库需求：目标到货 = 备库要求日期 - 预留天数。</span>
              </div>
              <div class="settings-rate-item">
                <label>部门零星采购预留天数
                  <input type="number" min="0" step="1" value="${ctx.escapeHtml(String(ctx.appSettings.targetDateRules.departmentReserveDays ?? 0))}" data-settings-target-date="departmentReserveDays">
                </label>
                <span class="muted">部门零星采购：目标到货 = 需求使用日期 - 预留天数。</span>
              </div>
              <div class="settings-rate-item">
                <label>研发采购预留天数
                  <input type="number" min="0" step="1" value="${ctx.escapeHtml(String(ctx.appSettings.targetDateRules.rdReserveDays ?? 0))}" data-settings-target-date="rdReserveDays">
                </label>
                <span class="muted">研发样机和试制采购的默认缓冲天数。</span>
              </div>
            </div>
          </div>
        </section>
      `;
    };

ctx.renderProcurementSettingsOrderSection = function renderProcurementSettingsOrderSection() {
      if (!ctx.settingsActiveMatches("order")) return "";
      if (!ctx.settingsSearchMatches(["采购订单", "明细模式", "备注模式", "表格模式", "标准模板", "采购明细"])) return "";
      const template = ctx.selectedSettingsPageTemplate();
      if (!template) return `<section class="settings-section"><div class="settings-empty">暂无采购明细模板，请先新建或导入模板。</div></section>`;
      return `
        <section class="settings-section">
          <div class="settings-section-head">
            <div>
              <h4>采购订单表单与明细模板</h4>
              <div class="muted">采购需求可使用备注模式或表格模式；表格字段可按模板维护并用于新增采购需求。</div>
            </div>
            <span class="tag shipping">${ctx.escapeHtml(String(ctx.appSettings.templates.length))} 个模板</span>
          </div>
          <div class="settings-config-card accent-blue">
            <div class="settings-stage-grid">
              <label>新增采购需求默认明细模式
                <select data-settings-default-detail-mode>
                  <option value="remark" ${ctx.appSettings.defaultDetailMode === "remark" ? "selected" : ""}>备注模式</option>
                  <option value="table" ${ctx.appSettings.defaultDetailMode === "table" ? "selected" : ""}>表格模式</option>
                </select>
              </label>
              <label>当前明细模板
                <select data-settings-template-select>
                  ${ctx.appSettings.templates.map(item => `<option value="${ctx.escapeHtml(item.id)}" ${item.id === template.id ? "selected" : ""}>${ctx.escapeHtml(item.name)}</option>`).join("")}
                </select>
              </label>
              <label>模板名称
                <input value="${ctx.escapeHtml(template.name)}" data-settings-template-name>
              </label>
            </div>
            <div class="settings-template-columns">
              ${ctx.lineColumnCatalog.map(column => `
                <label>
                  <input type="checkbox" value="${ctx.escapeHtml(column.key)}" data-settings-template-column ${template.columns.includes(column.key) ? "checked" : ""}>
                  <span>${ctx.escapeHtml(column.label)}</span>
                </label>
              `).join("")}
            </div>
            <div class="settings-inline-form">
              <input data-settings-template-new placeholder="输入新模板名称">
              <button class="secondary" type="button" data-settings-template-add>新建模板</button>
            </div>
            <div class="settings-upload">
              <label class="field-hint" for="settingsTemplateUploadPage">上传模板文件，JSON 的 columns 或 CSV 第一行可使用标准字段名称。</label>
              <input id="settingsTemplateUploadPage" type="file" accept=".json,.csv,application/json,text/csv" data-settings-template-upload>
            </div>
            <div class="detail-actions">
              <button class="secondary" type="button" data-settings-template-save>保存当前模板修改</button>
            </div>
          </div>
        </section>
      `;
    };

ctx.renderProcurementSettingsRuleSection = function renderProcurementSettingsRuleSection() {
      if (!ctx.settingsActiveMatches("supplier")) return "";
      if (!ctx.settingsSearchMatches(["供应商与匹配", "进项发票", "采购辅助费用", "部分匹配", "多次分摊"])) return "";
      const rules = ctx.appSettings.businessRules || {};
      return `
        <section class="settings-section">
          <div class="settings-section-head">
            <div>
              <h4>采购业务匹配规则</h4>
              <div class="muted">这些规则控制发票匹配和费用分摊页面的可操作范围。</div>
            </div>
          </div>
          <div class="settings-config-card accent-green">
            <div class="settings-toggle-grid">
              <label class="settings-toggle-row">
                <input type="checkbox" data-settings-rule="allowInvoicePartialMatch" ${rules.allowInvoicePartialMatch ? "checked" : ""}>
                <span>允许进项发票按订单内容进行部分金额匹配。</span>
              </label>
              <label class="settings-toggle-row">
                <input type="checkbox" data-settings-rule="allowExpenseMultipleAllocation" ${rules.allowExpenseMultipleAllocation ? "checked" : ""}>
                <span>允许同一笔采购辅助费用分多次分摊到不同采购订单。</span>
              </label>
            </div>
          </div>
        </section>
      `;
    };

ctx.settingsManagedSummary = function settingsManagedSummary() {
      return [
        ctx.window.mjProductLibrary.summary(),
        `${ctx.settingsOptionDefinitions().length} 类基础选项`,
        `${ctx.appSettings.templates.length} 个采购明细模板`,
        `${Object.keys(ctx.appSettings.workflowDays).length} 个流程节点`,
        "2 条匹配规则",
      ];
    };

ctx.settingsOptionDefinition = function settingsOptionDefinition(key) {
      return ctx.settingsOptionDefinitions().find(item => item.key === key);
    };

ctx.settingsSortedUnique = function settingsSortedUnique(items) {
      return [...new Set((items || []).filter(Boolean).map(String))]
        .sort((a, b) => a.localeCompare(b, "zh-Hans-CN"));
    };

ctx.selectedSettingsPageTemplate = function selectedSettingsPageTemplate() {
      return ctx.appSettings.templates.find(template => template.id === ctx.settingsPageTemplateId)
        || ctx.appSettings.templates[0]
        || null;
    };

ctx.normalizeTemplateColumns = function normalizeTemplateColumns(columns) {
      const source = Array.isArray(columns) ? columns : [];
      return [...new Set(source.map(column => {
        if (typeof column === "string") return ctx.lineColumnByLabel[column] || column;
        return column?.key || ctx.lineColumnByLabel[column?.label] || "";
      }).filter(key => ctx.lineColumnCatalog.some(column => column.key === key)))];
    };

ctx.makeTemplateId = function makeTemplateId() {
      return `template-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    };

ctx.handleProcurementSettingsTemplateUpload = function handleProcurementSettingsTemplateUpload(event) {
      const file = event.target.files?.[0];
      if (!file) return;
      const reader = new FileReader();
      ctx.handle(reader, 'onload', () => {
        try {
          const text = String(reader.result || "");
          let name = file.name.replace(/\.(json|csv)$/i, "") || "导入模板";
          let rawColumns = [];
          if (/\.json$/i.test(file.name)) {
            const data = JSON.parse(text);
            name = data.name || name;
            rawColumns = data.columns || [];
          } else {
            rawColumns = text.split(/\r?\n/)[0].split(",").map(value => value.trim()).filter(Boolean);
          }
          const columns = ctx.normalizeTemplateColumns(rawColumns);
          if (!columns.length) {
            ctx.showToast("没有识别到可用字段，请使用标准采购明细字段名。");
            return;
          }
          const template = { id: ctx.makeTemplateId(), name, columns };
          ctx.appSettings.templates.push(template);
          ctx.settingsPageTemplateId = template.id;
          ctx.markSettingsDirty();
          ctx.renderSettingsView();
          ctx.showToast(`已导入模板“${name}”，请保存设置。`);
        } catch (error) {
          ctx.showToast("模板文件解析失败，请检查 JSON 或 CSV 格式。");
        } finally {
          event.target.value = "";
        }
      });
      reader.readAsText(file);
    };

ctx.setComboboxOptions = function setComboboxOptions(id, options, value, fallbackLabel) {
      const api = ctx.comboboxRegistry.get(id);
      if (!api) return;
      api.setOptions(options);
      api.setValue(value, fallbackLabel);
    };

ctx.renderSettingsDemandTypes = function renderSettingsDemandTypes() {
      if (!ctx.settingsDemandTypes) return;
      ctx.settingsDemandTypes.innerHTML = ctx.appSettings.demandTypes.map((type, index) => `
        <div class="settings-list-row">
          <span>${ctx.escapeHtml(type)}</span>
          <button type="button" data-remove-demand-type="${index}" ${ctx.appSettings.demandTypes.length <= 1 ? "disabled" : ""}>删除</button>
        </div>
      `).join("");
      ctx.settingsDemandTypes.querySelectorAll("[data-remove-demand-type]").forEach(button => {
        ctx.listen(button, "click", () => {
          const index = Number(button.dataset.removeDemandType);
          if (ctx.appSettings.demandTypes.length <= 1) return;
          const removeDemandType = () => {
            ctx.appSettings.demandTypes.splice(index, 1);
            ctx.saveAppSettings();
            ctx.renderFilters();
            ctx.showToast("需求类型已删除。");
          };
          if (ctx.guardAccountOperation("settings-save", removeDemandType)) return;
          removeDemandType();
        });
      });
    };

ctx.renderSettingsTemplateEditor = function renderSettingsTemplateEditor() {
      const template = ctx.selectedSettingsTemplate();
      if (!template || !ctx.settingsTemplateName || !ctx.settingsTemplateColumns) return;
      ctx.settingsTemplateName.value = template.name;
      ctx.settingsTemplateColumns.innerHTML = ctx.lineColumnCatalog.map(column => `
        <label>
          <input type="checkbox" value="${ctx.escapeHtml(column.key)}" ${template.columns.includes(column.key) ? "checked" : ""}>
          <span>${ctx.escapeHtml(column.label)}</span>
        </label>
      `).join("");
    };

ctx.cloneSettings = function cloneSettings(settings) {
      return JSON.parse(JSON.stringify(settings));
    };

ctx.settingsOptionDefinitions = function settingsOptionDefinitions() {
      return [
        {
          key: "demandTypes",
          section: "basic",
          title: "采购需求类型",
          desc: "用于新增采购需求，例如销售任务单采购、研发采购和车间辅材采购。",
          placeholder: "新增需求类型",
          accent: "accent-green",
          get: () => ctx.appSettings.demandTypes,
          set: items => { ctx.appSettings.demandTypes = items; },
        },
        {
          key: "departments",
          section: "basic",
          title: "需求提出部门",
          desc: "用于新增采购需求的提出部门选择，也支持模糊输入检索。",
          placeholder: "新增需求提出部门",
          accent: "accent-blue",
          get: () => ctx.appSettings.departments,
          set: items => { ctx.appSettings.departments = items; },
        },
        {
          key: "orderTypes",
          section: "basic",
          title: "采购订单类型",
          desc: "用于采购订单基础资料和列表分类。",
          placeholder: "新增采购订单类型",
          accent: "accent-blue",
          get: () => ctx.appSettings.orderTypes,
          set: items => { ctx.appSettings.orderTypes = items; },
        },
        {
          key: "purchaseExpenseCategories",
          section: "finance",
          title: "采购辅助费用类别",
          desc: "用于采购辅助费用登记、订单分摊和费用统计。",
          placeholder: "新增采购辅助费用类别",
          accent: "accent-amber",
          get: () => ctx.appSettings.purchaseExpenseCategories,
          set: items => { ctx.appSettings.purchaseExpenseCategories = items; },
        },
        {
          key: "paymentMethods",
          section: "finance",
          title: "付款方式",
          desc: "用于付款申请、付款记录和供应商往来。",
          placeholder: "新增付款方式",
          accent: "accent-green",
          get: () => ctx.appSettings.paymentMethods,
          set: items => { ctx.appSettings.paymentMethods = items; },
        },
        {
          key: "paymentTerms",
          section: "finance",
          title: "采购付款条件",
          desc: "用于采购订单付款约定和付款节点提示。",
          placeholder: "新增付款条件",
          accent: "accent-amber",
          get: () => ctx.appSettings.paymentTerms,
          set: items => { ctx.appSettings.paymentTerms = items; },
        },
        {
          key: "invoiceTypes",
          section: "finance",
          title: "进项发票类型",
          desc: "用于进项发票登记、匹配和统计查询。",
          placeholder: "新增发票类型",
          accent: "accent-green",
          get: () => ctx.appSettings.invoiceTypes,
          set: items => { ctx.appSettings.invoiceTypes = items; },
        },
        {
          key: "arrivalStatuses",
          section: "warehouse",
          title: "到货状态",
          desc: "用于到货登记和采购节点状态选择。",
          placeholder: "新增到货状态",
          accent: "accent-blue",
          get: () => ctx.appSettings.arrivalStatuses,
          set: items => { ctx.appSettings.arrivalStatuses = items; },
        },
        {
          key: "inspectionResults",
          section: "warehouse",
          title: "验收结果",
          desc: "用于到货验收、异常登记和复验记录。",
          placeholder: "新增验收结果",
          accent: "accent-amber",
          get: () => ctx.appSettings.inspectionResults,
          set: items => { ctx.appSettings.inspectionResults = items; },
        },
        {
          key: "warehouseLocations",
          section: "warehouse",
          title: "入库仓库",
          desc: "用于采购入库和库存关联时选择目标仓库。",
          placeholder: "新增仓库",
          accent: "accent-blue",
          get: () => ctx.appSettings.warehouseLocations,
          set: items => { ctx.appSettings.warehouseLocations = items; },
        },
        {
          key: "supplierStatuses",
          section: "supplier",
          title: "供应商状态",
          desc: "用于供应商档案和供应商往来中的合作状态。",
          placeholder: "新增供应商状态",
          accent: "accent-blue",
          get: () => ctx.appSettings.supplierStatuses,
          set: items => { ctx.appSettings.supplierStatuses = items; },
        },
      ];
    };
}
