<script setup>
import { formatDecimal, formatRatioPercent } from '../../../domain/stock-quantity.js';
import ProcurementDisabledHint from '../../procurement/ProcurementDisabledHint.vue';
import {computed,onBeforeUnmount,reactive,ref,watch} from 'vue';
import BusinessDialog from '../../procurement/BusinessDialog.vue';
import Control from '../../procurement/ProcurementFilterControl.vue';
import {allocationMethods,money} from '../../../domain/settlement-v3.js';
const props=defineProps({ws:Object,row:Object,versions:Array,suspended:Boolean});const emit=defineEmits(['close']);
const error=ref(''),busy=ref(false);let disposed=false,timer;const identity=props.ws.identity;const current=()=>!disposed&&identity===props.ws.identity;
const name=id=>props.ws.metadata.people.find(x=>x.userId===id)?.name||id;
const rows=computed(()=>props.versions||[]);
const columnFilters=reactive({});
const headings=['关联采购 / 委外单据','来源任务产品','分摊基数 / 单位','分摊比例','调整前金额','本版金额'];
watch(rows,entries=>entries.forEach(entry=>columnFilters[entry.id]??=headings.map(()=>'')),{immediate:true});
const basis = (entry,line) => ['price','amount','manual'].includes(entry.method)
  ? money(line.basis) : formatDecimal(line.basis);
function values(entry,line){return [(line.sourceSnapshot.businessAllocations||[]).map(x=>x.businessNumber).join(' '),[line.sourceSnapshot.itemName,line.sourceSnapshot.itemCode,line.sourceSnapshot.taskNumber].join(' '),`${line.basis} ${unit(entry,line)}`,`${formatRatioPercent(line.ratio)}`,money(entry.previousSnapshot?.find(x=>x.taskProductId===line.taskProductId)?.amount||'0'),money(line.amount)];}
function unit(entry,line){return entry.method==='quantity'?line.sourceSnapshot.unit:entry.method==='weight'?'kg':entry.method==='volume'?'m³':entry.method==='equal'?'份':entry.method==='manual'?'按手工确认金额':'元';}
function matching(entry){return entry.lines.filter(line=>columnFilters[entry.id].every((filter,index)=>!filter||values(entry,line)[index].toLowerCase().includes(filter.toLowerCase())));}
function options(entry,index){return [...new Set(entry.lines.map(line=>values(entry,line)[index]))].filter(Boolean).map(value=>({value,label:value}));}
async function exportHistory(){busy.value=true;error.value='';try{const result=await props.ws.gateway.post('exports',{ledgerId:props.row.ledgerId,kind:'export',view:'cost-history',filters:{expenseId:props.row.id}});poll(result.item.id);}catch(cause){error.value=cause.message;busy.value=false;}}
async function poll(id){if(!current())return;try{const result=(await props.ws.gateway.get(`jobs/${id}`)).item;if(!current())return;if(result.status==='failed')throw new Error(result.error||'导出失败');if(result.status==='done'){await props.ws.gateway.download(`jobs/${id}?download=1`,result.result.filename);busy.value=false;}else timer=setTimeout(()=>poll(id),1000);}catch(cause){if(!disposed){error.value=cause.message;busy.value=false;}}}
onBeforeUnmount(()=>{disposed=true;clearTimeout(timer);});
</script>
<template>
<BusinessDialog open title="辅费分摊记录" :subtitle="`${row.number} · ${row.category||''}`" panel-class="pm-v3-document-dialog pm-v3-expense-detail pm-v3-expense-workspace" :busy="busy" :suspended="suspended" @close="emit('close')">
<div class="pm-dialog-body">
<p v-if="error" role="alert" class="pm-settlement-error">{{error}}</p>
<div class="pm-v3-cost-history-title"><h3>分摊记录（{{rows.length}} 次）</h3><ProcurementDisabledHint :disabled="busy||!rows.length" reason="导出正在生成，或尚无可导出的分摊记录。"><button type="button" class="pm-link-button" :disabled="busy||!rows.length" @click="exportHistory">导出分摊记录</button></ProcurementDisabledHint></div>
<p v-if="!rows.length" class="pm-v3-hint">尚无已确认的分摊记录。</p>
<details v-for="(entry,index) in rows" :key="entry.id" :open="index===0" class="pm-v3-cost-record">
<summary><strong>{{entry.number}}</strong><span class="pm-badge">{{entry.isCurrent?'当前版本':'历史版本'}}</span><span>{{allocationMethods.find(x=>x.value===entry.method)?.label}} · ¥{{money(entry.totalAmount)}} · 第 {{entry.version}} 版</span></summary>
<dl class="pm-v3-cost-record-fields"><div><dt>原辅费单号</dt><dd>{{row.number}}</dd></div><div><dt>确认人</dt><dd>{{name(entry.createdByUserId)}}</dd></div><div><dt>确认时间</dt><dd>{{entry.createdAt}}</dd></div></dl>
<p class="pm-v3-hint">分摊依据 / 调整原因：{{entry.reason}}</p>
<div class="pm-v3-table-tools"><span>{{matching(entry).length}} / {{entry.lines.length}} 条</span><button type="button" class="pm-button secondary" @click="columnFilters[entry.id].fill('')">清空表头筛选</button></div>
<div class="pm-table-scroll"><table class="pm-table pm-v3-cost-history-table" aria-label="分摊记录明细"><thead class="pm-table-head"><tr><th v-for="(heading,index) in headings" :key="heading"><span>{{heading}}</span><Control v-model="columnFilters[entry.id][index]" type="text" :options="options(entry,index)" placeholder="输入关键词" :aria-label="`筛选记录${heading}`" /></th></tr></thead><tbody>
<tr v-for="line in matching(entry)" :key="line.id"><td><small v-for="link in line.sourceSnapshot.businessAllocations" :key="link.key">{{link.businessNumber}} · ¥{{money(link.amount)}}</small><span v-if="!line.sourceSnapshot.businessAllocations?.length">历史产品关联</span></td><td><strong>{{line.sourceSnapshot.itemName}}</strong><small>{{line.sourceSnapshot.itemCode}} · {{line.sourceSnapshot.taskNumber}}</small></td><td>{{basis(entry,line)}} <small>{{unit(entry,line)}}</small></td><td>{{formatRatioPercent(line.ratio)}}</td><td>¥{{money(entry.previousSnapshot?.find(x=>x.taskProductId===line.taskProductId)?.amount||'0')}}</td><td>¥{{money(line.amount)}}</td></tr>
<tr v-if="!matching(entry).length"><td colspan="6" class="pm-empty">无匹配的分摊明细</td></tr>
</tbody><tfoot><tr><td colspan="5">本版本合计（替代上一版当前成本归属）</td><td>¥{{money(entry.totalAmount)}}</td></tr></tfoot></table></div>
<details v-if="entry.previousSnapshot?.length"><summary>调整前完整结果</summary><p v-for="line in entry.previousSnapshot" :key="line.id">{{line.sourceSnapshot?.itemName}} · ¥{{money(line.amount)}}<small v-for="link in line.sourceSnapshot?.businessAllocations" :key="link.key">{{link.businessNumber}} · ¥{{money(link.amount)}}</small></p></details>
</details>
</div>
</BusinessDialog>
</template>
