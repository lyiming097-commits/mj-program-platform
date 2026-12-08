<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { X } from '@lucide/vue';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
import { useModalFocus } from '@/composables/useModalFocus';
const props = defineProps({ open: Boolean, title: String, busy: Boolean, suspended: Boolean, returnFocus: Object });
const emit = defineEmits(['close', 'cancel-edit']);
const panel = ref(null), closeButton = ref(null), ready = ref(false);
const active = computed(() => ready.value && props.open);
function close() { if (!props.busy && !props.suspended) emit('close'); }
useModalFocus(active, panel, { initialFocus: closeButton, returnFocus: computed(() => props.returnFocus), onEscape: () => { if (document.activeElement?.closest?.('[data-account-field-editor]')) emit('cancel-edit'); else close(); } });
watch(active, value => document.body.classList.toggle('school-accounts-dialog-open', value));
onMounted(() => { ready.value = true; });
onBeforeUnmount(() => document.body.classList.remove('school-accounts-dialog-open'));
</script>
<template>
  <Teleport to="body">
    <div v-if="open" class="school-accounts-backdrop" v-backdrop-dismiss="close" :inert="suspended ? true : undefined" :aria-hidden="suspended ? 'true' : undefined">
      <section ref="panel" data-school-accounts-dialog class="school-accounts-dialog" role="dialog" aria-modal="true" aria-labelledby="school-accounts-dialog-title" :aria-busy="busy" tabindex="-1" @click.stop>
        <header class="school-accounts-header"><div class="school-accounts-heading"><h2 id="school-accounts-dialog-title">{{ title }}</h2><slot name="status" /></div><button ref="closeButton" type="button" class="prototype-icon-button" aria-label="关闭学校账号管理" :disabled="busy" @click="close"><X :size="20" /></button></header>
        <div class="school-accounts-content"><slot /></div>
      </section>
    </div>
  </Teleport>
</template>
<style scoped>
.school-accounts-backdrop{position:fixed;inset:0;z-index:calc(var(--mj-layer-drawer,70) - 1);display:flex;align-items:center;justify-content:center;padding:32px 24px;background:rgb(15 23 42 / 32%)}
.school-accounts-dialog{--prototype-list-inset:var(--mj-space,12px);display:flex;flex-direction:column;min-width:0;width:min(1120px, var(--prototype-desktop-width));height:min(720px, var(--prototype-desktop-width));max-height:100%;overflow:hidden;border:1px solid var(--mj-border);border-radius:var(--mj-dialog-radius,12px);background:var(--mj-surface);box-shadow:0 20px 48px rgb(15 23 42 / 20%);outline:none}
.school-accounts-header{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-shrink:0;padding:16px 20px;border-bottom:1px solid var(--mj-border)}
.school-accounts-heading{display:flex;align-items:center;flex-wrap:wrap;gap:10px;min-width:0}
.school-accounts-heading h2{font-size:16px;font-weight:600;min-width:0;overflow-wrap:anywhere}
.school-accounts-content{display:flex;flex:1;flex-direction:column;min-width:0;min-height:0;overflow:hidden}
:global(body.school-accounts-dialog-open){overflow:hidden}
</style>
