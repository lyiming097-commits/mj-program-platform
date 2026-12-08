// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.renderTaskSystemView = function renderTaskSystemView() {
      ctx.renderTaskSystemBoard();
    };

ctx.exportTaskSystem = function exportTaskSystem() {
      const rows = ctx.taskSystemVisibleTickets();
      const header = ["任务编号", "采购单号", "采购需求", "供应商", "节点", "发起人", "接收人", "催办内容", "要求办结", "状态", "创建时间", "办结时间", "办结说明"];
      const body = rows.map(ticket => {
        const order = ctx.procurementTaskOrder(ticket.orderId);
        return [
          ticket.id,
          ticket.orderId || "",
          order?.name || "",
          order?.supplier || "",
          ctx.procurementTaskStep(ticket.stepId)?.name || ticket.stepId || "",
          ticket.from || "",
          ticket.to || "",
          ticket.content || "",
          ticket.dueDate || "",
          ticket.status === "done" ? "已办结" : "未办结",
          ticket.createdAt || "",
          ticket.completedAt || "",
          ticket.completedNote || "",
        ];
      });
      const csv = [header, ...body]
        .map(line => line.map(cell => `"${String(cell ?? "").replaceAll('"', '""')}"`).join(","))
        .join("\n");
      const blob = new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = ctx.document.createElement("a");
      link.href = url;
      link.download = "迈杰采购任务系统.csv";
      link.click();
      URL.revokeObjectURL(url);
      ctx.showToast(`已导出 ${rows.length} 条采购任务。`);
    };

ctx.closeProcurementTaskModal = function closeProcurementTaskModal() {
      ctx.taskModalState = { open: false, mode: "new", ticketId: "", orderId: "", stepId: "" };
      ctx.taskModal?.classList.remove("show");
    };

ctx.submitProcurementTask = function submitProcurementTask(event) {
      event.preventDefault();
      if (ctx.taskModalState.mode === "complete") {
        const ticket = ctx.procurementTaskTickets.find(item => item.id === ctx.taskModalState.ticketId);
        if (!ticket || !ctx.ensureTaskTicketWritable(ticket, "该采购催办")) return;
        if (ctx.guardAccountOperation("task-complete", () => ctx.submitProcurementTask(event))) return;
        const note = ctx.document.getElementById("taskCompleteNote")?.value.trim() || "";
        ctx.completeProcurementTask(ctx.taskModalState.ticketId, note);
        return;
      }
      const order = ctx.procurementTaskOrder(ctx.taskModalState.orderId);
      const stepId = ctx.getComboboxValue(ctx.document.getElementById("taskStep"), ctx.taskModalState.stepId || ctx.processSteps[0].id);
      const to = ctx.getComboboxValue(ctx.document.getElementById("taskRecipient"), "");
      const content = ctx.document.getElementById("taskContent")?.value.trim() || "";
      const dueDate = ctx.document.getElementById("taskDueDate")?.value || "";
      const files = ctx.taskFileNames(ctx.document.getElementById("taskFiles"));
      if (!to || (!content && !files.length)) {
        ctx.showToast("请填写催办人员，并填写催办内容或上传附件。");
        return;
      }
      if (order?.due && dueDate && dueDate > order.due) {
        ctx.showToast(`催办办结时间不能晚于采购单计划到货日期 ${order.due}。`);
        return;
      }
      if (order ? !ctx.ensureOrderWritable(order, "该采购单") : !ctx.ensureSpecificAccountForWrite("采购催办")) return;
      if (ctx.guardAccountOperation("task-submit", () => ctx.submitProcurementTask(event))) return;
      const ticket = {
        id: `CG-URGE-${ctx.localDateCompact()}${String(ctx.procurementTaskTickets.length + 1).padStart(3, "0")}`,
        orderId: order?.id || "",
        stepId,
        from: ctx.currentActorName(),
        to,
        content: content || "见附件",
        dueDate,
        accountSetId: order?.accountSetId || ctx.selectedAccountSet,
        createdAt: ctx.currentTimeText(),
        status: "open",
        completedAt: "",
        completedNote: "",
        files,
      };
      ctx.procurementTaskTickets.unshift(ticket);
      if (order) {
        order.activity = Array.isArray(order.activity) ? order.activity : [];
        order.activity.unshift([
          "刚刚",
          "系统催办",
          `${ticket.from} 向 ${ticket.to} 发起催办：${ticket.content}${dueDate ? `；要求 ${dueDate} 前办结` : ""}。`,
        ]);
      }
      ctx.closeProcurementTaskModal();
      ctx.showToast("采购催办已发出。");
      ctx.render();
    };

ctx.renderTaskSystemBoard = function renderTaskSystemBoard() {
      if (!ctx.taskBoard) return;
      const actor = ctx.currentActorName();
      const rows = ctx.taskSystemVisibleTickets();
      const accountTickets = ctx.procurementTaskTickets.filter(ticket => {
        const order = ctx.procurementTaskOrder(ticket.orderId);
        return !order || ctx.orderInCurrentAccount(order);
      });
      const relatedTickets = accountTickets.filter(ticket =>
        ticket.status === "open" && (ticket.from === actor || ticket.to === actor),
      );
      const receivedCount = accountTickets.filter(ticket => ticket.status === "open" && ticket.to === actor).length;
      const sentCount = accountTickets.filter(ticket => ticket.status === "open" && ticket.from === actor).length;
      const doneCount = accountTickets.filter(ticket =>
        ticket.status === "done" && (ticket.from === actor || ticket.to === actor),
      ).length;
      const nodeOptions = [{ id: "all", name: "全部节点" }, ...ctx.processSteps];
      const people = ctx.procurementTaskPeople();
      ctx.taskBoard.innerHTML = `
        <div class="task-board">
          <div class="task-card">
            <div class="task-head">
              <div>
                <strong>任务系统</strong>
                <div class="muted">汇总采购流程中我催办的任务和别人催我的任务，支持按节点、人员、状态和关键字查询。</div>
              </div>
              <span class="task-user-chip">当前人员：${ctx.escapeHtml(actor)}</span>
            </div>
            <div class="task-tabs" role="tablist" aria-label="任务范围">
              ${[
                { id: "received", label: "别人催我的" },
                { id: "sent", label: "我催办的" },
                { id: "mine", label: "我的全部" },
                { id: "all", label: "全部任务" },
              ].map(item => `
                <button class="tab-button ${ctx.taskSystemState.scope === item.id ? "active" : ""}" type="button" data-task-scope="${item.id}" role="tab" aria-selected="${ctx.taskSystemState.scope === item.id}">
                  ${item.label}
                </button>
              `).join("")}
            </div>
            <div class="task-controls">
              <label class="task-control">任务状态
                <select data-task-status aria-label="任务状态">
                  <option value="open" ${ctx.taskSystemState.status === "open" ? "selected" : ""}>未办结</option>
                  <option value="done" ${ctx.taskSystemState.status === "done" ? "selected" : ""}>已办结</option>
                  <option value="all" ${ctx.taskSystemState.status === "all" ? "selected" : ""}>全部</option>
                </select>
              </label>
              <label class="task-control">节点
                <select data-task-node aria-label="采购节点">
                  ${nodeOptions.map(item => `
                    <option value="${ctx.escapeHtml(item.id)}" ${ctx.taskSystemState.node === item.id ? "selected" : ""}>${ctx.escapeHtml(item.name)}</option>
                  `).join("")}
                </select>
              </label>
              <label class="task-control">人员
                <input type="search" list="taskPersonFilterOptions" value="${ctx.escapeHtml(ctx.taskSystemState.personInput || ctx.taskSystemState.person || "")}" data-task-person placeholder="输入发起人或接收人" aria-label="按人员筛选">
                <datalist id="taskPersonFilterOptions">
                  ${people.map(person => `<option value="${ctx.escapeHtml(person)}"></option>`).join("")}
                </datalist>
              </label>
              <label class="task-control">关键字
                <input type="search" value="${ctx.escapeHtml(ctx.taskSystemState.query || "")}" data-task-query placeholder="搜索采购单、供应商、催办内容" aria-label="按关键字筛选">
              </label>
            </div>
          </div>
          <div class="task-card">
            <div class="task-summary-grid" aria-label="任务统计">
              <div class="task-summary-pill urgent">未办结<strong>${relatedTickets.length}</strong></div>
              <div class="task-summary-pill received">别人催我的<strong>${receivedCount}</strong></div>
              <div class="task-summary-pill sent">我催办的<strong>${sentCount}</strong></div>
              <div class="task-summary-pill done">已办结<strong>${doneCount}</strong></div>
            </div>
            <div class="task-table-wrap">
              <table class="task-table">
                <thead>
                  <tr>
                    <th style="width: 158px;">任务编号</th>
                    <th style="width: 210px;">采购单/供应商</th>
                    <th style="width: 108px;">节点</th>
                    <th style="width: 100px;">发起人</th>
                    <th style="width: 100px;">接收人</th>
                    <th>催办内容</th>
                    <th style="width: 108px;">要求办结</th>
                    <th style="width: 90px;">状态</th>
                    <th style="width: 210px;">操作</th>
                  </tr>
                </thead>
                <tbody>
                  ${rows.length ? rows.map(ticket => {
                    const order = ctx.procurementTaskOrder(ticket.orderId);
                    const step = ctx.procurementTaskStep(ticket.stepId);
                    return `
                      <tr>
                        <td class="task-order-cell">
                          <strong>${ctx.escapeHtml(ticket.id)}</strong>
                          <span>${ctx.escapeHtml(ticket.createdAt || "")}</span>
                        </td>
                        <td class="task-order-cell">
                          <strong>${ctx.escapeHtml(ticket.orderId || "未关联采购单")}</strong>
                          <span>${ctx.escapeHtml(order?.name || "未命名采购任务")}</span>
                          <span>${ctx.escapeHtml(order?.supplier || "待定供应商")}</span>
                        </td>
                        <td>${ctx.escapeHtml(step?.name || ticket.stepId || "采购节点")}</td>
                        <td>${ctx.escapeHtml(ticket.from || "")}</td>
                        <td>${ctx.escapeHtml(ticket.to || "")}</td>
                        <td>
                          ${ctx.escapeHtml(ticket.content || "")}
                          ${ticket.files?.length ? `<br><span class="muted">附件：${ctx.escapeHtml(ticket.files.join("、"))}</span>` : ""}
                          ${ticket.completedNote ? `<br><span class="muted">办结说明：${ctx.escapeHtml(ticket.completedNote)}</span>` : ""}
                        </td>
                        <td>${ctx.escapeHtml(ticket.dueDate || "未填写")}</td>
                        <td><span class="task-tag ${ticket.status === "done" ? "closed" : "open"}">${ticket.status === "done" ? "已办结" : "未办结"}</span></td>
                        <td>
                          <div class="task-action-row">
                            ${order ? `<button class="secondary" type="button" data-task-open-order="${ctx.escapeHtml(order.id)}">订单详情</button>` : ""}
                            ${ticket.status === "open" ? `<button class="primary" type="button" data-task-complete="${ctx.escapeHtml(ticket.id)}">办结</button>` : ""}
                            ${order ? `<button class="secondary" type="button" data-task-urge-again="${ctx.escapeHtml(order.id)}|${ctx.escapeHtml(ticket.stepId)}">继续催办</button>` : ""}
                          </div>
                        </td>
                      </tr>
                    `;
                  }).join("") : `
                    <tr><td colspan="9"><div class="task-empty">当前筛选条件下没有任务。</div></td></tr>
                  `}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      `;
      ctx.bindTaskSystemBoard();
    };

ctx.taskSystemVisibleTickets = function taskSystemVisibleTickets() {
      const actor = ctx.currentActorName();
      const personTerm = ctx.normalizeSearchText(ctx.taskSystemState.personInput || ctx.taskSystemState.person);
      const query = ctx.normalizeSearchText(ctx.taskSystemState.query);
      return ctx.procurementTaskTickets
        .filter(ticket => {
          const order = ctx.procurementTaskOrder(ticket.orderId);
          if (order && !ctx.orderInCurrentAccount(order)) return false;
          if (!order && ticket.accountSetId && !ctx.isConsolidatedAccountView() && ticket.accountSetId !== ctx.selectedAccountSet) return false;
          if (ctx.taskSystemState.scope === "received" && ticket.to !== actor) return false;
          if (ctx.taskSystemState.scope === "sent" && ticket.from !== actor) return false;
          if (ctx.taskSystemState.scope === "mine" && ticket.from !== actor && ticket.to !== actor) return false;
          if (ctx.taskSystemState.status !== "all" && ticket.status !== ctx.taskSystemState.status) return false;
          if (ctx.taskSystemState.node !== "all" && ticket.stepId !== ctx.taskSystemState.node) return false;
          if (personTerm && !ctx.fuzzyMatches(`${ticket.from} ${ticket.to}`, personTerm)) return false;
          const searchable = [
            ticket.id,
            ticket.from,
            ticket.to,
            ticket.content,
            ticket.orderId,
            order?.name,
            order?.supplier,
            ctx.procurementTaskStep(ticket.stepId)?.name,
          ].join(" ");
          return !query || ctx.fuzzyMatches(searchable, query);
        })
        .sort((a, b) => String(b.createdAt || "").localeCompare(String(a.createdAt || "")));
    };

ctx.procurementTaskOrder = function procurementTaskOrder(orderId) {
      return ctx.orders.find(order => order.id === orderId) || null;
    };

ctx.procurementTaskStep = function procurementTaskStep(stepId) {
      return ctx.processSteps.find(step => step.id === stepId) || ctx.processSteps[0];
    };

ctx.ensureTaskTicketWritable = function ensureTaskTicketWritable(ticket, label = "该采购任务") {
      if (!ticket || !ctx.ensureSpecificAccountForWrite(label)) return false;
      const accountId = ticket.accountSetId || ctx.accountSetFromOrderIds(ticket.orderId ? [ticket.orderId] : [], "");
      if (accountId && accountId !== ctx.selectedAccountSet) {
        ctx.showToast(`${label}属于“${ctx.accountLabelById(accountId)}”，当前为“${ctx.accountLabelById(ctx.selectedAccountSet)}”。请先切回对应帐套再操作。`);
        return false;
      }
      return true;
    };

ctx.completeProcurementTask = function completeProcurementTask(ticketId, note = "") {
      const ticket = ctx.procurementTaskTickets.find(item => item.id === ticketId);
      if (!ticket || ticket.status === "done") {
        ctx.closeProcurementTaskModal();
        return;
      }
      ticket.status = "done";
      ticket.completedAt = ctx.currentTimeText();
      ticket.completedNote = String(note || "").trim();
      const order = ctx.procurementTaskOrder(ticket.orderId);
      if (order) {
        order.activity = Array.isArray(order.activity) ? order.activity : [];
        order.activity.unshift([
          "刚刚",
          "系统催办",
          `${ticket.to} 已办结 ${ticket.from} 发起的催办：${ticket.content}${ticket.completedNote ? `；办结说明：${ticket.completedNote}` : ""}。`,
        ]);
      }
      ctx.closeProcurementTaskModal();
      ctx.showToast("采购催办已办结。");
      ctx.render();
    };

ctx.taskFileNames = function taskFileNames(input) {
      return [...(input?.files || [])].map(file => file.name).filter(Boolean);
    };

ctx.procurementTaskPeople = function procurementTaskPeople() {
      return [...new Set([
        ...Object.values(ctx.roles).map(role => role.label.split("：")[1]).filter(Boolean),
        ...ctx.accountScopedOrders().flatMap(order => [order.buyer, order.owner, order.requester]).filter(Boolean),
      ])];
    };

ctx.bindTaskSystemBoard = function bindTaskSystemBoard() {
      if (!ctx.taskBoard) return;
      ctx.taskBoard.querySelectorAll("[data-task-scope]").forEach(button => {
        ctx.listen(button, "click", () => {
          ctx.taskSystemState.scope = button.dataset.taskScope || "mine";
          ctx.renderTaskSystemView();
        });
      });
      ctx.listen(ctx.taskBoard.querySelector("[data-task-status]"), "change", event => {
        ctx.taskSystemState.status = event.target.value || "open";
        ctx.renderTaskSystemView();
      });
      ctx.listen(ctx.taskBoard.querySelector("[data-task-node]"), "change", event => {
        ctx.taskSystemState.node = event.target.value || "all";
        ctx.renderTaskSystemView();
      });
      const personInput = ctx.taskBoard.querySelector("[data-task-person]");
      ctx.listen(personInput, "input", () => {
        ctx.rerenderTaskBoardInput("[data-task-person]", value => {
          ctx.taskSystemState.personInput = value;
          ctx.taskSystemState.person = value;
        }, personInput);
      });
      const queryInput = ctx.taskBoard.querySelector("[data-task-query]");
      ctx.listen(queryInput, "input", () => {
        ctx.rerenderTaskBoardInput("[data-task-query]", value => {
          ctx.taskSystemState.query = value;
          ctx.searchInput.value = value;
        }, queryInput);
      });
      ctx.taskBoard.querySelectorAll("[data-task-open-order]").forEach(button => {
        ctx.listen(button, "click", () => ctx.openTaskOrderFromSystem(button.dataset.taskOpenOrder));
      });
      ctx.taskBoard.querySelectorAll("[data-task-complete]").forEach(button => {
        ctx.listen(button, "click", () => ctx.openProcurementTaskModal({
          mode: "complete",
          ticketId: button.dataset.taskComplete,
        }));
      });
      ctx.taskBoard.querySelectorAll("[data-task-urge-again]").forEach(button => {
        ctx.listen(button, "click", () => {
          const [orderId, stepId] = button.dataset.taskUrgeAgain.split("|");
          ctx.openProcurementTaskModal({ mode: "new", orderId, stepId });
        });
      });
    };

ctx.rerenderTaskBoardInput = function rerenderTaskBoardInput(selector, setter, input) {
      const value = input.value;
      const caret = input.selectionStart ?? value.length;
      setter(value);
      ctx.renderTaskSystemView();
      const next = ctx.taskBoard.querySelector(selector);
      if (!next) return;
      next.focus();
      next.setSelectionRange?.(caret, caret);
    };

ctx.openTaskOrderFromSystem = function openTaskOrderFromSystem(orderId) {
      const order = ctx.procurementTaskOrder(orderId);
      if (!order) return;
      ctx.taskPoolOnly = false;
      ctx.selectedStage = "all";
      ctx.selectedOrderId = order.id;
      ctx.selectedNodeId = ctx.currentProcurementNode(order).id;
      ctx.detailOpen = true;
      ctx.render();
      ctx.selectOrder(order.id);
    };

ctx.openProcurementTaskModal = function openProcurementTaskModal(options = {}) {
      ctx.taskModalState = {
        open: true,
        mode: options.mode === "complete" ? "complete" : "new",
        ticketId: options.ticketId || "",
        orderId: options.orderId || "",
        stepId: options.stepId || "",
      };
      ctx.renderProcurementTaskModal();
      if (ctx.taskModalState.mode === "complete") {
        ctx.window.setTimeout(() => ctx.document.getElementById("taskCompleteNote")?.focus(), 0);
      } else {
        ctx.window.setTimeout(() => ctx.document.getElementById("taskContent")?.focus(), 0);
      }
    };

ctx.openPurchaseOrderTaskScope = function openPurchaseOrderTaskScope(scope) {
      ctx.activeModule = "task";
      ctx.taskSystemState.scope = scope === "received" ? "received" : "sent";
      ctx.taskSystemState.status = "open";
      ctx.taskSystemState.node = "order";
      ctx.taskSystemState.person = "";
      ctx.taskSystemState.personInput = "";
      ctx.taskSystemState.query = "";
      ctx.render();
      ctx.showToast(scope === "received" ? "已打开“别人催我的”订单下达任务。" : "已打开“我的催办”订单下达任务。");
    };

ctx.renderProcurementTaskModal = function renderProcurementTaskModal() {
      if (!ctx.taskModal) return;
      const isComplete = ctx.taskModalState.mode === "complete";
      const ticket = ctx.procurementTaskTickets.find(item => item.id === ctx.taskModalState.ticketId);
      const order = ctx.procurementTaskOrder(ctx.taskModalState.orderId || ticket?.orderId);
      const step = ctx.procurementTaskStep(ctx.taskModalState.stepId || ticket?.stepId);
      ctx.taskModalTitle.textContent = isComplete ? "办结确认" : "发起催办";
      ctx.taskModalSubtitle.textContent = isComplete
        ? "确认采购催办任务已处理，可补充处理结果或沟通说明。"
        : `${order?.id || "未关联采购单"} · ${step?.name || "采购节点"} · 填写催办人员和办结要求。`;
      ctx.taskModalSubmit.textContent = isComplete ? "确认办结" : "发出催办";
      if (isComplete && ticket) {
        ctx.taskModalBody.innerHTML = `
          <div class="task-complete-card">
            <strong>${ctx.escapeHtml(ticket.id)} · ${ctx.escapeHtml(step?.name || ticket.stepId || "采购节点")}</strong>
            <span>${ctx.escapeHtml(order ? `${order.id} · ${order.name} · ${order.supplier}` : ticket.orderId || "未关联采购单")}</span>
            <span>${ctx.escapeHtml(ticket.from || "")} 催办 ${ctx.escapeHtml(ticket.to || "")} · ${ctx.escapeHtml(ticket.createdAt || "")}</span>
            <div class="field">
              <label for="taskCompleteContent">催办内容</label>
              <textarea id="taskCompleteContent" readonly>${ctx.escapeHtml(ticket.content || "")}</textarea>
            </div>
            <div class="field">
              <label for="taskCompleteNote">办结说明（可不填）</label>
              <textarea id="taskCompleteNote" placeholder="可填写处理结果、遗留事项或沟通说明。"></textarea>
            </div>
          </div>
        `;
      } else {
        const recipient = order?.buyer || order?.owner || "李强";
        const demoContent = order
          ? `请跟进 ${order.id}「${order.name}」当前“${step?.name || order.stageLabel || "采购节点"}”节点：确认责任人、预计完成时间和下一步处理结果，并在任务中回填说明。`
          : "请确认当前采购节点的处理进度、责任人和预计完成时间。";
        ctx.taskModalBody.innerHTML = `
          <div class="task-modal-grid">
            <div class="field">
              <label>关联采购单</label>
              <div class="task-modal-readonly">${ctx.escapeHtml(order ? `${order.id} · ${order.name}` : "未关联采购单")}</div>
            </div>
            <div class="field">
              <label for="taskStep">采购节点</label>
              <div class="combobox" data-combobox>
                <input id="taskStep" class="combobox-input" type="text" role="combobox" aria-label="采购节点" aria-autocomplete="list" aria-expanded="false" autocomplete="off">
                <button class="combobox-toggle" type="button" tabindex="-1" aria-label="展开采购节点">⌄</button>
                <div class="combobox-menu" role="listbox" hidden></div>
              </div>
            </div>
            <div class="field">
              <label for="taskRecipient">催办人员</label>
              <div class="combobox" data-combobox>
                <input id="taskRecipient" class="combobox-input" type="text" role="combobox" aria-label="催办人员" aria-autocomplete="list" aria-expanded="false" autocomplete="off">
                <button class="combobox-toggle" type="button" tabindex="-1" aria-label="展开催办人员">⌄</button>
                <div class="combobox-menu" role="listbox" hidden></div>
              </div>
            </div>
            <div class="field">
              <label for="taskDueDate">要求办结时间（可不填）</label>
              <input id="taskDueDate" type="date" max="${ctx.escapeHtml(order?.due || "")}" value="${ctx.escapeHtml(order?.due || "")}">
            </div>
            <div class="field full">
              <label for="taskContent">催办内容</label>
              <textarea id="taskContent" placeholder="填写需要对方处理的事项、背景、要求和注意点。">${ctx.escapeHtml(demoContent)}</textarea>
            </div>
            <div class="field full">
              <label for="taskFiles">催办附件</label>
              <input id="taskFiles" type="file" multiple accept="image/*,video/*,.pdf,.doc,.docx,.xls,.xlsx">
            </div>
          </div>
        `;
        ctx.window.setTimeout(() => {
          ctx.createCombobox("taskStep");
          ctx.createCombobox("taskRecipient");
          ctx.setComboboxOptions(
            "taskStep",
            ctx.processSteps.map(item => ({ value: item.id, label: item.name })),
            step?.id || ctx.processSteps[0].id,
          );
          ctx.setComboboxOptions(
            "taskRecipient",
            ctx.procurementTaskPeople().map(person => ({ value: person, label: person })),
            recipient,
          );
        }, 0);
      }
      ctx.taskModal.classList.add("show");
    };
}
