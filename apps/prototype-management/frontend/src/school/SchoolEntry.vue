<script setup lang="ts">
import { onBeforeUnmount } from 'vue';
import { nextTick, ref, watch } from 'vue';
import { Copy, ExternalLink, GraduationCap } from '@lucide/vue';

defineProps<{ allowed: boolean }>();
const defaultUrl = 'https://school.hzmaijie.com:4433/#/login?role=school';
let entryUrl = '';
try {
  const url = new URL(String(import.meta.env.VITE_SCHOOL_ENTRY_URL || defaultUrl).trim());
  if (['http:', 'https:'].includes(url.protocol) && !url.username && !url.password) entryUrl = url.href;
} catch { /* An invalid deployment address is shown as a page error. */ }



const address = ref<HTMLTextAreaElement | null>(null);
const copying = ref(false), notice = ref(''), error = ref('');
let addressObserver: ResizeObserver | undefined;
watch(address, field => {
  addressObserver?.disconnect();
  if (!field) return;
  let width = -1;
  const fitAddress = () => {
    if (field.clientWidth === width) return;
    width = field.clientWidth;
    field.style.height = 'auto';
    field.style.height = `${field.scrollHeight + field.offsetHeight - field.clientHeight}px`;
  };
  fitAddress();
  addressObserver = new ResizeObserver(fitAddress);
  addressObserver.observe(field);
}, { flush: 'post' });




async function copyLink() {
  if (copying.value || !entryUrl) return;
  copying.value = true; notice.value = ''; error.value = '';
  const previous = document.activeElement as HTMLElement | null;
  let copied = false;
  try {
    if (navigator.clipboard?.writeText) { await navigator.clipboard.writeText(entryUrl); copied = true; }
  } catch { /* Fall back for HTTP deployments and denied clipboard permissions. */ }
  if (!copied && address.value?.isConnected) {
    address.value.focus(); address.value.select();
    try { copied = document.execCommand('copy'); } catch { copied = false; }
  }
  copying.value = false;
  await nextTick();
  if (copied) {
    notice.value = '校方入口链接已复制。';
    if (previous?.isConnected) previous.focus({ preventScroll: true });
  } else {
    error.value = '无法自动复制，已选中入口地址，请手动复制。';
    address.value?.focus(); address.value?.select();
  }
}
onBeforeUnmount(() => addressObserver?.disconnect());
</script>

<template>
  <section class="school-entry" aria-label="校方入口">
    <div v-if="!allowed" class="school-entry-state">
      <h1>暂无访问权限</h1><p>请联系应用管理员分配访问权限。</p>
    </div>

    <div v-else class="school-entry-panel">
      <header class="school-entry-heading">
        <h1><GraduationCap :size="18" aria-hidden="true" />校方入口</h1>
        <p>打开校方系统，或复制链接发送给校方。</p>
      </header>
      <div class="school-entry-body">
        <p v-if="!entryUrl" class="school-entry-error" role="alert">校方入口地址配置无效，请联系管理员。</p>
        <div v-else class="school-entry-field">
          <label for="school-entry-address">校方入口链接</label>
          <div class="school-entry-link-row">
            <textarea id="school-entry-address" ref="address" :value="entryUrl" readonly rows="1" spellcheck="false" />
            <div class="school-entry-actions">
              <a class="school-entry-button school-entry-primary" :href="entryUrl" target="_blank" rel="noopener noreferrer" aria-label="直接进入校方系统（新标签页）"><ExternalLink :size="16" aria-hidden="true" />直接进入</a>
              <button class="school-entry-button" type="button" :disabled="copying" @click="copyLink"><Copy :size="16" aria-hidden="true" />{{ copying ? '复制中…' : '复制链接' }}</button>
            </div>
          </div>
          <div class="school-entry-feedback">
            <p v-if="notice" class="school-entry-notice" role="status">{{ notice }}</p>
            <p v-if="error" class="school-entry-error" role="alert">{{ error }}</p>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.school-entry {
  --entry-content-padding: 20px;
  --entry-address-basis: 420px;
  --entry-address-line-height: 20px;
  --entry-address-padding-y: 7px;
  --entry-control-font-size: 13px;
  --entry-title-size: 18px;
  --entry-field-focus: var(--mj-field-focus-border, #60a5fa);
  --entry-field-shadow: var(--mj-field-focus-shadow, 0 0 0 3px rgb(96 165 250 / 13%));
  display: flex; flex-direction: column; flex: 1; min-width: 0; min-height: 0; padding: var(--mj-space); overflow: auto;
  color: var(--mj-text); font-size: var(--mj-text-size);
}
.school-entry-panel {
  display: flex; flex-direction: column; flex: 1; width: 100%; min-width: 0; min-height: 0;
  overflow: hidden; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); background: var(--mj-surface);
}
.school-entry-heading { display: flex; align-items: center; flex-wrap: wrap; flex-shrink: 0; gap: var(--mj-space); padding: var(--mj-space) var(--entry-content-padding); border-bottom: 1px solid var(--mj-border); }
.school-entry-heading h1 { display: flex; align-items: center; gap: 8px; margin: 0; font-size: var(--entry-title-size); font-weight: 600; }
.school-entry-heading h1 svg { flex-shrink: 0; color: var(--mj-primary); }
.school-entry-heading p { margin: 0; color: var(--mj-muted); font-size: var(--mj-caption-size); }
.school-entry-body { flex: 1; min-height: 0; min-width: 0; overflow: auto; padding: var(--entry-content-padding); }
.school-entry-field { display: flex; flex-direction: column; gap: 8px; min-width: 0; }
.school-entry-field label { color: var(--mj-muted); font-size: var(--mj-caption-size); }
.school-entry-link-row { display: flex; align-items: flex-start; flex-wrap: wrap; gap: var(--mj-space); min-width: 0; }
.school-entry-field textarea { display: block; flex: 1 1 var(--entry-address-basis); width: 100%; min-width: min(100%, var(--entry-address-basis)); max-width: 100%; min-height: var(--mj-control-height); resize: none; overflow: hidden; margin: 0; border: var(--mj-field-border-width, 1px) solid var(--mj-field-border, var(--mj-border)); border-radius: var(--mj-field-radius, var(--mj-control-radius)); padding: var(--entry-address-padding-y) var(--mj-field-padding-x, 10px); background: var(--mj-field-background, var(--mj-surface)); color: var(--mj-field-text, var(--mj-body)); font: inherit; font-size: var(--entry-control-font-size); line-height: var(--entry-address-line-height); overflow-wrap: anywhere; }
.school-entry-field textarea:focus { outline: none; border-color: var(--entry-field-focus); box-shadow: var(--entry-field-shadow); }
.school-entry-actions { display: flex; flex: 0 0 auto; flex-wrap: wrap; gap: 8px; }
.school-entry-button { display: inline-flex; align-items: center; justify-content: center; gap: 7px; min-height: var(--mj-control-height); padding: 0 var(--mj-space); border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); background: var(--mj-surface); color: var(--mj-body); font: inherit; font-size: var(--entry-control-font-size); font-weight: 600; white-space: nowrap; text-decoration: none; cursor: pointer; }
.school-entry-button:hover { background: var(--mj-surface-soft); }
.school-entry-primary { border-color: var(--mj-primary); background: var(--mj-primary); color: var(--mj-surface); }
.school-entry-primary:hover { border-color: var(--mj-primary-hover); background: var(--mj-primary-hover); }
.school-entry-button:focus-visible { outline: 2px solid var(--mj-primary); outline-offset: 2px; }
.school-entry-button:disabled { opacity: .6; cursor: not-allowed; }
.school-entry-feedback { min-height: var(--entry-address-line-height); }
.school-entry-notice, .school-entry-error { margin: 0; font-size: var(--mj-caption-size); overflow-wrap: anywhere; }
.school-entry-notice { color: var(--mj-success); }
.school-entry-error { color: var(--mj-danger); }
.school-entry-state { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--mj-space); min-height: 240px; text-align: center; color: var(--mj-muted); }
.school-entry-state h1 { margin: 0; color: var(--mj-text); font-size: var(--entry-title-size); font-weight: 600; }
.school-entry-state p { margin: 0; }
.school-entry { --entry-title-size: 16px; padding: var(--entry-workspace-inset, 0px); overflow: hidden; }
</style>
