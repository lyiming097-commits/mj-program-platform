<script setup>
import '../../styles/task-flow.css';
import { computed, ref, watch } from 'vue';
import { hasDirectPurchase } from '../../domain/direct-purchase.js';
import TaskSourceSheet from './TaskSourceSheet.vue';
import TaskFlowIntake from './TaskFlowIntake.vue';
import TaskFlowPreparation from './TaskFlowPreparation.vue';
import TaskAuxiliaryPurchases from './TaskAuxiliaryPurchases.vue';
import TaskFlowAssembly from './TaskFlowAssembly.vue';
import TaskFlowChat from './TaskFlowChat.vue';
import TaskNodeActivity from './TaskNodeActivity.vue';
import TaskFlowCloseout from './TaskFlowCloseout.vue';
import TaskObservationPanel from './TaskObservationPanel.vue';
import TaskProductCards from './TaskProductCards.vue';
const props = defineProps({task:Object,state:Object,detail:Object,node:Object,nodeId:String,productId:String,writable:Boolean,autoSave:Boolean,suspended:Boolean,requestLeave:Function,command:Function,refreshCloseout:Function});
const emit = defineEmits(['bom','purchase','reload','reload-execution','dirty-change','busy-change','action','covered-change']);
const nodeRef=ref(null),chatRef=ref(null),auxiliaryRef=ref(null),nodeDirty=ref(false),chatDirty=ref(false),auxiliaryDirty=ref(false),covered=ref(false);
const productTask=computed(()=>({...props.task,products:props.task.products.filter(row=>row.executionMode!=='direct_purchase')}));
const directVisible=computed(()=>hasDirectPurchase(props.task)&&(!props.productId||props.task.products.some(row=>row.id===props.productId&&row.executionMode==='direct_purchase')));
const productVisible=computed(()=>productTask.value.products.length&&(!props.productId||productTask.value.products.some(row=>row.id===props.productId)));
const intake=computed(()=>['summary','pending','intake_approval'].includes(props.nodeId));
const financial=computed(()=>['expense','invoice','payment','archive'].includes(props.nodeId));
const nodeActivity=computed(()=>(props.detail?.taskFlow?.activity || []).filter(row=>row.nodeId===props.nodeId));
const chatNode=computed(()=>props.detail?.taskFlow?.nodes.find(row=>row.id===props.nodeId));
const chatWritable=computed(()=>props.writable&&Boolean(chatNode.value?.capabilities?.canComment));
watch(()=>nodeDirty.value||chatDirty.value||auxiliaryDirty.value,value=>emit('dirty-change',value),{immediate:true,flush:'sync'});
function cover(value){covered.value=value;emit('covered-change',value);}
function discard(){nodeRef.value?.discard?.();chatRef.value?.discard?.();auxiliaryRef.value?.discard?.();}
defineExpose({discard});
</script>
<template>
  <div class="pm-task-execution-detail pm-task-execution-flow" :class="{'pm-task-intake-flow':intake}" aria-label="任务执行节点详情">
    <section v-if="!detail" class="pm-info-section"><p class="pm-muted">正在加载执行节点详情…</p></section>
    <template v-else>
      <TaskFlowIntake v-if="intake" :task="task" :state="state" :detail="detail" :node-id="nodeId"/>
      <TaskSourceSheet v-else-if="nodeId==='source'" :task="task"/>
      <section v-else-if="['purchase','assembly'].includes(nodeId)&&!productVisible" class="pm-info-section"><p class="pm-muted">{{ nodeId==='purchase'?'辅料无需备料。':'辅料无需装配。' }}</p></section>
      <TaskFlowPreparation ref="nodeRef" v-else-if="nodeId==='purchase'" :task="productTask" :state="state" :detail="detail" :product-id="productId" :writable="writable" :command="command" :suspended="suspended" :request-leave="requestLeave" @dirty-change="nodeDirty=$event" @covered-change="cover" @reload="emit('reload',{production:true})" @reload-execution="scope=>emit('reload-execution',scope)" @bom="emit('bom',$event)" @purchase="emit('purchase',$event)" @action="(kind,payload)=>emit('action',kind,payload)" @technical="payload=>emit('action','toggleTechnical',payload)"/>
      <TaskFlowAssembly :command="command" v-else-if="nodeId==='assembly'" ref="nodeRef" :task="productTask" :state="state" :detail="detail" :product-id="productId" :writable="writable" :suspended="suspended" :request-leave="requestLeave" @reload="emit('reload',{production:true})" @dirty-change="nodeDirty=$event" @covered-change="cover"/>
      <template v-else-if="['quality','warehouse','shipping'].includes(nodeId)">
        <TaskObservationPanel live :task="task" :state="state" :node="nodeId" :product-id="productId"/>
      </template>
      <TaskFlowCloseout v-else-if="financial" ref="nodeRef" :task="task" :state="state" :detail="detail" :kind="nodeId" :writable="writable" :command="command" :refresh="refreshCloseout" @busy-change="emit('busy-change',$event)" :suspended="suspended" :request-leave="requestLeave" @dirty-change="nodeDirty=$event" @covered-change="cover" @reload="emit('reload',{purchases:true})" @purchase="emit('purchase',$event)"/>
      <TaskAuxiliaryPurchases v-if="directVisible&&['pending','quality'].includes(nodeId)" ref="auxiliaryRef" :task="task" :state="state" :detail="detail" :product-id="productId" :writable="writable" :command="command" :suspended="suspended||covered" :request-leave="requestLeave" @dirty-change="auxiliaryDirty=$event" @reload-execution="emit('reload-execution')" @purchase="emit('purchase',$event)" @action="(kind,payload)=>emit('action',kind,payload)"/>
      <TaskFlowChat v-if="chatNode" ref="chatRef" :state="state" :task="task" :detail="detail" :node-id="nodeId" :writable="chatWritable&&!suspended&&!covered" :command="command" @dirty-change="chatDirty=$event" @reload="emit('reload-execution')" @action="(kind,payload)=>emit('action',kind,payload)"/>
      <details v-if="nodeId==='assembly'" class="pm-info-section"><summary>订单明细产品</summary><TaskProductCards :task="productTask" :writable="false" :command="command" :request-leave="requestLeave"/></details>
    </template>
  </div>
  <TaskNodeActivity v-if="detail" :key="`${task.id}:${nodeId}`" :rows="nodeActivity"/>
</template>
