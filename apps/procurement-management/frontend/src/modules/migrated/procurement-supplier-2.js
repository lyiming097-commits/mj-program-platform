// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.renderSupplierAgreements = function renderSupplierAgreements(supplier,options={}) {
      const data=ctx.supplierAgreementsInAccount().filter(item=>item.supplier===supplier).map(item=>({item,progress:ctx.supplierAgreementProgress(item)}));
      const rank={eligible:0,requested:1,partial:2,tracking:3,future:4,expired:5,completed:6,closed:7};
      data.sort((a,b)=>rank[a.progress.status]-rank[b.progress.status] || String(b.item.createdAt).localeCompare(String(a.item.createdAt)));
      const ready=data.filter(({progress})=>progress.eligible && ['eligible','requested','partial'].includes(progress.status));
      const active=data.filter(({progress})=>!['completed','closed'].includes(progress.status));
      const preview=Boolean(options.preview);
      const filter=ctx.supplierRelationState.agreementFilter || 'all';
      const filtered=preview?(active.length?active.slice(0,2):data.slice(0,1)):data.filter(({progress})=>filter==='all'||filter==='ready'&&ready.some(row=>row.progress===progress)||filter==='active'&&!['completed','closed'].includes(progress.status)||filter==='completed'&&['completed','closed'].includes(progress.status));
      const amount=ready.reduce((sum,{progress})=>sum+Math.round(progress.remaining*100),0)/100;
      return `<section class="sr-panel sa-panel"><div class="sr-panel-head"><h3>合作约定 ${ready.length?`<span class="sa-ready-badge">${ready.length} 项已达标</span>`:''}</h3>
        ${preview?`<button type="button" class="sr-link" data-sr-tab="agreements">查看全部 ${data.length} 项 →</button>`:'<span class="sr-muted">按约定有效期累计，不受上方日期筛选影响</span>'}</div>
        ${ctx.initializeSupplierAgreements.loadError?'<p class="sa-error">合作约定数据读取失败，暂时无法保存。</p>':''}
        ${ready.length?`<div class="sa-alert"><strong>可跟进退款 / 抵扣 ${ctx.escapeHtml(ctx.formatPaymentAmount(amount))}</strong><span>包含打样费返还等已达标约定，尚未兑现。</span></div>`:''}
        ${!preview?`<div class="sr-record-filters">${[['all','全部',data.length],['ready','已达标待兑现',ready.length],['active','跟进中',active.length],['completed','已兑现 / 关闭',data.length-active.length]].map(([value,label,count])=>`<button type="button" class="sr-chip ${value===filter?'active':''}" aria-pressed="${value===filter}" data-sa-filter="${value}">${label} <span>${count}</span></button>`).join('')}</div>`:''}
        <div class="sa-list">${filtered.map(({item,progress})=>`<article class="sa-card ${progress.eligible&&progress.remaining>0&&!item.closedAt?'is-ready':''}" data-sa-card="${ctx.escapeHtml(item.id)}">
          <div class="sa-card-head"><div><strong>${ctx.escapeHtml(item.title)}</strong><span class="sr-muted">${ctx.escapeHtml(item.kind)} · ${ctx.escapeHtml(item.method)}</span></div><span class="sa-status ${progress.eligible&&!item.closedAt&&progress.remaining>0?'ready':''}">${ctx.escapeHtml(progress.label)}</span></div>
          <p class="sa-condition">${ctx.escapeHtml(ctx.supplierAgreementConditionText(item))}</p>
          <div class="sa-progress"><div><span>已累计 ${ctx.escapeHtml(item.metric==='quantity'?`${progress.current} ${item.unit}`:ctx.formatPaymentAmount(progress.current))}</span><strong>${progress.eligible?'已满足数量 / 金额条件':`还差 ${ctx.escapeHtml(item.metric==='quantity'?`${progress.shortfall} ${item.unit}`:ctx.formatPaymentAmount(progress.shortfall))}`}</strong></div><progress max="1" value="${progress.ratio}" aria-label="约定达标进度"></progress></div>
          <div class="sa-card-bottom"><span>约定返还 <strong>${ctx.escapeHtml(ctx.formatPaymentAmount(item.benefitAmount))}</strong>${progress.recovered?` · 已兑现 ${ctx.escapeHtml(ctx.formatPaymentAmount(progress.recovered))}`:''}</span>
            <button type="button" class="sr-link" data-sa-detail="${ctx.escapeHtml(item.id)}">查看 / 跟进 →</button></div>
          <p class="sa-footnote">${ctx.escapeHtml(item.startDate)} 起${item.endDate?` 至 ${ctx.escapeHtml(item.endDate)}`:' · 长期有效'} · 负责人 ${ctx.escapeHtml(item.owner)}${ctx.isConsolidatedAccountView()?` · ${ctx.escapeHtml(ctx.accountLabelById(item.accountSetId))}`:''}</p>
          ${progress.missing.length?`<p class="sa-footnote">${ctx.escapeHtml(progress.missing.join('；'))}，请核对。</p>`:''}
          ${item.requestedAt&&!progress.eligible&&progress.remaining>0?'<p class="sa-footnote">订单调整后尚未满足条件，请重新核对已申请的约定。</p>':''}
        </article>`).join('') || `<div class="sa-empty"><strong>${data.length?'暂无符合筛选的约定':'暂无合作约定'}</strong><p>${data.length?'可切换其他筛选条件。':'例如：累计采购满 100 件，供应商退还打样费 500 元。'}</p>${!data.length&&ctx.supplierAgreementCanManage()?'<button type="button" class="secondary" data-sa-new>新建合作约定</button>':''}</div>`}</div>
        ${preview&&active.length>2?`<p class="sr-muted">还有 ${active.length-2} 项待跟进约定，可在合作约定中查看。</p>`:''}
        ${!preview?'<p class="sa-footnote">累计已下单或已审批订单，询价、草稿、取消单不计入；按约定商品与单位匹配。退款或抵扣由采购登记后视为已兑现。</p>':''}
      </section>`;
    };

ctx.renderSupplierRelationProducts = function renderSupplierRelationProducts(supplier) {
      const products = ctx.supplierProductRows(supplier,ctx.supplierRelationCustomerOrders(supplier));
      return `<section class="sr-panel"><div class="sr-panel-head"><h3>供货商品 <span class="sr-muted">${products.length} 项</span></h3><span class="sr-muted">全部历史采购 · 不受日期筛选影响</span></div>
        <div class="supplier-relation-table-wrap"><table class="sr-products-table"><thead><tr><th>商品 / 规格</th><th>累计采购数量</th><th>采购次数</th><th>最近采购订单</th></tr></thead><tbody>
          ${products.map(product=>`<tr><td><strong>${ctx.escapeHtml(product.name)}</strong><small>${ctx.escapeHtml(product.model || product.code || '规格未记录')}</small></td>
            <td>${ctx.escapeHtml(`${product.totalDemand} ${product.unit}`)}</td><td>${product.orderCount} 单</td><td><button type="button" class="sr-link" data-supplier-relation-order-detail="${ctx.escapeHtml(product.latestOrderId)}">${ctx.escapeHtml(product.latestOrder)}</button><small>${ctx.escapeHtml(product.latestDate || '日期未记录')}</small></td></tr>`).join('') || '<tr><td colspan="4"><div class="sr-empty">暂无供货商品记录</div></td></tr>'}
        </tbody></table></div></section>`;
    };

ctx.renderSupplierRelationRecords = function renderSupplierRelationRecords(supplier) {
      const all = ctx.supplierRelationRecords(supplier);
      const group = ctx.supplierRelationState.recordType || 'all';
      const matches=(row,type)=>type==='all'||type==='imported'&&row.imported||row.group===type;
      const rows = all.filter(row=>matches(row,group));
      const types=[['all','全部'],['contracts','采购订单'],['inbound','到货 / 入库'],['invoices','发票'],['payments','付款'],['expenses','辅费'],['followup','跟进'],['imported','导入历史']];
      const amount = rows.reduce((sum,row)=>sum+Number(row.amount || 0),0);
      return `<section class="sr-panel"><div class="sr-panel-head"><h3>往来明细</h3><span class="sr-muted">按各单据日期筛选 · ${rows.length} 条</span></div>
        <div class="sr-record-filters" aria-label="往来类型">${types.map(([id,label])=>`<button type="button" class="sr-chip ${id===group?'active':''}" aria-pressed="${id===group}" data-sr-record-type="${id}">${label} <span>${all.filter(row=>matches(row,id)).length}</span></button>`).join('')}</div>
        ${group==='invoices'||group==='expenses'?`<p class="sr-muted">${group==='invoices'?'发票票面':'辅费登记'}金额合计 ${ctx.escapeHtml(ctx.formatPaymentAmount(amount))}</p>`:''}
        <div class="supplier-relation-table-wrap"><table class="sr-record-table"><thead><tr><th>日期</th><th>往来类型</th><th>单据 / 内容</th><th>金额</th><th>状态</th></tr></thead><tbody>
          ${rows.map(row=>`<tr><td>${ctx.escapeHtml(ctx.supplierRelationDateText(row.date) || '未记录')}</td><td>${ctx.escapeHtml(row.type)}${row.imported?' <span class="sri-tag">导入</span>':''}</td><td><strong>${ctx.escapeHtml(row.no || row.orderId || '未记录单号')}</strong><small>${ctx.escapeHtml(row.content || row.note || '—')}</small>${row.imported&&row.content&&row.note?`<small>备注：${ctx.escapeHtml(row.note)}</small>`:''}${row.orderId&&row.orderId!==row.no?`<small>关联订单 ${ctx.escapeHtml(row.orderId)}</small>`:''}</td><td class="sr-money">${row.amount===undefined?'—':ctx.escapeHtml(ctx.formatPaymentAmount(row.amount))}</td><td>${ctx.escapeHtml(row.status || (row.imported?'历史记录':'已记录'))}</td></tr>`).join('') || '<tr><td colspan="5"><div class="sr-empty">当前日期范围内暂无该类往来记录</div></td></tr>'}
        </tbody></table></div></section>`;
    };

ctx.renderSupplierRelationMetrics = function renderSupplierRelationMetrics(ordersForSupplier) {
      const summary = ctx.supplierRelationFinancialSummary(ordersForSupplier);
      return `<div class="sr-metrics">${[
        ['采购订单总额',summary.orderAmount,`${ordersForSupplier.length} 张采购订单`,''],
        ['已付货款',summary.paidAmount,'所选订单累计已支付',''],
        ['未付货款',summary.unpaidAmount,'所选订单尚未支付','attention'],
        ['未开票金额',summary.invoiceUnissuedAmount,'所选订单尚未关联发票',''],
      ].map(([label,value,hint,style])=>`<article class="sr-metric ${style}"><span>${label}</span><strong>${ctx.escapeHtml(ctx.formatPaymentAmount(value))}</strong><small>${ctx.escapeHtml(hint)}</small></article>`).join('')}</div>`;
    };

ctx.renderSupplierRelationOrdersSection = function renderSupplierRelationOrdersSection(ordersForSupplier, options = {}) {
      const preview = Boolean(options.preview);
      const rows = preview ? ordersForSupplier.slice(0,4) : ordersForSupplier;
      const total = ordersForSupplier.reduce((sum,order)=>sum+ctx.paymentOrderTotal(order),0);
      const selected = ordersForSupplier.find(order=>order.id===ctx.supplierRelationState.nodeOrderId);
      return `<section class="sr-panel"><div class="sr-panel-head"><h3>${preview?'最近采购订单':'采购订单详情'} <span class="sr-muted">${ordersForSupplier.length} 张</span></h3>
          ${preview?'<button type="button" class="sr-link" data-sr-tab="orders">查看全部 →</button>':`<span class="sr-muted">金额合计 ${ctx.escapeHtml(ctx.formatPaymentAmount(total))}</span>`}</div>
        <div class="supplier-relation-table-wrap"><table class="sr-order-table"><thead><tr><th>采购订单 / 内容</th><th>订单日期</th><th>订单金额</th><th>未付货款</th><th>状态</th><th>详情</th></tr></thead><tbody>
        ${rows.map(order=>{
          const financials=ctx.supplierRelationOrderFinancials(order);
          return `<tr><td><strong>${ctx.escapeHtml(order.contractNumber || order.id)}</strong><small class="sr-order-name" title="${ctx.escapeHtml(order.name)}">${ctx.escapeHtml(order.name || '未命名订单')}</small></td>
            <td>${ctx.escapeHtml(ctx.supplierRelationOrderDate(order) || '未记录')}</td><td class="sr-money">${ctx.escapeHtml(ctx.formatPaymentAmount(financials.orderAmount))}</td>
            <td class="sr-money ${financials.unpaidAmount>0.005?'sr-pending':''}">${ctx.escapeHtml(ctx.formatPaymentAmount(financials.unpaidAmount))}</td>
            <td><span class="status-pill ${order.stage==='done'?'done':'progress'}">${ctx.escapeHtml(order.stageLabel || '执行中')}</span></td>
            <td><div class="sr-row-actions"><button class="sr-link" type="button" data-supplier-relation-order-detail="${ctx.escapeHtml(order.id)}">查看明细</button>${!preview&&!order.sourceKey?`<button class="sr-link" type="button" data-supplier-relation-order="${ctx.escapeHtml(order.id)}">节点</button>`:''}</div></td></tr>`;
        }).join('') || '<tr><td colspan="6"><div class="sr-empty">当前日期范围内暂无采购订单</div></td></tr>'}</tbody></table></div>
        ${!preview&&selected&&!selected.sourceKey?ctx.renderSupplierRelationOrderNodePanel(selected):''}</section>`;
    };

ctx.renderSupplierImportSummary = function renderSupplierImportSummary(supplier) {
      const profile=ctx.srImportProfile(supplier),rows=ctx.srImportRecords(supplier).filter(row=>ctx.supplierRelationDateInRange(row.date));
      if(!profile&&!rows.length)return '';
      return `<section class="sr-panel sri-summary"><div class="sr-panel-head"><h3>导入资料与历史往来</h3><button type="button" class="sr-link" data-sri-records>查看历史明细 ${rows.length} 条 →</button></div>
        ${profile?`<dl class="sri-contact">${[['联系人',profile.contact],['联系电话',profile.phone],['结算方式',profile.settlement],['账期',profile.accountPeriod],['支付方式',profile.paymentMethod],['备注',profile.note]].filter(item=>item[1]).map(([label,value])=>`<div><dt>${label}</dt><dd>${ctx.escapeHtml(value)}</dd></div>`).join('')}</dl>`:''}
        <div class="sri-totals">${[['采购订单','历史采购'],['付款','历史付款'],['进项发票','历史发票'],['退货','历史退货']].map(([type,label])=>`<div><span>${label}</span><strong>${ctx.escapeHtml(ctx.formatPaymentAmount(rows.filter(row=>row.type===type).reduce((sum,row)=>sum+Number(row.amount||0),0)))}</strong></div>`).join('')}</div>
        <p class="sri-hint">历史金额按所选日期展示，供对账参考。采购订单、付款与开票执行汇总仍按系统单据计算。</p></section>`;
    };

ctx.renderSupplierProfileSection = function renderSupplierProfileSection(supplier, ordersForSupplier) {
      const profile = ctx.supplierRelationSettlementProfile(supplier,ordersForSupplier);
      const products = ctx.supplierProductRows(supplier,ordersForSupplier);
      return `<div class="sr-profile-grid">
        <section class="sr-panel"><div class="sr-panel-head"><h3>结算约定</h3><div class="sa-settlement-controls"><span class="sr-muted">${ctx.escapeHtml(profile.source)}</span>${ctx.supplierAgreementCanManage()?'<button type="button" class="sr-link" data-sa-settlement>编辑约定</button>':''}</div></div>
          <div class="sr-settlement-main">${ctx.escapeHtml(profile.settlement)}</div>
          <dl class="sr-rule-list"><div><dt>账期</dt><dd>${ctx.escapeHtml(profile.accountPeriod)}</dd></div><div><dt>支付方式</dt><dd>${ctx.escapeHtml(profile.paymentMethod)}</dd></div></dl>
          ${profile.mixed?'<p class="sr-muted">存在不同订单约定，具体以各采购订单为准。</p>':''}
          ${profile.note?`<p class="sa-settlement-note">${ctx.escapeHtml(profile.note)}</p>`:''}
        </section>
        <section class="sr-panel"><div class="sr-panel-head"><h3>供货商品</h3><button class="sr-link" type="button" data-sr-tab="products">查看全部 ${products.length} 项 →</button></div>
          <p class="sr-muted">按历史采购商品汇总</p><div class="sr-product-chips">${products.slice(0,5).map(product=>`<span title="${ctx.escapeHtml(product.model || product.name)}">${ctx.escapeHtml(product.name)}</span>`).join('') || '<span class="sr-muted">暂无供货商品记录</span>'}</div>
          ${products.length>5?`<p class="sr-muted">还有 ${products.length-5} 项商品，可在供货商品中查看。</p>`:''}
        </section></div>`;
    };

ctx.renderSupplierRelationSummarySection = function renderSupplierRelationSummarySection(ordersForSupplier) {
      const summary = ctx.supplierRelationFinancialSummary(ordersForSupplier);
      return `<section class="sr-panel"><div class="sr-panel-head"><h3>往来汇总</h3><span class="sr-muted">所选订单的累计执行情况</span></div>
        <div class="sr-finance-progress">${[
          ['到货',summary.arrivalAmount,summary.arrivalDueAmount,'已到货','未到货',summary.unreceivedAmount],
          ['开票',summary.invoiceIssuedAmount,summary.invoiceDueAmount,'已开票','未开票',summary.invoiceUnissuedAmount],
          ['付款',summary.paidAmount,summary.payableAmount,'已付款','未付款',summary.unpaidAmount],
        ].map(([label,done,total,doneLabel,pendingLabel,pending])=>`<div class="sr-progress-row"><strong>${label}</strong><div><div class="sr-progress-labels"><span>${doneLabel} ${ctx.escapeHtml(ctx.formatPaymentAmount(done))}</span><span>${pendingLabel} ${ctx.escapeHtml(ctx.formatPaymentAmount(pending))}</span></div><progress max="${total || 1}" value="${Math.min(total,done)}" aria-label="${label}金额进度"></progress></div></div>`).join('')}</div>
        <details class="sr-more-summary" data-supplier-relation-section="summary" ${ctx.supplierRelationState.expandedSections.summary?'open':''}><summary>完整金额汇总 · 含退货</summary>
          ${ctx.renderSupplierFinanceDashboard(summary)}<p class="sr-muted">货款与采购辅费分别统计；到货金额沿用订单到货数据，无金额记录时按订单阶段估算。</p></details>
        </section>`;
    };

ctx.scheduleSupplierRelationRender = function scheduleSupplierRelationRender(input) {
      const cursorStart = input.selectionStart;
      const cursorEnd = input.selectionEnd;
      ctx.window.clearTimeout(ctx.scheduleSupplierRelationRender.timer);
      ctx.scheduleSupplierRelationRender.timer = ctx.window.setTimeout(() => {
        ctx.renderSupplierRelationView();
        const nextInput = ctx.supplierBoard.querySelector("[data-supplier-relation-query]");
        if (!nextInput) return;
        nextInput.focus();
        if (typeof cursorStart === "number") nextInput.setSelectionRange(cursorStart, cursorEnd);
      }, 180);
    };

ctx.renderSupplierRelationView = function renderSupplierRelationView() {
      if (!ctx.supplierBoard) return;
      ctx.supplierBoard.innerHTML = ctx.renderSupplierRelationsBoard();
      ctx.bindSupplierRelationsBoard();
    };

ctx.openSupplierOrderDetailModal = function openSupplierOrderDetailModal(orderId) {
      const order=ctx.supplierRelationAllOrders().find(item=>item.id===orderId);
      if(!order)return;
      ctx.openSupplierOrderDetailModal.returnFocus=ctx.document.activeElement;
      ctx.supplierOrderDetailTitle.textContent=`${order.contractNumber || order.id} · 采购订单详情`;
      ctx.supplierOrderDetailSubtitle.textContent=`${order.supplier} · ${order.name || '采购订单'}`;
      ctx.supplierOrderDetailBody.innerHTML=ctx.renderSupplierOrderDetailModalBody(order);
      ctx.supplierOrderDetailModal.classList.add('show');ctx.supplierOrderDetailBody.scrollTop=0;
      ctx.document.getElementById('supplierOrderDetailClose').focus();ctx.bindCollapsiblePanels(ctx.supplierOrderDetailBody);
    };

ctx.supplierRelationAllOrders = function supplierRelationAllOrders() {
      const legacy = ctx.accountScopedOrders().filter(ctx.roleCanSee);
      let contracts = [];
      try { contracts = ctx.ppAllRows().filter(row => row.sourceKey && row.rowKey.startsWith('contract:')); } catch (_) {}
      return [...legacy, ...contracts.map(row => ({
        id: row.rowKey, sourceKey: row.sourceKey, sourceOrderId: row.orderId,
        accountSetId: row.accountSetId, contractNumber: row.contractNumber,
        supplier: row.supplier, buyer: row.buyer, name: row.name, items: row.name,
        amount: row.total, createdAt: row.createdAt || '', due: row.due,
        stage: row.arrived ? 'warehouse' : 'placed', stageLabel: row.arrival,
        progress: row.arrival === '已到货' ? 100 : 0, settlement: row.settlement,
        paymentMethod: row.paymentMethod, paymentRow: row,
        lines: [{name:row.name, productName:row.name, productCode:row.productCode || '', model:row.model || '', quantity:row.quantity || '',
          unit:row.unit || '', unitPrice:row.unitPrice || '', supplier:row.supplier, status:row.arrival}],
      }))];
    };

ctx.bindSupplierAgreements = function bindSupplierAgreements() {
      ctx.supplierBoard.querySelectorAll('[data-sa-new]').forEach(button=>ctx.listen(button, 'click',()=>ctx.openSupplierAgreementEditor()));
      ctx.supplierBoard.querySelectorAll('[data-sa-detail]').forEach(button=>ctx.listen(button, 'click',()=>ctx.openSupplierAgreementDetail(button.dataset.saDetail)));
      ctx.supplierBoard.querySelectorAll('[data-sa-filter]').forEach(button=>ctx.listen(button, 'click',()=>{ctx.supplierRelationState.agreementFilter=button.dataset.saFilter;ctx.renderSupplierRelationView();}));
      ctx.listen(ctx.supplierBoard.querySelector('[data-sa-settlement]'), 'click',ctx.openSupplierSettlementEditor);
    };

ctx.bindSupplierImport = function bindSupplierImport() {
      ctx.listen(ctx.supplierBoard.querySelector('[data-sri-open]'), 'click',ctx.openSupplierImport);
      ctx.listen(ctx.supplierBoard.querySelector('[data-sri-history]'), 'click',ctx.openSupplierImportHistory);
      ctx.supplierBoard.querySelectorAll('[data-sri-records]').forEach(button=>ctx.listen(button, 'click',()=>{
        ctx.supplierRelationState.tab='records';ctx.supplierRelationState.recordType='imported';ctx.renderSupplierRelationView();
      }));
    };

ctx.srImportProfile = function srImportProfile(supplier) {
      const profiles=ctx.srImportVisible('suppliers').filter(item=>item.supplier===supplier);
      return profiles.length===1?profiles[0]:null;
    };

ctx.supplierRelationOrderDate = function supplierRelationOrderDate(order) {
      return ctx.supplierRelationDateText(order?.createdAt || order?.activity?.[0]?.[0] || '');
    };

ctx.supplierRelationDateText = function supplierRelationDateText(value) {
      const text = String(value || "").trim();
      if (!text) return "";
      if (/^\d{4}-\d{2}-\d{2}/.test(text)) return text.slice(0, 10);
      if (/^\d{2}-\d{2}/.test(text)) return `${ctx.currentDateISO().slice(0, 4)}-${text.slice(0, 5)}`;
      if (text === "刚刚") return ctx.currentDateISO();
      return text.slice(0, 10);
    };

ctx.supplierAgreementStore = function supplierAgreementStore() {
      return ctx.initializeSupplierAgreements.state || {version:1,agreements:[],settlements:[]};
    };

ctx.supplierRelationPaymentRows = function supplierRelationPaymentRows(supplier) {
      return [
        ...ctx.paymentState.records.filter(ctx.purchaseRecordInCurrentAccount).filter(item=>item.supplier===supplier).map(item=>({
          ...item,type:item.kind==='expense'?'采购辅费付款':item.kind==='non_order'?'非采购付款':'采购订单付款',
          date:item.paymentDate || item.createdAt || '',status:'已付款',no:item.voucher || item.id})),
        ...ctx.paymentState.requests.filter(ctx.purchaseRecordInCurrentAccount).filter(item=>item.supplier===supplier&&item.status!=='done').map(item=>({
          ...item,type:item.kind==='expense'?'采购辅费付款申请':item.kind==='non_order'?'非采购付款申请':'采购订单付款申请',
          date:item.requestDate || item.createdAt || '',status:ctx.paymentStatusLabel(item.status),no:item.id})),
      ].map(item=>({...item,orderId:(item.orderIds || []).join('、'),rowKeys:[item.rowKey || (item.sourceKey?`contract:${item.sourceKey}`:'')].filter(Boolean),
        content:item.note || item.paymentMethod || '供应商付款',amount:Number(item.amount || 0)}))
        .filter(item=>ctx.supplierRelationDateInRange(item.date)).sort((a,b)=>String(b.date).localeCompare(String(a.date)));
    };

ctx.paymentSupplierOptions = function paymentSupplierOptions() {
      return [...new Set([
        ...ctx.accountScopedOrders().map(order => order.supplier).filter(Boolean),
        ...ctx.paymentState.requests.filter(ctx.purchaseRecordInCurrentAccount).map(request => request.supplier).filter(Boolean),
        ...ctx.paymentState.records.filter(ctx.purchaseRecordInCurrentAccount).map(record => record.supplier).filter(Boolean),
      ])].sort();
    };

ctx.paymentSupplierOrders = function paymentSupplierOrders(supplier) {
      if (!supplier) return [];
      return ctx.paymentOrdersEligible()
        .filter(order => ctx.paymentFuzzyMatches(order.supplier, supplier))
        .filter(order => ctx.paymentSearchMatches(order.id, order.name, order.supplier, order.items, order.buyer));
    };

ctx.bindPaymentSupplierPicker = function bindPaymentSupplierPicker(kind) {
      const input = ctx.paymentBoard.querySelector(`[data-payment-picker="${kind}"]`);
      const results = ctx.paymentBoard.querySelector(`[data-payment-picker-results="${kind}"]`);
      if (!input) return;
      const options = kind === "query_buyer" ? ctx.paymentBuyerOptions() : ctx.paymentSupplierOptions();
      const inputState = {
        supplier: "supplier",
        non_order_supplier: "nonOrderSupplierInput",
        query_buyer: "queryBuyerInput",
        query_supplier: "querySupplierInput",
      }[kind];
      ctx.listen(input, "input", () => {
        ctx.paymentState[inputState] = input.value;
        if (kind === "supplier") ctx.paymentState.supplier = "";
        if (kind === "non_order_supplier") ctx.paymentState.nonOrderSupplier = "";
        if (kind === "query_buyer") ctx.paymentState.queryBuyer = "";
        if (kind === "query_supplier") ctx.paymentState.querySupplier = "";
        const matches = ctx.paymentMatchedOptions(options, input.value);
        if (results) {
          results.innerHTML = matches.length
            ? matches.map(option => `<button class="payment-pick-result" type="button" data-payment-picker-option="${ctx.escapeHtml(kind)}" data-value="${ctx.escapeHtml(option)}">${ctx.escapeHtml(option)}</button>`).join("")
            : `<span class="muted">暂无匹配项</span>`;
        }
      });
      ctx.listen(input, "keydown", event => {
        if (event.key !== "Enter") return;
        event.preventDefault();
        const first = ctx.paymentMatchedOptions(options, input.value, 1)[0];
        if (first) ctx.applyPaymentSupplier(kind, first);
      });
      ctx.listen(results, "click", event => {
        const button = event.target.closest("[data-payment-picker-option]");
        if (!button) return;
        ctx.applyPaymentSupplier(kind, button.dataset.value || "");
      });
    };

ctx.applyPaymentSupplier = function applyPaymentSupplier(kind, value) {
      if (kind === "supplier") {
        ctx.paymentState.supplier = value;
        ctx.paymentState.supplierInput = value;
        ctx.paymentState.selectedOrderIds = [];
      } else if (kind === "non_order_supplier") {
        ctx.paymentState.nonOrderSupplier = value;
        ctx.paymentState.nonOrderSupplierInput = value;
      } else if (kind === "query_buyer") {
        ctx.paymentState.queryBuyer = value;
        ctx.paymentState.queryBuyerInput = value;
      } else if (kind === "query_supplier") {
        ctx.paymentState.querySupplier = value;
        ctx.paymentState.querySupplierInput = value;
      }
      ctx.renderPaymentView();
    };

ctx.purchaseInvoiceSupplierOptions = function purchaseInvoiceSupplierOptions() {
      return [...new Set([
        ...ctx.accountScopedOrders().map(order => order.supplier).filter(value => value && value !== "待定"),
        ...ctx.purchaseInvoiceRecords.filter(ctx.purchaseInvoiceRecordInCurrentAccount).map(record => record.supplier).filter(Boolean),
      ])].sort((a, b) => a.localeCompare(b, "zh-Hans-CN"));
    };

ctx.purchaseInvoiceOrdersForSupplier = function purchaseInvoiceOrdersForSupplier() {
      const supplier = String(ctx.purchaseInvoiceState.supplier || "").trim();
      if (!supplier) return [];
      const query = [ctx.purchaseInvoiceState.orderSearch, ctx.searchTerm].filter(Boolean).join(" ");
      return ctx.accountScopedOrders()
        .filter(ctx.roleCanSee)
        .filter(order => order.supplier === supplier)
        .filter(order => ["placed", "arrival", "inspect", "warehouse", "payment", "done"].includes(order.stage))
        .filter(order => ctx.purchaseInvoiceOrderRemainingAmount(order) > 0.005)
        .filter(order => !query || ctx.paymentFuzzyMatches([
          order.id,
          order.name,
          order.supplier,
          order.items,
          order.buyer,
          order.stageLabel,
        ].join(" "), query))
        .sort((a, b) => String(b.due || "").localeCompare(String(a.due || "")));
    };

ctx.purchaseExpenseSupplierOptions = function purchaseExpenseSupplierOptions() {
      return [...new Set([
        ...ctx.accountScopedOrders().map(order => order.supplier).filter(Boolean),
        ...ctx.purchaseExpenseTasks.filter(ctx.purchaseExpenseTaskInCurrentAccount).map(task => task.supplier).filter(Boolean),
        ...ctx.purchaseExpenseTasks.filter(ctx.purchaseExpenseTaskInCurrentAccount).flatMap(task => (task.allocations || []).map(item => item.supplier)).filter(Boolean),
      ])].sort();
    };

ctx.supplierRelationOrderFinancials = function supplierRelationOrderFinancials(order) {
      const orderAmount = ctx.paymentOrderTotal(order);
      const returnAmount = ctx.supplierRelationReturnAmount(order);
      const arrivalAmount = order.paymentRow ? Number(order.paymentRow.arrivalAmount || 0) : ctx.supplierRelationInboundAmount(order);
      const row = order.paymentRow || {orderId:order.id,total:orderAmount};
      const paidAmount = Math.min(orderAmount,ctx.ppSummary(row).paid);
      const invoiceIssuedAmount = Math.min(orderAmount,ctx.fmScopedInvoices().reduce((sum,invoice) =>
        sum + (invoice.links || []).filter(link => link.kind !== 'expense' && link.rowKey === (order.paymentRow?.rowKey || `order:${order.id}`))
          .reduce((amount,link)=>amount+Number(link.amount || 0),0),0));
      return {orderAmount,arrivalDueAmount:orderAmount,arrivalAmount,returnAmount,
        unreceivedAmount:Math.max(0,orderAmount-arrivalAmount+returnAmount),invoiceDueAmount:orderAmount,
        invoiceIssuedAmount,invoiceUnissuedAmount:Math.max(0,orderAmount-invoiceIssuedAmount),
        payableAmount:orderAmount,paidAmount,unpaidAmount:Math.max(0,orderAmount-paidAmount)};
    };

ctx.supplierSettlementCustom = function supplierSettlementCustom(supplier) {
      if(ctx.isConsolidatedAccountView())return null;
      const record=ctx.supplierAgreementStore().settlements.find(item=>item.accountSetId===ctx.selectedAccountSet && item.supplier===supplier);
      if(!record || ctx.selectedRole==='buyer' && record.updatedBy!==ctx.currentActorName()
        && !ctx.supplierRelationAllOrders().some(order=>order.accountSetId===record.accountSetId && order.supplier===supplier))return null;
      return record;
    };

ctx.srImportVisible = function srImportVisible(kind) {
      try {
        const visibleOrders=ctx.supplierRelationAllOrders(),store=ctx.srImportStore(),actor=ctx.currentActorName();
        return store[kind].filter(item=>ctx.purchaseRecordInCurrentAccount(item))
          .filter(item=>ctx.selectedRole!=='buyer' || item.buyer===ctx.currentActorName() || item.createdBy===ctx.currentActorName()
            || store.suppliers.some(profile=>profile.accountSetId===item.accountSetId&&profile.supplier===item.supplier&&(profile.buyer===actor||profile.createdBy===actor))
            || visibleOrders.some(order=>order.accountSetId===item.accountSetId&&order.supplier===item.supplier));
      } catch(error) { return []; }
    };

ctx.supplierAgreementProgress = function supplierAgreementProgress(agreement,allOrders=ctx.supplierRelationAllOrders()) {
      const today=ctx.currentDateISO(),limit=agreement.endDate&&agreement.endDate<today?agreement.endDate:today;
      const missing=new Set(),rows=[];
      let amountCents=0,quantity=0;
      const matches=(value,expected)=>!expected || ctx.supplierAgreementProductKey(value)===ctx.supplierAgreementProductKey(expected);
      const seen=new Set();
      allOrders.forEach(order=>{
        const key=`${order.accountSetId}|${order.id}`;
        if(seen.has(key) || order.accountSetId!==agreement.accountSetId || order.supplier!==agreement.supplier)return;
        seen.add(key);
        if(!order.sourceKey && allOrders.some(item=>item.sourceOrderId===order.id && item.accountSetId===order.accountSetId && item.supplier===order.supplier))return;
        if(order.paymentRow ? order.paymentRow.agreementApproved!==true :
          !['placed','arrival','inspect','warehouse','payment','invoice','expense','done'].includes(order.stage) || order.taskPool)return;
        if(order.cancelled || order.void || ['cancelled','void','canceled'].includes(order.status))return;
        const date=ctx.supplierRelationOrderDate(order);
        if(!date){missing.add('部分订单未记录订单日期');return;}
        if(date<agreement.startDate || date>limit)return;
        const lines=(order.lines || []).map((line,index)=>({line,normalized:ctx.normalizePurchaseOrderLine(order,line,index)}))
          .filter(({normalized,line})=>normalized.supplier===agreement.supplier && matches(normalized.name,agreement.productName)
            && matches(normalized.productCode || line.productCode || line.code,agreement.productCode)
            && matches(normalized.model,agreement.productModel)
            && (agreement.metric!=='quantity' || matches(normalized.unit,agreement.unit)));
        let orderValue=0;
        if(agreement.metric==='quantity'){
          lines.forEach(({normalized})=>{
            const value=ctx.parsePaymentAmount(normalized.quantity);
            if(!value)missing.add('部分商品未记录有效采购数量');
            quantity+=Math.max(0,value);orderValue+=Math.max(0,value);
          });
        }else if(!agreement.productName){
          orderValue=Math.max(0,ctx.paymentOrderTotal(order));amountCents+=Math.round(orderValue*100);
        }else{
          lines.forEach(({line,normalized})=>{
            const value=ctx.parsePaymentAmount(normalized.amount || line.amount) || ctx.parsePaymentAmount(normalized.quantity)*ctx.parsePaymentAmount(normalized.unitPrice);
            if(!value)missing.add('部分商品未记录有效采购金额');
            amountCents+=Math.round(Math.max(0,value)*100);orderValue+=Math.max(0,value);
          });
        }
        if(orderValue>0)rows.push({id:order.id,no:order.contractNumber || order.id,date,value:orderValue});
      });
      const current=agreement.metric==='quantity'?Math.round(quantity*10000)/10000:amountCents/100;
      const eligible=agreement.metric==='amount'?amountCents>=Math.round(agreement.threshold*100):current+0.000001>=agreement.threshold;
      const receipts=agreement.receipts || [];
      const recoveredCents=receipts.reduce((sum,item)=>sum+Math.round(Number(item.amount)*100),0);
      const remaining=Math.max(0,Math.round(agreement.benefitAmount*100)-recoveredCents)/100;
      let status=agreement.closedAt?'closed':remaining<=0?'completed':recoveredCents>0?'partial':agreement.requestedAt?'requested':eligible?'eligible':
        today<agreement.startDate?'future':agreement.endDate&&today>agreement.endDate?'expired':'tracking';
      const labels={closed:'已关闭',completed:'已兑现',partial:'部分已兑现',requested:'已申请待兑现',eligible:'已达标待跟进',future:'未开始',expired:'已到期未达标',tracking:'累计中'};
      return {current,eligible,status,label:labels[status],rows,missing:[...missing],recovered:recoveredCents/100,remaining,
        shortfall:Math.max(0,Math.round((agreement.threshold-current)*10000)/10000),ratio:Math.min(1,current/Number(agreement.threshold))};
    };

ctx.supplierRelationDateInRange = function supplierRelationDateInRange(value) {
      const date = ctx.supplierRelationDateText(value);
      const { start, end } = ctx.supplierRelationDateRange();
      if (!date) return !start && !end;
      if (start && date < start) return false;
      if (end && date > end) return false;
      return true;
    };

ctx.supplierRelationPurchaseContractRows = function supplierRelationPurchaseContractRows(supplier) {
      return ctx.supplierRelationOrders(supplier).map(order=>({orderId:order.id,no:order.contractNumber || order.id,
        date:ctx.supplierRelationOrderDate(order),content:order.name,amount:ctx.paymentOrderTotal(order),buyer:order.buyer || '未指定',
        status:order.stageLabel || '执行中'}));
    };
}
