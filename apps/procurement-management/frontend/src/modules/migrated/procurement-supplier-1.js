// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.renderSupplierRelationsBoard = function renderSupplierRelationsBoard() {
      const candidates = ctx.supplierRelationCandidates();
      const selected = ctx.selectedSupplierRelationSupplier(candidates);
      const periodOrders = ctx.supplierRelationOrders(selected);
      const history = ctx.supplierRelationCustomerOrders(selected);
      const profile = ctx.supplierRelationSettlementProfile(selected,history);
      const products = ctx.supplierProductRows(selected,history);
      const records = selected ? ctx.supplierRelationRecords(selected) : [];
      const tab = ctx.supplierRelationState.tab || 'overview';
      const agreements=ctx.supplierAgreementsInAccount().filter(item=>item.supplier===selected);
      const tabs=[['overview','往来概览',''],['orders','采购订单',periodOrders.length],['products','供货商品',products.length],['records','往来明细',records.length],['agreements','合作约定',agreements.length]];
      return `<div class="supplier-relation-board sr-workspace ${ctx.supplierSidebarCollapsed?'sr-sidebar-collapsed':''}">
        ${typeof ctx.openSupplierImport==='function'&&ctx.supplierAgreementCanManage()?'<div class="sri-toolbar"><div><strong>供应商资料与历史往来</strong><small>批量导入资料，统一查询历史单据</small></div><div class="sri-toolbar-actions"><button type="button" class="primary" data-sri-history>导入记录</button><button type="button" class="primary" data-sri-open>＋ 导入供应商往来</button></div></div>':''}
        <div class="supplier-relation-layout">
          <aside class="supplier-relation-card sr-supplier-sidebar"><div class="sr-panel-head sr-sidebar-head"><h3>合作供应商</h3><div class="sr-sidebar-actions"><span class="sr-muted">${candidates.length} 家</span>
              <button class="sr-sidebar-toggle" type="button" data-supplier-sidebar-toggle aria-expanded="${!ctx.supplierSidebarCollapsed}" aria-controls="supplierSidebarContent" aria-label="${ctx.supplierSidebarCollapsed?'展开合作供应商':'向左收起合作供应商'}" title="${ctx.supplierSidebarCollapsed?'展开合作供应商':'向左收起合作供应商'}"><svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 5l-5 5 5 5"/></svg></button>
            </div></div>
            <div class="sr-sidebar-content" id="supplierSidebarContent" ${ctx.supplierSidebarCollapsed?'hidden':''}>
            <label class="supplier-relation-control">查找供应商<input type="search" data-supplier-relation-query value="${ctx.escapeHtml(ctx.supplierRelationState.query)}" placeholder="供应商、商品或采购员" autocomplete="off"></label>
            <div class="sr-sidebar-filters"><label class="supplier-relation-control">合作往来<select data-sr-filter="cooperation">${[['all','全部合作供应商'],['orders','有采购订单'],['unpaid','有未付货款'],['benefits','有达标待兑现约定']].map(([value,label])=>`<option value="${value}" ${ctx.supplierRelationState.cooperation===value?'selected':''}>${label}</option>`).join('')}</select></label>
              <label class="supplier-relation-control">结算方式<select data-sr-filter="settlementFilter">${[['','全部方式'],['月结','月结'],['现付','现付'],['预付','预付'],['款到','款到发货'],['验收','验收后付款'],['承兑','承兑'],['未记录','未记录']].map(([value,label])=>`<option value="${value}" ${ctx.supplierRelationState.settlementFilter===value?'selected':''}>${label}</option>`).join('')}</select></label></div>
            <div class="sr-sidebar-caption"><span>供应商历史往来</span><button class="sr-link" type="button" data-sr-reset>重置筛选</button></div>
            <div class="supplier-result-list">${candidates.map(item=>`<button type="button" class="supplier-result-card ${selected===item.supplier?'active':''}" data-supplier-relation-select="${ctx.escapeHtml(item.supplier)}" aria-pressed="${selected===item.supplier}">
              <strong>${ctx.escapeHtml(item.supplier)}</strong><span>${ctx.escapeHtml(item.profile.settlement)} · ${item.orderCount} 张采购订单</span>${item.readyBenefits?`<span class="sa-ready-badge">${item.readyBenefits} 项约定已达标待兑现</span>`:''}<span class="sr-supplier-bottom"><span>${ctx.escapeHtml(item.buyerText)}</span><span>${item.orderCount?ctx.escapeHtml(ctx.formatPaymentAmount(item.amount)):'服务 / 其他往来'}</span></span></button>`).join('') || '<div class="supplier-relation-empty"><strong>没有匹配的供应商</strong><span>请调整关键词或筛选条件。</span></div>'}</div>
            </div>
          </aside>
          <div class="supplier-relation-sections">
            ${selected?`<section class="supplier-relation-card sr-current"><div class="supplier-relation-current-head"><div><div class="sr-eyebrow">当前供应商</div><h2>${ctx.escapeHtml(selected)}</h2><div class="sr-current-meta"><span class="sr-settlement-tag">${ctx.escapeHtml(profile.settlement)}</span><span>采购员 ${ctx.escapeHtml(candidates.find(item=>item.supplier===selected)?.buyerText || '未指定')}</span></div></div>${ctx.renderSupplierRelationDateControls()}</div>
              <p class="sr-scope">${ctx.escapeHtml(ctx.supplierRelationRangeText())} · 订单与汇总按订单日期筛选，往来明细按单据日期筛选</p></section>
              <div class="sa-tabs-toolbar"><div class="sr-tabs" role="tablist" aria-label="供应商往来视图">${tabs.map(([id,label,count])=>`<button type="button" role="tab" id="sr-tab-${id}" aria-controls="sr-content" aria-selected="${tab===id}" tabindex="${tab===id?0:-1}" data-sr-tab="${id}" class="${tab===id?'active':''}">${label}${count!==''?`<span>${count}</span>`:''}</button>`).join('')}</div>${ctx.supplierAgreementCanManage()?'<button type="button" class="secondary sa-new-button" data-sa-new>＋ 新建合作约定</button>':''}</div>
              <div id="sr-content" role="tabpanel" aria-labelledby="sr-tab-${tab}" class="sr-tab-content">${tab==='agreements'?ctx.renderSupplierAgreements(selected):tab==='products'?ctx.renderSupplierRelationProducts(selected):tab==='records'?ctx.renderSupplierRelationRecords(selected):
                `${ctx.renderSupplierRelationMetrics(periodOrders)}<p class="sr-metric-note">金额为所选订单截至目前的累计状态；采购辅费在往来明细中查看。</p>${tab==='orders'?ctx.renderSupplierRelationOrdersSection(periodOrders):`${typeof ctx.renderSupplierImportSummary==='function'?ctx.renderSupplierImportSummary(selected):''}${ctx.renderSupplierProfileSection(selected,history)}${ctx.renderSupplierAgreements(selected,{preview:true})}${ctx.renderSupplierRelationSummarySection(periodOrders)}${ctx.renderSupplierRelationOrdersSection(periodOrders,{preview:true})}`}`}</div>`:
              '<section class="supplier-relation-card sr-no-selection"><strong>暂无可查看的供应商</strong><p class="sr-muted">调整左侧筛选条件后查看结算约定、商品与采购往来。</p></section>'}
          </div></div></div>`;
    };

ctx.bindSupplierRelationsBoard = function bindSupplierRelationsBoard() {
      ctx.listen(ctx.supplierBoard.querySelector('[data-supplier-sidebar-toggle]'), 'click',event=>{
        ctx.supplierSidebarCollapsed=!ctx.supplierSidebarCollapsed;
        ctx.supplierBoard.querySelector('.sr-workspace').classList.toggle('sr-sidebar-collapsed',ctx.supplierSidebarCollapsed);
        ctx.supplierBoard.querySelector('#supplierSidebarContent').hidden=ctx.supplierSidebarCollapsed;
        const button=event.currentTarget,label=ctx.supplierSidebarCollapsed?'展开合作供应商':'向左收起合作供应商';
        button.setAttribute('aria-expanded',String(!ctx.supplierSidebarCollapsed));
        button.setAttribute('aria-label',label);
        button.title=label;
        try { ctx.localStorage.setItem('mj-purchase-supplier-sidebar-collapsed',String(ctx.supplierSidebarCollapsed)); }
        catch (error) { /* The sidebar remains usable without browser storage. */ }
      });
      const input=ctx.supplierBoard.querySelector('[data-supplier-relation-query]');
      let composing=false;
      ctx.listen(input, 'compositionstart',()=>{composing=true;ctx.window.clearTimeout(ctx.scheduleSupplierRelationRender.timer);});
      ctx.listen(input, 'compositionend',()=>{composing=false;input.dispatchEvent(new Event('input'));});
      ctx.listen(input, 'input',()=>{
        if(composing)return;
        ctx.supplierRelationState.query=input.value; ctx.supplierRelationState.nodeOrderId='';
        ctx.searchInput.value=input.value; ctx.searchTerm=input.value; ctx.scheduleSupplierRelationRender(input);
      });
      ctx.supplierBoard.querySelectorAll('[data-sr-filter]').forEach(select=>ctx.listen(select, 'change',()=>{
        ctx.supplierRelationState[select.dataset.srFilter]=select.value; ctx.supplierRelationState.nodeOrderId='';ctx.renderSupplierRelationView();
      }));
      ctx.listen(ctx.supplierBoard.querySelector('[data-sr-reset]'), 'click',()=>{
        Object.assign(ctx.supplierRelationState,{query:'',cooperation:'all',settlementFilter:'',nodeOrderId:''});ctx.searchInput.value='';ctx.searchTerm='';ctx.renderSupplierRelationView();
      });
      const applyDate=()=>{
        const {startDate,endDate}=ctx.supplierRelationState;
        if(startDate&&endDate&&startDate>endDate){ctx.supplierRelationState.startDate=endDate;ctx.supplierRelationState.endDate=startDate;ctx.showToast('已按先后顺序调整日期范围。');}
        ctx.supplierRelationState.nodeOrderId='';ctx.renderSupplierRelationView();
      };
      ctx.supplierBoard.querySelectorAll('[data-supplier-relation-date]').forEach(control=>ctx.listen(control, 'change',()=>{
        ctx.supplierRelationState[control.dataset.supplierRelationDate==='start'?'startDate':'endDate']=control.value;
        ctx.supplierRelationState.datePreset=ctx.supplierRelationState.startDate||ctx.supplierRelationState.endDate?'custom':'all';applyDate();
      }));
      ctx.supplierBoard.querySelectorAll('[data-sr-date-preset]').forEach(button=>ctx.listen(button, 'click',()=>{
        const preset=button.dataset.srDatePreset,today=ctx.currentDateISO();
        const start=new Date(`${today}T12:00:00`);start.setDate(start.getDate()-89);
        const startText=`${start.getFullYear()}-${String(start.getMonth()+1).padStart(2,'0')}-${String(start.getDate()).padStart(2,'0')}`;
        Object.assign(ctx.supplierRelationState,{datePreset:preset,startDate:preset==='month'?`${today.slice(0,7)}-01`:preset==='quarter'?startText:'',endDate:preset==='all'?'':today});applyDate();
      }));
      ctx.supplierBoard.querySelectorAll('[data-supplier-relation-select]').forEach(button=>ctx.listen(button, 'click',()=>{
        ctx.supplierRelationState.selectedSupplier=button.dataset.supplierRelationSelect;ctx.supplierRelationState.nodeOrderId='';ctx.renderSupplierRelationView();
      }));
      const selectTab=(tab,focus=false)=>{
        ctx.supplierRelationState.tab=tab;ctx.supplierRelationState.nodeOrderId='';ctx.renderSupplierRelationView();
        if(focus)ctx.supplierBoard.querySelector(`#sr-tab-${tab}`)?.focus();
      };
      ctx.supplierBoard.querySelectorAll('[data-sr-tab]').forEach(button=>ctx.listen(button, 'click',()=>selectTab(button.dataset.srTab,button.getAttribute('role')==='tab')));
      ctx.listen(ctx.supplierBoard.querySelector('[role="tablist"]'), 'keydown',event=>{
        const tabs=[...ctx.supplierBoard.querySelectorAll('.sr-tabs [role="tab"]')],index=tabs.indexOf(ctx.document.activeElement);
        if(index<0||!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
        event.preventDefault();const next=event.key==='Home'?0:event.key==='End'?tabs.length-1:(index+(event.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length;
        selectTab(tabs[next].dataset.srTab,true);
      });
      ctx.supplierBoard.querySelectorAll('[data-sr-record-type]').forEach(button=>ctx.listen(button, 'click',()=>{ctx.supplierRelationState.recordType=button.dataset.srRecordType;ctx.renderSupplierRelationView();}));
      ctx.supplierBoard.querySelectorAll('[data-supplier-relation-section]').forEach(details=>ctx.listen(details, 'toggle',()=>{ctx.supplierRelationState.expandedSections[details.dataset.supplierRelationSection]=details.open;}));
      ctx.supplierBoard.querySelectorAll('[data-supplier-relation-order-detail]').forEach(button=>ctx.listen(button, 'click',()=>ctx.openSupplierOrderDetailModal(button.dataset.supplierRelationOrderDetail)));
      ctx.supplierBoard.querySelectorAll('[data-supplier-relation-order]').forEach(button=>ctx.listen(button, 'click',()=>{
        const order=ctx.supplierRelationAllOrders().find(item=>item.id===button.dataset.supplierRelationOrder);if(!order)return;
        ctx.supplierRelationState.nodeOrderId=order.id;ctx.supplierRelationState.nodeStageIndex=ctx.currentProcurementNodeIndex(order);ctx.renderSupplierRelationView();
      }));
      ctx.supplierBoard.querySelectorAll('[data-supplier-relation-node]').forEach(button=>ctx.listen(button, 'click',()=>{
        const [id,index]=button.dataset.supplierRelationNode.split('|');ctx.supplierRelationState.nodeOrderId=id;ctx.supplierRelationState.nodeStageIndex=Number(index);ctx.renderSupplierRelationView();
      }));
      ctx.supplierBoard.querySelectorAll('[data-node-operation-view]').forEach(button=>ctx.listen(button, 'click',()=>ctx.openNodeOperationView(button.dataset.nodeOperationView,'supplier')));
      ctx.listen(ctx.supplierBoard.querySelector('[data-supplier-relation-close-node]'), 'click',()=>{ctx.supplierRelationState.nodeOrderId='';ctx.renderSupplierRelationView();});
      ctx.bindCollapsiblePanels(ctx.supplierBoard);
      ctx.bindSupplierAgreements();
      if(typeof ctx.bindSupplierImport==='function')ctx.bindSupplierImport();
    };

ctx.exportSupplierRelations = function exportSupplierRelations() {
      const supplier=ctx.selectedSupplierRelationSupplier();
      if(!supplier){ctx.showToast('当前没有可导出的供应商往来数据。');return;}
      const profile=ctx.supplierRelationSettlementProfile(supplier,ctx.supplierRelationCustomerOrders(supplier));
      const ordersForSupplier=ctx.supplierRelationOrders(supplier);
      const records=ctx.supplierRelationRecords(supplier).filter(row=>row.group!=='contracts'||row.imported);
      const imported=typeof ctx.srImportProfile==='function'?ctx.srImportProfile(supplier):null;
      const extra=note=>[imported?.accountPeriod || '',imported?.paymentMethod || '',imported?.contact || '',imported?.phone || '',note || ''];
      const body=[...(imported?[[supplier,imported.settlement || '','供应商档案','','','','','',imported.buyer || '',...extra(imported.note)]]:[]),
        ...ordersForSupplier.map(order=>[supplier,profile.settlement,'采购订单',ctx.supplierRelationOrderDate(order),order.contractNumber || order.id,order.name,ctx.paymentOrderTotal(order),order.stageLabel,order.buyer || '',...extra('')]),
        ...records.map(row=>[supplier,row.imported?(imported?.settlement || ''):profile.settlement,row.type,ctx.supplierRelationDateText(row.date),row.no || row.orderId,row.content || row.note || '',row.amount ?? '',row.status,row.buyer || row.operator || '',...extra(row.note)])];
      ctx.exportCsvRows(['供应商','结算方式','往来类型','日期','单号','内容','金额','状态','采购员 / 记录人','账期','支付方式','联系人','联系电话','备注'],body,`迈杰供应商往来-${supplier}-${ctx.supplierRelationRangeText()}.csv`,`已导出${supplier}的 ${body.length} 条资料与往来记录。`);
    };

ctx.closeSupplierOrderDetailModal = function closeSupplierOrderDetailModal() {
      ctx.supplierOrderDetailModal.classList.remove('show');ctx.supplierOrderDetailBody.innerHTML='';
      if(ctx.openSupplierOrderDetailModal.returnFocus?.isConnected)ctx.openSupplierOrderDetailModal.returnFocus.focus();
    };

ctx.supplierRelationCandidates = function supplierRelationCandidates() {
      const map = new Map();
      const allOrders = ctx.supplierRelationAllOrders();
      const add = (supplier,buyer='',source='') => {
        const name = String(supplier || '').trim();
        if (!name || /^(待定|待确定|待确认|待选择|未指定)(供应商)?$/.test(name)) return null;
        const row = map.get(name) || {supplier:name,buyers:new Set(),sources:new Set(),orderCount:0,amount:0,unpaid:0};
        if (buyer) row.buyers.add(buyer);
        if (source) row.sources.add(source);
        map.set(name,row); return row;
      };
      allOrders.forEach(order => {
        const row = add(order.supplier,order.buyer,'采购订单');
        if (!row) return;
        row.orderCount += 1;
        row.amount += ctx.paymentOrderTotal(order);
        row.unpaid += ctx.supplierRelationOrderFinancials(order).unpaidAmount;
      });
      ctx.paymentState.requests.filter(ctx.purchaseRecordInCurrentAccount).forEach(item=>add(item.supplier,item.buyer,'付款申请'));
      ctx.paymentState.records.filter(ctx.purchaseRecordInCurrentAccount).forEach(item=>add(item.supplier,item.buyer,'付款记录'));
      ctx.purchaseExpenseTasks.filter(ctx.purchaseExpenseTaskInCurrentAccount).forEach(item=>add(item.supplier,item.createdBy,'采购辅费'));
      ctx.purchaseInvoiceRecords.filter(ctx.purchaseInvoiceRecordInCurrentAccount).forEach(item=>add(item.supplier,item.createdBy,'进项发票'));
      ctx.supplierAgreementsInAccount().forEach(item=>add(item.supplier,item.owner,'合作约定'));
      ctx.supplierAgreementStore().settlements.filter(item=>ctx.supplierSettlementCustom(item.supplier)===item).forEach(item=>add(item.supplier,item.updatedBy,'结算约定'));
      if(typeof ctx.srImportVisible==='function')ctx.srImportVisible('suppliers').forEach(item=>add(item.supplier,item.buyer || item.createdBy,'导入资料'));
      const query = ctx.supplierRelationState.query || '';
      return [...map.values()].map(row => {
        const supplierOrders = allOrders.filter(order=>order.supplier===row.supplier);
        const profile = ctx.supplierRelationSettlementProfile(row.supplier,supplierOrders);
        const products = ctx.supplierProductRows(row.supplier,supplierOrders);
        const benefits=ctx.supplierAgreementsInAccount().filter(item=>item.supplier===row.supplier).map(item=>ctx.supplierAgreementProgress(item,allOrders));
        return {...row,profile,readyBenefits:benefits.filter(item=>['eligible','requested','partial'].includes(item.status)&&item.eligible).length,buyerText:[...row.buyers].join('、') || '未指定采购员',sourceText:[...row.sources].join('、'),
          productText:products.map(item=>`${item.name} ${item.model}`).join(' ')};
      }).filter(row => [row.supplier,row.buyerText,row.productText].some(value=>ctx.paymentFuzzyMatches(value,query)))
        .filter(row => ctx.supplierRelationState.cooperation !== 'orders' || row.orderCount > 0)
        .filter(row => ctx.supplierRelationState.cooperation !== 'unpaid' || row.unpaid > 0.005)
        .filter(row => ctx.supplierRelationState.cooperation !== 'benefits' || row.readyBenefits > 0)
        .filter(row => !ctx.supplierRelationState.settlementFilter || row.profile.settlement.includes(ctx.supplierRelationState.settlementFilter))
        .sort((a,b)=>a.supplier.localeCompare(b.supplier,'zh-Hans-CN'));
    };

ctx.selectedSupplierRelationSupplier = function selectedSupplierRelationSupplier(candidates = ctx.supplierRelationCandidates()) {
      if (
        ctx.supplierRelationState.selectedSupplier
        && candidates.some(item => item.supplier === ctx.supplierRelationState.selectedSupplier)
      ) {
        return ctx.supplierRelationState.selectedSupplier;
      }
      const first = candidates[0]?.supplier || "";
      ctx.supplierRelationState.selectedSupplier = first;
      return first;
    };

ctx.supplierRelationOrders = function supplierRelationOrders(supplier) {
      return ctx.supplierRelationCustomerOrders(supplier)
        .filter(order => ctx.supplierRelationDateInRange(ctx.supplierRelationOrderDate(order)))
        .sort((a,b) => ctx.supplierRelationOrderDate(b).localeCompare(ctx.supplierRelationOrderDate(a)));
    };

ctx.supplierRelationCustomerOrders = function supplierRelationCustomerOrders(supplier) {
      return ctx.supplierRelationAllOrders().filter(order => order.supplier === supplier);
    };

ctx.supplierRelationSettlementProfile = function supplierRelationSettlementProfile(supplier, supplierOrders, options = {}) {
      const custom=options.useCustom===false?null:ctx.supplierSettlementCustom(supplier);
      if(custom)return {...custom,accountPeriod:custom.accountPeriod || '未约定',source:'供应商自定义约定',mixed:false};
      const sorted = [...supplierOrders].sort((a,b) => ctx.supplierRelationOrderDate(b).localeCompare(ctx.supplierRelationOrderDate(a)));
      const order = sorted.find(item => item.settlement || item.paymentTerm || item.paymentTerms);
      const requests = [...ctx.paymentState.requests, ...ctx.paymentState.records]
        .filter(ctx.purchaseRecordInCurrentAccount).filter(item => item.supplier === supplier)
        .sort((a,b) => String(b.requestDate || b.createdAt || '').localeCompare(String(a.requestDate || a.createdAt || '')));
      const request = requests.find(item => item.settlement);
      const expense = ctx.purchaseExpenseTasks.filter(ctx.purchaseExpenseTaskInCurrentAccount)
        .find(item => item.supplier === supplier && item.settlement);
      const quote = sorted.flatMap(item => item.quoteComparisons || [])
        .find(item => item.supplier === supplier && item.payment);
      const imported=typeof ctx.srImportProfile==='function'?ctx.srImportProfile(supplier):null;
      const record = order || request || expense || imported;
      const raw = record?.settlement || order?.paymentTerm || order?.paymentTerms || quote?.payment || imported?.settlement || '';
      const days = record?.monthDays || raw.match(/月结\s*(\d+)\s*天/)?.[1];
      const settlement = raw === '月结' && days ? `月结 ${days} 天` : raw || '未记录';
      const terms = [...new Set(sorted.map(item => item.settlement || item.paymentTerm || item.paymentTerms).filter(Boolean))];
      return {settlement, paymentMethod:record?.paymentMethod || imported?.paymentMethod || (/承兑/.test(raw) ? '承兑汇票' : '未记录'),
        accountPeriod:imported?.accountPeriod || (/月结/.test(raw) ? days ? `${days} 天` : '账期未记录' : /验收/.test(raw) ? '验收后结算' : /预付|款到/.test(raw) ? '按预付约定' : '未记录'),
        source:order ? '采购订单约定' : request ? '付款记录约定' : expense ? '辅费结算约定' : quote ? '历史报价约定' : imported ? '导入供应商资料' : '暂无结算约定',
        mixed:terms.length > 1};
    };

ctx.supplierProductRows = function supplierProductRows(supplier, ordersForSupplier) {
      const map = new Map();
      [...ordersForSupplier].sort((a,b) => ctx.supplierRelationOrderDate(b).localeCompare(ctx.supplierRelationOrderDate(a))).forEach(order => {
        (order.lines || []).forEach((line,index) => {
          const normalized = ctx.normalizePurchaseOrderLine(order,line,index);
          if (normalized.supplier && normalized.supplier !== supplier) return;
          const name = normalized.name || line.productName;
          if (!name) return;
          const unit = line.unit || ctx.quantityUnitFromText(normalized.quantity);
          const model = normalized.model || line.model || '';
          const key = `${name}|${model}|${unit}`;
          const row = map.get(key) || {name,model,unit,code:normalized.productCode || line.code || '',
            orderIds:new Set(), totalDemand:0, latestOrder:order.contractNumber || order.id,
            latestOrderId:order.id, latestDate:ctx.supplierRelationOrderDate(order), category:order.type || '采购商品'};
          row.orderIds.add(order.id);
          row.totalDemand += ctx.parsePaymentAmount(normalized.quantity);
          map.set(key,row);
        });
      });
      return [...map.values()].map(row=>({...row,orderCount:row.orderIds.size}));
    };

ctx.supplierRelationRecords = function supplierRelationRecords(supplier) {
      return [
        ...ctx.supplierRelationPurchaseContractRows(supplier).map(row=>({...row,group:'contracts',type:'采购订单'})),
        ...ctx.supplierRelationInboundRows(supplier).map(row=>({...row,group:'inbound'})),
        ...ctx.supplierRelationScopedInvoiceRows(supplier).map(row=>({...row,group:'invoices'})),
        ...ctx.supplierRelationPaymentRows(supplier).map(row=>({...row,group:'payments'})),
        ...ctx.supplierRelationExpenseRows(supplier).map(row=>({...row,group:'expenses',type:'采购辅费',content:row.category,status:'已登记',no:row.no || row.orderId})),
        ...ctx.supplierRelationFollowUpRows(supplier).map(row=>({...row,group:'followup',type:'采购跟进',no:row.orderId})),
        ...(typeof ctx.srImportRecords==='function'?ctx.srImportRecords(supplier):[]),
      ].filter(row=>ctx.supplierRelationDateInRange(row.date)).sort((a,b)=>String(b.date || '').localeCompare(String(a.date || '')));
    };

ctx.supplierAgreementsInAccount = function supplierAgreementsInAccount() {
      const visible=ctx.supplierRelationAllOrders();
      return ctx.supplierAgreementStore().agreements.filter(item=>ctx.isConsolidatedAccountView() || item.accountSetId===ctx.selectedAccountSet)
        .filter(item=>ctx.selectedRole!=='buyer' || item.owner===ctx.currentActorName() || item.createdBy===ctx.currentActorName()
          || visible.some(order=>order.accountSetId===item.accountSetId && order.supplier===item.supplier));
    };

ctx.openSupplierImport = function openSupplierImport() {
      const context={account:ctx.selectedAccountSet,actor:ctx.currentActorName(),role:ctx.selectedRole};
      try{ctx.srImportGuard(context);ctx.srImportStore();}catch(error){ctx.showToast(error.message);return;}
      const dialog=ctx.supplierAgreementDialog('supplierImportDialog','导入供应商往来',`${ctx.currentAccountSet().name || context.account} · 导入供应商资料与历史单据`);
      dialog.classList.add('sri-dialog');let originalRows=null,checked=[],fileName='',reading=0;
      const body=dialog.querySelector('.pp-dialog-body');
      body.innerHTML=`<div class="sri-steps"><span class="active">1 下载模板</span><span>2 选择文件并预览</span><span>3 确认导入</span></div>
        <section class="sri-guide"><div><strong>先整理资料，再一次导入</strong><p>支持 Excel（.xlsx）和 CSV。读取 Excel 第一个可见工作表，单次最多 5000 行、10 MB。</p></div><button type="button" class="secondary" data-sri-template>下载导入模板</button></section>
        <details class="sri-help"><summary>填写说明与支持的往来类型</summary><p>“供应商”必填；只导入资料时，往来类型留空或填写“供应商档案”。历史单据须填写往来类型、日期、单号和内容；订单、到货、发票、付款和辅费须填写金额。</p><p>往来类型：供应商档案、采购订单、到货 / 入库、进项发票、付款、采购辅费、采购跟进、退货、其他往来。日期示例：2026-10-16；金额以元为单位。</p><p>同帐套按供应商、往来类型和单号检查重复；相同记录跳过，内容不同则提示核对。已有资料仅补充空白字段。可导入本页面导出的 CSV。</p><p>历史记录带“导入”标识，供查询与对账；实际付款、发票关联和退货审批请使用对应业务单据。</p></details>
        <label class="sri-file"><strong>选择导入文件</strong><input type="file" accept=".xlsx,.csv" data-sri-file><small data-sri-file-label>选择文件后预览，确认前不会写入数据。</small></label>
        <p class="sri-error" role="alert" data-sri-error hidden></p><div data-sri-preview aria-live="polite"></div>
        <footer class="sri-footer"><span data-sri-footer-hint>数据将保存在当前浏览器的本公司帐套中。</span><div><button type="button" class="secondary" data-sri-cancel>取消</button><button type="button" class="primary" data-sri-confirm disabled>确认导入</button></div></footer>`;
      const error=message=>{const node=body.querySelector('[data-sri-error]');node.textContent=message;node.hidden=!message;};
      const confirm=body.querySelector('[data-sri-confirm]'),preview=body.querySelector('[data-sri-preview]');
      ctx.handle(body.querySelector('[data-sri-template]'), 'onclick', ()=>ctx.exportCsvRows(ctx.srImportFields().map(item=>item[1]),[],'供应商往来导入模板.csv','已下载模板，请填写后导入。'));
      ctx.handle(body.querySelector('[data-sri-cancel]'), 'onclick', ()=>dialog.close());
      ctx.listen(dialog, 'close',()=>{reading++;},{once:true});
      ctx.handle(body.querySelector('[data-sri-file]'), 'onchange', async event=>{
        const request=++reading,file=event.target.files[0];originalRows=null;checked=[];confirm.disabled=true;preview.innerHTML='';error('');if(!file)return;
        try{
          ctx.srImportGuard(context);if(file.size>10*1024*1024)throw new Error('文件超过 10 MB，请拆分后导入。');
          if(!/\.(xlsx|csv)$/i.test(file.name))throw new Error('请选择 .xlsx 或 .csv；旧版 .xls 请先另存为 .xlsx。');
          body.querySelector('[data-sri-file-label]').textContent='正在读取并检查…';
          const buffer=await file.arrayBuffer();let parsed;
          if(/\.xlsx$/i.test(file.name))parsed=await ctx.srImportXlsx(buffer);
          else {let value=new TextDecoder('utf-8',{fatal:false}).decode(buffer);if(value.includes('\uFFFD'))value=new TextDecoder('gb18030').decode(buffer);parsed={rows:ctx.srImportCsv(value)};}
          if(request!==reading||!dialog.open)return;ctx.srImportGuard(context);
          context.date1904=parsed.date1904;originalRows=parsed.rows;fileName=file.name;checked=ctx.srImportValidate(originalRows,context);
          body.querySelector('[data-sri-file-label]').textContent=`${file.name}${parsed.sheetName?' · 工作表：'+parsed.sheetName:''}`;
          const counts=Object.fromEntries(['ready','duplicate','error'].map(state=>[state,checked.filter(item=>item.state===state).length]));
          confirm.disabled=counts.error>0||counts.ready===0;confirm.textContent=`确认导入 ${counts.ready} 行`;
          preview.innerHTML=`<div class="sri-counts"><div><span>读取数据</span><strong>${checked.length}</strong></div><div class="ready"><span>可导入</span><strong>${counts.ready}</strong></div><div><span>重复跳过</span><strong>${counts.duplicate}</strong></div><div class="${counts.error?'error':''}"><span>需修正</span><strong>${counts.error}</strong></div></div>
            ${counts.error?'<p class="sri-error">请修正错误行后重新选择文件，全部检查通过后即可导入。</p>':''}
            <div class="sri-preview-table"><table><thead><tr><th>原文件行号</th><th>检查结果</th><th>供应商 / 类型</th><th>日期 / 单号</th><th>内容</th><th>金额（元）</th></tr></thead><tbody>${[...checked].sort((a,b)=>(a.state==='error'?0:1)-(b.state==='error'?0:1)).slice(0,200).map(item=>`<tr class="${item.state}"><td>${item.line}</td><td><strong>${{ready:'可导入',duplicate:'跳过',error:'需修正'}[item.state]}</strong><small>${ctx.escapeHtml(item.reason)}</small></td><td><strong>${ctx.escapeHtml(item.record.supplier)}</strong><small>${ctx.escapeHtml(item.record.type)}</small></td><td>${ctx.escapeHtml(item.record.date||'—')}<small>${ctx.escapeHtml(item.record.no||'—')}</small></td><td>${ctx.escapeHtml(item.record.content||item.record.note||'—')}</td><td>${item.record.amount===undefined?'—':ctx.escapeHtml(ctx.formatPaymentAmount(item.record.amount))}</td></tr>`).join('')}</tbody></table></div>
            <p class="sri-hint">${checked.length>200?'预览前 200 行，错误行优先显示；导入会检查并处理全部行。':'以上为全部数据。'}重复行自动跳过。</p>
            <button type="button" class="sr-link" data-sri-results>下载检查结果</button>`;
          ctx.handle(preview.querySelector('[data-sri-results]'), 'onclick', ()=>ctx.exportCsvRows(['原文件行号','检查结果','说明',...ctx.srImportFields().map(item=>item[1])],checked.map(item=>[item.line,{ready:'可导入',duplicate:'跳过',error:'需修正'}[item.state],item.reason,...ctx.srImportFields().map(([key])=>item.original[key]??'')]),'供应商往来导入检查结果.csv','已下载检查结果。'));
        }catch(problem){if(request!==reading)return;error(problem.message || '文件读取失败，请检查格式。');body.querySelector('[data-sri-file-label]').textContent='请检查文件后重新选择。';}
      });
      ctx.handle(confirm, 'onclick', ()=>{
        if(!originalRows)return;confirm.disabled=true;
        try{
          const result=ctx.srImportCommit(originalRows,context,fileName);dialog.close();
          Object.assign(ctx.supplierRelationState,{selectedSupplier:result.supplier,query:'',cooperation:'all',settlementFilter:'',startDate:'',endDate:'',datePreset:'all',tab:'overview',recordType:'all'});
          ctx.searchInput.value='';ctx.searchTerm='';ctx.renderSupplierRelationView();
          ctx.showToast(`已导入 ${result.count} 行，跳过 ${result.duplicates} 行重复记录。`);
        }catch(problem){error(problem.message || '保存失败，数据未导入，请重试。');confirm.disabled=false;}
      });
      dialog.append(body.querySelector('.sri-footer'));
      dialog.showModal();
    };

ctx.supplierAgreementCanManage = function supplierAgreementCanManage() {
      return ['buyer','leader','manager'].includes(ctx.selectedRole) && !ctx.isConsolidatedAccountView();
    };

ctx.renderSupplierRelationDateControls = function renderSupplierRelationDateControls() {
      const preset = ctx.supplierRelationState.datePreset || 'all';
      return `<div class="sr-date-area">
        <div class="sr-date-presets" aria-label="快捷日期">${[['all','全部时间'],['month','本月'],['quarter','近90天']].map(([key,label])=>
          `<button type="button" class="sr-chip ${preset===key?'active':''}" aria-pressed="${preset===key}" data-sr-date-preset="${key}">${label}</button>`).join('')}</div>
        <div class="supplier-relation-date-controls">
          <label>开始日期<input type="date" aria-label="开始日期" value="${ctx.escapeHtml(ctx.supplierRelationState.startDate)}" data-supplier-relation-date="start"></label>
          <span class="sr-date-separator" aria-hidden="true">—</span>
          <label>结束日期<input type="date" aria-label="结束日期" value="${ctx.escapeHtml(ctx.supplierRelationState.endDate)}" data-supplier-relation-date="end"></label>
        </div></div>`;
    };

ctx.supplierRelationRangeText = function supplierRelationRangeText() {
      const { start, end } = ctx.supplierRelationDateRange();
      if (start && end) return `${start} 至 ${end}`;
      if (start) return `${start} 以后`;
      if (end) return `${end} 以前`;
      return "全部时间";
    };
}
