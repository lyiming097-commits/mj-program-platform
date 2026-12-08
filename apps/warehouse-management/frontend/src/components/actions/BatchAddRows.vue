<script setup>
import { nextTick, ref } from "vue";
import { batchRowCount } from "@/data/batchEditing.js";
defineProps({ count: Number });
const emit = defineEmits(["add"]);
const open = ref(false), value = ref("1"), error = ref(""), input = ref(null), trigger = ref(null);
async function toggle() { open.value = !open.value; error.value = ""; await nextTick(); (open.value ? input.value : trigger.value)?.focus(); }
function add() {
  try { const count = batchRowCount(value.value); open.value = false; error.value = ""; emit("add", count); }
  catch (reason) { error.value = reason.message; input.value?.focus(); }
}
</script>
<template>
  <div class="wm-batch-add">
    <button ref="trigger" type="button" class="wm-secondary-button" :aria-expanded="open" @click="toggle">添加物料</button>
    <div v-if="open" role="group" aria-label="批量添加物料行" class="wm-batch-add">
      <label>添加几行 <input ref="input" v-model="value" type="number" min="1" max="100" step="1" aria-label="添加几行" :aria-invalid="Boolean(error)" @keydown.enter.prevent.stop="!$event.repeat && add()" /></label>
      <button type="button" class="wm-primary-button" @click="add">确认添加</button><button type="button" class="wm-secondary-button" @click="toggle">取消</button>
      <span v-if="error" role="alert" class="wm-form-error">{{ error }}</span>
    </div><span>共 {{ count }} 行；Tab 下一项，回车下一物料</span>
  </div>
</template>
