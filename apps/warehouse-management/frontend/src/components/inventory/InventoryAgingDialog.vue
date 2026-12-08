<script setup>
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import {computed,ref} from "vue";
import {X} from "@lucide/vue";
import {backdropDismiss as vBackdropDismiss} from "@platform-ui/backdrop-dismiss.js";
import {useModalFocus} from "@/composables/useModalFocus.js";
import InventoryAgingPanel from "./InventoryAgingPanel.vue";
const props=defineProps({open:Boolean,initialMode:{type:String,default:"risk"},busy:Boolean,suspended:Boolean});
const emit=defineEmits(["close","transfer","lock","open-detail"]);
const panel=ref(null);
function close(){if(!props.busy&&!props.suspended)emit("close");}
useModalFocus(computed(()=>props.open),panel,{onEscape:close,suspended:computed(()=>props.suspended)});
</script>
<template>
  <Teleport to="body"><div v-if="open" v-show="!suspended" class="wm-dialog-backdrop" v-backdrop-dismiss="close">
    <section ref="panel" class="wm-inventory-aging-dialog" role="dialog" aria-modal="true" aria-labelledby="inventory-aging-title">
      <header><div><h2 id="inventory-aging-title">库存金额与库龄分析</h2><p>按库龄、近 30 天出入库和库存金额识别异常库存</p></div><WarehouseDisabledHint  :disabled="busy" :reason="'正在处理当前操作，请稍候'" label="关闭库龄分析"><button type="button" class="wm-icon-button" aria-label="关闭库龄分析" :disabled="busy" @click="close"><X class="h-4 w-4" /></button></WarehouseDisabledHint></header>
      <InventoryAgingPanel :initial-mode="initialMode" :busy="busy" @transfer="emit('transfer',$event)" @lock="emit('lock',$event)" @open-detail="emit('open-detail',$event)" />
    </section>
  </div></Teleport>
</template>
