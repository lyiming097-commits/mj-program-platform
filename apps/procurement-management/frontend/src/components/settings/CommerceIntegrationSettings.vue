<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import { apiGet, apiPost } from '../../api';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
const props = defineProps({ canManageApp:Boolean, suspended:Boolean });
const emit = defineEmits(['dirty-change','busy-change']);
const config=ref(null), draft=ref(null), baseline=ref(''), busy=ref(false), error=ref(''), inbox=ref([]), page=ref(1), pages=ref(0);
const prefix='/api/procurement-management/commerce-integration';
const ledgerOptions = computed(() => (config.value?.ledgers || []).map(item => ({
  value: item.id, label: item.name, description: `主体 ${item.companySubjectId}`,
})));
const dirty=computed(()=>!!draft.value&&JSON.stringify(draft.value)!==baseline.value);
watch(dirty,value=>emit('dirty-change',value));watch(busy,value=>emit('busy-change',value));
onBeforeUnmount(()=>{emit('dirty-change',false);emit('busy-change',false);});
async function loadInbox(){const data=await apiGet(`${prefix}/inbox?page=${page.value}&pageSize=20`);inbox.value=data.items;pages.value=data.totalPages;}
async function load(){
 if(!props.canManageApp)return;busy.value=true;error.value='';
 try{config.value=(await apiGet(prefix)).item;draft.value={mappings:config.value.mappings.map(({companySubjectId,ledgerId})=>({companySubjectId,ledgerId}))};baseline.value=JSON.stringify(draft.value);await loadInbox();}
 catch(e){error.value=e.status===404?'商务采购对接接口尚未发布，暂不能保存配置。':e.message;}
 finally{busy.value=false;}
}
async function save(){
 busy.value=true;error.value='';
 try{
  // The previous backend requires its existing switch value for mapping edits.
  const payload=config.value.automaticIntake ? draft.value : {...draft.value,enabled:config.value.enabled};
  await apiPost(prefix,payload);await load();
 }catch(e){error.value=e.message;}
 finally{busy.value=false;}
}
async function retry(row){busy.value=true;error.value='';try{await apiPost(`${prefix}/inbox/${row.releaseId}/retry`,{});await loadInbox();}catch(e){error.value=e.message;}finally{busy.value=false;}}
async function changePage(step){page.value+=step;try{await loadInbox();}catch(e){error.value=e.message;}}
function selectLedger(row,id){row.ledgerId=id;row.companySubjectId=config.value.ledgers.find(item=>item.id===id)?.companySubjectId||'';}
function discard(){if(baseline.value)draft.value=JSON.parse(baseline.value);}
watch(()=>props.canManageApp,load,{immediate:true});defineExpose({discard});
</script>
<template>
  <section class="commerce-settings" aria-label="商务采购对接配置">
    <header>
      <h2>商务订单对接</h2>
      <ProcurementDisabledHint :disabled="busy || dirty" :reason="busy ? '请等待当前请求完成' : '请先保存或放弃映射修改'">
        <button class="pm-button" :disabled="busy || dirty" @click="load">刷新</button>
      </ProcurementDisabledHint>
    </header>
    <p v-if="!canManageApp">仅应用管理员可维护对接配置。</p>
    <p v-if="error" role="alert" class="pm-form-error">{{ error }}</p>
    <template v-if="config && draft">
      <p v-if="config.automaticIntake" role="status">自动接入 · 商务发布采购需求后，由采购独立审批、接收和执行。</p>
      <p v-else role="status">自动接入待后端更新。当前同步{{ config.enabled ? '已开启' : '未开启' }}。</p>
      <p v-if="config.intakeBlockedReason" class="pm-form-error" role="alert">{{ config.intakeBlockedReason }}</p>
      <p v-if="config.lastError" class="pm-form-error" role="alert">{{ config.lastError }}</p>
      <p>待处理 {{ config.blockedCount }} 项 · 最近同步 {{ config.lastSuccessAt ? new Date(config.lastSuccessAt).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' }) : '尚未同步' }}</p>
      <h3>公司主体与采购账套</h3>
      <p>唯一匹配的启用账套会自动使用。同一主体有多个账套时，请指定一个。已接入任务的归属不能改动。</p>
      <div v-for="(row, index) in draft.mappings" :key="index" class="commerce-mapping">
        <span>主体 {{ row.companySubjectId || '待选择' }}</span>
        <ProcurementDisabledHint :disabled="busy || suspended" reason="请等待当前办理完成">
          <PlatformSearchSelect :model-value="row.ledgerId" :options="ledgerOptions" :disabled="busy || suspended"
            :aria-label="`第${index+1}项公司账套`" @update:model-value="selectLedger(row, $event)" />
        </ProcurementDisabledHint>
        <ProcurementDisabledHint :disabled="busy || suspended" reason="请等待当前办理完成">
          <button type="button" class="pm-button" :disabled="busy || suspended" @click="draft.mappings.splice(index, 1)">移除</button>
        </ProcurementDisabledHint>
      </div>
      <div class="commerce-actions">
        <ProcurementDisabledHint :disabled="busy || suspended" reason="请等待当前办理完成">
          <button type="button" class="pm-button" :disabled="busy || suspended" @click="draft.mappings.push({companySubjectId:'',ledgerId:''})">新增映射</button>
        </ProcurementDisabledHint>
        <ProcurementDisabledHint :disabled="busy || !dirty || suspended" :reason="!dirty ? '没有待保存的映射修改' : '请等待当前办理完成'">
          <button type="button" class="pm-button pm-primary" :disabled="busy || !dirty || suspended" @click="save">保存配置</button>
        </ProcurementDisabledHint>
        <ProcurementDisabledHint v-if="dirty" :disabled="busy" reason="请等待当前请求完成">
          <button type="button" class="pm-button" :disabled="busy" @click="discard">放弃修改</button>
        </ProcurementDisabledHint>
      </div>
      <h3>接入待处理</h3>
      <table>
        <thead><tr><th>商务订单 / 版本</th><th>原因</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="row in inbox" :key="row.releaseId">
            <td>{{ row.sourceOrderNumber || row.sourceOrderId }} · {{ row.sourceRevision }}</td>
            <td>{{ row.error.message }}</td>
            <td>
              <ProcurementDisabledHint v-if="row.status === 'blocked'" :disabled="busy || suspended" reason="请等待当前办理完成">
                <button class="pm-button" :disabled="busy || suspended" @click="retry(row)">重新尝试</button>
              </ProcurementDisabledHint>
              <span v-else>需正式变更</span>
            </td>
          </tr>
          <tr v-if="!inbox.length"><td colspan="3">暂无待处理记录</td></tr>
        </tbody>
      </table>
      <div v-if="pages > 1" class="commerce-actions">
        <ProcurementDisabledHint :disabled="page <= 1" reason="已是第一页">
          <button class="pm-button" :disabled="page <= 1" @click="changePage(-1)">上一页</button>
        </ProcurementDisabledHint>
        <span>{{ page }} / {{ pages }}</span>
        <ProcurementDisabledHint :disabled="page >= pages" reason="已是最后一页">
          <button class="pm-button" :disabled="page >= pages" @click="changePage(1)">下一页</button>
        </ProcurementDisabledHint>
      </div>
    </template>
  </section>
</template>
<style scoped>.commerce-settings{padding:16px;font-size:13px;color:#334155}.commerce-settings header,.commerce-actions{display:flex;gap:8px;align-items:center;justify-content:space-between}.commerce-settings h2,.commerce-settings h3{font-size:14px;font-weight:600;margin:14px 0}.commerce-settings p{margin:10px 0;color:#64748b}.commerce-mapping{display:grid;grid-template-columns:180px 1fr auto;gap:12px;margin:10px 0;align-items:center}.commerce-mapping > :deep(.pm-disabled-hint):nth-child(2){width:100%}.commerce-actions{justify-content:flex-start;margin:12px 0}.commerce-settings table{width:100%;border-collapse:collapse;text-align:left}.commerce-settings td,.commerce-settings th{padding:9px;border-bottom:1px solid #e2e8f0}.commerce-settings th{background:#f8fafc}</style>
