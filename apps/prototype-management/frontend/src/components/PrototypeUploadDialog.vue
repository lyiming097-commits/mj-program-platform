<script setup>
import { computed, ref } from "vue";
import { LoaderCircle, Upload, X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { useModalFocus } from "@/composables/useModalFocus";
import "@/prototypeVersionForm.css";

const props = defineProps({ open: Boolean, suspended: Boolean, busy: Boolean, conflict: Boolean, error: String, returnFocus: Object });
const emit = defineEmits(["close", "reload"]);
const panel = ref(null);
const initialFocus = computed(() => panel.value?.querySelector("#prototype-files-prototype-choose"));
function close() { if (!props.busy && !props.suspended) emit("close"); }
useModalFocus(computed(() => props.open), panel, { initialFocus, returnFocus: computed(() => props.returnFocus), onEscape: close });
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="prototype-upload-backdrop" v-backdrop-dismiss="close" :inert="suspended ? true : undefined" :aria-hidden="suspended ? 'true' : undefined" @dragover.prevent @drop.prevent>
      <section ref="panel" class="prototype-upload-dialog prototype-version-form-dialog" role="dialog" aria-modal="true" aria-labelledby="prototype-upload-dialog-title" tabindex="-1">
        <header class="prototype-upload-dialog-header"><h2 id="prototype-upload-dialog-title">上传新版本</h2><button type="button" class="prototype-icon-button" aria-label="关闭上传新版本" :disabled="busy" @click="close"><X :size="18" /></button></header>
        <div class="prototype-upload-dialog-body prototype-version-form-body"><slot /></div>
        <div v-if="error" class="prototype-error prototype-upload-dialog-error" role="alert">{{ error }}<button v-if="conflict" type="button" class="prototype-text-button" @click="emit('reload')">重新加载并核对</button></div>
        <div v-if="busy" class="prototype-saving" role="status"><LoaderCircle :size="16" class="animate-spin" /><span>正在上传并保存新版本…</span><progress aria-label="正在上传版本附件" /></div>
        <footer class="prototype-upload-dialog-footer"><button type="button" class="prototype-button" :disabled="busy" @click="close">取消上传</button><button type="submit" form="prototype-version-upload-form" class="prototype-button primary" :disabled="busy || conflict"><Upload :size="16" />保存新版本</button></footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.prototype-upload-backdrop { position: fixed; inset: 0; z-index: var(--mj-layer-dialog); display: flex; align-items: center; justify-content: center; padding: 16px; background: rgb(15 23 42 / 40%); }
.prototype-upload-dialog { --prototype-upload-width: 680px; display: flex; width: var(--prototype-upload-width); max-width: 100%; max-height: calc(100dvh - 32px); flex-direction: column; overflow: hidden; border: 1px solid var(--mj-border); border-radius: var(--mj-dialog-radius); background: var(--mj-surface); box-shadow: 0 20px 60px rgb(15 23 42 / 20%); }
.prototype-upload-dialog-header { display: flex; flex-shrink: 0; align-items: center; justify-content: space-between; gap: var(--mj-space); border-bottom: 1px solid var(--mj-border); padding: 16px var(--prototype-drawer-padding); }
.prototype-upload-dialog-header h2 { margin: 0; color: var(--mj-text); font-size: 16px; font-weight: 600; }
.prototype-upload-dialog-body :deep(button:disabled) { cursor: not-allowed; opacity: .45; }
.prototype-upload-dialog-error { border-radius: 0; border-right: 0; border-left: 0; }
.prototype-upload-dialog-footer { display: flex; flex-shrink: 0; justify-content: flex-end; gap: 8px; border-top: 1px solid var(--mj-border); padding: 12px var(--prototype-drawer-padding); }
</style>
