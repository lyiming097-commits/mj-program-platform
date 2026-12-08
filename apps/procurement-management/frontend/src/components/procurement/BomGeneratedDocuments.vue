<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import { ref, useId } from "vue";
import { ChevronRight } from "@lucide/vue";
import StatusBadge from "./StatusBadge.vue";
import { DOCUMENT_LABELS } from "../../domain/constants.js";

defineProps({ documents: Array, taskId: String, editable: Boolean, disabledReason: String, busy: Boolean });
const emit = defineEmits(["action"]);
const expanded = ref(false);
const contentId = useId();
</script>

<template>
  <section class="pm-generated-panel pm-bom-documents">
    <button
      
      type="button"
      class="pm-bom-disclosure"
      :aria-expanded="expanded"
      :aria-controls="contentId"
      @click="expanded = !expanded"
    >
      <ChevronRight :size="14" aria-hidden="true" />
      <strong>已生成的单据草稿</strong>
      <span>{{ documents.length }} 张</span>
    </button>
    
    <ul :id="contentId" v-show="(expanded)" class="pm-document-list">
      <li v-for="doc in documents" :key="doc.id">
        <span>{{ DOCUMENT_LABELS[doc.type] }} · {{ doc.id }}</span>
        <StatusBadge :value="doc.status" />
        <small>{{ doc.lines.length }} 项</small>
        <ProcurementDisabledHint v-if="doc.type === 'purchase'" :disabled="!editable || busy" :reason="!editable ? disabledReason : busy ? '正在办理操作，请稍候再试。' : ''"><button
          
          type="button"
          class="pm-link"
          :disabled="!editable || busy"
          @click="emit('action', 'purchase', { taskId, documentId: doc.id })"
        >制作采购合同</button></ProcurementDisabledHint>
      </li>
    </ul>
  </section>
</template>
