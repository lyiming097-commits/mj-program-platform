import { nextTick } from 'vue';
import { useContractOriginal } from './useContractOriginal.js';
import { formDraft } from '../domain/form-drafts.js';
import { isContractCurrent } from '../domain/contracts.js';
import { validateContract } from '../domain/commands/purchases.js';
import { renderContract, contractPdf, downloadContract, printDocumentPages } from '../domain/contract-document.js';
import { useContractAutosave } from './useContractAutosave.js';

export function useContractActions({ props, draft, snapshot, busy, saving, busyAction, readonly, validation, previewImage, errors, error, emit, prefill }) {
  const original=useContractOriginal();
  const data = () => JSON.parse(JSON.stringify(draft.value));
  function reportError(reason, { reveal = true } = {}) {
    errors.value = validation.fieldErrors(reason); error.value = reason.message || '操作失败，请重试。';
    if (reveal) void validation.revealInvalidFields();
  }
  const autosave = useContractAutosave({ props, draft, snapshot, saving,
    allowSchedule: () => prefill?.allowSchedule() ?? true,
    enabled: () => (props.state.context.account && props.state.context.account!=='all' && props.form?.kind === 'purchase') && !readonly.value,
    reportError: reason => reportError(reason, { reveal: false }),
  });

  async function run(action) {
    if (busy.value) return;
    busy.value = true; error.value = ''; errors.value = {};
    try { await action(); }
    catch (reason) { reportError(reason); }
    finally { busy.value = false; await nextTick(); if (Object.keys(errors.value).length) await validation.focusInvalidField(); }
  }

  async function ensureVersion() {
    await prefill?.settle();
    await autosave.flush({ retry: true });
    if (isContractCurrent(draft.value)) return;
    if (readonly.value) throw new Error('当前合同版本不可用，请联系采购负责人核对。');
    const result = await props.command('generatePurchase', {
      purchaseId: draft.value.id, expectedVersion: draft.value.expectedVersion,
    }, { autoSave: true });
    await nextTick();
    autosave.acceptSaved(result.purchaseId);
  }

  async function documentAction(action) {
    if (busy.value || action === 'generate' && readonly.value) return;
    if ((action === 'preview') && previewImage.value) {
      previewImage.value = '';
      return;
    }
    const printTarget=action==='print'?window.open('','_blank'):null;
    let printed=false;
    busyAction.value = action;
    await run(async () => {
      if(action==='print'&&!printTarget)throw new Error('打印窗口未打开，请允许浏览器打开打印窗口后重试。');
      {
        await prefill?.settle();
        if (['export','print'].includes(action) && !readonly.value) validation.assertComplete();
        if (['export','print'].includes(action)) await ensureVersion();
        else if (!readonly.value) await autosave.flush({ retry: true });
      }
      const current = data();
      if(current.server?.contractSource==='supplier_upload') {
        if(action==='generate')return;
        await original.open({id:current.server.supplierContractOriginalId,
          filename:current.server.supplierContractSnapshot?.file?.filename},action==='export');
        return;
      }
      if (!props.state.server) validateContract(props.state, current);
      if (['export','print'].includes(action) && !isContractCurrent(current)) throw new Error('合同已修改，请重新生成后导出。');
      const preview = props.state.server ? { ...current,
        supplier: current.server?.header?.supplierSnapshot?.name
          || props.state.server.suppliers.find(s => s.id === props.state.server.profiles.find(p => p.id === current.supplier)?.supplierId)?.name || '',
        buyer: props.state.server.people.employees.find(p => p.userId === current.buyer)?.name || '',
        approver: props.state.server.people.employees.find(p => p.userId === current.approver)?.name || '',
      } : current;
      const canvas = await renderContract(preview);
      previewImage.value = Array.isArray(canvas) ? canvas.map(page => page.toDataURL('image/png')) : canvas.toDataURL('image/png');
      if (action === 'export') downloadContract(await contractPdf(canvas), current.contractNumber||current.number);
      if(action==='print'){await printDocumentPages(canvas,printTarget,`委外合同 ${current.contractNumber||current.number}`);printed=true;}
    });
    if(printTarget&&!printed)printTarget.close();
    busyAction.value = '';
  }

  async function command(kind, payload) {
    await run(async () => {
      if (kind === 'submitPurchase') {
        await prefill?.settle();
        validation.assertComplete({ participants: true });
        await ensureVersion();
        payload = { ...payload, purchaseId: draft.value.id, expectedVersion: draft.value.expectedVersion,
          expectedContractId: draft.value.server?.generatedContractId };
      }
      const id = draft.value.id;
      await props.command(kind, payload);
      draft.value = formDraft({ ...props.form, purchaseId: id }, props.state);
      snapshot.value = JSON.stringify(draft.value);
    });
  }

  async function retrySave() { await run(async () => { await prefill?.settle(); await autosave.flush({ retry: true }); }); }
  async function close() {
    if (busy.value || saving.value) return;
    await prefill?.settle();
    if ((props.form?.kind === 'purchase') && props.state.context.account && props.state.context.account !== 'all' && autosave.dirty.value) {
      await run(async () => { await autosave.flush({ retry: true }); });
      if (autosave.dirty.value) return;
    }
    emit('close');
  }
  async function openOriginal(version, download=false) {
    await run(()=>original.open({id:version.originalAttachmentId,
      filename:version.headerSnapshot?.supplierContract?.snapshot?.file?.filename},download));
  }
  return { original, openOriginal, autosave, documentAction, command, retrySave, close };
}
