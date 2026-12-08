<script setup>
import SourceDocumentDialog from './SourceDocumentDialog.vue';
import ExpenseDetail from './ExpenseDetail.vue';
import RecordDrawer from './RecordDrawer.vue';
import Ticket from './PaymentTicketDialog.vue';
import ExpenseEditor from './ExpenseEditor.vue';
import DocumentEditor from './DocumentEditor.vue';
import CostDrawer from './CostDrawer.vue';
import AdvanceDialog from './AdvanceDialog.vue';
import OperationsDialog from './OperationsDialog.vue';
defineProps({ ws: Object, record: Object, editor: Object, operation: Object, cost: Object, requestLeave: Function, suspended: Boolean });
const emit = defineEmits(['action','close-record','close-editor','close-operation','saved','document-saved','dirty-change','busy-change']);
</script>
<template>
  <SourceDocumentDialog v-if="record?.kind==='sources'&&ws.supported&&!editor&&!cost" :key="`${ws.identity}:${record.kind}:${record.id}`" :ws="ws" :record="record" :suspended="suspended||Boolean(operation)" @close="emit('close-record')" @action="emit('action',$event)" />
  <ExpenseDetail v-else-if="record?.kind==='expenses'&&ws.supported&&!editor&&!cost" :key="`${ws.identity}:expense:${record.id}`" :ws="ws" :record="record" :suspended="suspended||Boolean(operation)" @close="emit('close-record')" @action="emit('action',$event)" />
  <RecordDrawer v-else-if="record&&ws.supported&&!editor&&!cost" :key="`${ws.identity}:${record.kind}:${record.id}`" :ws="ws" :record="record" :request-leave="requestLeave" :suspended="suspended||Boolean(operation)" @close="emit('close-record')" @action="emit('action',$event)" @saved="emit('saved',$event)" />
  <Ticket v-if="editor?.type==='ticket'" :key="`${ws.identity}:ticket`" :ws="ws" :seed="editor.seed" :request-leave="requestLeave" :suspended="suspended" @close="emit('close-editor')" @saved="emit('saved',$event)" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)" />
  <ExpenseEditor v-else-if="editor?.type==='expenses'" :key="`${ws.identity}:expense-editor`" :ws="ws" :seed="editor.seed" :request-leave="requestLeave" :suspended="suspended" @close="emit('close-editor')" @saved="emit('document-saved',$event)" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)" />
  <DocumentEditor v-else-if="editor" :key="`${ws.identity}:${editor.type}`" :ws="ws" :kind="editor.type" :seed="editor.seed" :request-leave="requestLeave" :suspended="suspended" @close="emit('close-editor')" @saved="emit('document-saved',$event)" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)" />
  <CostDrawer v-if="cost" :key="`${ws.identity}:cost:${cost.id}`" :ws="ws" :row="cost" :request-leave="requestLeave" :suspended="suspended" @close="emit('close-editor')" @saved="emit('saved',$event)" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)" />
  <AdvanceDialog v-if="operation?.type==='advance'" :key="`${ws.identity}:advance`" :ws="ws" :operation="operation" :request-leave="requestLeave" :suspended="suspended" @close="emit('close-operation')" @saved="emit('saved',$event)" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)" />
  <OperationsDialog v-else-if="operation" :key="`${ws.identity}:${operation.type}:${operation.row?.id||''}`" :ws="ws" :operation="operation" :request-leave="requestLeave" :suspended="suspended" @close="emit('close-operation')" @saved="emit('saved',$event)" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)" />
</template>
