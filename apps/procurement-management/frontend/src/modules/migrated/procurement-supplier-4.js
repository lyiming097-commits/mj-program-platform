// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.openSupplierAgreementEditor = function openSupplierAgreementEditor(id='') {
      const original=ctx.supplierAgreementStore().agreements.find(item=>item.id===id);
      const supplier=original?.supplier || ctx.selectedSupplierRelationSupplier();
      const account=original?.accountSetId || ctx.selectedAccountSet;
      try{ctx.supplierAgreementGuard(account,supplier);}catch(error){ctx.showToast(error.message);return;}
      if(original && (original.requestedAt || original.receipts?.length || original.closedAt)){ctx.showToast('已申请、兑现或关闭的约定请在跟进记录中查看。');return;}
      const draft=original || {title:'打样费返还',kind:'打样费返还',metric:'quantity',productName:'',productCode:'',productModel:'',unit:'件',threshold:'',benefitAmount:'',method:'退款',startDate:ctx.currentDateISO(),endDate:'',owner:ctx.currentActorName(),note:'',reference:''};
      const products=ctx.supplierProductRows(supplier,ctx.supplierRelationCustomerOrders(supplier));
      const options=(values,current)=>[...new Set([current,...values])].filter(Boolean).map(value=>`<option ${value===current?'selected':''}>${ctx.escapeHtml(value)}</option>`).join('');
      const dialog=ctx.supplierAgreementDialog('supplierAgreementEditor',original?'编辑合作约定':'新建合作约定',supplier);
      dialog.querySelector('.pp-dialog-body').innerHTML=`<form id="supplierAgreementForm"><div class="sa-form">
        <label>约定名称 *<input name="title" required maxlength="100" value="${ctx.escapeHtml(draft.title)}" placeholder="例如：控制面板打样费返还"></label>
        <label>约定类型<select name="kind">${options(['打样费返还','模具费返还','采购返利','其他返还 / 优惠'],draft.kind)}</select></label>
        <label>达标条件<select name="metric"><option value="quantity" ${draft.metric==='quantity'?'selected':''}>累计采购数量</option><option value="amount" ${draft.metric==='amount'?'selected':''}>累计采购金额</option></select></label>
        <label><span data-sa-threshold-label>达标数量 *</span><input type="number" name="threshold" min="0.0001" step="0.0001" required value="${draft.threshold}"></label>
        <label>物料名称 ${draft.metric==='quantity'?'*':''}<span class="sa-form-hint">按名称精确匹配；金额约定可留空统计全部物料。</span><input name="productName" list="saProductOptions" maxlength="160" value="${ctx.escapeHtml(draft.productName)}" placeholder="选择历史物料或填写物料名称"><datalist id="saProductOptions">${[...new Set(products.map(product=>product.name))].map(name=>`<option value="${ctx.escapeHtml(name)}"></option>`).join('')}</datalist></label>
        <label>物料编码<input name="productCode" list="saProductCodeOptions" maxlength="120" value="${ctx.escapeHtml(draft.productCode || '')}" placeholder="选择历史编码或手动填写"><datalist id="saProductCodeOptions">${[...new Set(products.map(product=>product.code))].map(code=>`<option value="${ctx.escapeHtml(code)}"></option>`).join('')}</datalist><span class="sa-form-hint">填写后按物料名称和编码同时匹配；留空时兼容旧约定。</span></label>
        <label>规格 / 型号<input name="productModel" maxlength="120" value="${ctx.escapeHtml(draft.productModel)}" placeholder="留空包含该商品所有规格"></label>
        <label data-sa-unit-field>数量单位 *<input name="unit" maxlength="20" value="${ctx.escapeHtml(draft.unit)}" placeholder="例如：件、台、套"></label>
        <label>约定返还金额（元） *<input name="benefitAmount" type="number" min="0.01" step="0.01" required value="${draft.benefitAmount}"></label>
        <label>兑现方式<select name="method">${options(['退款','货款抵扣','退款或货款抵扣','返利'],draft.method)}</select></label>
        <label>跟进负责人 *<input name="owner" maxlength="60" required value="${ctx.escapeHtml(draft.owner)}"></label>
        <label>累计开始日期 *<input name="startDate" type="date" required value="${ctx.escapeHtml(draft.startDate)}"></label>
        <label>截止日期<input name="endDate" type="date" value="${ctx.escapeHtml(draft.endDate)}"><span class="sa-form-hint">留空表示长期有效。</span></label>
        <label class="full">沟通 / 合同依据<input name="reference" maxlength="300" value="${ctx.escapeHtml(draft.reference)}" placeholder="例如：合同编号、邮件日期或沟通记录编号"></label>
        <label class="full">补充约定<textarea name="note" rows="3" maxlength="2000" placeholder="例如：不含样品单；达标后退到公司账户。">${ctx.escapeHtml(draft.note)}</textarea><span class="sa-form-hint">其他附加条件请人工核对，自动进度只计算上述数量或金额。</span></label>
      </div><p class="sa-form-hint">累计已下单 / 已审批的订单，以订单日期和约定商品为准。</p><p class="sa-error" role="alert" hidden></p>
      <footer class="sa-form-footer"><button type="button" class="secondary" data-sa-cancel>取消</button><button type="submit" class="primary">保存约定</button></footer></form>`;
      const form=dialog.querySelector('form');
      const update=()=>{
        const quantity=form.elements.metric.value==='quantity';
        form.querySelector('[data-sa-threshold-label]').textContent=quantity?'达标数量 *':'达标金额（元） *';
        form.elements.threshold.step=quantity?'0.0001':'0.01';form.elements.threshold.min=quantity?'0.0001':'0.01';
        form.elements.productName.required=quantity;form.elements.unit.required=quantity;
        form.querySelector('[name="productName"]').closest('label').firstChild.textContent=`物料名称 ${quantity?'*':''}`;
        form.querySelector('[data-sa-unit-field]').hidden=!quantity;
      };
      ctx.handle(form.elements.metric, 'onchange', update);update();
      ctx.handle(form.querySelector('[data-sa-cancel]'), 'onclick', ()=>dialog.close());
      ctx.handle(form, 'onsubmit', event=>{
        event.preventDefault();const errorNode=form.querySelector('.sa-error');errorNode.hidden=true;
        try{
          ctx.supplierAgreementGuard(account,supplier);
          const field=name=>form.elements[name].value.trim();
          const record={...draft,id:original?.id || `SA-${crypto.randomUUID()}`,supplier,accountSetId:account,title:field('title'),kind:field('kind'),
            metric:field('metric'),threshold:Number(field('threshold')),productName:field('productName'),productCode:field('productCode'),productModel:field('productModel'),unit:field('unit'),
            benefitAmount:Number(field('benefitAmount')),method:field('method'),startDate:field('startDate'),endDate:field('endDate'),
            owner:field('owner'),note:field('note'),reference:field('reference'),createdAt:original?.createdAt || ctx.currentTimeText(),createdBy:original?.createdBy || ctx.currentActorName(),
            updatedAt:ctx.currentTimeText(),updatedBy:ctx.currentActorName(),receipts:original?.receipts || []};
          if(!record.title || !record.owner || !record.startDate || !Number.isFinite(record.threshold) || record.threshold<=0 || !Number.isFinite(record.benefitAmount)||record.benefitAmount<=0)throw new Error('请填写有效的约定名称、达标条件和返还金额。');
          if(record.metric==='quantity'&&(!record.productName||!record.unit))throw new Error('数量约定请填写物料名称与数量单位，避免不同物料混算。');
          if(!record.productName && (record.productCode || record.productModel))throw new Error('填写物料编码或规格 / 型号时，请同时填写物料名称。');
          if(record.endDate&&record.endDate<record.startDate)throw new Error('截止日期不能早于开始日期。');
          ctx.supplierAgreementSave(store=>{
            const index=store.agreements.findIndex(item=>item.id===record.id);
            if(original){const current=store.agreements[index];if(!current || JSON.stringify(current)!==JSON.stringify(original) || current.requestedAt || current.receipts?.length || current.closedAt)throw new Error('该约定已变更，请重新打开。');store.agreements[index]=record;}
            else store.agreements.push(record);
          });
          dialog.close();ctx.supplierRelationState.tab='agreements';ctx.supplierRelationState.agreementFilter='all';ctx.renderSupplierRelationView();ctx.showToast('合作约定已保存，达标进度将随订单更新。');
        }catch(error){errorNode.textContent=error.message || '保存失败，请重试。';errorNode.hidden=false;}
      });
      dialog.showModal();
    };

ctx.openSupplierAgreementDetail = function openSupplierAgreementDetail(id) {
      const item=ctx.supplierAgreementsInAccount().find(record=>record.id===id);
      if(!item || !ctx.supplierRelationCandidates().some(row=>row.supplier===item.supplier))return;
      const progress=ctx.supplierAgreementProgress(item),canManage=ctx.supplierAgreementCanManage()&&item.accountSetId===ctx.selectedAccountSet;
      const dialog=ctx.supplierAgreementDialog('supplierAgreementDetail',item.title,item.supplier);
      dialog.querySelector('.pp-dialog-body').innerHTML=`<div class="sa-detail-summary"><span class="sa-status">${ctx.escapeHtml(progress.label)}</span><h4>${ctx.escapeHtml(ctx.supplierAgreementConditionText(item))}</h4>
        <div class="sa-detail-amounts"><div><span>累计采购</span><strong>${ctx.escapeHtml(item.metric==='quantity'?`${progress.current} ${item.unit}`:ctx.formatPaymentAmount(progress.current))}</strong></div><div><span>待兑现</span><strong>${ctx.escapeHtml(ctx.formatPaymentAmount(progress.remaining))}</strong></div><div><span>已兑现</span><strong>${ctx.escapeHtml(ctx.formatPaymentAmount(progress.recovered))}</strong></div></div>
        <p>${ctx.escapeHtml(item.startDate)} 起${item.endDate?` 至 ${ctx.escapeHtml(item.endDate)}`:' · 长期有效'} · ${ctx.escapeHtml(item.method)} · 负责人 ${ctx.escapeHtml(item.owner)}</p>
        ${item.note?`<p class="sa-note">补充约定：${ctx.escapeHtml(item.note)}</p>`:''}${item.reference?`<p class="sa-note">沟通 / 合同依据：${ctx.escapeHtml(item.reference)}</p>`:''}
        ${progress.missing.length?`<p class="sa-note">${ctx.escapeHtml(progress.missing.join('；'))}，请核对。</p>`:''}
        <p class="sa-form-hint">上方数量 / 金额达到后，还需核对补充约定；到期后仍可跟进在有效期内已达标的约定。</p></div>
        <details class="sa-detail-orders"><summary>计入进度的订单 · ${progress.rows.length} 张</summary><div class="supplier-relation-table-wrap"><table class="sr-record-table"><thead><tr><th>采购单号</th><th>订单日期</th><th>本次累计</th></tr></thead><tbody>${progress.rows.map(row=>`<tr><td>${ctx.escapeHtml(row.no)}</td><td>${ctx.escapeHtml(row.date)}</td><td>${ctx.escapeHtml(item.metric==='quantity'?`${row.value} ${item.unit}`:ctx.formatPaymentAmount(row.value))}</td></tr>`).join('') || '<tr><td colspan="3" class="sr-empty">暂无符合约定的已下单订单</td></tr>'}</tbody></table></div></details>
        <section class="sa-history"><h4>跟进与兑现记录</h4>${item.requestedAt?`<p>${ctx.escapeHtml(item.requestedAt)} · ${ctx.escapeHtml(item.requestedBy)} 已申请 / 已联系供应商</p>`:''}
          ${(item.receipts || []).map(receipt=>`<p>${ctx.escapeHtml(receipt.date)} · ${ctx.escapeHtml(receipt.method)} ${ctx.escapeHtml(ctx.formatPaymentAmount(receipt.amount))}<small>依据：${ctx.escapeHtml(receipt.reference)} · ${ctx.escapeHtml(receipt.by)}</small></p>`).join('')}
          ${item.closedAt?`<p>已关闭：${ctx.escapeHtml(item.closeReason)} · ${ctx.escapeHtml(item.closedBy)}</p>`:''}
          ${!item.requestedAt&&!item.receipts?.length&&!item.closedAt?'<p class="sr-muted">暂无跟进记录</p>':''}</section>
        <p class="sa-error" role="alert" hidden></p><footer class="sa-form-footer">
          ${canManage&&!item.closedAt&&progress.remaining>0?`${!item.requestedAt&&!item.receipts?.length?'<button type="button" class="secondary" data-sa-edit>编辑约定</button>':''}<button type="button" class="sr-link" data-sa-close>关闭约定</button>${progress.eligible?`${!item.requestedAt?'<button type="button" class="secondary" data-sa-request>登记已申请</button>':''}<button type="button" class="primary" data-sa-receive>登记退款 / 抵扣</button>`:''}`:''}
          <button type="button" class="secondary" data-sa-cancel>关闭窗口</button></footer>`;
      ctx.handle(dialog.querySelector('[data-sa-cancel]'), 'onclick', ()=>dialog.close());
      ctx.listen(dialog.querySelector('[data-sa-edit]'), 'click',()=>{dialog.close();ctx.openSupplierAgreementEditor(id);});
      ctx.listen(dialog.querySelector('[data-sa-receive]'), 'click',()=>{dialog.close();ctx.openSupplierAgreementReceipt(id);});
      ctx.listen(dialog.querySelector('[data-sa-close]'), 'click',()=>{dialog.close();ctx.openSupplierAgreementClose(id);});
      ctx.listen(dialog.querySelector('[data-sa-request]'), 'click',()=>{
        try{
          ctx.supplierAgreementGuard(item.accountSetId,item.supplier);
          ctx.supplierAgreementSave(store=>{
            const current=store.agreements.find(record=>record.id===id);
            if(!current || current.closedAt || !ctx.supplierAgreementProgress(current).eligible || current.requestedAt)throw new Error('约定状态已变更，请重新查看。');
            current.requestedAt=ctx.currentTimeText();current.requestedBy=ctx.currentActorName();
          });
          dialog.close();ctx.renderSupplierRelationView();ctx.openSupplierAgreementDetail(id);ctx.showToast('已登记申请 / 跟进状态。');
        }catch(error){const node=dialog.querySelector('.sa-error');node.textContent=error.message;node.hidden=false;}
      });
      dialog.showModal();
    };

ctx.openSupplierSettlementEditor = function openSupplierSettlementEditor() {
      const supplier=ctx.selectedSupplierRelationSupplier(),account=ctx.selectedAccountSet;
      try{ctx.supplierAgreementGuard(account,supplier);}catch(error){ctx.showToast(error.message);return;}
      const existing=ctx.supplierSettlementCustom(supplier),profile=ctx.supplierRelationSettlementProfile(supplier,ctx.supplierRelationCustomerOrders(supplier));
      const draft=existing || {settlement:profile.settlement==='未记录'?'':profile.settlement,accountPeriod:profile.accountPeriod==='未记录'?'':profile.accountPeriod,
        paymentMethod:profile.paymentMethod==='未记录'?'':profile.paymentMethod,note:''};
      const dialog=ctx.supplierAgreementDialog('supplierSettlementEditor','自定义结算约定',supplier);
      dialog.querySelector('.pp-dialog-body').innerHTML=`<form id="supplierSettlementForm"><div class="sa-form">
        <label class="full">结算方式 *<input name="settlement" required maxlength="160" value="${ctx.escapeHtml(draft.settlement)}" list="saSettlementOptions" placeholder="例如：预付30%，验收后付尾款"><datalist id="saSettlementOptions"><option>月结 30 天</option><option>月结 60 天</option><option>货到验收后付款</option><option>预付30%，验收后付尾款</option><option>款到发货</option><option>承兑</option></datalist></label>
        <label>账期 / 结算节点<input name="accountPeriod" maxlength="160" value="${ctx.escapeHtml(draft.accountPeriod)}" placeholder="例如：每月25日对账，次月15日付款"></label>
        <label>支付方式 *<input name="paymentMethod" required maxlength="120" list="saPaymentOptions" value="${ctx.escapeHtml(draft.paymentMethod)}" placeholder="支持自定义"><datalist id="saPaymentOptions"><option>银行转账</option><option>承兑汇票</option><option>现金</option><option>银行转账或承兑汇票</option></datalist></label>
        <label class="full">补充条款<textarea name="note" rows="3" maxlength="2000" placeholder="例如：先开票后付款，按双方对账结果结算。">${ctx.escapeHtml(draft.note)}</textarea></label></div>
        <p class="sa-form-hint">作为当前帐套下该供应商的默认约定展示；已有采购订单仍以各单据约定为准。</p><p class="sa-error" role="alert" hidden></p><footer class="sa-form-footer"><button type="button" class="secondary" data-sa-cancel>取消</button><button type="submit" class="primary">保存结算约定</button></footer></form>`;
      const form=dialog.querySelector('form');ctx.handle(form.querySelector('[data-sa-cancel]'), 'onclick', ()=>dialog.close());
      ctx.handle(form, 'onsubmit', event=>{
        event.preventDefault();
        try{
          ctx.supplierAgreementGuard(account,supplier);
          const settlement=form.elements.settlement.value.trim(),paymentMethod=form.elements.paymentMethod.value.trim();
          if(!settlement || !paymentMethod)throw new Error('请填写结算方式与支付方式。');
          const record={accountSetId:account,supplier,settlement,paymentMethod,accountPeriod:form.elements.accountPeriod.value.trim(),note:form.elements.note.value.trim(),updatedAt:ctx.currentTimeText(),updatedBy:ctx.currentActorName()};
          ctx.supplierAgreementSave(store=>{const index=store.settlements.findIndex(item=>item.accountSetId===account&&item.supplier===supplier);if(index<0)store.settlements.push(record);else store.settlements[index]=record;});
          dialog.close();ctx.renderSupplierRelationView();ctx.showToast('供应商结算约定已保存。');
        }catch(error){const node=form.querySelector('.sa-error');node.textContent=error.message;node.hidden=false;}
      });dialog.showModal();
    };

ctx.openSupplierImportHistory = function openSupplierImportHistory() {
      const context={account:ctx.selectedAccountSet,actor:ctx.currentActorName(),role:ctx.selectedRole};
      try{ctx.srImportGuard(context);}catch(error){ctx.showToast(error.message);return;}
      const dialog=ctx.supplierAgreementDialog('supplierImportHistory','导入记录','查看本帐套的导入批次，误导入可撤销该批次');dialog.classList.add('sri-dialog');
      const body=dialog.querySelector('.pp-dialog-body');
      const renderHistory=()=>{
        const batches=ctx.srImportStore().batches.filter(item=>item.accountSetId===context.account&&(ctx.selectedRole!=='buyer'||item.by===context.actor)).reverse();
        body.innerHTML=`<div class="sri-history">${batches.map(item=>`<article><div><strong>${ctx.escapeHtml(item.fileName)}</strong><small>${ctx.escapeHtml(item.at)} · ${ctx.escapeHtml(item.by)} · ${item.count} 行</small></div>${item.undoneAt?'<span class="sri-tag">已撤销</span>':`<button type="button" class="sr-link" data-sri-undo="${ctx.escapeHtml(item.id)}">撤销本批次</button>`}</article>`).join('')||'<p class="sr-empty">暂无导入记录</p>'}</div><p class="sri-error" data-sri-error role="alert" hidden></p>`;
        body.querySelectorAll('[data-sri-undo]').forEach(button=>ctx.handle(button, 'onclick', ()=>{
          if(!button.dataset.confirm){button.dataset.confirm='yes';button.textContent='确认撤销';return;}
          try{ctx.srImportGuard(context);ctx.srImportUndo(button.dataset.sriUndo);renderHistory();ctx.renderSupplierRelationView();ctx.showToast('该批次的导入记录已撤销。');}
          catch(error){const node=body.querySelector('[data-sri-error]');node.textContent=error.message;node.hidden=false;}
        }));
      };
      try{renderHistory();dialog.showModal();}catch(error){ctx.showToast(error.message);}
    };

ctx.supplierPaymentRuleProfile = function supplierPaymentRuleProfile(supplier, ordersForSupplier) {
      const quotePayment = ordersForSupplier
        .flatMap(order => Array.isArray(order.quoteComparisons) ? order.quoteComparisons : [])
        .find(quote => quote.supplier === supplier && quote.payment)?.payment || "";
      const orderTypeText = ordersForSupplier.map(order => `${order.type || ""} ${order.name || ""}`).join(" ");
      const isOutsource = /外协|加工|精密|石材|折弯|开孔|表面处理/.test(`${supplier} ${orderTypeText}`);
      const isElectronic = /电子|智联|模块|传感器|线束|电气/.test(`${supplier} ${orderTypeText}`);
      const isConsumable = /商贸|综合|办公|耗材|辅材/.test(`${supplier} ${orderTypeText}`);
      const paymentTerm = quotePayment || (isOutsource ? "验收后付款" : isElectronic ? "月结30天" : isConsumable ? "月结30天" : "货到验收后付款");
      const needsPrepay = /预付|款到|先款/.test(paymentTerm) || (isOutsource && ordersForSupplier.some(order => ctx.parsePaymentAmount(order.amount) > 35000));
      const prepayRate = /50%/.test(paymentTerm)
        ? "50%"
        : /30%/.test(paymentTerm) || needsPrepay
          ? "30%"
          : "不预付";
      const invoiceType = isConsumable ? "增值税普通发票" : "增值税专用发票";
      const accountPeriod = /月结/.test(paymentTerm)
        ? paymentTerm.match(/月结\s*\d+\s*天/)?.[0] || "月结30天"
        : /验收/.test(paymentTerm)
          ? "验收通过后申请付款"
          : /款到|预付/.test(paymentTerm)
            ? "付款后排产/发货"
            : "按合同约定";
      return {
        settlement: paymentTerm,
        paymentMethod: paymentTerm.includes("承兑") ? "承兑汇票" : "银行转账",
        accountPeriod,
        needsPrepay: needsPrepay ? "是" : "否",
        prepayRate,
        invoiceType,
        invoiceRequired: "是",
        paymentTrigger: /月结/.test(paymentTerm)
          ? "入库/对账后按账期付款"
          : /验收/.test(paymentTerm)
            ? "到货检验合格后付款"
            : /款到|预付/.test(paymentTerm)
              ? "付款审批通过后通知供应商发货或排产"
              : "按采购订单节点付款",
        riskControl: needsPrepay
          ? "预付款需走付款审批并关联订单"
          : "按到货、入库、发票、应付台账核对后付款",
      };
    };

ctx.setPurchaseInvoiceStatsSupplier = function setPurchaseInvoiceStatsSupplier(value) {
      ctx.purchaseInvoiceState.statsSupplier = value;
      ctx.purchaseInvoiceState.statsSupplierInput = value;
      ctx.renderPurchaseInvoiceView();
    };

ctx.setPurchaseInvoiceSupplier = function setPurchaseInvoiceSupplier(value) {
      ctx.purchaseInvoiceState.supplier = value;
      ctx.purchaseInvoiceState.supplierInput = value;
      ctx.purchaseInvoiceState.orderSearch = "";
      ctx.purchaseInvoiceState.selectedOrderIds = [];
      ctx.purchaseInvoiceState.expandedOrderIds = [];
      ctx.purchaseInvoiceState.selectedLineKeys = [];
      ctx.purchaseInvoiceState.allocationAmounts = {};
      ctx.renderPurchaseInvoiceView();
    };

ctx.supplierRelationReturnAmount = function supplierRelationReturnAmount(order) {
      const direct = ctx.parsePaymentAmount(order?.returnAmount || order?.returnedAmount || order?.purchaseReturnAmount || 0);
      const entries = [
        ...(Array.isArray(order?.returnEntries) ? order.returnEntries : []),
        ...(Array.isArray(order?.returnRecords) ? order.returnRecords : []),
        ...(Array.isArray(order?.returns) ? order.returns : []),
      ];
      return entries.reduce((sum, entry) => sum + ctx.parsePaymentAmount(entry?.amount || entry?.returnAmount || entry), direct);
    };

ctx.supplierRelationInboundAmount = function supplierRelationInboundAmount(order) {
      const total = ctx.parsePaymentAmount(order?.amount);
      const ratioByStage = {
        request: 0,
        quote: 0,
        order: 0,
        placed: .35,
        arrival: .68,
        inspect: .86,
        warehouse: 1,
        payment: 1,
        done: 1,
      };
      return total * (ratioByStage[order?.stage] ?? 0);
    };

ctx.supplierAgreementProductKey = function supplierAgreementProductKey(value) {
      return String(value || '').normalize('NFKC').trim().toLowerCase();
    };

ctx.supplierRelationPushUnique = function supplierRelationPushUnique(rows, seen, row, key) {
      if (!ctx.supplierRelationDateInRange(row.date)) return false;
      const rowKey = key || [row.type, row.orderId, row.no, row.date, row.content, row.amount].join("|");
      if (rowKey && seen.has(rowKey)) return false;
      if (rowKey) seen.add(rowKey);
      rows.push(row);
      return true;
    };

ctx.srImportType = function srImportType(type) {
      const types={供应商档案:'profile',采购订单:'contracts','到货 / 入库':'inbound',进项发票:'invoices',付款:'payments',采购辅费:'expenses',采购跟进:'followup',退货:'historical',其他往来:'historical',采购订单付款申请:'historical',采购辅费付款申请:'historical',非采购付款申请:'historical'};
      const aliases={'档案':'供应商档案','到货':'到货 / 入库','入库':'到货 / 入库','到货记录':'到货 / 入库','入库记录':'到货 / 入库','发票':'进项发票','采购进项发票':'进项发票','辅费进项发票':'进项发票',
        '付款记录':'付款','采购订单付款':'付款','采购辅费付款':'付款','非采购付款':'付款','跟进':'采购跟进','辅费':'采购辅费','退货记录':'退货','其他':'其他往来'};
      const label=aliases[type] || type;
      return Object.hasOwn(types,label)?{label,group:types[label]}:null;
    };

ctx.srImportKey = function srImportKey(item) {
      return JSON.stringify([item.accountSetId,item.supplier,ctx.srImportType(item.type)?.label || item.type,item.no].map(value=>String(value||'').normalize('NFKC').trim()));
    };

ctx.srImportNativeKeys = function srImportNativeKeys() {
      const keys=new Set(),add=(item,type,no)=>{if(no)keys.add(ctx.srImportKey({accountSetId:item.accountSetId || ctx.selectedAccountSet,supplier:item.supplier,type,no}));};
      ctx.supplierRelationAllOrders().forEach(order=>{
        add(order,'采购订单',order.contractNumber||order.id);
        if(order.paymentRow){if(order.paymentRow.warehouseNo)add(order,'到货 / 入库',order.paymentRow.warehouseNo);}
        else if(['placed','arrival','inspect','warehouse','payment','invoice','expense','done'].includes(order.stage)){
          const prefix=['warehouse','payment','invoice','expense','done'].includes(order.stage)?'RK-':'ARR-';add(order,'到货 / 入库',prefix+order.id.slice(-6));
        }
      });
      ctx.paymentState.records.filter(ctx.purchaseRecordInCurrentAccount).forEach(item=>add(item,'付款',item.voucher||item.id));
      ctx.paymentState.requests.filter(ctx.purchaseRecordInCurrentAccount).forEach(item=>add(item,item.kind==='expense'?'采购辅费付款申请':item.kind==='non_order'?'非采购付款申请':'采购订单付款申请',item.id));
      ctx.fmScopedInvoices().forEach(item=>add(item,'进项发票',item.invoiceNo||item.id));
      ctx.purchaseExpenseTasks.filter(ctx.purchaseExpenseTaskInCurrentAccount).forEach(item=>add(item,'采购辅费',item.no||item.id));
      return keys;
    };

ctx.srImportDate = function srImportDate(value,date1904=false) {
      let text=String(value || '').trim();if(!text)return '';
      if(/^\d+(\.\d+)?$/.test(text)){
        const serial=Number(text);
        if(serial<1||serial>2958465)return null;
        const epoch=date1904?Date.UTC(1904,0,1):Date.UTC(1899,11,30);
        text=new Date(epoch+Math.floor(serial)*86400000).toISOString().slice(0,10);
      }
      const match=text.match(/^(\d{4})[-/年.](\d{1,2})[-/月.](\d{1,2})日?$/);if(!match)return null;
      const formatted=`${match[1]}-${match[2].padStart(2,'0')}-${match[3].padStart(2,'0')}`,date=new Date(formatted+'T12:00:00Z');
      return Number.isFinite(date.getTime())&&date.toISOString().slice(0,10)===formatted?formatted:null;
    };

ctx.supplierAgreementReadStore = function supplierAgreementReadStore() {
      const raw=ctx.localStorage.getItem('mj-supplier-agreements-v1');
      if(!raw)return {version:1,agreements:[],settlements:[]};
      const data=JSON.parse(raw);
      if(data?.version!==1 || !Array.isArray(data.agreements) || !Array.isArray(data.settlements))throw new Error('合作约定数据无法读取，请保留现有数据后检查。');
      return data;
    };

ctx.supplierFinanceChip = function supplierFinanceChip(label, amount, className, hint = "", pending = false) {
      return `
        <div class="supplier-finance-chip ${ctx.escapeHtml(className)} ${pending && amount > 0.005 ? "is-pending" : ""}">
          <span>${ctx.escapeHtml(label)}</span>
          <strong>${ctx.escapeHtml(ctx.formatPaymentAmount(amount))}</strong>
          ${hint ? `<small>${ctx.escapeHtml(hint)}</small>` : ""}
        </div>
      `;
    };

ctx.supplierRelationSubjectRowsForOrder = function supplierRelationSubjectRowsForOrder(order) {
      const supplier=order.supplier;
      const byOrder=row=>order.sourceKey ? (row.rowKeys || []).includes(order.id) || row.orderId===order.id
        : (row.rowKeys || []).length ? row.rowKeys.includes(`order:${order.id}`) : ctx.supplierRelationRowMatchesOrder(row,order.id);
      // Order detail always shows its full history, independent of the workspace date range.
      const start=ctx.supplierRelationState.startDate,end=ctx.supplierRelationState.endDate;
      try {
        ctx.supplierRelationState.startDate='';ctx.supplierRelationState.endDate='';
        return {contractRows:ctx.supplierRelationPurchaseContractRows(supplier).filter(row=>row.orderId===order.id),
          inboundRows:ctx.supplierRelationInboundRows(supplier).filter(byOrder),invoiceRows:ctx.supplierRelationScopedInvoiceRows(supplier).filter(byOrder),
          paymentRows:ctx.supplierRelationPaymentRows(supplier).filter(byOrder),expenseRows:ctx.supplierRelationExpenseRows(supplier).filter(byOrder),
          followUpRows:ctx.supplierRelationFollowUpRows(supplier).filter(byOrder)};
      } finally {ctx.supplierRelationState.startDate=start;ctx.supplierRelationState.endDate=end;}
    };

ctx.supplierAgreementGuard = function supplierAgreementGuard(account,supplier) {
      if(!ctx.supplierAgreementCanManage())throw new Error('请以采购或管理角色在具体公司帐套中操作。');
      if(account!==ctx.selectedAccountSet)throw new Error('帐套已变更，请重新打开后保存。');
      if(!ctx.supplierRelationCandidates().some(item=>item.supplier===supplier))throw new Error('当前无法查看该供应商，请重新选择。');
    };

ctx.supplierAgreementSave = function supplierAgreementSave(change) {
      if(ctx.initializeSupplierAgreements.loadError)throw new Error('合作约定数据读取失败，暂时无法保存。');
      const next=structuredClone(ctx.supplierAgreementReadStore());
      change(next);
      ctx.localStorage.setItem('mj-supplier-agreements-v1',JSON.stringify(next));
      ctx.initializeSupplierAgreements.state=next;
    };

ctx.openSupplierAgreementReceipt = function openSupplierAgreementReceipt(id) {
      const item=ctx.supplierAgreementsInAccount().find(record=>record.id===id);if(!item)return;
      try{ctx.supplierAgreementGuard(item.accountSetId,item.supplier);}catch(error){ctx.showToast(error.message);return;}
      const progress=ctx.supplierAgreementProgress(item);
      if(!progress.eligible || item.closedAt || progress.remaining<=0){ctx.showToast('请先核对约定达标状态。');return;}
      const dialog=ctx.supplierAgreementDialog('supplierAgreementReceipt','登记退款 / 抵扣',`${item.supplier} · ${item.title}`);
      dialog.querySelector('.pp-dialog-body').innerHTML=`<form id="supplierAgreementReceiptForm"><p>剩余可兑现 ${ctx.escapeHtml(ctx.formatPaymentAmount(progress.remaining))}</p><div class="sa-form">
        <label>兑现方式<select name="method"><option>退款到账</option><option>货款抵扣</option><option>返利到账</option></select></label>
        <label>本次金额（元） *<input name="amount" type="number" min="0.01" max="${progress.remaining}" step="0.01" required value="${progress.remaining}"></label>
        <label>兑现日期 *<input name="date" type="date" required max="${ctx.currentDateISO()}" value="${ctx.currentDateISO()}"></label>
        <label>凭证 / 抵扣订单号 *<input name="reference" required maxlength="300" placeholder="填写到账凭证或抵扣采购订单号"></label></div>
        <p class="sa-form-hint">仅登记实际已到账或已抵扣的金额，支持分次兑现。</p><p class="sa-error" role="alert" hidden></p><footer class="sa-form-footer"><button type="button" class="secondary" data-sa-cancel>取消</button><button type="submit" class="primary">确认登记</button></footer></form>`;
      const form=dialog.querySelector('form');ctx.handle(form.querySelector('[data-sa-cancel]'), 'onclick', ()=>dialog.close());
      ctx.handle(form, 'onsubmit', event=>{
        event.preventDefault();
        try{
          ctx.supplierAgreementGuard(item.accountSetId,item.supplier);
          const amount=Number(form.elements.amount.value),date=form.elements.date.value,reference=form.elements.reference.value.trim();
          if(!Number.isFinite(amount)||amount<=0||!reference||!date||date>ctx.currentDateISO())throw new Error('请填写实际兑现的金额、日期和凭证。');
          ctx.supplierAgreementSave(store=>{
            const current=store.agreements.find(record=>record.id===id),fresh=current&&ctx.supplierAgreementProgress(current);
            if(!current || current.closedAt || !fresh.eligible || Math.round(amount*100)>Math.round(fresh.remaining*100))throw new Error('金额超过剩余可兑现金额，或约定状态已变更。');
            (current.receipts ||= []).push({id:crypto.randomUUID(),amount:Math.round(amount*100)/100,date,reference,method:form.elements.method.value,by:ctx.currentActorName(),registeredAt:ctx.currentTimeText()});
          });
          dialog.close();ctx.renderSupplierRelationView();ctx.showToast('退款 / 抵扣记录已保存。');
        }catch(error){const node=form.querySelector('.sa-error');node.textContent=error.message;node.hidden=false;}
      });dialog.showModal();
    };

ctx.openSupplierAgreementClose = function openSupplierAgreementClose(id) {
      const item=ctx.supplierAgreementsInAccount().find(record=>record.id===id);if(!item)return;
      try{ctx.supplierAgreementGuard(item.accountSetId,item.supplier);}catch(error){ctx.showToast(error.message);return;}
      const dialog=ctx.supplierAgreementDialog('supplierAgreementClose','关闭合作约定',`${item.supplier} · ${item.title}`);
      dialog.querySelector('.pp-dialog-body').innerHTML='<form><label class="sa-close-reason">关闭原因 *<textarea name="reason" rows="3" required maxlength="500" placeholder="例如：供应商取消约定，已另行协商"></textarea></label><p class="sa-form-hint">关闭后停止待兑现提醒，历史约定与兑现记录仍保留。</p><p class="sa-error" role="alert" hidden></p><footer class="sa-form-footer"><button type="button" class="secondary" data-sa-cancel>取消</button><button type="submit" class="primary">确认关闭</button></footer></form>';
      const form=dialog.querySelector('form');ctx.handle(form.querySelector('[data-sa-cancel]'), 'onclick', ()=>dialog.close());
      ctx.handle(form, 'onsubmit', event=>{
        event.preventDefault();
        try{
          ctx.supplierAgreementGuard(item.accountSetId,item.supplier);const reason=form.elements.reason.value.trim();if(!reason)throw new Error('请填写关闭原因。');
          ctx.supplierAgreementSave(store=>{const current=store.agreements.find(record=>record.id===id);if(!current || current.closedAt)throw new Error('约定状态已变更。');current.closedAt=ctx.currentTimeText();current.closedBy=ctx.currentActorName();current.closeReason=reason;});
          dialog.close();ctx.renderSupplierRelationView();ctx.showToast('约定已关闭，历史记录已保留。');
        }catch(error){const node=form.querySelector('.sa-error');node.textContent=error.message;node.hidden=false;}
      });dialog.showModal();
    };

ctx.srImportUndo = function srImportUndo(id) {
      const context={account:ctx.selectedAccountSet,actor:ctx.currentActorName(),role:ctx.selectedRole};ctx.srImportGuard(context);
      const store=ctx.srImportStore(),batch=store.batches.find(item=>item.id===id&&item.accountSetId===context.account);
      if(!batch||batch.undoneAt)throw new Error('该批次已撤销或不可查看。');
      if(ctx.selectedRole==='buyer'&&batch.by!==context.actor)throw new Error('仅能撤销自己导入的批次。');
      const newer=store.batches.slice(store.batches.indexOf(batch)+1).some(item=>item.accountSetId===batch.accountSetId&&!item.undoneAt
        &&item.supplierChanges.some(change=>batch.supplierChanges.some(previous=>previous.supplier===change.supplier)));
      if(newer)throw new Error('该供应商后续还有导入记录，请先撤销较新的相关批次。');
      store.records=store.records.filter(item=>item.batchId!==id);
      for(const change of batch.supplierChanges){
        const index=store.suppliers.findIndex(item=>item.accountSetId===batch.accountSetId&&item.supplier===change.supplier);
        if(index<0||store.suppliers[index].lastBatchId!==id)continue;
        if(change.before)store.suppliers[index]=change.before;
        else if(!store.records.some(item=>item.accountSetId===batch.accountSetId&&item.supplier===change.supplier))store.suppliers.splice(index,1);
      }
      batch.undoneAt=ctx.currentTimeText();batch.undoneBy=context.actor;
      ctx.localStorage.setItem('mj-supplier-import-v1',JSON.stringify(store));
    };

ctx.supplierRelationRowMatchesOrder = function supplierRelationRowMatchesOrder(row, orderId) {
      const text = String(row?.orderId || "");
      if (!text) return false;
      return text.split(/[、,，;；\s]+/).filter(Boolean).includes(orderId) || text.includes(orderId);
    };
}
