import { moneyInputText } from '../domain/money.js';
import { formatDecimal } from '../domain/stock-quantity.js';
import { createValidationGate } from '../validation/validation-gate.js';
import { preparationMaterialRules } from '../validation/preparation-rules.js';
import { serverFieldErrors } from '../domain/form-validation.js';
import { computed, ref, watch } from 'vue';
import { apiPost } from '../api.js';
import { API } from '../data/server/common.js';
import { useReservationPreparation } from './useReservationPreparation.js';
import { isProductionPlanSaved, productionExecution } from '../domain/production-preparation.js';
import { preparationMaterialLines } from '../domain/preparation-material-lines.js';
import { warehouseDispatchReason } from '../domain/warehouse-dispatch.js';
import { usePreparationSupplierRecommendations } from './usePreparationSupplierRecommendations.js';
import { preparationPurchaseReference } from '../data/server/preparation-refresh.js';
import { isStockPlanSaved } from '../domain/parts-stock.js';
import { useProductionPreparationContinuation } from './useProductionPreparationContinuation.js';
import { canUseBusiness } from '../domain/access.js';
import { useFinishedInboundRegistration } from './useFinishedInboundRegistration.js';
import { outsourcingStockPlan, isOutsourcePlanSaved } from '../domain/outsourcing-stock.js';
import { buildPreparationParts } from '../domain/preparation-parts.js';
import { useArrivedMaterialReservation } from './useArrivedMaterialReservation.js';
import { prePurchaseRegistrationReason } from '../domain/prepurchase.js';

const labels = { stock: '库存备料预留', finished: '成品采购登记', parts: '登记预采购', production: '车间生产登记', custom: '定制内容' };
const today = () => new Date().toLocaleDateString('sv-SE');
const partKey = part => JSON.stringify([part.itemId, part.sourceKey]);
const partInputs = part => Object.fromEntries(['selected', 'reserveQuantity', 'supplierProfileId', 'unitPrice', 'requiredDate', 'purchaserUserId'].map(key => [key, part[key]]));

export function useTaskFlowPreparation(props, emit) {
  const validation = createValidationGate();
  // Native footer retries validate before submit(), so restore the command scope here too.
  const validationPartIds = action => action?.partIds
    ?? ((committed.value || uncertain.value) ? continuation?.partIds : null);
  const validationApplies = (key, action) => {
    const match = /^parts\.(\d+)\./.exec(key);
    return !match || selectedParts(validationPartIds(action)).includes(draft.value.parts[Number(match[1])]);
  };
  const form = ref(null), draft = ref({}), busy = ref(false), error = ref(''), fieldErrors = ref({}), baseline = ref('');
  const fileList = ref([]), run = ref(null), committed = ref(null), inventory = ref(null);
  const reservation=useReservationPreparation(props,{form,draft,busy,error});
  const finishedInbound = computed(() => form.value?.stockPurpose === 'finished-inbound');
  const inbound = useFinishedInboundRegistration(props, { form, draft, baseline, busy, enabled: finishedInbound });
  const uncertain = computed(() => reservation.uncertain.value || inbound.uncertain.value);
  const supply = usePreparationSupplierRecommendations(props,form,draft);
  let uploaded = 0;
  let continuation = null;
  const stockPlanSaved = part => Boolean((form.value?.type === 'parts' || part.action === 'outsource') && isStockPlanSaved(part));
  const outsourcePlan = computed(() => outsourcingStockPlan(draft.value.parts || []));
  const productionPlanSaved = part => Boolean((form.value?.type === 'production') && (isProductionPlanSaved(part) || isOutsourcePlanSaved(part)));
  const materialForm = computed(() => form.value?.type === 'parts' || (form.value?.type === 'production'));
  const canSelectPart = part => !((form.value?.type === 'parts') && part.prePurchase)
    && !part.locked && !stockPlanSaved(part) && !productionPlanSaved(part) && (Number(part.quantity) > 0 || Number(part.reserveQuantity) > 0);
  const normalizePartSelection = part => {
    if (materialForm.value && !canSelectPart(part)) part.selected = false;
    return part;
  };
  const selectedParts = partIds => (draft.value.parts || []).filter(part => part.selected && canSelectPart(part)
    && (!partIds || partIds.includes(part.id)));
  const productionContinuation = useProductionPreparationContinuation(props, { form, draft, baseline, run, inventory, buildParts, selectedParts });
  const arrivedMaterials = useArrivedMaterialReservation(props, { form, draft, run, inventory, busy, error, fieldErrors, validation, reservation, continueParts });
  const preOutsourceBlockedReason = computed(() => (props.state.server?.access?.features?.preOutsourceMaking!==true
      ? '委外登记需要配套后端更新，当前暂不能提交。' : ''));
  const registrationReason = partIds => {
    const features = props.state.server?.access?.features || {};
    if (features.productionSchedulingRelease && !features.manualProductionIssueOnly
        && ['parts','production'].includes(form.value?.type) && form.value?.row.product.supply === 'make')
      return '移除自动下发需要配套后端更新，当前暂不能登记该自制产品。';
    if(form.value?.type==='parts')return prePurchaseRegistrationReason(props.state);
    if(form.value?.type==='production' && selectedParts(partIds).some(part=>part.action==='outsource')) {
      return preOutsourceBlockedReason.value;
    }
    return '';
  };
  const registrationBlockedReason = computed(() => registrationReason(
    committed.value || uncertain.value ? continuation?.partIds : null));
  watch(() => materialForm.value
    ? (draft.value.parts || []).filter(part => part.selected && !canSelectPart(part)) : [],
  parts => parts.forEach(normalizePartSelection));
  const materialSubmitReason = computed(() => {
    if (arrivedMaterials.pending.value) return '';
    if (form.value?.type === 'parts' && Object.keys(draft.value.componentSettings || {}).length)
      return '请先应用或清除未应用的组件设置。';
    if (!materialForm.value || form.value.registrationId || committed.value || reservation.uncertain.value || selectedParts().length) return '';
    if (form.value.type === 'production') return '请选择尚未登记或已修改的生产物料。';
    return draft.value.parts.some(part => part.selected && !part.locked)
      ? '所选库存计划已保存，内容未变化，无需重复保存。' : '请选择待办理零部件。';
  });
  const selectionApplies = computed(() => materialForm.value && !form.value.registrationId && !committed.value && !uncertain.value
    && !arrivedMaterials.pending.value && draft.value.parts.some(canSelectPart));
  const selectionMissing = computed(() => selectionApplies.value && !selectedParts().length
    && !Object.keys(draft.value.componentSettings || {}).length);
  const materialGroupKey = parts => `materialGroups.${parts[0]?.id || 'empty'}.parts`;
  const validationRules = action => {
    if (action?.groupParts) return [{ key: materialGroupKey(action.groupParts),
      value: action.groupParts.filter(part => part.selected && canSelectPart(part)), required: true,
      message: '请先勾选本组的待办理物料。' }];
    return [
      ...(selectionApplies.value ? [{ key:'parts', value:selectedParts(), required:true, message:materialSubmitReason.value }] : []),
      ...(!form.value?.registrationId && materialForm.value
        ? preparationMaterialRules(form.value.type,draft.value,selectedParts(validationPartIds(action)),outsourcePlan.value) : []),
    ];
  };
  const comparable = value => JSON.stringify(value);
  const dirty = computed(() => Boolean(form.value && (comparable(draft.value) !== comparable(JSON.parse(baseline.value || '{}')) || fileList.value.length || busy.value || uncertain.value)));
  watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
  watch(() => Boolean(form.value), value => emit('covered-change', value), { flush: 'sync' });
  const people = computed(() => (props.state.server.people.employees || []).map(row => ({ value: row.userId, label: row.name, searchText: [row.userId,row.pinyin,row.pinyinInitials].filter(Boolean).join(' ') })));
  const suppliers = computed(() => supply.options.value || props.state.server.profiles.filter(row => row.cooperationStatus !== '停止合作').map(row => ({ value: row.id, label: props.state.server.suppliers.find(item => item.id === row.supplierId)?.name || row.supplierId })));
  const registrations = computed(() => (props.detail.taskFlow.preparations || []).filter(row => row.taskProductId === form.value?.row.product.id && row.splitKey === (form.value?.row.splitKey || '')));
  const refs = computed(() => registrations.value.flatMap(row => row.executionRefs || []));
  const dispatchReason = purchaseId => warehouseDispatchReason(props.state, purchaseId);
  const finishedPurchaseId = computed(() => refs.value.find(row => row.type === 'purchase')?.lineId);
  const finishedDispatchReason = computed(() => dispatchReason(finishedPurchaseId.value));
  function partsDispatchFor(parts) {
    const candidates = parts.filter(part => part.purchaseId);
    const purchaseIds = [...new Set(candidates.map(part => part.purchaseId).filter(id => !dispatchReason(id)))];
    return { purchaseIds, reason: purchaseIds.length ? '' : candidates.length
      ? dispatchReason(candidates[0].purchaseId)
      : '当前没有已制作的采购单，请先制作采购单并完成审批下单。' };
  }
  const partsDispatch = computed(() => {
    const independent = (form.value?.type === 'parts');
    // Creation selection excludes existing orders. Dispatch keeps its own scope
    // of ordered, unpublished lines and still opens the existing confirmation.
    const candidates = (draft.value.parts || []).filter(part => independent ? part.purchaseId : part.selected);
    const purchaseIds = [...new Set(candidates.map(part => part.purchaseId).filter(id => id && !dispatchReason(id)))];
    return { purchaseIds, reason: purchaseIds.length ? '' : candidates.length
      ? dispatchReason(candidates.find(part => part.purchaseId)?.purchaseId)
      : independent ? '当前没有已制作的采购单，请先制作采购单并完成审批下单。'
      : '请先勾选需要下推的零部件。' };
  });
  const records = computed(() => registrations.value.map(row => ({ ...row, files: row.attachments || props.detail.taskFlow.records.purchase.find(record => record.id === row.nodeRecordId)?.attachments || [] })));
  const calls = computed(() => registrations.value.filter(row => row.action === 'stock').reduce((sum,row) => sum + Number(row.quantity),0));
  const purchaseHint = computed(() => supply.hint(draft.value));
  const purchaseFacts = computed(() => {
    const product = props.detail.taskFlow.products.find(row => row.id === form.value?.row.product.id);
    const target = form.value?.row.splitKey ? product?.executionTargets?.find(row => row.key === form.value.row.splitKey) : product;
    return target?.purchaseFacts?.[form.value?.type] || {orderedQuantity:'0',receivedQuantity:'0',qualifiedQuantity:'0',remainingQuantity:'0',records:[]};
  });
  const executionFor = part => productionExecution(props.detail.taskFlow.materialExecutions || [], part);
  function discard() { if (busy.value || uncertain.value) return; supply.reset(); reservation.reset();inbound.reset();form.value = null; fileList.value = []; committed.value = null; error.value = ''; fieldErrors.value = {}; uploaded = 0; continuation = null;  }
  function guard(action) { if (props.requestLeave) props.requestLeave(action); else action(); }
  function close() { if (!busy.value && !uncertain.value) guard(discard); }
  async function open(type, row) {
    if (busy.value || uncertain.value) return;
    guard(async () => {
      run.value = null; inventory.value = null; committed.value = null; uploaded = 0; error.value = ''; fieldErrors.value = {}; fileList.value = []; continuation = null;
      
      const isInbound = (type === 'stock');
      form.value = { type, row, title: isInbound ? '成品入库登记' : labels[type], stockPurpose: isInbound ? 'finished-inbound' : undefined };
      reservation.reset();
      inbound.reset();
      supply.reset();
      const history = (props.detail.taskFlow.preparations || []).filter(item => item.taskProductId === row.product.id && item.splitKey === (row.splitKey || ''));
      const used = history.filter(item => ['stock','finished'].includes(item.action)).reduce((sum,item) => sum + Number(item.quantity),0);
      const planned = Math.max(0,...history.filter(item => ['parts','production'].includes(item.action)).map(item => Number(item.quantity)));
      const quantity = row.remainingQuantity!=null
        ? String(row.remainingQuantity)
        : Math.max(0,Number(row.quantity) - used - (['stock','finished'].includes(type)?planned:0));
      draft.value = { operationId: crypto.randomUUID(), expectedVersion: props.detail.taskFlow.taskVersion, taskId: props.task.id, productId: row.product.id, splitKey: row.splitKey || '', action: type, purchaseOrderMode:'separate', quantity: formatDecimal(quantity, '0'), reserveQuantity: '0', ...(type === 'parts' ? {} : {registeredDate: today(), date: today(), handlerUserId: props.state.context.userId, note: ''}), supplierProfileId: '', unitPrice: '0', requiredDate: '', ...((['stock','parts'].includes(type)) ? {} : { completed: false }), parts: [] };
      if(type === 'finished') {
        const existing = props.state.purchases.find(order => order.id === refs.value.find(ref => ref.type === 'purchase')?.lineId);
        if(existing) { draft.value.supplierProfileId=existing.server.supplierProfileId || '';draft.value.unitPrice=moneyInputText(existing.price); }
      }
      baseline.value = JSON.stringify(draft.value);
      if (isInbound) {
        Object.assign(draft.value, { warehouseId: '', unitCost: '', zeroCostConfirmed: false });
        baseline.value = JSON.stringify(draft.value);
        await inbound.refresh();
        return;
      }
      if(type==='stock' && !finishedInbound.value){await reservation.refresh();baseline.value=JSON.stringify(draft.value);}
      if (['parts','production'].includes(type)) {
        busy.value = true;
        try {
          run.value = (await apiPost(`${API}/bom-runs`, { taskProductId: row.product.id, splitKey: row.splitKey || '', expectedVersion: Number(draft.value.expectedVersion), liveInventory:true,...(props.state.server?.access?.features?.partsCalculationProjection ? {projection:'workbench'} : {}),planningQuantity:draft.value.quantity,planningScope:type==='production'?'production':'parts' })).item;
          inventory.value = run.value.inventory || null;
          draft.value.parts = buildParts(run.value, quantity, type);
          baseline.value = JSON.stringify(draft.value);
        } catch (cause) { error.value = cause.message || 'BOM 读取失败'; }
        finally { busy.value = false; }
      }
      if(['finished','production'].includes(type)) { busy.value=true;try { await supply.load(); baseline.value=JSON.stringify(draft.value); } finally { busy.value=false; } }
    });
  }
  function buildParts(current, quantity, type) {
    return buildPreparationParts(current, quantity, type, {
      purchases: props.state.purchases,
      productionOrders: props.detail.productionOrders, executions: props.detail.taskFlow.materialExecutions || [],
    }).map(normalizePartSelection);
  }

  async function refreshInventory() {
    if(busy.value||reservation.uncertain.value||!form.value||!['parts','production'].includes(form.value.type)||form.value.registrationId||committed.value)return;
    const savedDraft=JSON.parse(baseline.value);
    const savedParts=new Map(savedDraft.parts.map(part=>[partKey(part),part]));
    busy.value=true;error.value='';fieldErrors.value={};inventory.value=null;
    try {
      const current=(await apiPost(`${API}/bom-runs`,{taskProductId:form.value.row.product.id,splitKey:form.value.row.splitKey||'',expectedVersion:Number(draft.value.expectedVersion),liveInventory:true,...(props.state.server?.access?.features?.partsCalculationProjection ? {projection:'workbench'} : {}),planningQuantity:draft.value.quantity,planningScope:form.value.type==='production'?'production':'parts'})).item;
      const leaves=preparationMaterialLines(current.lines,form.value.type);
      if(!draft.value.parts.length){draft.value.parts=buildParts(current,draft.value.quantity,form.value.type);}
      if(leaves.length!==draft.value.parts.length||leaves.some(line=>!draft.value.parts.some(part=>part.itemId===line.itemId&&part.sourceKey===line.sourceLevelPath)))throw new Error('BOM 结构已变化，请保留填写内容并重新打开表单核对');
      const refreshed=new Map(buildParts(current,draft.value.quantity,form.value.type).map(part=>[partKey(part),part]));
      const baselineParts=draft.value.parts.map(part=>{
        const next=refreshed.get(partKey(part)), saved=savedParts.get(partKey(part));
        const readOnly=next.locked||Boolean((form.value.type==='parts')&&next.prePurchase);
        const inputs=partInputs(part);
        Object.assign(part,next,readOnly?{}:inputs);
        normalizePartSelection(part);
        return normalizePartSelection({...part,...(!readOnly&&saved?partInputs(saved):{})});
      });
      run.value=current;inventory.value=current.inventory;
      baseline.value=JSON.stringify({...savedDraft,parts:baselineParts});
    } catch(cause){fieldErrors.value=serverFieldErrors(cause);error.value=cause.message||'实时库存读取失败，请重试';}
    finally{busy.value=false;}
  }
  function hasUnsubmittedPartEdits() {
    const initial = new Map(JSON.parse(baseline.value).parts.map(part => [partKey(part), part]));
    const submitted = new Set(selectedParts().map(partKey));
    return draft.value.parts.some(part => {
      const key = partKey(part), original = initial.get(key);
      return !submitted.has(key) && original && canSelectPart(part)
        && JSON.stringify(partInputs(part)) !== JSON.stringify(partInputs(original));
    });
  }
  async function continueParts(result, partIds) {
    const previous=new Map(JSON.parse(baseline.value).parts.map(part=>[partKey(part),part]));
    const saved=new Set(selectedParts(partIds).map(partKey));
    draft.value.parts.forEach(part=>{if(saved.has(partKey(part)))part.selected=false;});
    draft.value={...draft.value,operationId:crypto.randomUUID(),expectedVersion:result.taskVersion};
    baseline.value=JSON.stringify({...draft.value,parts:draft.value.parts.map(part=>{
      const original=previous.get(partKey(part));
      return {...part,...(!saved.has(partKey(part))&&original?partInputs(original):{})};
    })});
    fileList.value=[];committed.value=null;uploaded=0;
    await refreshInventory();
  }
  function edit(record) {
    if (busy.value || uncertain.value || record.action === 'parts') return;
    guard(() => {
      const inbound = (record.action === 'stock') && !record.warehouseReservationKey;
      form.value = {...form.value,type:record.action,title:inbound ? '成品入库登记' : labels[record.action],stockPurpose:inbound ? 'finished-inbound' : undefined,registrationId:record.id};
      draft.value = {...draft.value,operationId:crypto.randomUUID(),expectedVersion:props.detail.taskFlow.taskVersion,registrationId:record.id,registrationVersion:record.version,quantity:formatDecimal(record.quantity, ''),date:record.registeredDate,registeredDate:record.registeredDate,handlerUserId:record.handlerUserId,note:record.note};
      if ((['stock','parts'].includes(record.action))) delete draft.value.completed;
      else draft.value.completed = Boolean(record.details.completed);
      baseline.value=JSON.stringify(draft.value);fileList.value=[];committed.value=null;uploaded=0;continuation=null;
    });
  }
  async function submit(afterSave, purchaseRunLineId, confirmed=false, partIds=null) {
    if (busy.value || !props.writable) return;
    // Recover the exact scope of a committed/uncertain command before retrying.
    if (!afterSave && !partIds && continuation) ({afterSave,purchaseRunLineId,partIds}=continuation);
    const scope = partIds || (purchaseRunLineId ? [purchaseRunLineId] : null);
    const blocked = registrationReason(scope);
    if (blocked) { error.value = blocked; return; }
    if (form.value?.type === 'production' && !form.value.registrationId && !committed.value
      && new Set(selectedParts(scope).map(part => part.action)).size > 1) {
      error.value = '请分别使用内部生产或委外加工分组的批量登记按钮。'; return;
    }
    if (arrivedMaterials.pending.value) return arrivedMaterials.save();
    if (!committed.value && !uncertain.value && !validation.validate({ action: { partIds: scope }, only: scope ? key => {
      const match = /^parts\.(\d+)\./.exec(key);
      return !match || scope.includes(draft.value.parts[Number(match[1])]?.id);
    } : undefined })) return;
    if (finishedInbound.value && !form.value.registrationId && !committed.value && !uncertain.value && inbound.disabledReason.value) {
      error.value = inbound.disabledReason.value; return;
    }
    if (materialSubmitReason.value) { error.value = materialSubmitReason.value; return; }
    continuation=afterSave||partIds?{afterSave,purchaseRunLineId,partIds}:null;
    busy.value = true; error.value = ''; fieldErrors.value = {};
    try {
      const {type} = form.value;
      const scope = (type==='parts'&&!form.value.registrationId&&!afterSave)&&
        props.state.server?.access?.features?.prePurchaseRegistrationRefresh
        ? {productId:draft.value.productId,splitKey:draft.value.splitKey||'',runId:run.value?.id} : null;
      const refreshOptions={refresh:'preparation',runId:run.value?.id,purchaseFirst:Boolean(afterSave),purchaseRunLineId,
        prePurchaseRefresh:Boolean(scope)};
      const attachmentOptions={refresh:'execution'};
      if (form.value.registrationId) {
        const input=Object.fromEntries(['operationId','expectedVersion','taskId','registrationId','registrationVersion','handlerUserId','note'].map(key=>[key,draft.value[key]]));
        if ('completed' in draft.value) input.completed = draft.value.completed;
        committed.value ||= await props.command('updatePreparation',{...input,registeredDate:draft.value.date},refreshOptions);
        for(const file of fileList.value.slice(uploaded)){await props.command('uploadExecutionAttachment',{objectType:'task-node-record',objectId:committed.value.recordId,expectedVersion:Number(committed.value.recordVersion)+uploaded,file},attachmentOptions);uploaded++;}
      } else {
        const input = {...draft.value, ...(type==='parts'?{prePurchase:true,purchaseOrderMode:'separate'}:type==='production'?{preOutsource:true,purchaseOrderMode:'separate'}:{})};
        delete input.componentSettings;
        if(type==='stock' && !finishedInbound.value){
          if(!reservation.preview.value||reservation.selectionChanged.value)throw new Error('请刷新所选仓库的实时库存后再确认备料');
          input.inventorySignature=reservation.preview.value.inventorySignature;
        }
        if (['parts','production'].includes(type)) {
          if (!run.value) throw new Error('请先成功读取当前 BOM');
          const chosen = selectedParts(partIds);
          if (!chosen.length) throw new Error('请选择待办理零部件');
          input.runId = run.value.id; input.runVersion = run.value.version;
          if(type==='parts'||inventory.value?.planningScope==='production'){
            if(!inventory.value)throw new Error('请先成功读取仓储实时库存');
            input.inventorySignature=inventory.value.signature;
          }
          input.items = chosen.map(row => ({ runLineId:row.id,action:row.action,quantity:String(row.quantity),extraStockQuantity:String(row.reserveQuantity),supplierProfileId:row.supplierProfileId || null,unitPrice:String(row.unitPrice),requiredDate:row.requiredDate || null,...((type === 'parts'||row.action==='outsource') ? (props.state.server?.access?.features?.fixedMaterialPurchasers === true ? {purchaserUserId:row.purchaserUserId || '',materialRuleVersion:row.materialRuleVersion || ''} : {}) : {note:input.note}) }));
        } else { delete input.items; }
        if (finishedInbound.value) committed.value ||= await inbound.execute(saved => props.command('saveFinishedInbound', saved, refreshOptions), input);
        else committed.value ||= await reservation.execute(saved=>props.command(type==='stock'?'saveInventoryCall':'savePreparation',saved,refreshOptions),input);
        for (const file of (type === 'parts' ? [] : fileList.value.slice(uploaded))) {
          await props.command('uploadExecutionAttachment',{objectType:'task-node-record',objectId:committed.value.recordId,expectedVersion:Number(committed.value.recordVersion)+uploaded,file},attachmentOptions); uploaded++;
        }
      }
      const result = committed.value;
      if(scope)emit('reload-execution',scope);
      busy.value = false;
      if ((type==='production') && !form.value.registrationId) {
        busy.value = true;
        await productionContinuation.resume(result, partIds);
        fileList.value=[];committed.value=null;uploaded=0;
      } else if (type==='parts' && (partIds || scope && hasUnsubmittedPartEdits()
        || afterSave && purchaseRunLineId && !preparationPurchaseReference(result,purchaseRunLineId))) {
        await continueParts(result, partIds);
      } else if (afterSave) {
        // The contract opens above this saved registration. Keep it available
        // for later note/date edits without submitting the creation twice.
        form.value = {...form.value,registrationId:result.id};
        draft.value = {...draft.value,operationId:crypto.randomUUID(),expectedVersion:result.taskVersion,
          registrationId:result.id,registrationVersion:result.version};
        baseline.value=JSON.stringify(draft.value);fileList.value=[];committed.value=null;uploaded=0;
      } else discard();
      continuation=null;
      busy.value = false;
      if(!scope)emit('reload-execution');
      afterSave?.(result);
    } catch (cause) {
      fieldErrors.value=serverFieldErrors(cause);
      if (['parts','production'].includes(form.value?.type) && !reservation.uncertain.value && !committed.value && /^(WAREHOUSE_|BINDING_|SNAPSHOT_|LIVE_INVENTORY_)/.test(cause.code || '')) inventory.value = null;
      error.value = cause.message || '保存失败，已保留填写内容';
    }
    finally { busy.value = false; }
  }
  async function submitMaterialGroup(parts) {
    if ((!['parts','production'].includes(form.value?.type))
      || form.value.type === 'parts' && draft.value.purchaseOrderMode !== 'by_supplier') return;
    const partIds = parts.filter(part => part.selected && canSelectPart(part)).map(part => part.id);
    if (!partIds.length) {
      validation.validate({ action: { groupParts: parts }, only: key => key === materialGroupKey(parts) });
      return;
    }
    await submit(undefined, undefined, false, partIds);
  }
  async function contract(part, registrationOnly = false, view = 'contract') {
    if(form.value?.type==='parts'){if(part)part.selected=true;await submit(undefined, undefined, false, part?[part.id]:null);return;}
    const existing = part ? part.purchaseId : refs.value.find(row => row.type === 'purchase')?.lineId;
    if (existing && !registrationOnly) { emit('purchase',{id:existing,view}); return; }
    if(part?.action==='outsource'){part.selected=true;await submit(undefined,undefined,false,[part.id]);return;}
    if (part && stockPlanSaved(part)) return;
    if (part) part.selected = true;
    await submit(result => {
      const purchase = preparationPurchaseReference(result, part?.id);
      if (purchase) emit('purchase',purchase.lineId);
    }, part?.id, false, part?.action === 'outsource' ? [part.id] : null);
  }
  function dispatch(purchaseId = finishedPurchaseId.value) {
    if (busy.value || committed.value) return;
    const reason = dispatchReason(purchaseId);
    if (reason) { error.value = reason; return; }
    emit('action', 'warehouseDispatch', { purchaseId });
  }
  function dispatchParts(parts) {
    if (busy.value || committed.value) return;
    const target = Array.isArray(parts) ? partsDispatchFor(parts) : partsDispatch.value;
    if (target.reason) { error.value = target.reason; return; }
    emit('action', 'warehouseDispatch', { purchaseIds: target.purchaseIds,
      ...(Array.isArray(parts) ? { preservePreparation: true } : {}) });
  }

  return {validation,validationApplies,validationRules,materialGroupKey,selectionMissing,registrationReason,registrationBlockedReason,preOutsourceBlockedReason,fieldErrors,outsourcePlan,arrivedMaterials,productionIssued:productionContinuation.issued,supply,reservation,inbound,uncertain,finishedInbound,dispatch,dispatchParts,partsDispatchFor,submitMaterialGroup,dispatchReason,finishedDispatchReason,partsDispatch,stockPlanSaved,productionPlanSaved,canSelectPart,materialSubmitReason,form,draft,busy,error,dirty,fileList,committed,people,suppliers,registrations,records,refs,calls,purchaseHint,purchaseFacts,executionFor,run,inventory,refreshInventory,open,edit,close,discard,submit,contract};
}
