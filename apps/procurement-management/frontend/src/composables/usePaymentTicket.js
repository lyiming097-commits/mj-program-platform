import { formatDecimal } from '../domain/stock-quantity.js';
import { compareMoney, sumMoney, moneyText } from '../domain/money.js';
import { computed, reactive, ref, watch, onMounted, onBeforeUnmount } from 'vue';
import { paymentSeed, money } from '../domain/settlement-v3.js';
import { distributePaymentAmount, paymentCents, centsText, paymentTicketColumns } from '../domain/payment-ticket.js';
import { apiFetchRaw } from '../api.js';
import { headerMap } from '../data/server/purchases.js';
import { renderContract, contractPdf } from '../domain/contract-document.js';
import { API } from '../data/server/common.js';

const sumAmounts = rows => centsText(rows.reduce((sum, row) => {
  try { return sum + paymentCents(row.amount || '0'); } catch { return sum; }
}, 0n));

export function usePaymentTicket(props, emit) {
  const defaults = paymentSeed(props.ws.account === 'all' ? '' : props.ws.account);
  const payload = props.seed?.payload || {};
  const form = reactive({ ...defaults, ...Object.fromEntries(Object.entries(payload).filter(([key]) => Object.hasOwn(defaults, key) || key === 'resubmissionOf')) });
  form.exchangeRate = formatDecimal(form.exchangeRate, String(form.exchangeRate ?? ''));
  // An old draft must explicitly choose a supported type before it is saved again.
  if (form.scenario === 'staged') form.scenario = '';
  form.paymentFormVersion = 1;
  form.submissionMaterials = Object.fromEntries(Object.entries(defaults.submissionMaterials).map(([key, value]) => [key, payload.submissionMaterials?.[key] ?? value]));
  form.attachmentDraftId = null;
  if (!payload.submissionMaterials) form.submissionMaterials.evidenceTypes = form.invoiceRequiredLater ? [] : ['invoice'];
  const rows = ref([]), amountError = ref(''), error = ref(''), busy = ref(false), baseline = ref(''), preview = ref(null);
  const draftId = ref(props.seed?.draftId || ''), draftVersion = ref(props.seed?.version), files = ref([]);
  const screen = ref('form'), confirmationMode = ref('submit'), sourcePicker = ref(false), selectedSource = ref('');
  const category = ref(props.seed?.kind === 'expense' ? 'expense' : props.seed?.kind === 'reimbursement' ? 'reimbursement' : 'supplier');
  const sourceOptions = new Map(), partyOptions = new Map(), sources = reactive(new Map());
  const selectedProducts = ref([]), candidateDetail = ref(null), lineFilters = reactive({});
  const supported = computed(() => props.ws.state.server?.access?.features?.paymentFormPrototype === true && props.ws.state.server?.access?.features?.moneyPrecision6 === true);
  const ledgers = computed(() => (props.ws.state.server?.ledgers || []).map(row => ({ value: row.id, label: row.name })));
  const people = computed(() => props.ws.metadata.people.map(row => ({ value: row.userId, label: row.name })));
  const supervisors = computed(() => props.ws.metadata.people.filter(row => row.userId !== props.ws.state.context.userId && row.roles?.some(role => ['admin', 'supervisor'].includes(role))).map(row => ({ value: row.userId, label: row.name })));
  const accounts = kind => props.ws.metadata.accounts.filter(row => row.kind === kind && row.enabled && (!form.ledgerId || !row.ledgerId || row.ledgerId === form.ledgerId));
  const subjects = computed(() => accounts('current').map(row => ({ value: row.code, label: `${row.code} ${row.name}` })));
  const cashAccounts = computed(() => accounts('cash').map(row => ({ value: row.id, label: `${row.code} ${row.name}` })));
  const prepay = computed(() => form.scenario === 'prepay');
  const title = computed(() => prepay.value ? '预付单' : '付款单');
  const total = computed(() => sumAmounts(rows.value)), amountInput = ref('0.000000');
  watch(total, value => { amountInput.value = value; });
  watch(() => form.invoiceRequiredLater, later => {
    form.submissionMaterials.evidenceTypes = later ? form.submissionMaterials.evidenceTypes.filter(value => value !== 'invoice') : [...new Set([...form.submissionMaterials.evidenceTypes, 'invoice'])];
  });
  const discountTotal = computed(() => sumAmounts(rows.value.map(row => ({ amount: row.discount }))));
  const quantityTotal = computed(() => rows.value.reduce((sum, row) => sum + Number(row.settlementQuantity || 0), 0));
  const ticketColumns = paymentTicketColumns;
  const visibleRows = computed(() => rows.value.map((row, index) => ({ row, index })).filter(({ row, index }) => ticketColumns.every(([key]) => !lineFilters[key] || String(key === 'index' ? index + 1 : key === 'baseAmount' ? row.amount : key === 'baseDiscount' ? row.discount : row[key] || '').toLowerCase().includes(String(lineFilters[key]).toLowerCase()))));
  const snapshot = () => JSON.stringify({ form, rows: rows.value.map(({ evidence, ...row }) => row), files: files.value.map(({ file, ...value }) => ({ ...value, filename: file?.name || value.filename })) });
  const dirty = computed(() => snapshot() !== baseline.value);
  watch(dirty, value => emit('dirty-change', value), { immediate: true });
  watch(busy, value => emit('busy-change', value), { flush: 'sync' });
  watch(() => JSON.stringify([form, rows.value, files.value.map(row => row.id || row.key)]), () => { preview.value = null; });
  let disposed = false, detailSerial = 0;
  const sourceType = computed(() => category.value === 'expense' ? 'expense' : category.value === 'reimbursement' ? 'reimbursement' : 'goods');
  const materials = computed(() => [...sources.values()].filter(data => rows.value.some(row => row.sourceId === data.source.id)).map(data => data.materials).filter(Boolean));
  const available = computed(() => sumMoney([...sources.values()].filter(data => rows.value.some(row => row.sourceId === data.source.id)).map(data=>data.source.available||'0')));
  function clearLineFilters() { Object.keys(lineFilters).forEach(key => delete lineFilters[key]); }
  function close() { if (busy.value) return; if (props.requestLeave) props.requestLeave(() => emit('close'), { dirty: dirty.value, discard: () => emit('close') }); else emit('close'); }
  function replaceSources(action) { if (busy.value) return; if (rows.value.length && props.requestLeave) props.requestLeave(action, { dirty: true, discard: action }); else action(); }
  function changeCategory(value) {
    replaceSources(() => { category.value = value; rows.value = []; sources.clear(); form.payeeName = ''; form.accountingUnit = ''; form.supplierName = ''; form.bankName = ''; form.bankAccount = ''; selectedSource.value = ''; candidateDetail.value = null; });
  }
  function changeParty(value) {
    if (value === form.payeeName) return;
    replaceSources(() => { const party = partyOptions.get(value); rows.value = []; sources.clear(); form.payeeName = value; form.accountingUnit = value; form.supplierName = value; form.bankName = party?.bank || ''; form.bankAccount = party?.account || ''; selectedSource.value = ''; candidateDetail.value = null; });
  }
  function changeLedger(value) {
    if (props.ws.fixedLedgerId && value !== props.ws.fixedLedgerId) { error.value = '节点办理必须使用当前任务的公司账套'; return; }
    if (value === form.ledgerId) return;
    if (draftId.value) { error.value = '已保存草稿的公司账套不可更改，请另建申请'; return; }
    if (!form.ledgerId && rows.value.every(row => row.sourceKind === 'non_order')) { form.ledgerId = value; form.suggestedCashAccountId = null; return; }
    replaceSources(() => { form.ledgerId = value; rows.value = []; sources.clear(); form.suggestedCashAccountId = null; selectedSource.value = ''; candidateDetail.value = null; });
  }
  async function fetchParties({ q = '', page = 1, pageSize = 50 } = {}) {
    if (!supported.value) throw new Error('付款表单配套后端尚未上线，请等待更新');
    const result = await props.ws.gateway.get('payment-parties', { ledgerId: form.ledgerId, category: ['non_order','reimbursement'].includes(form.kind) ? 'non_order' : category.value, search: q, page, pageSize });
    result.items.forEach(row => partyOptions.set(row.name, row));
    return { ...result, items: result.items.map(row => ({ value: row.name, label: [row.code, row.name].filter(Boolean).join(' · ') })) };
  }
  async function fetchSources({ q = '', page = 1, pageSize = 50 } = {}) {
    const params = { ...(form.ledgerId ? { ledgerId: form.ledgerId } : {}), search: q, page, pageSize, showAll: '1', sourceType: sourceType.value, ...(form.payeeName ? { payee: form.payeeName } : {}), headerFilters: category.value === 'outsource' ? JSON.stringify({ origin: '委外合同' }) : category.value === 'supplier' ? JSON.stringify({ origin: '采购合同' }) : '{}' };
    const result = await (sourceType.value === 'reimbursement' ? props.ws.gateway.get('advances', params) : props.ws.gateway.page(sourceType.value === 'expense' ? 'expenses' : 'sources', params));
    result.items.forEach(row => sourceOptions.set(row.id, row));
    return { ...result, items: result.items.map(row => ({ value: row.id, label: `${row.number} · ${row.ledgerName || ''} · ${row.payeeName || row.supplierName || ''} · 可申请 ${money(row.available)}` })) };
  }
  async function loadCandidate(id) {
    selectedSource.value = id; candidateDetail.value = null; selectedProducts.value = [];
    if (!id) return;
    const serial = ++detailSerial; busy.value = true; error.value = '';
    try {
      const data = (await props.ws.gateway.source(sourceType.value, id)).item;
      if (disposed || serial !== detailSerial) return;
      candidateDetail.value = data;
      selectedProducts.value = (data.products || []).filter(row => row.taskProductId).map(row => row.taskProductId);
    } catch (cause) { if (!disposed && serial === detailSerial) error.value = cause.message; }
    finally { if (!disposed && serial === detailSerial) busy.value = false; }
  }
  async function addSource(row, type = sourceType.value, data = null, productIds = null) {
    if (!row) return;
    busy.value = true; error.value = '';
    try {
      const ledger = row.ledgerId;
      if (!ledger || ledger === 'all') throw new Error('来源公司账套信息不完整，请刷新核对');
      if (form.ledgerId && form.ledgerId !== ledger) throw new Error('一次制单只能选择同一公司账套');
      type = row.sourceType || type;
      data ||= (await props.ws.gateway.source(type, row.id)).item;
      if (disposed) return;
      const source = data.source;
      if (rows.value.length && form.payeeName && (source.payeeName || source.employeeName || source.supplierName) !== form.payeeName) throw new Error('请选择同一核算单位的付款来源');
      if (rows.value.length && (form.kind === 'reimbursement') !== (type === 'reimbursement')) throw new Error('垫付报销与对外付款须分别制作');
      form.ledgerId = ledger; sources.set(row.id, data);
      if (!rows.value.length) {
        form.kind = type; category.value = type === 'expense' ? 'expense' : type === 'reimbursement' ? 'reimbursement' : source.kind === 'outsource' ? 'outsource' : 'supplier';
        if (!props.seed?.payload && type === 'goods') form.scenario = compareMoney(source.qualified || '0','0') === 0 && compareMoney(source.paid || '0','0') === 0 && (compareMoney(source.policy?.prepayAmount || '0','0') > 0 || Number(source.policy?.prepayPercent || 0) > 0) ? 'prepay' : 'payable';
        form.accountingSubject = type === 'reimbursement' ? '2241' : prepay.value ? '1123' : '2202';
        form.accountingUnit = source.supplierName || source.issuerName || source.payeeName || '';
        form.supplierName = source.supplierName || source.issuerName || source.payeeName || source.employeeName || '';
        form.payeeName = source.payeeName || source.employeeName || form.supplierName;
        form.bankName = source.bankName || ''; form.bankAccount = source.bankAccount || '';
      }
      const products = (data.products || []).filter(product => product.taskProductId && (!productIds || productIds.includes(product.taskProductId)));
      if (productIds && data.products?.some(product => product.taskProductId) && !products.length) throw new Error('请至少选择一个来源产品');
      const entries = (products.length ? products : [{}]).filter(product => !rows.value.some(line => line.sourceId === row.id && (line.taskProductId || '') === (product.taskProductId || '')));
      const existing = rows.value.filter(line => line.sourceId === row.id);
      const amounts = entries.length ? distributePaymentAmount(compareMoney(source.available || '0','0') > 0 ? source.available : '0.000001', entries.map(product => ({ amount: product.amount || '0' }))) : [];
      if (!form.submissionMaterials.warehouseNo) form.submissionMaterials.warehouseNo = (data.materials?.receipts || []).map(row => row.documentNumber).filter(Boolean).filter((value,index,all) => all.indexOf(value) === index).join('、').slice(0,255);
      entries.forEach((product, index) => {
        if (rows.value.some(line => line.sourceId === row.id && (line.taskProductId || '') === (product.taskProductId || ''))) return;
        rows.value.push({ key: crypto.randomUUID(), sourceId: row.id, sourceKind: type, sourceNumber: source.number, orderKind: source.kind,
          ledgerId: ledger, payeeName: form.payeeName, expectedVersion: Number(source.version),
          purchaseOrderId: type === 'goods' ? row.id : undefined, expenseId: type === 'expense' ? row.id : undefined, employeeAdvanceId: type === 'reimbursement' ? row.id : undefined,
          purchaseAllocationId: product.id, taskProductId: product.taskProductId, subject: product.productName || source.category || source.number,
          taskNumber: product.taskNumber || '', contractNumber: source.contractNumber || '', productName: product.productName || '', itemCode: product.itemCode || '', unit: product.unit || '', settlementQuantity: formatDecimal(product.quantity, null),
          amount: !existing.length && compareMoney(source.available || '0','0') > 0 ? amounts[index] : '0.000000', discount: '0.000000', currentAccount: form.accountingSubject,
          invoiceAllocationId: '', evidence: data.invoices || [], terms: source.settlementText || '' });
      });
      selectedSource.value = ''; candidateDetail.value = null; sourcePicker.value = false;
    } catch (cause) { error.value = cause.message || '来源读取失败'; }
    finally { if (!disposed) busy.value = false; }
  }
  function addCandidate() { return addSource(sourceOptions.get(selectedSource.value), sourceType.value, candidateDetail.value, selectedProducts.value); }
  function independent() { form.kind = 'non_order'; form.accountingSubject = '2241'; rows.value.push({ key: crypto.randomUUID(), sourceId: 'non_order', sourceKind: 'non_order', subject: '', amount: '', discount: '0.000000', currentAccount: '2241', evidence: [] }); sourcePicker.value = false; }
  function updateAmount(value) { amountInput.value = value; preview.value = null; try { const amounts = distributePaymentAmount(value, rows.value); rows.value.forEach((row, index) => { row.amount = amounts[index]; }); amountError.value = ''; error.value = ''; } catch (cause) { amountError.value = cause.message; error.value = cause.message; } }
  function changeEvidence(value, checked) {
    if (value === 'invoice') { form.invoiceRequiredLater = !checked; form.submissionMaterials.evidenceTypes = checked ? ['invoice'] : []; }
    else form.submissionMaterials.evidenceTypes = checked ? [value] : [];
  }
  function selectFiles(event) { for (const file of event.target.files || []) files.value.push({ key: crypto.randomUUID(), file, filename: file.name, operationId: crypto.randomUUID(), id: null, error: '', version: null }); event.target.value = ''; }
  function removeFile(file) { files.value = files.value.filter(value => value !== file); }
  async function original(file, mode = 'preview', previewWindow = null) {
    const popup = mode === 'preview' ? previewWindow || window.open('about:blank', '_blank') : null;
    try {
      let blob = file.file;
      if (!blob) { const response = await apiFetchRaw(`${API}/attachments/${file.id || file.attachmentId}?inline=1`); if (!response.ok) throw new Error('材料读取失败，请核对权限后重试'); blob = await response.blob(); }
      const url = URL.createObjectURL(blob);
      if (mode === 'download') { const anchor = document.createElement('a'); anchor.href = url; anchor.download = file.filename; anchor.click(); }
      else if (popup) popup.location.href = url;
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (cause) { popup?.close(); error.value = cause.message; }
  }
  async function contractMaterial(contract, mode = 'preview') {
    const popup = mode === 'preview' ? window.open('about:blank', '_blank') : null;
    busy.value = true; error.value = '';
    try {
      const header = contract.headerSnapshot?.header || {};
      const data = { ...Object.fromEntries(Object.entries(headerMap).map(([key, field]) => [key, header[field] || ''])),
        contractNumber: contract.number, buyerCompany: header.buyerSubject || '', supplier: header.supplierSnapshot?.name || '',
        server: { header, lines: contract.linesSnapshot } };
      const file = await contractPdf(await renderContract(data));
      await original({ file, filename: `${contract.number || '采购合同'}.pdf` }, mode, popup);
    } catch (cause) { popup?.close(); error.value = cause.message; }
    finally { busy.value = false; }
  }
  function receiptMaterial(receipt) {
    return original({ file: new Blob([JSON.stringify(receipt,null,2)],{type:'application/json'}), filename:`仓储回执-${receipt.documentNumber||receipt.externalId||receipt.id}.json` }, 'download');
  }
  function bodies() {
    if (!form.ledgerId || form.ledgerId === 'all') throw new Error('请选择公司账套');
    if (!['payable', 'prepay'].includes(form.scenario)) throw new Error('请选择应付货款或预付货款');
    if (!rows.value.length) throw new Error('请添加付款来源或独立款项明细');
    if (amountError.value) throw new Error(amountError.value);
    rows.value.forEach(row => paymentCents(row.amount));
    const grouped = new Map();
    rows.value.forEach(row => { if (!grouped.has(row.sourceId)) grouped.set(row.sourceId, []); grouped.get(row.sourceId).push(row); });
    const materials = { evidenceTypes: form.submissionMaterials.evidenceTypes, warehouseNo: form.submissionMaterials.warehouseNo, acceptanceInfo: form.submissionMaterials.acceptanceInfo, attachmentIds: files.value.filter(row => row.id).map(row => row.id) };
    return [...grouped.values()].map(items => {
      const lines = items.map(row => Object.fromEntries(['purchaseOrderId', 'expenseId', 'employeeAdvanceId', 'purchaseAllocationId', 'taskProductId', 'settlementQuantity', 'expectedVersion', 'subject', 'amount', 'discount', 'currentAccount'].filter(key => row[key] != null && row[key] !== '').map(key => [key, ['amount','discount','settlementQuantity'].includes(key) ? String(row[key]) : row[key]])));
      const invoiceUsages = form.invoiceRequiredLater ? [] : items.flatMap((row, index) => row.invoiceAllocationId ? [{ [row.sourceKind === 'non_order' ? 'invoiceId' : 'invoiceAllocationId']: row.invoiceAllocationId, requestLineNo: index + 1, amount: String(row.amount) }] : []);
      return { ...form, submissionMaterials: materials, attachmentDraftId: draftId.value || null, ...(items[0].sourceKind === 'goods' ? { settlementText: items[0].terms || '' } : {}), kind: items[0].sourceKind, documentType: prepay.value ? 'prepay' : 'payment', amount: sumAmounts(items), lines, invoiceUsages };
    });
  }
  let commandId = crypto.randomUUID(), commandSignature = '';
  function command(payload) { const signature = JSON.stringify(payload); if (commandSignature && signature !== commandSignature) commandId = crypto.randomUUID(); commandSignature = signature; return { ...payload, operationId: commandId }; }
  async function persistDraft() {
    const requests = bodies(); let offset = 0;
    const invoiceUsages = requests.flatMap(request => { const values = request.invoiceUsages.map(value => ({ ...value, requestLineNo: value.requestLineNo + offset })); offset += request.lines.length; return values; });
    const body = command({ ...requests[0], lines: requests.flatMap(row => row.lines), amount: total.value, invoiceUsages,
      ...(draftId.value ? { expectedVersion: Number(draftVersion.value) } : {}) });
    if (!draftId.value || !files.value.some(row => !row.id && row.version)) {
      const result = draftId.value ? await props.ws.gateway.put(`drafts/${draftId.value}`, body, draftVersion.value) : await props.ws.gateway.post('drafts', body);
      draftId.value = result.item.id; draftVersion.value = result.item.version;
    }
    for (const file of files.value.filter(row => !row.id)) {
      try {
        file.version ||= draftVersion.value;
        const result = await props.ws.gateway.upload('payment-draft', draftId.value, file.file, file.version, file.operationId);
        file.id = result.item.id; file.error = '';
        // Upload increments the locked draft once. Do not rebase on unrelated concurrent edits.
        draftVersion.value = Number(file.version) + 1;
      } catch (cause) { file.error = cause.message; throw new Error(`草稿已保存；附件“${file.filename}”上传未完成，重试仅继续保存和上传。${cause.message}`); }
    }
    // Include newly uploaded IDs in the durable draft before any final submission.
    const finalRequests = bodies(); let finalOffset = 0;
    const finalUsages = finalRequests.flatMap(request => { const values = request.invoiceUsages.map(value => ({ ...value, requestLineNo: value.requestLineNo + finalOffset })); finalOffset += request.lines.length; return values; });
    const result2 = await props.ws.gateway.put(`drafts/${draftId.value}`, command({ ...finalRequests[0], lines: finalRequests.flatMap(row => row.lines), amount: total.value, invoiceUsages: finalUsages, expectedVersion: Number(draftVersion.value) }), draftVersion.value);
    draftVersion.value = result2.item.version;
    return result2.item;
  }
  function openConfirmation(mode = 'submit') {
    if (busy.value) return;
    if (mode !== 'draft' && !form.purpose.trim()) { error.value = '请填写付款摘要'; return; }
    error.value = ''; confirmationMode.value = mode; screen.value = 'confirm'; preview.value = null;
  }
  async function save(mode) {
    if (busy.value) return;
    if (!supported.value) { error.value = '付款表单配套后端尚未上线，请等待更新'; return; }
    if (mode !== 'draft' && !form.purpose.trim()) { error.value = '请填写付款摘要'; return; }
    if (mode === 'draft' && !form.ledgerId) { openConfirmation('draft'); return; }
    busy.value = true; error.value = '';
    try {
      if (mode === 'draft') { const result = await persistDraft(); baseline.value = snapshot(); emit('saved', result); emit('close'); }
      else if (mode === 'preview') {
        if (!form.supervisorUserId) throw new Error('请选择审核主管；无人可选时请保存草稿');
        if (!form.suggestedCashAccountId) throw new Error('请选择现金类科目；未维护时请保存草稿');
        if (files.value.length || draftId.value) await persistDraft();
        preview.value = (await props.ws.gateway.post('requests/group-preview', { ledgerId: form.ledgerId, requests: bodies() })).item;
      } else {
        if (!preview.value) throw new Error('请先核对单据分组');
        if (files.value.some(row => !row.id)) throw new Error('附件尚未全部上传，请重新核对单据');
        const result = await props.ws.gateway.post('requests/batch', command({ ledgerId: form.ledgerId, requests: bodies(), previewToken: preview.value.previewToken, ...(draftId.value ? { draftId: draftId.value, draftVersion: Number(draftVersion.value) } : {}) }));
        baseline.value = snapshot(); emit('saved', result.item); emit('close');
      }
    } catch (cause) { error.value = cause.message || '保存失败，输入已保留'; }
    finally { if (!disposed) busy.value = false; }
  }
  async function fetchIndependentInvoices({ q = '', page = 1, pageSize = 50 } = {}) {
    if (!form.ledgerId || !form.payeeName) return [];
    const result = await props.ws.gateway.page('invoices', { ledgerId: form.ledgerId, issuer: form.payeeName, search: q, page, pageSize });
    return { ...result, items: result.items.filter(row => row.originalComplete && row.currency === 'CNY' && row.faceStatus === 'valid' && !['void', 'rejected'].includes(row.status) && Number(row.allocationAvailable) > 0).map(row => ({ value: row.id, label: `${row.invoiceNumber} · 可用 ${money(row.allocationAvailable)}` })) };
  }
  onMounted(async () => {
    baseline.value = snapshot();
    if (props.seed?.source) await addSource(props.seed.source, props.seed.kind || 'goods');
    for (const source of props.seed?.sources || []) await addSource(source, source.sourceType || props.seed.kind || 'goods');
    if (props.seed?.payload) {
      busy.value = true;
      try {
        for (const line of payload.lines || []) {
          const id = line.purchaseOrderId || line.expenseId || line.employeeAdvanceId;
          if (id && !sources.has(id)) sources.set(id, (await props.ws.gateway.source(line.purchaseOrderId ? 'goods' : line.expenseId ? 'expense' : 'reimbursement', id)).item);
        }
        rows.value = (payload.lines || []).map((line, index) => {
          const id = line.purchaseOrderId || line.expenseId || line.employeeAdvanceId || 'non_order', data = sources.get(id);
          const product = data?.products?.find(row => row.taskProductId === line.taskProductId);
          const usage = (payload.invoiceUsages || []).find(row => row.requestLineId === line.id || row.requestLineNo === index + 1);
          const normalized = value => {try{return moneyText(value||'0');}catch{return value;}};
          return { ...line, settlementQuantity:formatDecimal(line.settlementQuantity, null), amount:normalized(line.amount), discount:normalized(line.discount), key: crypto.randomUUID(), sourceId: id, sourceKind: line.purchaseOrderId ? 'goods' : line.expenseId ? 'expense' : line.employeeAdvanceId ? 'reimbursement' : 'non_order', sourceNumber: data?.source?.number || '', contractNumber: data?.source?.contractNumber || '', taskNumber: product?.taskNumber || line.sourceSnapshot?.taskNumber || '', productName: product?.productName || line.sourceSnapshot?.product?.itemName || '', itemCode: product?.itemCode || line.sourceSnapshot?.product?.itemCode || '', expectedVersion: data?.source?.version || line.expectedVersion, evidence: data?.invoices || [], invoiceAllocationId: usage?.invoiceAllocationId || usage?.invoiceId || '', subject: line.subject || line.nonOrderSubject || '' };
        });
        category.value = form.kind === 'expense' ? 'expense' : form.kind === 'reimbursement' ? 'reimbursement' : [...sources.values()].some(data => data.source.kind === 'outsource') ? 'outsource' : 'supplier';
        const restored = [];
        if (form.resubmissionOf) restored.push(...((await props.ws.gateway.files('payment', form.resubmissionOf)).items || []));
        if (draftId.value) restored.push(...((await props.ws.gateway.files('payment-draft', draftId.value)).items || []));
        const ids = payload.submissionMaterials?.attachmentIds;
        files.value = [...new Map(restored.filter(row => !ids || ids.includes(row.id)).map(row => [row.id, { ...row, key: row.id }])).values()];
      } catch (cause) { error.value = cause.message; } finally { busy.value = false; }
    }
    baseline.value = snapshot();
    if (payload.scenario === 'staged') error.value = '分期付款已移除，请重新选择应付货款或预付货款';
  });
  onBeforeUnmount(() => { disposed = true; detailSerial++; });
  return { form, rows, error, busy, preview, draftId, files, screen, confirmationMode, sourcePicker, selectedSource, category,
    candidateDetail, selectedProducts, supported, ledgers, people, supervisors, subjects, cashAccounts, prepay, title, total, amountInput,
    discountTotal, quantityTotal, ticketColumns, visibleRows, materials, available, lineFilters,
    clearLineFilters, close, changeCategory, changeParty, changeLedger, fetchParties, fetchSources, loadCandidate,
    addCandidate, independent, updateAmount, changeEvidence, selectFiles, removeFile, original, contractMaterial, receiptMaterial, openConfirmation, save, fetchIndependentInvoices };
}
