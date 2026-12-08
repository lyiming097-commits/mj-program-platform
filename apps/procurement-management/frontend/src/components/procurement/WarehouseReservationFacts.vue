<script setup>
import { ref, useId } from 'vue';


import PreparationSection from './PreparationSection.vue';
import WarehouseReservationTable from './WarehouseReservationTable.vue';

defineProps({facts:{type:Array,default:()=>[]},commands:{type:Array,default:()=>[]},writable:Boolean,busy:Boolean});
const emit=defineEmits(['cancel']);

const labels={prepared:'双方确认中',active:'已预留',cancelled:'已释放',replaced:'已替换','pending-disposal':'需求取消待处置'};
const showHelp = ref(false);
const helpId = `reservation-help-${useId()}`;
</script>
<template>
  <PreparationSection v-if="facts.length||commands.length" class="pm-reservation-facts" label="仓储备料事实">
    <template #heading>
      <div  class="pm-reservation-heading">
        <h3>仓储备料事实 <span class="pm-reservation-count">{{ facts.length }}</span></h3>
        <button type="button" class="pm-link pm-reservation-help" aria-label="仓储备料口径说明" :aria-expanded="showHelp" :aria-controls="helpId" :aria-describedby="showHelp ? helpId : undefined" @click.stop="showHelp=!showHelp" @keydown.stop @keydown.esc.prevent="showHelp=false" @blur="showHelp=false">说明</button>
        <span v-show="showHelp" :id="helpId" class="pm-reservation-help-text" role="tooltip">按各预留明细的基本单位分别查看；在途调拨和手工完成标记不计为实际领用。</span>
      </div>
      
    </template>
    <p v-for="command in commands" :key="command.reservationCommandId" class="pm-reservation-command" role="status">处理中 · {{command.reservationCommandId}}<span v-if="command.reservationError"> · {{command.reservationError}}</span></p>
    <WarehouseReservationTable  :facts="facts" :status-labels="labels" :writable="writable" :busy="busy||commands.length>0" @cancel="emit('cancel',$event)"/>
    
    
  </PreparationSection>
</template>

<style scoped>
  .pm-reservation-heading { position: relative; display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.pm-reservation-count { margin-left: 4px; color: var(--mj-muted); font-size: 12px; font-weight: 500; }
.pm-reservation-help { min-height: 28px; font-size: 12px; }
.pm-reservation-help-text { position: absolute; top: calc(100% + 4px); left: 0; z-index: 10; box-sizing: border-box; width: min(340px, 100%); padding: 8px 10px; border: 1px solid var(--mj-border); border-radius: 8px; background: var(--mj-surface); color: var(--mj-body); font-size: 12px; font-weight: 400; line-height: 1.6; }
.pm-reservation-command { margin: 0 0 8px; color: var(--mj-warning); overflow-wrap: anywhere; }
</style>
