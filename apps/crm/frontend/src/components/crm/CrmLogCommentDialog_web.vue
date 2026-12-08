<script setup>
import { onBeforeUnmount, onMounted, ref, useId } from 'vue';
import { X } from '@lucide/vue';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';

const props = defineProps({ title: String, busy: Boolean, wide: Boolean });
const emit = defineEmits(['close']);
const dialog = ref(null);
const titleId = useId();
function close() {
  if (!props.busy) emit('close');
}
onMounted(() => dialog.value?.showModal());
onBeforeUnmount(() => dialog.value?.close());
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="crm-log-comment-dialog" :aria-labelledby="titleId" @cancel.prevent="close" v-backdrop-dismiss="close">
      <section class="crm-log-comment-window" :class="{ 'is-wide': wide }">
        <header class="crm-log-comment-head">
          <h2 :id="titleId">{{ title }}</h2>
          <button type="button" :aria-label="`关闭${title}`" :disabled="busy" @click="close"><X :size="18" aria-hidden="true" /></button>
        </header>
        <div class="crm-log-comment-body"><slot /></div>
        <footer v-if="$slots.footer" class="crm-log-comment-foot"><slot name="footer" /></footer>
      </section>
    </dialog>
  </Teleport>
</template>

<style scoped>
.crm-log-comment-dialog { width:auto; max-width:calc(100vw - 24px); max-height:calc(100dvh - 24px); margin:auto; overflow:visible; border:0; border-radius:8px; padding:0; background:transparent; color:var(--mj-text,#0f172a); }
.crm-log-comment-dialog::backdrop { background:rgb(15 23 42 / 38%); }
.crm-log-comment-window { display:flex; flex-direction:column; width:min(580px,calc(100vw - 24px)); max-height:calc(100dvh - 24px); overflow:hidden; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; background:#fff; box-shadow:0 20px 55px rgb(15 23 42 / 22%); }
.crm-log-comment-window.is-wide { width:min(1160px,calc(100vw - 24px)); }
.crm-log-comment-head,.crm-log-comment-foot { display:flex; min-height:42px; flex:none; align-items:center; justify-content:space-between; padding:4px 12px; background:var(--mj-surface-soft,#f8fafc); }
.crm-log-comment-head { border-bottom:1px solid var(--mj-border,#e2e8f0); }
.crm-log-comment-head h2 { font-size:14px; font-weight:600; }
.crm-log-comment-head button { display:grid; width:30px; height:30px; place-items:center; border-radius:4px; color:var(--mj-muted,#64748b); }
.crm-log-comment-head button:hover { background:var(--mj-primary-soft,#eff6ff); }
.crm-log-comment-body { min-height:0; overflow:auto; padding:10px 12px; }
.crm-log-comment-foot { justify-content:flex-end; border-top:1px solid var(--mj-border,#e2e8f0); }
</style>
