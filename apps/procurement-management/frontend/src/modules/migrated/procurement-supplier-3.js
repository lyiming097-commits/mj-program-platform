// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.supplierRelationInboundRows = function supplierRelationInboundRows(supplier) {
      return ctx.supplierRelationCustomerOrders(supplier).flatMap(order=>{
        if(order.paymentRow){
          if(!order.paymentRow.warehouseNo && !order.paymentRow.arrivalAmount)return [];
          return [{type:'到货 / 入库',date:order.paymentRow.inboundDate || '',orderId:order.id,
            rowKeys:[order.id],no:order.paymentRow.warehouseNo || '入库单号未记录',content:order.name,
            amount:Number(order.paymentRow.arrivalAmount || 0),status:order.paymentRow.arrival}];
        }
        if(!['placed','arrival','inspect','warehouse','payment','invoice','expense','done'].includes(order.stage))return [];
        const warehouse=['warehouse','payment','invoice','expense','done'].includes(order.stage);
        return [{type:warehouse?'入库记录':'到货记录',date:ctx.supplierRelationOrderDate(order),orderId:order.id,
          no:warehouse?`RK-${order.id.slice(-6)}`:`ARR-${order.id.slice(-6)}`,content:`${order.items || order.name} · ${order.itemCount || ''}`,
          amount:ctx.supplierRelationInboundAmount(order),status:warehouse?'已入库':order.stageLabel || '执行中'}];
      }).filter(row=>ctx.supplierRelationDateInRange(row.date)).sort((a,b)=>String(b.date).localeCompare(String(a.date)));
    };

ctx.supplierRelationScopedInvoiceRows = function supplierRelationScopedInvoiceRows(supplier) {
      const paymentRows=ctx.ppAllRows();
      return ctx.fmScopedInvoices().filter(invoice=>invoice.supplier===supplier).map(invoice=>{
        const links=invoice.links || [],orderIds=[];
        links.forEach(link=>{
          if(link.kind==='expense')ctx.fmExpense(link.expenseId)?.allocations.forEach(item=>orderIds.push(item.orderId));
          else {const order=paymentRows.find(row=>row.rowKey===link.rowKey);if(order)orderIds.push(order.orderId);}
        });
        return {type:invoice.purpose==='expense'?'辅费进项发票':'采购进项发票',date:invoice.invoiceDate || invoice.createdAt || '',
          orderId:[...new Set(orderIds)].join('、'),rowKeys:links.map(link=>link.rowKey).filter(Boolean),
          no:invoice.invoiceNo || invoice.id,content:links.map(link=>`${ctx.fmLinkLabel(link)} ${ctx.formatPaymentAmount(link.amount)}`).join('；') || invoice.note || '待关联',
          amount:Number(invoice.totalAmount || 0),status:`${ctx.fmInvoiceStatus(invoice)} · ${ctx.fmInvoiceAudit(invoice)}`};
      });
    };

ctx.supplierRelationExpenseRows = function supplierRelationExpenseRows(supplier) {
      const rows = [];
      const seen = new Set();
      ctx.purchaseExpenseTasks.filter(ctx.purchaseExpenseTaskInCurrentAccount).forEach(task => {
        const allocations = task.allocations || [];
        const matchingAllocations = allocations.filter(item => (item.supplier || task.supplier) === supplier);
        if (matchingAllocations.length) {
          matchingAllocations.forEach(item => {
            ctx.supplierRelationPushUnique(rows, seen, {
              date: item.time || task.registeredAt || task.createdAt || "",
              category: item.category || task.category || "采购辅助费用",
              orderId: item.orderId || "",
              buyer: item.buyer || task.createdBy || "",
              amount: Number(item.amount || 0),
              note: task.note || "",
            }, `expense-allocation|${task.id}|${item.orderId || ""}|${item.time || ""}`);
          });
          return;
        }
        if (task.supplier === supplier) {
          ctx.supplierRelationPushUnique(rows, seen, {
            date: task.registeredAt || task.createdAt || "",
            category: task.category || "采购辅助费用",
            orderId: "",
            buyer: task.createdBy || "",
            amount: Number(task.amount || 0),
            note: task.note || "待分摊费用",
          }, `expense-task|${task.id}`);
        }
      });
      return rows.sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")));
    };

ctx.supplierRelationFollowUpRows = function supplierRelationFollowUpRows(supplier) {
      const rows = [];
      const seen = new Set();
      ctx.supplierRelationCustomerOrders(supplier).forEach(order => {
        (order.activity || []).forEach((activity, index) => {
          const date = ctx.supplierRelationDateText(activity[0]);
          ctx.supplierRelationPushUnique(rows, seen, {
            date,
            orderId: order.id,
            operator: activity[1] || "系统",
            content: activity[2] || "",
            status: /风险|等待|待/.test(activity[2] || "") ? "待跟进" : "已记录",
          }, `follow-up|${order.id}|${index}|${activity[0] || ""}`);
        });
      });
      return rows.sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")));
    };

ctx.srImportRecords = function srImportRecords(supplier) {
      return ctx.srImportVisible('records').filter(item=>item.supplier===supplier).map(item=>({...item,imported:true,
        group:ctx.srImportType(item.type)?.group || 'historical'}));
    };

ctx.srImportGuard = function srImportGuard(context) {
      if(!ctx.supplierAgreementCanManage())throw new Error('请以采购或管理角色在具体公司帐套中导入。');
      if(context.account!==ctx.selectedAccountSet||context.actor!==ctx.currentActorName()||context.role!==ctx.selectedRole)throw new Error('帐套或角色已切换，请重新打开导入窗口。');
    };

ctx.srImportStore = function srImportStore() {
      const raw=ctx.localStorage.getItem('mj-supplier-import-v1');
      if(!raw)return {version:1,suppliers:[],records:[],batches:[]};
      const data=JSON.parse(raw);
      if(data.version!==1 || !['suppliers','records','batches'].every(key=>Array.isArray(data[key])))throw new Error('导入数据读取失败，请保留浏览器数据后检查。');
      return data;
    };

ctx.supplierAgreementDialog = function supplierAgreementDialog(id,title,supplier) {
      const dialog=ctx.fmDialog(id,title,supplier);
      dialog.classList.add('sa-dialog');
      const before=ctx.document.activeElement;
      ctx.listen(dialog, 'close',()=>{if(before?.isConnected&&!ctx.document.querySelector('dialog[open]'))before.focus();},{once:true});
      return dialog;
    };

ctx.srImportFields = function srImportFields() {
      return [
        ['supplier','供应商',['供应商名称']],['type','往来类型',['类型']],['date','日期',['往来日期','单据日期']],['no','单号',['单据编号','单据号']],
        ['content','内容',['往来内容']],['amount','金额',['金额（元）']],['status','状态',[]],['buyer','采购员 / 记录人',['采购员','负责人','记录人']],
        ['settlement','结算方式',[]],['accountPeriod','账期',['账期（天）']],['paymentMethod','支付方式',[]],['contact','联系人',[]],['phone','联系电话',['电话']],['note','备注',[]]
      ];
    };

ctx.srImportXlsx = async function srImportXlsx(buffer) {
      const bytes=new Uint8Array(buffer),view=new DataView(buffer),entries=new Map();let end=-1,total=0;
      for(let i=bytes.length-22;i>=Math.max(0,bytes.length-65557);i--)if(view.getUint32(i,true)===0x06054b50){end=i;break;}
      if(end<0)throw new Error('Excel 文件无法读取，请另存为标准 .xlsx 文件。');
      if(view.getUint16(end+4,true)||view.getUint16(end+6,true))throw new Error('不支持分卷 Excel 文件。');
      const count=view.getUint16(end+10,true);let position=view.getUint32(end+16,true);
      if(count>2000)throw new Error('工作簿过大，请只保留需要导入的工作表。');
      for(let i=0;i<count;i++){
        if(view.getUint32(position,true)!==0x02014b50)throw new Error('Excel 文件目录损坏。');
        const flags=view.getUint16(position+8,true),method=view.getUint16(position+10,true),size=view.getUint32(position+20,true),unpacked=view.getUint32(position+24,true);
        const nameSize=view.getUint16(position+28,true),extra=view.getUint16(position+30,true),comment=view.getUint16(position+32,true);
        const name=new TextDecoder().decode(bytes.subarray(position+46,position+46+nameSize));
        if(flags&1)throw new Error('请先取消 Excel 文件密码保护。');
        total+=unpacked;if(total>40*1024*1024)throw new Error('工作簿内容过大，请拆分后导入。');
        entries.set(name,{method,size,unpacked,offset:view.getUint32(position+42,true)});position+=46+nameSize+extra+comment;
      }
      const read=async name=>{
        const entry=entries.get(name);if(!entry)return '';
        const offset=entry.offset,start=offset+30+view.getUint16(offset+26,true)+view.getUint16(offset+28,true);
        let data=bytes.subarray(start,start+entry.size);
        if(entry.method===8){
          const reader=new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader(),chunks=[];let length=0;
          while(true){const chunk=await reader.read();if(chunk.done)break;length+=chunk.value.length;
            if(length>entry.unpacked||length>40*1024*1024){await reader.cancel();throw new Error('Excel 解压内容过大。');}chunks.push(chunk.value);}
          data=new Uint8Array(length);let index=0;chunks.forEach(chunk=>{data.set(chunk,index);index+=chunk.length;});
        }else if(entry.method!==0)throw new Error('不支持该 Excel 压缩格式，请重新另存。');
        const doc=new DOMParser().parseFromString(new TextDecoder().decode(data),'application/xml');
        if(doc.getElementsByTagName('parsererror').length)throw new Error('Excel 工作表格式有误。');
        return doc;
      };
      const nodes=(doc,name)=>doc?[...doc.getElementsByTagNameNS('*',name)]:[];
      const workbook=await read('xl/workbook.xml'),relations=await read('xl/_rels/workbook.xml.rels');
      const sheet=nodes(workbook,'sheet').find(item=>item.getAttribute('state')!=='hidden');
      if(!sheet)throw new Error('工作簿没有可读取的工作表。');
      const relation=nodes(relations,'Relationship').find(item=>item.getAttribute('Id')===sheet.getAttributeNS('http://schemas.openxmlformats.org/officeDocument/2006/relationships','id'));
      const target=relation?.getAttribute('Target') || '';
      const pathParts=(target.startsWith('/')?target.slice(1):'xl/'+target).split('/'),clean=[];
      pathParts.forEach(part=>{if(part==='..')clean.pop();else if(part&&part!=='.')clean.push(part);});
      const doc=await read(clean.join('/'));if(!doc)throw new Error('找不到 Excel 工作表。');
      const strings=nodes(await read('xl/sharedStrings.xml'),'si').map(item=>nodes(item,'t').map(node=>node.textContent).join(''));
      const sheetRows=nodes(doc,'row');if(sheetRows.length>5001)throw new Error('单次最多导入 5000 行，请拆分工作表。');
      const rows=sheetRows.map((item,index)=>{const row=[];row.sourceLine=Number(item.getAttribute('r'))||index+1;nodes(item,'c').forEach(cell=>{
        const reference=cell.getAttribute('r') || '',letters=reference.match(/^[A-Z]+/)?.[0];
        let column=0;for(const letter of letters||'A')column=column*26+letter.charCodeAt(0)-64;
        if(column>200)throw new Error('工作表列数过多，请使用导入模板。');
        if(nodes(cell,'f').length)throw new Error(`第 ${row.sourceLine} 行含公式，请先复制并粘贴为值再导入。`);
        const type=cell.getAttribute('t'),value=nodes(cell,'v')[0]?.textContent || '';
        row[column-1]=type==='s'?strings[Number(value)] || '':type==='inlineStr'?nodes(cell,'t').map(node=>node.textContent).join(''):value;
      });return row;});
      return {rows,sheetName:sheet.getAttribute('name'),date1904:['1','true'].includes(nodes(workbook,'workbookPr')[0]?.getAttribute('date1904'))};
    };

ctx.srImportCsv = function srImportCsv(text) {
      const rows=[];let row=[],value='',quoted=false,closed=false;
      text=text.replace(/^\uFEFF/,'');
      const delimiter=text.split(/\r?\n/,1)[0].includes('\t')?'\t':',';
      const cell=()=>{row.push(value);value='';closed=false;};
      const line=()=>{cell();rows.push(row);row=[];if(rows.length>5001)throw new Error('单次最多导入 5000 行，请拆分文件。');};
      for(let i=0;i<text.length;i++){
        const char=text[i];
        if(quoted){if(char==='"'&&text[i+1]==='"'){value+='"';i++;}else if(char==='"'){quoted=false;closed=true;}else value+=char;}
        else if(char==='"'&&!value&&!closed)quoted=true;
        else if(char===delimiter)cell();
        else if(char==='\r'||char==='\n'){if(char==='\r'&&text[i+1]==='\n')i++;line();}
        else if(closed&&!/\s/.test(char))throw new Error('CSV 引号格式有误，请用 Excel 重新另存为 CSV。');
        else value+=char;
      }
      if(quoted)throw new Error('CSV 引号未闭合，请检查文件。');
      if(value||row.length||closed)line();
      return rows;
    };

ctx.srImportValidate = function srImportValidate(rows,context) {
      const populated=rows.map((cells,index)=>({cells,line:cells.sourceLine||index+1})).filter(row=>row.cells.some(cell=>String(cell??'').trim()));
      if(!populated.length)throw new Error('文件为空，请填写模板后重新选择。');
      if(populated.length>5001)throw new Error('单次最多导入 5000 行。');
      const headers=populated[0].cells.map(value=>String(value||'').replace(/^\uFEFF/,'').trim()),fields=ctx.srImportFields(),columns=new Map();
      headers.forEach((header,index)=>{const field=fields.find(item=>[item[1],...item[2]].includes(header));if(!field)return;
        if(columns.has(field[0]))throw new Error(`表头“${field[1]}”重复，请保留一列。`);columns.set(field[0],index);});
      if(!columns.has('supplier'))throw new Error('缺少“供应商”表头，请下载模板或使用供应商往来导出文件。');
      const store=ctx.srImportStore(),known=new Map(store.records.map(item=>[ctx.srImportKey(item),item])),native=ctx.srImportNativeKeys(),profiles=new Map();
      store.suppliers.forEach(item=>profiles.set(JSON.stringify([item.accountSetId,item.supplier]),{...item}));
      const profileFields=['buyer','settlement','accountPeriod','paymentMethod','contact','phone'],result=[];
      for(const row of populated.slice(1)){
        const data=Object.fromEntries(fields.map(([key])=>[key,String(row.cells[columns.get(key)]??'').trim()])),errors=[];
        const type=ctx.srImportType(data.type || '供应商档案');
        const record={...data,accountSetId:context.account,createdBy:context.actor,type:type?.label || data.type,date:ctx.srImportDate(data.date,context.date1904)};
        if(!data.supplier||/^(待定|待确定|待确认|待选择|未指定)(供应商)?$/.test(data.supplier))errors.push('请填写有效的供应商名称');
        if(Object.values(data).some(value=>value.length>2000))errors.push('单个字段不能超过 2000 字');
        if(data.supplier.length>150)errors.push('供应商名称不能超过 150 字');
        if(!type)errors.push('往来类型不支持，请参照模板说明');
        if(data.date&&record.date===null)errors.push('日期无效，请填写 YYYY-MM-DD');
        if(type&&type.group!=='profile'){
          if(!data.date)errors.push('历史往来须填写日期');
          if(!data.no)errors.push('历史往来须填写单号，用于检查重复');
          if(!data.content)errors.push('历史往来须填写内容');
          if(!data.amount&&['contracts','inbound','invoices','payments','expenses'].includes(type.group))errors.push('该类往来须填写金额');
        }
        if(data.amount){const raw=data.amount.replace(/[,，￥¥\s]/g,'');
          if(!/^-?\d+(\.\d{1,2})?$/.test(raw)||!Number.isFinite(Number(raw))||Math.abs(Number(raw))>999999999999)errors.push('金额须为最多两位小数的有效数字');
          else {record.amount=Number(raw);if(record.amount<0&&!['invoices','historical'].includes(type?.group))errors.push('该类往来金额不能为负数');}
        }else delete record.amount;
        const profileKey=JSON.stringify([context.account,data.supplier]),profile=profiles.get(profileKey),updates={};
        profileFields.forEach(key=>{if(data[key]){if(profile?.[key]&&profile[key]!==data[key])errors.push(`${fields.find(field=>field[0]===key)[1]}与已有资料不一致，请核对`);else if(!profile?.[key])updates[key]=data[key];}});
        if(type?.group==='profile'&&data.note&&profile?.note&&profile.note!==data.note)errors.push('备注与已有供应商资料不一致');
        if(type?.group==='profile'&&data.note&&!profile?.note)updates.note=data.note;
        let state=errors.length?'error':'ready',reason=errors.join('；');
        const key=ctx.srImportKey(record),old=known.get(key);
        if(state==='ready'&&type.group!=='profile'){
          if(native.has(key)){state='duplicate';reason='系统已有同供应商、同类型、同单号记录';}
          else if(old){const same=['date','content','amount','status','note'].every(field=>String(old[field]??'')===String(record[field]??''));
            state=same?'duplicate':'error';reason=same?'已导入或文件内重复':'同供应商、同类型、同单号的内容有变化，请核对原记录';}
        }else if(state==='ready'&&profile&&!Object.keys(updates).length){state='duplicate';reason='供应商资料已存在';}
        if(state==='ready'){
          profiles.set(profileKey,{...(profile||{}),...updates,accountSetId:context.account,supplier:data.supplier,createdBy:context.actor});
          if(type.group!=='profile')known.set(key,record);
        }
        result.push({line:row.line,record,original:data,state,reason,profileUpdates:updates});
      }
      if(!result.length)throw new Error('模板只有表头，请先填写供应商或历史往来数据。');
      return result;
    };

ctx.srImportCommit = function srImportCommit(rows,context,fileName) {
      ctx.srImportGuard(context);
      const checked=ctx.srImportValidate(rows,context);
      if(checked.some(item=>item.state==='error'))throw new Error('请先修正错误行，再重新选择文件。');
      const ready=checked.filter(item=>item.state==='ready');if(!ready.length)throw new Error('没有可导入的新记录。');
      const store=ctx.srImportStore(),batchId=crypto.randomUUID(),stamp=ctx.currentTimeText(),supplierChanges=[];
      for(const item of ready){
        const record=item.record;let profile=store.suppliers.find(value=>value.accountSetId===context.account&&value.supplier===record.supplier);
        if(!supplierChanges.some(value=>value.supplier===record.supplier))supplierChanges.push({supplier:record.supplier,before:profile?structuredClone(profile):null});
        if(!profile){profile={id:crypto.randomUUID(),accountSetId:context.account,supplier:record.supplier,createdBy:context.actor,createdAt:stamp};store.suppliers.push(profile);}
        if(Object.keys(item.profileUpdates).length)Object.assign(profile,item.profileUpdates);
        if(item.record.type==='供应商档案' || Object.keys(item.profileUpdates).length || !profile.lastBatchId)profile.lastBatchId=batchId;
        if(record.type!=='供应商档案')store.records.push({...record,buyer:record.buyer || profile.buyer || '',id:crypto.randomUUID(),batchId,importedAt:stamp,fileName});
      }
      const batch={id:batchId,accountSetId:context.account,by:context.actor,at:stamp,fileName,count:ready.length,supplierChanges};
      store.batches.push(batch);
      ctx.localStorage.setItem('mj-supplier-import-v1',JSON.stringify(store));
      return {batch,count:ready.length,duplicates:checked.length-ready.length,supplier:ready[0].record.supplier};
    };

ctx.supplierRelationDateRange = function supplierRelationDateRange() {
      const start = ctx.supplierRelationDateText(ctx.supplierRelationState.startDate);
      const end = ctx.supplierRelationDateText(ctx.supplierRelationState.endDate);
      if (start && end && start > end) return { start: end, end: start };
      return { start, end };
    };

ctx.initializeSupplierAgreements = function initializeSupplierAgreements() {
      try{ctx.initializeSupplierAgreements.state=ctx.supplierAgreementReadStore();ctx.initializeSupplierAgreements.loadError=false;}
      catch(error){ctx.initializeSupplierAgreements.state={version:1,agreements:[],settlements:[]};ctx.initializeSupplierAgreements.loadError=true;}
      ctx.listen(ctx.window, 'storage',event=>{
        if(event.key!=='mj-supplier-agreements-v1')return;
        try{ctx.initializeSupplierAgreements.state=ctx.supplierAgreementReadStore();ctx.initializeSupplierAgreements.loadError=false;}
        catch(error){ctx.initializeSupplierAgreements.loadError=true;}
        if(ctx.activeModule==='supplier')ctx.renderSupplierRelationView();
      });
    };

ctx.supplierAgreementConditionText = function supplierAgreementConditionText(item) {
      const product=item.productName?`${item.productName}${item.productCode?` · 编码 ${item.productCode}`:''}${item.productModel?`（${item.productModel}）`:''}`:'本供应商全部商品';
      return `${product} · ${item.metric==='quantity'?`累计采购满 ${item.threshold} ${item.unit}`:`累计采购满 ${ctx.formatPaymentAmount(item.threshold)}`}`;
    };

ctx.supplierRelationFinancialSummary = function supplierRelationFinancialSummary(ordersForSupplier) {
      return ordersForSupplier.reduce((summary, order) => {
        const financials = ctx.supplierRelationOrderFinancials(order);
        Object.entries(financials).forEach(([key, value]) => {
          summary[key] = Number(summary[key] || 0) + Number(value || 0);
        });
        return summary;
      }, {
        orderAmount: 0,
        arrivalDueAmount: 0,
        arrivalAmount: 0,
        returnAmount: 0,
        unreceivedAmount: 0,
        invoiceDueAmount: 0,
        invoiceIssuedAmount: 0,
        invoiceUnissuedAmount: 0,
        payableAmount: 0,
        paidAmount: 0,
        unpaidAmount: 0,
      });
    };

ctx.renderSupplierRelationOrderNodePanel = function renderSupplierRelationOrderNodePanel(order) {
      if (!order) return "";
      const currentIndex = ctx.currentProcurementNodeIndex(order);
      const selectedIndex = Number.isInteger(Number(ctx.supplierRelationState.nodeStageIndex))
        ? Number(ctx.supplierRelationState.nodeStageIndex)
        : currentIndex;
      const stageIndex = Math.max(0, Math.min(ctx.procurementNodes.length - 1, selectedIndex));
      const selectedNode = ctx.procurementNodes[stageIndex] || ctx.procurementNodes[currentIndex] || ctx.procurementNodes[0];
      const selectedNodeState = ctx.nodeState(order, stageIndex, currentIndex);
      return `
        <div class="supplier-relation-node-panel">
          <div class="supplier-relation-node-head">
            <div>
              <strong>${ctx.escapeHtml(order.id)} 节点图</strong>
              <span class="muted">点击上方节点可查看对应采购节点内容；节点内容沿用采购订单详情逻辑。</span>
            </div>
            <button class="secondary" type="button" data-supplier-relation-close-node>关闭节点图</button>
          </div>
          <div class="procurement-flow">
            <div class="procurement-flow-scroll">
              <div class="procurement-flow-track" role="tablist" aria-label="供应商往来采购节点">
                ${ctx.procurementNodes.map((node, index) => {
                  const state = ctx.nodeState(order, index, currentIndex);
                  const selected = index === stageIndex;
                  const connectorState = order.stage === "done" || index < currentIndex ? "done" : "";
                  return `
                    <div class="procurement-node-item">
                      <button
                        class="procurement-node-button ${state} ${selected ? "selected" : ""}"
                        type="button"
                        role="tab"
                        aria-selected="${selected}"
                        data-supplier-relation-node="${ctx.escapeHtml(order.id)}|${index}"
                        title="查看${ctx.escapeHtml(node.name)}">
                        <span class="procurement-node-meta">${ctx.escapeHtml(node.role)}</span>
                        <span class="procurement-node-badge">${ctx.nodeStatusLabel(state)}</span>
                        <span class="procurement-node-dot">${state === "done" ? "✓" : index + 1}</span>
                        <strong>${ctx.escapeHtml(node.name)}</strong>
                      </button>
                      ${index < ctx.procurementNodes.length - 1 ? `<span class="procurement-node-connector ${connectorState}" aria-hidden="true"></span>` : ""}
                    </div>
                  `;
                }).join("")}
              </div>
            </div>
            ${ctx.renderNodeContent(order, selectedNode, selectedNodeState)}
          </div>
        </div>
      `;
    };

ctx.renderSupplierFinanceDashboard = function renderSupplierFinanceDashboard(financials, options = {}) {
      const compact = Boolean(options.compact);
      const chipGridClass = compact ? "supplier-order-finance-grid" : "supplier-finance-chip-grid";
      const group = (title, chips, className = "") => compact
        ? chips.join("")
        : `
          <div class="supplier-finance-group ${ctx.escapeHtml(className)}">
            <div class="supplier-finance-group-title">${ctx.escapeHtml(title)}</div>
            <div class="supplier-finance-chip-grid">${chips.join("")}</div>
          </div>
        `;
      const content = [
        group("采购订单金额", [
          ctx.supplierFinanceChip("采购订单金额", financials.orderAmount, "order"),
        ]),
        group("到货情况", [
          ctx.supplierFinanceChip("采购应到货金额", financials.arrivalDueAmount, "arrival-due", "等于采购订单金额"),
          ctx.supplierFinanceChip("采购到货金额", financials.arrivalAmount, "arrival"),
          ctx.supplierFinanceChip("采购退货金额", financials.returnAmount, "return"),
          ctx.supplierFinanceChip("采购未到货金额", financials.unreceivedAmount, "unreceived", "应到货 - 到货金额 + 退货金额", true),
        ], "arrival-status"),
        group("开票情况", [
          ctx.supplierFinanceChip("采购应开票金额", financials.invoiceDueAmount, "invoice-due"),
          ctx.supplierFinanceChip("采购已开票金额", financials.invoiceIssuedAmount, "invoice-paid"),
          ctx.supplierFinanceChip("采购未开票金额", financials.invoiceUnissuedAmount, "invoice-unpaid", "应开票 - 已开票", true),
        ]),
        group("付款情况", [
          ctx.supplierFinanceChip("采购应付金额", financials.payableAmount, "payable"),
          ctx.supplierFinanceChip("采购已付款金额", financials.paidAmount, "paid"),
          ctx.supplierFinanceChip("采购未付款金额", financials.unpaidAmount, "unpaid", "应付 - 已付款", true),
        ]),
      ];
      return compact
        ? `<div class="${chipGridClass}">${content.join("")}</div>`
        : `<div class="supplier-finance-dashboard">${content.join("")}</div>`;
    };

ctx.renderSupplierOrderDetailModalBody = function renderSupplierOrderDetailModalBody(order) {
      const profile=ctx.supplierRelationSettlementProfile(order.supplier,[order],{useCustom:false});
      const rows=ctx.supplierRelationSubjectRowsForOrder(order);
      const subjects=[['采购合同 / 报价',rows.contractRows],['到货 / 入库',rows.inboundRows],['进项发票',rows.invoiceRows],['付款记录',rows.paymentRows],['采购辅费',rows.expenseRows],['采购跟进',rows.followUpRows]];
      const fields=[['采购单编号',order.contractNumber || order.id],['供应商',order.supplier],['采购员',order.buyer || '未指定'],['订单日期',ctx.supplierRelationOrderDate(order) || '未记录'],['计划到货',order.due || '未设置'],['结算方式',profile.settlement]];
      return `<div class="supplier-order-detail-modal-body sr-detail"><div class="supplier-order-detail-summary">${fields.map(([label,value])=>`<div class="detail-field"><label>${label}</label><strong>${ctx.escapeHtml(value)}</strong></div>`).join('')}</div>
        ${ctx.renderSupplierRelationMetrics([order])}
        <section class="sr-panel"><div class="sr-panel-head"><h3>采购商品明细</h3><span class="sr-muted">${ctx.escapeHtml(order.stageLabel || '执行中')}</span></div>${ctx.renderOrderLineTable(order)}</section>
        <details class="sr-panel sr-detail-finance"><summary>查看到货、开票与付款汇总</summary>${ctx.renderSupplierFinanceDashboard(ctx.supplierRelationOrderFinancials(order))}</details>
        <section class="sr-panel"><div class="sr-panel-head"><h3>关联往来单据</h3><span class="sr-muted">本订单全部历史记录</span></div><div class="sr-detail-records">${subjects.map(([title,records])=>
          `<details><summary>${title}<span>${records.length} 条</span></summary><div class="supplier-relation-table-wrap"><table class="sr-record-table"><thead><tr><th>日期</th><th>单据 / 内容</th><th>金额</th><th>状态</th></tr></thead><tbody>${records.map(row=>`<tr><td>${ctx.escapeHtml(ctx.supplierRelationDateText(row.date) || '未记录')}</td><td><strong>${ctx.escapeHtml(row.no || row.orderId || '—')}</strong><small>${ctx.escapeHtml(row.content || row.category || row.note || '—')}</small></td><td>${row.amount===undefined?'—':ctx.escapeHtml(ctx.formatPaymentAmount(row.amount))}</td><td>${ctx.escapeHtml(row.status || '已登记')}</td></tr>`).join('') || '<tr><td colspan="4" class="sr-empty">暂无记录</td></tr>'}</tbody></table></div></details>`).join('')}</div></section></div>`;
    };
}
