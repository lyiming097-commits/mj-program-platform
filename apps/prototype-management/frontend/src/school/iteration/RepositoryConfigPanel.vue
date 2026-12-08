<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, useId, watch } from 'vue';
import { ChevronRight, GitBranch, RefreshCw } from '@lucide/vue';
import { operationLabels, repositoryOperationState, canRetryRepositoryOperation, time } from './contracts';
import type { RepositoryConfig, Service } from './contracts';
const props = defineProps<{ service: Service; identityKey?: string; suspended?: boolean; recycled?: boolean; collapsible?: boolean }>();
const emit = defineEmits<{ changed: []; 'dirty-change': [boolean]; 'busy-change': [boolean] }>();
const data = ref<RepositoryConfig | null>(null), error = ref(''), loading = ref(false), busy = ref(false), conflict = ref(false);
const draft = reactive({ remote_url: '', default_branch: 'main', artifact_directory: '', entry_path: '' });
const configHelpId = useId();
const contentId = useId(), expanded = ref(false);
const showConfiguration = computed(() => !props.collapsible || expanded.value);
const repositoryStatus = computed(() => {
  if (!data.value) return loading.value ? '正在读取…' : '状态暂不可用';
  if (data.value.enabled) return '已启用 · 配置已锁定';
  return data.value.configured ? '已配置 · 尚未启用' : '未绑定';
});
const configSources = { repository: '仓库配置', project: '网页后备配置', auto: '自动识别' };
const initial = ref(''), confirmation = ref(false), bump = ref('patch');
const dirty = computed(() => !!initial.value && initial.value !== JSON.stringify(draft));
const active = computed(() => data.value?.operations.some(op => ['queued','running','reconcile'].includes(op.status)));
const locked = computed(() => !!props.recycled || !data.value?.canConfigure || data.value.enabled || !!active.value || busy.value || props.suspended || conflict.value);
let sequence = 0, alive = true, controller: AbortController | null = null, timer: ReturnType<typeof setTimeout> | undefined;
watch(dirty, v => emit('dirty-change', v), { flush: 'sync' });
watch(busy, v => emit('busy-change', v), { flush: 'sync' });
function completedOperations(value: RepositoryConfig): string {
  return value.operations.filter(op => op.kind === 'initialize'
    ? op.result.initializationStatus === 'completed' : op.status === 'succeeded')
    .map(op => op.id + ':' + (op.result.versionLabel || '')).join('|');
}
function apply(value: RepositoryConfig, preserve = false) {
  data.value = value;
  if (!preserve) {
    Object.assign(draft, { remote_url: value.remoteUrl, default_branch: value.defaultBranch, artifact_directory: value.artifactDirectory, entry_path: value.entryPath });
    initial.value = JSON.stringify(draft);
  }
}
async function load(preserve = false) {
  const n = ++sequence; controller?.abort(); controller = new AbortController(); loading.value = true;
  try {
    const value = await props.service.repository(controller.signal);
    if (!alive || n !== sequence) return;
    const previous = data.value ? completedOperations(data.value) : null;
    apply(value, preserve || dirty.value);
    if (previous !== null && previous !== completedOperations(value)) emit('changed');
    clearTimeout(timer);
    if (value.operations.some(op => (['queued','running'].includes(op.status) || ['queued','running'].includes(op.result.importStatus || '')))) timer = setTimeout(() => { void load(true); }, 2000);
  } catch(e) {
    if (alive && n === sequence && (e as Error).name !== 'AbortError') error.value = Number((e as any).status || (e as any).code) === 404
      ? '仓库接口尚未部署，请在后端升级后重试。' : (e as Error).message;
  } finally { if (n === sequence) loading.value = false; }
}
async function run(fn: () => Promise<unknown>) {
  if (busy.value || props.suspended) return;
  const n = sequence; busy.value = true; error.value = '';
  try { await fn(); if (alive && n === sequence) await load(); }
  catch(e) { if (alive && n === sequence) { error.value = (e as Error).message; conflict.value = Number((e as any).status || (e as any).code) === 409; } }
  finally { if (alive) busy.value = false; }
}
async function save() {
  if (locked.value || !data.value) return;
  const token = sequence;
  await run(async () => {
    const value = await props.service.saveRepository({ ...draft, revision: data.value!.revision });
    if (!alive || token !== sequence) return;
    apply(value); emit('changed');
  });
}
async function act(action: 'check' | 'import') {
  if (!data.value || !data.value.canConfigure || props.recycled || active.value || dirty.value || conflict.value) return;
  if (action === 'import' && !confirmation.value) return;
  await run(async () => {
    await props.service.repositoryAction(action, { revision: data.value!.revision, enable: !data.value!.enabled, bump: bump.value });
    if (action === 'import') confirmation.value = false;
  });
}
watch(() => props.identityKey, () => { data.value = null; initial.value = ''; error.value = ''; conflict.value = false; void load(); }, { immediate: true });
onBeforeUnmount(() => { alive = false; sequence++; controller?.abort(); clearTimeout(timer); emit('dirty-change', false); emit('busy-change', false); });
defineExpose({ discard: () => { if (data.value) apply(data.value); confirmation.value = false; }, refresh: () => load(true) });
</script>
<template>
  <section class="repository-config" aria-label="Git 仓库配置">
    <div class="repository-heading">
      <h3>
        <button v-if="collapsible" type="button" class="repository-disclosure" :disabled="suspended"
          :aria-expanded="expanded" :aria-controls="contentId" @click="expanded = !expanded">
          <ChevronRight :size="16" aria-hidden="true"/>Git 仓库
        </button>
        <template v-else><GitBranch :size="18" aria-hidden="true"/>Git 仓库</template>
      </h3>
      <span v-if="collapsible || data">{{ repositoryStatus }}</span>
      <span v-if="collapsible && !expanded && active" role="status">有仓库操作待处理</span>
      <span v-if="collapsible && !expanded && dirty">有未保存配置</span>
      <button v-show="showConfiguration" type="button" class="repository-button" :disabled="loading || busy || suspended"
        @click="conflict = false; error = ''; load(true)"><RefreshCw :size="14"/>重新读取</button>
    </div>
    <div v-show="showConfiguration" :id="contentId" class="repository-content">
    <p v-if="loading && !data" role="status">正在读取仓库配置…</p>
    <p v-if="error" role="alert" class="repository-error">{{ error }}</p>
    <template v-if="data">
      <p v-if="!data.available" role="status" class="repository-notice">Git 接入不可用：请由服务端管理员检查公司实例地址、连接策略和服务账号 Secret。</p>
      <form @submit.prevent="save">
        <p :id="configHelpId">仓库根目录 prototype.config.json 优先；以下目录和入口作为后备配置。</p>
        <fieldset :disabled="locked" :aria-describedby="configHelpId" class="repository-fields">
          <label class="repository-url">仓库地址<input v-model="draft.remote_url" type="url" required maxlength="1024" placeholder="http://172.16.100.20/zhuwang/test.git" autocomplete="off" /></label>
          <label>主分支<input v-model="draft.default_branch" required maxlength="128" autocomplete="off" /></label>
          <label>静态产物目录<input v-model="draft.artifact_directory" maxlength="1024" placeholder="留空表示仓库根目录" autocomplete="off" /></label>
          <label>HTML 入口（选填）<input v-model="draft.entry_path" maxlength="1024" placeholder="留空时自动识别 HTML 入口" autocomplete="off" /></label>
        </fieldset>
        <div v-if="data.canConfigure && !recycled" class="repository-actions">
          <button v-if="!data.enabled" type="submit" class="repository-button primary" :disabled="locked || !data.available">保存配置</button>
          <button type="button" class="repository-button" :disabled="busy || active || dirty || suspended || !data.configured || !data.available || conflict" @click="act('check')">连接检查</button>
          <small v-if="dirty">请先保存配置再检查或导入。</small>
        </div>
      </form>
      <div v-if="data.canConfigure && data.configured && !recycled" class="repository-import">
        <label class="repository-check"><input v-model="confirmation" type="checkbox" :disabled="busy || active || suspended"/>{{ data.enabled ? '确认将主分支当前 Commit 导入为新的内部正式版本' : '确认导入主分支并启用仓库模式；启用后配置锁定，原型改由仓库生成' }}</label>
        <div class="repository-actions"><label>版本递增<select v-model="bump" :disabled="busy || active || suspended"><option value="patch">patch</option><option value="minor">minor</option><option value="major">major</option></select></label><button type="button" class="repository-button primary" :disabled="!confirmation || busy || active || dirty || suspended || !data.available || conflict" @click="act('import')">{{ data.enabled ? '导入新的正式版本' : '启用并导入首版' }}</button></div>
      </div>
      <p v-if="data.remoteHead">主线 Commit：<code>{{ data.remoteHead }}</code></p>
      <ol v-if="data.operations.length" class="repository-operations" aria-label="仓库操作记录">
        <li v-for="op in data.operations" :key="op.id">
          <div>
            <strong>{{ operationLabels[op.kind] }}</strong>
            <span :class="{ 'repository-error': op.result.initializationStatus !== 'superseded' && (['failed','reconcile'].includes(op.status) || ['failed','cancelled','reconcile'].includes(op.result.importStatus || '') || !!op.result.importError) }">
              {{ repositoryOperationState(op) }}
            </span>
            <time>{{ time(op.createdAt) }}</time>
          </div>
          <template v-if="op.result.initializationStatus === 'superseded'">
            <details v-if="op.result.importError || op.error">
              <summary>历史失败原因</summary>
              <p>{{ op.result.importError || op.error }}</p>
            </details>
          </template>
          <template v-else>
            <p v-if="op.error" role="alert">{{ op.error }}</p>
            <p v-if="op.result.importError" role="alert">{{ op.result.importError }}</p>
          </template>
          <p v-if="op.result.codeCommit">代码提交：<code>{{ op.result.codeCommit }}</code></p>
          <p v-if="op.result.syncError" role="alert">{{ op.result.syncError }}</p>
          <p v-if="op.result.message">{{ op.result.message }}</p>
          <p v-if="op.result.resolvedConfig">实际目录：<code>{{ op.result.resolvedConfig.artifactDirectory || "/" }}</code>（{{ configSources[op.result.resolvedConfig.artifactDirectorySource] }}） · HTML 入口：<code>{{ op.result.resolvedConfig.entryPath }}</code>（{{ configSources[op.result.resolvedConfig.entryPathSource] }}）</p>
          <p v-if="op.result.versionLabel">{{ op.result.versionLabel }}</p>
          <p v-if="op.result.fileCount">{{ op.result.fileCount }} 个静态文件 · {{ ((op.result.size || 0) / 1048576).toFixed(2) }} MB</p>
          <button v-if="data.canConfigure && !recycled && canRetryRepositoryOperation(op)" type="button" class="repository-button" :disabled="busy || suspended" @click="run(() => service.retryOperation(op.id))">
            {{ op.status === 'reconcile' || ['commit','initialize'].includes(op.kind) ? '核对原操作结果' : '重试操作' }}
          </button>
          <button v-if="data.canConfigure && !recycled && ['queued','running'].includes(op.status) && ['check','import','sync'].includes(op.kind)" type="button" class="repository-button" :disabled="busy || suspended" @click="run(() => service.cancelOperation(op.id))">取消操作</button>
        </li>
      </ol>
    </template>
    </div>
  </section>
</template>
<style scoped>
.repository-content { display: grid; gap: var(--repository-gap); }
.repository-disclosure {
  display: inline-flex;
  align-items: center;
  gap: var(--mj-space-2, 8px);
  padding: 2px 0;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
}
.repository-disclosure[aria-expanded="true"] svg { transform: rotate(90deg); }
.repository-config{--repository-gap:var(--mj-space-4,16px);--repository-radius:var(--mj-control-radius,8px);display:grid;gap:var(--repository-gap);padding:var(--mj-space-5,20px);border:1px solid var(--mj-border,#e2e8f0);border-radius:var(--repository-radius);background:var(--mj-surface,#fff);margin-block:var(--repository-gap);font-size:var(--mj-font-size-sm,14px)}
.repository-heading,.repository-heading h3,.repository-actions,.repository-operations li>div{display:flex;align-items:center;gap:var(--mj-space-2,8px);flex-wrap:wrap}.repository-heading h3{margin:0;font-size:inherit}.repository-heading>span{color:var(--mj-muted,#64748b)}.repository-heading>button{margin-left:auto}
.repository-fields{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:var(--repository-gap);padding:0;border:0;min-width:0}.repository-url{grid-column:1/-1}.repository-fields label,.repository-actions>label{display:grid;gap:var(--mj-space-2,8px);min-width:0}.repository-config input:not([type=checkbox]),.repository-config select{width:100%;box-sizing:border-box;border:1px solid var(--mj-border,#cbd5e1);border-radius:var(--repository-radius);padding:var(--mj-space-2,8px) var(--mj-space-3,12px);background:var(--mj-surface,#fff);color:inherit;font:inherit}.repository-config input:focus-visible,.repository-config select:focus-visible,.repository-button:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:2px}.repository-actions{margin-top:var(--mj-space-3,12px)}
.repository-button{display:inline-flex;align-items:center;gap:var(--mj-space-2,8px);border:1px solid var(--mj-border,#cbd5e1);border-radius:var(--repository-radius);padding:var(--mj-space-2,8px) var(--mj-space-3,12px);font:inherit;background:var(--mj-surface,#fff);color:inherit;cursor:pointer}.repository-button.primary{background:var(--mj-primary,#2563eb);border-color:var(--mj-primary,#2563eb);color:white}.repository-button:disabled{opacity:.5;cursor:not-allowed}
.repository-config p{margin:0;overflow-wrap:anywhere}.repository-error{color:var(--mj-danger,#b91c1c)}.repository-notice{padding:var(--mj-space-3,12px);background:var(--mj-surface-soft,#f8fafc);border-radius:var(--repository-radius)}.repository-import{border-top:1px solid var(--mj-border,#e2e8f0);padding-top:var(--repository-gap)}.repository-check{display:flex;gap:var(--mj-space-2,8px);align-items:flex-start}.repository-check input{margin-top:3px}.repository-operations{display:grid;gap:var(--mj-space-3,12px);list-style:none;padding:0;margin:0}.repository-operations li{display:grid;gap:var(--mj-space-2,8px);border-top:1px solid var(--mj-border,#e2e8f0);padding-top:var(--mj-space-3,12px)}.repository-operations time{color:var(--mj-muted,#64748b);margin-left:auto}.repository-config code{overflow-wrap:anywhere}.repository-config small{color:var(--mj-muted,#64748b)}
</style>
