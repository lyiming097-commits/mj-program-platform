import { onBeforeUnmount, ref } from 'vue';
import { apiFetchRaw } from '../api.js';
import { API } from '../data/server/common.js';

export function useContractOriginal() {
  const preview=ref(null);
  function close(){if(preview.value)URL.revokeObjectURL(preview.value.url);preview.value=null;}
  async function open(original, download=false) {
    const response=await apiFetchRaw(`${API}/attachments/${original.id}?inline=${download?'0':'1'}`);
    const blob=await response.blob(),url=URL.createObjectURL(blob);
    if(download) {
      const anchor=document.createElement('a');anchor.href=url;anchor.download=original.filename || '供应商合同';
      anchor.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    } else {
      close();preview.value={url,filename:original.filename || '供应商合同原件',contentType:blob.type};
    }
  }
  onBeforeUnmount(close);
  return {preview,open,close};
}
