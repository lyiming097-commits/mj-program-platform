<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue';
import { ArrowUp, Paperclip, ClipboardPaste, X, FileText, FileSpreadsheet, FileImage, FileVideo, Play } from '@lucide/vue';
import ComposerActionMenu from './ComposerActionMenu.vue';
import VoiceProposalEditor from '../school/VoiceProposalEditor.vue';
import { useComposerAttachments } from '../composables/composer-attachments.js';
import { useModalFocus } from '../composables/useModalFocus.js';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
import { PROPOSAL_ACCEPT, clipboardImages, proposalFileError } from '../ui/proposal-composer.js';
const props=defineProps({ modelValue:String, files:{type:Array,default:()=>[]}, projectId:String, disabled:Boolean, sending:Boolean, sendDisabled:Boolean, inputLocked:Boolean, sendLabel:{type:String,default:'发送提议'}, placeholder:{type:String,default:'输入提议，粘贴图片或拖入附件…'}, error:String, invalid:Boolean });
const emit=defineEmits(['update:modelValue','update:files','submit','busy-change','overlay-change']);
const root=ref(null), editor=ref(null), picker=ref(null), actionMenu=ref(null), voiceTarget=ref(null), fileError=ref(''), media=ref(null), dragging=ref(false);
let composing = false;
const id=useId();
const cards = useComposerAttachments(() => props.files);
const previewPanel = ref(null), previewClose = ref(null), previewVideo = ref(null), previewTrigger = ref(null), previewError = ref(false);
const removalLocked = computed(() => props.disabled || props.sending || props.inputLocked);
useModalFocus(computed(() => !!media.value), previewPanel, { initialFocus: previewClose, returnFocus: previewTrigger, onEscape: closePreview });
watch(media, value => emit('overlay-change', !!value));
watch(() => props.files, files => { if (media.value && !files.includes(media.value.file)) closePreview(); }, { flush: 'sync' });
function fileIcon(card) {
  if (card.kind === 'video') return FileVideo;
  if (card.kind === 'image') return FileImage;
  return /\.(xlsx?|csv)$/i.test(card.file.name) ? FileSpreadsheet : FileText;
}
async function removeFile(index) {
  if (removalLocked.value) return;
  emit('update:files', props.files.filter((_, i) => i !== index));
  await nextTick();
  const buttons = root.value?.querySelectorAll('.composer-remove:not(:disabled)');
  if (buttons?.length) buttons[Math.min(index, buttons.length - 1)].focus({ preventScroll: true });
  else focus();
}
function closeMenu(focus=false){actionMenu.value?.close(focus);}
function focus(){editor.value?.focus();}
function addFiles(list, clipboard=false){if(props.disabled||props.inputLocked)return false;const selected=[...list];const message=proposalFileError(props.modelValue,[...props.files,...selected],true);if(message){fileError.value=message;return false;}if(clipboard)selected.filter(f=>f.type.startsWith('image/')).forEach(f=>clipboardImages.add(f));fileError.value='';emit('update:files',[...props.files,...selected]);return true;}
function transfer(event){const files=[...(event.clipboardData?.files || event.dataTransfer?.files || [])];if(!files.length)return;if(event.target.closest('input,textarea')&&!files.length)return;event.preventDefault();event.stopImmediatePropagation();dragging.value=false;addFiles(files,event.type==='paste');}
async function paste(){closeMenu();fileError.value='';try{if(navigator.clipboard?.read){const items=await navigator.clipboard.read(), files=[];let text='';for(const item of items){const type=item.types.find(t=>!t.startsWith('text/'));if(type){const blob=await item.getType(type);files.push(new File([blob],`粘贴图片-${Date.now()}-${files.length+1}.${type.split('/')[1]==='jpeg'?'jpg':type.split('/')[1]}`,{type}));}else if(item.types.includes('text/plain'))text+=(await (await item.getType('text/plain')).text());}if(files.length)addFiles(files,true);if(text)editor.value?.insertText(text);if(!files.length&&!text)fileError.value='剪贴板没有可读取的内容，请选择文件或在输入框按 Ctrl/⌘+V。';}else if(navigator.clipboard?.readText){editor.value?.insertText(await navigator.clipboard.readText());}else throw Error();}catch{fileError.value='浏览器未提供剪贴板内容，请在输入框按 Ctrl/⌘+V，或选择文件。';}focus();}
function handleEscape(event) {
  if (!dismissPopup()) return;
  event.preventDefault();
  event.stopPropagation();
}
function sendOnEnter(event) {
  if (event.isComposing || event.keyCode === 229 || composing) return;
  event.preventDefault();
  if (!event.repeat && !props.disabled && !props.sendDisabled) emit('submit');
}
function stopPreviewVideo() { const video = previewVideo.value; if (video) { video.pause(); video.removeAttribute('src'); video.load(); } }
function closePreview() { stopPreviewVideo(); media.value = null; if (!previewTrigger.value?.isConnected) nextTick(focus); }
function preview(card, event) { closeMenu(); previewTrigger.value = event.currentTarget; previewError.value = false; media.value = card; }
function dismissPopup(){return actionMenu.value?.dismissPopup() || false;}
function reset(){closePreview();closeMenu();fileError.value='';composing=false;focus();}
defineExpose({addFiles,focus,reset,closeMenu,dismissPopup});
onBeforeUnmount(stopPreviewVideo);
</script>
<template>
<div ref="root" class="proposal-composer-wrap" @keydown.esc="handleEscape" @paste.capture="transfer" @drop.capture="transfer" @dragover.prevent="dragging=!disabled" @dragleave.self="dragging=false">
  <div class="proposal-composer" data-mj-field-surface :aria-invalid="invalid || undefined" :class="{'is-dragging':dragging,'is-invalid':invalid}">
    <slot name="context"/>
    <div v-if="files.length" class="proposal-composer-files" role="group" aria-label="待提交附件">
      <div v-for="(card,index) in cards" :key="card.file" class="composer-file">
        <button v-if="card.kind !== 'file'" type="button" class="composer-thumbnail" :aria-label="`${card.kind === 'video' ? '查看视频' : '查看图片'} ${card.file.name}`" @click="preview(card,$event)">
          <img v-if="card.thumbnail && !card.failed" :src="card.thumbnail" alt="" @error="card.failed=true"/>
          <component :is="fileIcon(card)" v-else :size="24" aria-hidden="true"/>
          <Play v-if="card.kind === 'video' && card.thumbnail && !card.failed" class="composer-video-mark" :size="18" aria-hidden="true"/>
        </button>
        <span v-else class="composer-thumbnail composer-file-icon" role="img" :aria-label="`附件 ${card.file.name}`"><component :is="fileIcon(card)" :size="24" aria-hidden="true"/></span>
        <button type="button" class="composer-remove" :aria-label="`移除附件 ${card.file.name}`" :disabled="removalLocked" @click.stop="removeFile(index)"><span class="composer-remove-badge"><X :size="12" aria-hidden="true"/></span></button>
      </div>
    </div>
    <VoiceProposalEditor ref="editor" :controls-target="voiceTarget" :project-id="projectId" :model-value="modelValue" :disabled="disabled || inputLocked" plain auto-resize :editor-id="`${id}-detail`" aria-label="提议内容" :placeholder="placeholder" :invalid="invalid" :show-paste-button="false" @keydown.enter.exact="sendOnEnter" @compositionstart="composing = true" @compositionend="composing = false" @update:model-value="emit('update:modelValue',$event)" @busy-change="emit('busy-change',$event)" @preview-open-change="emit('overlay-change',$event)"/>
    <p v-if="fileError || error" class="composer-error" role="alert">{{fileError || error}}</p>
    <div class="proposal-composer-controls">
      <div class="composer-left-controls">
        <ComposerActionMenu ref="actionMenu" label="提议操作" :boundary="root" :disabled="disabled || inputLocked" v-slot="{ close }">
          <button type="button" role="menuitem" @click="close(); picker.click()"><Paperclip :size="16"/>添加附件</button>
          <button type="button" role="menuitem" @click="paste"><ClipboardPaste :size="16"/>粘贴</button>
          <slot name="actions" :close="closeMenu"/>
        </ComposerActionMenu>
        <slot name="after-plus" :close="closeMenu"/>
      </div>
      <div class="composer-send-controls">
        <div ref="voiceTarget" class="composer-voice-target"></div>
        <button type="button" class="composer-send" :aria-label="sending?'正在发送提议':sendLabel" :title="`${sendLabel}（Enter，Shift + Enter 换行）`" :disabled="disabled || sendDisabled" @click="emit('submit')"><ArrowUp :size="21"/></button>
      </div>
    </div>
    <input ref="picker" type="file" multiple :accept="PROPOSAL_ACCEPT" hidden aria-label="选择提议附件" @change="addFiles($event.target.files);$event.target.value=''"/>
  </div>
  <slot name="status"/>
  <Teleport to="body">
    <div v-if="media" v-backdrop-dismiss="closePreview" class="proposal-composer-lightbox">
      <div ref="previewPanel" class="composer-preview-panel" role="dialog" aria-modal="true" :aria-label="media.kind === 'video' ? '查看待提交视频' : '查看待提交图片'" tabindex="-1">
        <button ref="previewClose" type="button" class="composer-icon composer-preview-close" :aria-label="media.kind === 'video' ? '关闭视频' : '关闭图片'" @click="closePreview"><X :size="24"/></button>
        <p v-if="previewError" class="composer-preview-error" role="alert">浏览器无法预览此文件，附件已保留，可继续发送。</p>
        <video v-else-if="media.kind === 'video'" ref="previewVideo" :src="media.url" controls preload="metadata" playsinline :aria-label="`待提交视频 ${media.file.name}`" @error="previewError=true"/>
        <img v-else :src="media.url" :alt="media.file.name" @error="previewError=true"/>
      </div>
    </div>
  </Teleport>
</div>
</template>
<style scoped>
.proposal-composer-wrap{--composer-radius:12px;--composer-control:32px;--voice-input-min-height:48px;--voice-input-max-height:min(32vh,240px);position:relative;width:100%;min-width:0;color:var(--mj-text,#334155)}
.proposal-composer{width:100%;border:1px solid var(--mj-border,#e2e8f0);border-radius:var(--composer-radius);background:var(--mj-surface,#fff);padding:12px;box-shadow:none}
.proposal-composer:focus-within,.is-dragging{border-color:var(--mj-primary,#2563eb)}.is-invalid{border-color:var(--mj-danger,#dc2626)}
.proposal-composer-controls,.composer-left-controls,.composer-send-controls{display:flex;align-items:center;gap:6px}.proposal-composer-controls{justify-content:space-between;margin-top:8px}.composer-voice-target{display:flex;align-items:center;flex-wrap:wrap;justify-content:flex-end}.composer-icon,.composer-send,.composer-left-controls :deep(.composer-icon){display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;width:var(--composer-control);height:var(--composer-control);border:0;border-radius:50%;background:transparent;color:var(--mj-muted,#64748b);cursor:pointer}.composer-icon:hover,.composer-left-controls :deep(.composer-icon:hover){background:var(--mj-primary-soft,#eff6ff);color:var(--mj-primary,#2563eb)}.composer-send{background:var(--mj-primary,#2563eb);color:white}.composer-icon:disabled,.composer-send:disabled,.composer-left-controls :deep(.composer-icon:disabled){opacity:.45;cursor:not-allowed}.composer-icon:focus-visible,.composer-send:focus-visible,.composer-left-controls :deep(.composer-icon:focus-visible){outline:2px solid var(--mj-primary,#2563eb);outline-offset:2px}
.proposal-composer-files{--composer-file-width:80px;--composer-file-height:64px;--composer-file-gap:8px;--composer-file-radius:8px;--composer-remove-hit:24px;--composer-remove-size:16px;--composer-file-padding:4px;display:flex;flex-wrap:wrap;align-content:flex-start;gap:var(--composer-file-gap);max-height:calc(2 * var(--composer-file-height) + var(--composer-file-gap) + 2 * var(--composer-file-padding));overflow:auto;padding:var(--composer-file-padding);margin-bottom:var(--composer-file-gap);scrollbar-width:thin}
.composer-file{position:relative;flex:0 0 var(--composer-file-width);height:var(--composer-file-height)}
.composer-thumbnail{--mj-control-height:var(--composer-file-height);display:flex;align-items:center;justify-content:center;width:100%;height:100%;min-height:0;overflow:hidden;border:1px solid var(--mj-border,#e2e8f0);border-radius:var(--composer-file-radius);background:var(--mj-surface-soft,#f8fafc);padding:0;color:var(--mj-muted,#64748b);cursor:zoom-in}
.composer-thumbnail img{display:block;width:100%;height:100%;object-fit:contain}.composer-file-icon{cursor:default}.composer-thumbnail:focus-visible,.composer-remove:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:2px}
.composer-video-mark{position:absolute;inset:0;margin:auto;border-radius:50%;background:var(--mj-body,#475569);color:var(--mj-surface,#fff);padding:3px;box-sizing:content-box}
.composer-remove{--mj-control-height:var(--composer-remove-hit);position:absolute;z-index:1;top:calc((var(--composer-remove-size) - var(--composer-remove-hit)) / 2);right:calc((var(--composer-remove-size) - var(--composer-remove-hit)) / 2);display:flex;align-items:center;justify-content:center;width:var(--composer-remove-hit);height:var(--composer-remove-hit);min-height:var(--composer-remove-hit);border:0;border-radius:50%;padding:0;background:transparent;cursor:pointer}
.composer-remove-badge{display:flex;align-items:center;justify-content:center;width:var(--composer-remove-size);height:var(--composer-remove-size);border-radius:50%;background:var(--mj-muted,#64748b);color:var(--mj-surface,#fff)}.composer-remove:hover .composer-remove-badge{background:var(--mj-body,#475569)}.composer-remove:disabled{opacity:.45;cursor:not-allowed}
.composer-error{color:var(--mj-danger,#dc2626);font-size:12px;margin:6px 0}
.proposal-composer-lightbox{--composer-control:32px;position:fixed;inset:0;z-index:2000;display:flex;overflow:auto;background:#0f172ae6;padding:24px}
.composer-preview-panel{position:relative;display:grid;place-items:center;flex-shrink:0;margin:auto;outline:none}.composer-preview-panel :is(img,video){display:block;max-width:calc(var(--prototype-desktop-width,100vw) * .9);max-height:85vh;object-fit:contain}.composer-preview-panel .composer-preview-close{position:fixed;right:24px;top:20px;z-index:1;background:var(--mj-surface,#fff)}.composer-preview-error{padding:24px;color:var(--mj-surface,#fff)}

.proposal-composer :deep(.voice-proposal-editor>textarea){font-size:14px;border-radius:0}.proposal-composer :deep(.voice-editor-feedback){font-size:11px}
</style>
