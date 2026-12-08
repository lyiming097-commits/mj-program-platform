<script setup>
import { computed, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { exportWorkbenchContract, previewWorkbenchContract } from './crm-api_web.js';

const props = defineProps({
  mode: { type: String, required: true },
  payload: { type: Object, required: true },
  endpoint: { type: String, default: '/api/crm/workbench-historical-contracts/output' },
});
const emit = defineEmits(['close']);
const id = useId();
const modal = ref(null);
const printable = ref(null);
const sections = [
  ['products', '产品清单'],
  ['fees', '辅助费用承担'],
  ['payment', '付款方式'],
  ['delivery', '交货与收货'],
  ['clauses', '合同条款'],
];
const selectedSections = defineModel('sections', { type: Array });
const included = computed({
  get: () => selectedSections.value ?? sections.map(([key]) => key),
  set: value => { selectedSections.value = value; },
});
const format = defineModel('format', { type: String, default: 'pdf' });
const contractDocument = ref(null);
const loading = ref(true);
const exporting = ref(false);
const error = ref('');
let requestNumber = 0;
const plainText = computed(() => {
  const document = contractDocument.value;
  if (!document) return '';
  return [document.title, '', ...document.basics, ...document.sections.flatMap(section => [
    '', section.title, ...(section.columns ? [section.columns.join('\t')] : []),
    ...(section.rows || []).map(row => row.join('\t')), ...(section.lines || []),
  ])].join('\n');
});

async function refresh() {
  const request = ++requestNumber;
  loading.value = true;
  error.value = '';
  try {
    const result = await previewWorkbenchContract({ ...props.payload, sections: included.value }, props.endpoint);
    if (request === requestNumber) contractDocument.value = result.document;
  } catch (cause) {
    if (request === requestNumber) {
      contractDocument.value = null;
      error.value = cause?.message || '合同预览生成失败';
    }
  } finally {
    if (request === requestNumber) loading.value = false;
  }
}

async function download() {
  if (loading.value || exporting.value || !contractDocument.value) return;
  exporting.value = true;
  error.value = '';
  try {
    if (format.value === 'pdf') {
      printDocument();
      return;
    }
    const { blob, filename } = await exportWorkbenchContract({ ...props.payload, sections: included.value }, format.value, props.endpoint);
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (cause) {
    error.value = cause?.message || '合同导出失败';
  } finally {
    exporting.value = false;
  }
}

function printDocument() {
  const popup = window.open('', '_blank', 'width=900,height=760');
  if (!popup) throw new Error('浏览器拦截了打印窗口，请允许此页面打开窗口后重试。');
  popup.opener = null;
  const output = popup.document;
  output.documentElement.lang = 'zh-CN';
  output.title = contractDocument.value.title;
  const style = output.createElement('style');
  style.textContent = `
    @page { size: A4; margin: 20mm; }
    body { max-width: 900px; margin: 28px auto; padding-inline: 16px; color: #172337; font: 14px/1.55 system-ui, sans-serif; overflow-wrap: anywhere; }
    h4 { text-align: center; font-size: 24px; margin: 0 0 12px; }
    h5 { font-size: 17px; margin: 20px 0 6px; break-after: avoid; }
    p { margin: 5px 0; white-space: pre-wrap; }
    table { width: 100%; border-collapse: collapse; }
    td, th { padding: 4px 6px; border: 1px solid #bbc7d4; text-align: start; }
    tr { break-inside: avoid; }
    thead { display: table-header-group; }
    @media print { body { padding: 0; margin: 0; } }
  `;
  output.head.append(style);
  const content = output.importNode(printable.value, true);
  content.removeAttribute('style');
  output.body.replaceChildren(content);
  popup.focus();
  popup.requestAnimationFrame(() => { if (!popup.closed) popup.print(); });
}

function close() {
  if (exporting.value) return;
  modal.value.close();
  emit('close');
}

onMounted(() => {
  modal.value.showModal();
  refresh();
});
onBeforeUnmount(() => { requestNumber += 1; });
watch(included, refresh);
</script>

<template>
  <dialog
    ref="modal"
    data-crm-overlay-root
    class="historical-contract-output"
    :aria-labelledby="id"
    @cancel.prevent="close"
  >
    <header class="flex items-center justify-between border-b border-slate-200 px-4 py-2">
      <h3 :id="id" class="text-sm font-semibold">{{ mode === 'export' ? '合同导出' : '合同预览' }}</h3>
      <button type="button" class="historical-output-action" :disabled="exporting" autofocus @click="close">关闭</button>
    </header>
    <div class="historical-output-body">
      <div v-if="mode === 'export'" class="mb-3 space-y-3 border-b border-slate-200 pb-3">
        <label class="flex items-center gap-3">
          <span>导出格式</span>
          <select v-model="format" class="historical-output-action" :disabled="exporting">
            <option value="pdf">PDF（打印窗口另存为 PDF）</option>
            <option value="docx">Word / WPS（.docx）</option>
            <option value="txt">纯文本（.txt）</option>
          </select>
        </label>
        <fieldset :disabled="exporting">
          <legend class="font-medium">对外输出内容</legend>
          <div class="mt-1 flex flex-wrap gap-x-4 gap-y-2">
            <label v-for="[key, label] in sections" :key="key" class="flex items-center gap-1.5">
              <input v-model="included" type="checkbox" :value="key" />{{ label }}
            </label>
          </div>
        </fieldset>
      </div>
      <p v-if="error" role="alert" class="mb-2 text-red-700">{{ error }}</p>
      <p v-if="loading" role="status" class="text-slate-500">正在生成合同内容…</p>
      <button v-else-if="!contractDocument && error" type="button" class="historical-output-action" @click="refresh">重试</button>
      <pre v-if="mode === 'export' && contractDocument && !loading" class="historical-output-text" aria-label="对外合同内容" tabindex="0">{{ plainText }}</pre>
      <article v-if="contractDocument && !loading" v-show="mode === 'preview'" ref="printable" class="historical-output-document" aria-label="对外合同内容">
        <h4 class="mb-3 text-center text-lg font-semibold">{{ contractDocument.title }}</h4>
        <p v-for="(line, index) in contractDocument.basics" :key="index">{{ line }}</p>
        <section v-for="section in contractDocument.sections" :key="section.key" class="mt-4">
          <h5 class="mb-1 font-semibold">{{ section.title }}</h5>
          <div v-if="section.rows?.length" class="overflow-x-auto">
            <table :aria-label="section.title" class="my-2 w-full border-collapse">
              <thead class="bg-slate-100">
                <tr><th v-for="column in section.columns" :key="column" scope="col">{{ column }}</th></tr>
              </thead>
              <tbody>
                <tr v-for="(row, index) in section.rows" :key="index">
                  <td v-for="(cell, cellIndex) in row" :key="cellIndex">{{ cell }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-for="(line, index) in section.lines" :key="index">{{ line }}</p>
        </section>
      </article>
    </div>
    <footer v-if="mode === 'export'" class="flex justify-end border-t border-slate-200 px-4 py-2">
      <button
        type="button"
        class="historical-output-action historical-output-download"
        :disabled="loading || exporting || !contractDocument"
        @click="download"
      >{{ exporting ? '正在导出…' : '确认导出' }}</button>
    </footer>
  </dialog>
</template>

<style scoped>
.historical-contract-output { position: fixed; inset: 0; margin: auto; width: min(690px, calc(100% - 22px)); max-height: 88vh; padding: 0; overflow: hidden; border: 1px solid #dbe4ef; border-radius: 8px; background: white; color: #1f2937; }
.historical-contract-output[open] { display: flex; flex-direction: column; }
.historical-contract-output::backdrop { background: #192c4673; }
.historical-contract-output :is(header, footer) { padding: 7px 11px; background: #f4f7fc; }
.historical-output-body { min-height: 0; overflow: auto; padding: 9px 11px; font-size: 12px; }
.historical-output-text { max-height: 35vh; overflow: auto; padding: 6px 8px; border: 1px solid #dbe4ef; white-space: pre-wrap; overflow-wrap: anywhere; font: inherit; }
.historical-output-document { height: min(58vh, 560px); overflow: auto; padding: 12px; border: 1px solid #dbe4ef; border-radius: 4px; overflow-wrap: anywhere; }
.historical-output-document p { white-space: pre-wrap; line-height: 1.7; }
.historical-output-document :is(th, td) { padding: 5px 6px; border: 1px solid #cbd5e1; text-align: left; }
.historical-output-action { min-height: 29px; padding: 3px 10px; border: 1px solid #cbd5e1; border-radius: 4px; background: white; font-size: 12px; }
.historical-output-download { border-color: #2563eb; background: #2563eb; color: white; }
.historical-output-action:disabled { opacity: .5; cursor: not-allowed; }
</style>
