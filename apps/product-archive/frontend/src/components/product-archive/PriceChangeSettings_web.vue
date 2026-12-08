<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { Settings, X, Search } from '@lucide/vue';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
import { matchesDirectorySearchKeyword } from '@platform-ui/directory-search.js';
import PeopleEditor from './ProductArchivePricePeopleEditor_web.vue';
import { CONFIG_STAGES, emptyFlowScopes, validateSingleApprovers } from './priceChangeFlow.js';
import { vFloatingLayer } from './floatingLayerDirective.js';
import { useProductArchiveWorkspaceContext } from './ProductArchiveWorkspaceContext_web';
const context = useProductArchiveWorkspaceContext();
const props = defineProps({ open: Boolean, config: Object, directory: Object, busy: Boolean, reloading: Boolean, resetKey: Number, suspended: Boolean, error: String, returnFocus: Object });
const emit = defineEmits(['close', 'save', 'dirty', 'reload']);
const scopes = ref(emptyFlowScopes()), original = ref(''), stage = ref('initiation'), search = ref(''), localError = ref('');
const panel = ref(null), tabList = ref(null);
const pickerOpen = ref(false);
const interactionSuspended = computed(() => props.suspended || pickerOpen.value);
let previousFocus = null, disposed = false;
const dirty = computed(() => JSON.stringify(scopes.value) !== original.value);
watch(() => props.open, open => { if (open) { scopes.value = JSON.parse(JSON.stringify(props.config.scopes)); original.value = JSON.stringify(scopes.value); stage.value = 'initiation'; search.value = ''; localError.value = ''; } }, { immediate: true });
watch(() => props.resetKey, () => {
  if (!props.open) return;
  scopes.value = JSON.parse(JSON.stringify(props.config.scopes)); original.value = JSON.stringify(scopes.value);
  search.value = ''; localError.value = '';
  nextTick(() => { if (!disposed && props.open) tabList.value?.querySelector('[aria-selected="true"]')?.focus(); });
});
watch([() => props.open, dirty], ([open, value]) => emit('dirty', open && value), { immediate: true, flush: 'sync' });
const options = computed(() => (props.directory?.employees || []).filter(row => matchesDirectorySearchKeyword(search.value, { names: [row.name], ids: [row.userId || row.id], pinyin: [row.pinyin], pinyinInitials: [row.pinyinInitials] })));
function choose(person) { if (!props.busy && props.config.canConfigure) scopes.value[stage.value] = { departments: [], excludedEmployees: [], employees: [{ id: String(person.userId || person.id), name: person.name }] }; }
function save() {
  if (props.busy || !props.config.canConfigure || !dirty.value) return;
  try { validateSingleApprovers(scopes.value); localError.value = ''; emit('save', JSON.parse(JSON.stringify(scopes.value))); }
  catch (error) { localError.value = error.message; }
}
function close() { if (!props.busy && !interactionSuspended.value) emit('close'); }
function selectStage(key) { if (!props.busy) { stage.value = key; search.value = ''; } }
async function navigateStages(event) {
  if (props.busy || !['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  const index = CONFIG_STAGES.findIndex(item => item.key === stage.value);
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? CONFIG_STAGES.length - 1
    : (index + (event.key === 'ArrowDown' ? 1 : -1) + CONFIG_STAGES.length) % CONFIG_STAGES.length;
  selectStage(CONFIG_STAGES[next].key);
  await nextTick(); tabList.value?.querySelector('[aria-selected="true"]')?.focus();
}
function handleKeydown(event) {
  if (!props.open || interactionSuspended.value || !panel.value) return;
  if (event.key === 'Escape') { event.preventDefault(); event.stopImmediatePropagation(); close(); return; }
  if (event.key !== 'Tab') return;
  const items = [...panel.value.querySelectorAll('button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"]')]
    .filter(element => element.tabIndex >= 0 && element.getClientRects().length);
  const first = items[0] || panel.value, last = items.at(-1) || panel.value;
  if (!panel.value.contains(document.activeElement) || document.activeElement === panel.value || (event.shiftKey ? document.activeElement === first : document.activeElement === last)) {
    event.preventDefault(); (event.shiftKey ? last : first).focus();
  }
}
watch(() => props.open, async open => {
  if (open) {
    previousFocus = props.returnFocus || document.activeElement;
    window.addEventListener('keydown', handleKeydown, true);
    await nextTick();
    if (!disposed && props.open) tabList.value?.querySelector('[aria-selected="true"]')?.focus();
  } else {
    window.removeEventListener('keydown', handleKeydown, true);
    const target = previousFocus; previousFocus = null;
    await nextTick();
    if (target?.isConnected && !target.closest('[inert]')) target.focus({ preventScroll: true });
  }
}, { immediate: true });
onBeforeUnmount(() => { disposed = true; window.removeEventListener('keydown', handleKeydown, true); emit('dirty', false); });
</script>
<template>
  <Teleport to="body">
    <div v-if="open" class="pc-settings-backdrop" v-floating-layer="context.floatingLayerBinding('priceChangeSettings')" v-backdrop-dismiss="close" :inert="interactionSuspended ? true : undefined" :aria-hidden="interactionSuspended ? 'true' : undefined">
      <section ref="panel" class="pc-settings-modal" role="dialog" aria-modal="true" aria-labelledby="price-change-settings-title" :aria-busy="busy" tabindex="-1" @click.stop>
    <header class="pc-drawer-header"><span class="pc-drawer-icon"><Settings :size="22" /></span><div class="min-w-0 flex-1"><h2 id="price-change-settings-title">流程设置</h2></div><button class="pc-icon-button" aria-label="关闭流程设置" :disabled="busy" @click="close"><X :size="20" /></button></header>
    <div class="pc-settings-layout">
      <nav ref="tabList" class="pc-settings-tabs" role="tablist" aria-label="人员配置阶段" aria-orientation="vertical" @keydown="navigateStages"><button v-for="item in CONFIG_STAGES" :id="`price-settings-tab-${item.key}`" :key="item.key" role="tab" :aria-selected="stage === item.key" :aria-controls="`price-settings-panel-${item.key}`" :tabindex="stage === item.key ? 0 : -1" :class="{ active: stage === item.key }" :disabled="busy" @click="selectStage(item.key)">{{ item.label }}</button></nav>
      <div :id="`price-settings-panel-${stage}`" class="pc-settings-content" role="tabpanel" :aria-labelledby="`price-settings-tab-${stage}`" tabindex="0">
      <PeopleEditor v-if="stage === 'initiation'" v-model="scopes.initiation" :directory="directory" :disabled="busy" :readonly="!config.canConfigure" :members="config.members.initiation" people-label="价格申请人员" picker-mode="dialog" :picker-layer="context.floatingLayerBinding('priceChangePeoplePicker')" :suspended="suspended" @picker-open="pickerOpen = $event" />
      <section v-else :key="stage" class="pc-section">
        <h3>{{ stage === 'first' ? '价格审核人员' : '价格发布人员' }}</h3>
        <p class="pc-selected-person">当前选择：{{ scopes[stage].employees[0]?.name || '未设置' }}</p>
        <template v-if="config.canConfigure">
          <label class="pc-search"><Search :size="16" /><input v-model="search" type="search" :disabled="busy" aria-label="搜索阶段人员" placeholder="姓名、工号或拼音" /></label>
          <div class="pc-person-options" role="radiogroup" :aria-label="stage === 'first' ? '选择价格审核人员' : '选择价格发布人员'">
            <label v-for="person in options" :key="person.userId || person.id"><input type="radio" :name="`approver-${stage}`" :checked="scopes[stage].employees[0]?.id === String(person.userId || person.id)" :disabled="busy" @change="choose(person)" /><span>{{ person.name }}<small>{{ person.userId || person.id }} · {{ (person.departments || []).map(item => item.name).join(' / ') }}</small></span></label>
            <p v-if="!options.length" class="pc-empty">没有匹配的人员</p>
          </div>
        </template>
      </section>
      </div>
    </div>
    <p v-if="error || localError" role="alert" class="pc-error">{{ error || localError }}<button v-if="error" class="pc-link" :disabled="busy" @click="emit('reload')">重新加载核对</button></p>
    <footer class="pc-drawer-footer"><button class="pc-button" :disabled="busy" @click="close">{{ config.canConfigure ? '取消' : '关闭' }}</button><button v-if="config.canConfigure" class="pc-button primary" :disabled="busy || !dirty" @click="save">{{ reloading ? '正在加载…' : busy ? '正在保存…' : '保存设置' }}</button></footer>
      </section>
    </div>
  </Teleport>
</template>
