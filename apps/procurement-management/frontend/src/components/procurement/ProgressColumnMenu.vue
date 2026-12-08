<script setup>
import { useListValueRangeSelection } from '../../composables/useListRangeSelection.js';
import ProcurementFilterControl from './ProcurementFilterControl.vue';
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
const props=defineProps({field:Object,anchor:Object,rows:Array,view:Object,fetchOptions:Function,fetchKey:String});
const emit=defineEmits(['close','action','filter']);
const root=ref(null),mode=ref('menu'),query=ref(''),selected=ref([]),position=ref({});
const values=ref([]),total=ref(0),page=ref(0),loading=ref(false),error=ref('');
let sequence=0,timer;
const visible=computed(()=>values.value);
async function loadOptions(reset=false){
 const current=++sequence,requested=reset?1:page.value+1;
 loading.value=true;error.value='';
 if(reset)values.value=[];
 try{
  const data=await props.fetchOptions({q:query.value,page:requested,pageSize:50});
  if(current!==sequence)return;
  values.value=[...new Set([...(reset?[]:values.value),...data.items.map(item=>String(item.value))])];
  total.value=data.total;page.value=requested;
 }catch(reason){if(current===sequence)error.value=reason.message||'候选加载失败';}
 finally{if(current===sequence)loading.value=false;}
}
watch(query,()=>{clearTimeout(timer);timer=setTimeout(()=>loadOptions(true),300);});
watch(()=>props.fetchKey,()=>{sequence++;if(mode.value==='filter')void loadOptions(true);});
function locate(){const rect=props.anchor?.getBoundingClientRect();if(rect)position.value={left:`${Math.max(8,Math.min(rect.left,innerWidth-286))}px`,top:`${Math.max(8,Math.min(rect.bottom+5,innerHeight-(mode.value==='filter'?410:355)))}px`,maxHeight:`${innerHeight-16}px`};}
function close(){emit('close');props.anchor?.focus();}
function outside(e){if(!root.value?.contains(e.target)&&e.target!==props.anchor)close();}
function key(e){
 if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close();return;}
 if(mode.value!=='menu'||!root.value?.contains(e.target))return;
 const items=[...root.value.querySelectorAll('[role="menuitem"]')],index=items.indexOf(document.activeElement);
 if(['ArrowDown','ArrowUp','Home','End'].includes(e.key)){
  e.preventDefault();const next=e.key==='Home'?0:e.key==='End'?items.length-1:(index+(e.key==='ArrowUp'?-1:1)+items.length)%items.length;items[next]?.focus();
 }
}
function filter(){const rule=props.view.rules.find(r=>r.field===props.field.key&&r.op==='in');selected.value=rule?(Array.isArray(rule.value)?[...rule.value]:String(rule.value).split(',')):[];mode.value='filter';void loadOptions(true);locate();nextTick(()=>root.value?.querySelector('input')?.focus());}
function action(name){if(name==='filter')return filter();emit('action',name);close();}
onMounted(()=>{locate();document.addEventListener('pointerdown',outside);window.addEventListener('resize',locate);window.addEventListener('scroll',locate,true);document.addEventListener('keydown',key,true);nextTick(()=>root.value?.querySelector('button')?.focus());});
onBeforeUnmount(()=>{sequence++;clearTimeout(timer);document.removeEventListener('pointerdown',outside);window.removeEventListener('resize',locate);window.removeEventListener('scroll',locate,true);document.removeEventListener('keydown',key,true);});
const selection = useListValueRangeSelection(() => mode.value === 'menu' ? [] : visible.value, {
  key: value => value,
  values: () => selected.value,
  setValues: values => { selected.value = values; },
  scope: () => [props.field.key, props.fetchKey, query.value],
});
</script>
<template>
 <Teleport to="body"><section ref="root" class="pm-column-popover" :style="position" :role="mode==='menu'?'menu':'dialog'" :aria-label="mode==='menu'?'列操作':`${field.label}列筛选`">
  <strong>{{field.label}}</strong>
  <template v-if="mode==='menu'"><button v-for="[id,label] in [['asc','升序排列'],['desc','降序排列'],['group','按字段分组'],['hide','隐藏字段'],['edit','编辑字段'],['freeze','冻结至此列'],['unfreeze','取消冻结'],['filter','按列筛选']]" :key="id" type="button" role="menuitem" @click="action(id)">{{label}}</button></template>
  <template v-else><ProcurementFilterControl inline v-validation-field="{ key: 'query', value: query }" v-model="query" type="search" :aria-label="`搜索${field.label}列值`" placeholder="搜索列值"/><label class="pm-multivalue-all pm-filter-checkbox"><input type="checkbox" :checked="visible.length > 0 && visible.every(v=>selected.includes(v))" :indeterminate.prop="visible.some(v=>selected.includes(v))&&!visible.every(v=>selected.includes(v))" @change="selection.reset();selected=$event.target.checked?[...new Set([...selected,...visible])]:selected.filter(v=>!visible.includes(v))"/>全选</label><div class="pm-multivalue-list" role="listbox" aria-multiselectable="true" :aria-label="`${field.label}列值`"><label v-for="value in visible" :key="value" class="pm-filter-checkbox" role="option" :aria-selected="selected.includes(value)"><input type="checkbox" :checked="selected.includes(value)" v-bind="selection.bind(value)"/> <span>{{value||'未填写'}}</span></label><p v-if="loading" class="pm-muted" role="status">加载候选中…</p><p v-else-if="error" role="alert">{{error}} <button type="button" class="pm-button pm-small" @click="loadOptions(!page)">重试</button></p><p v-else-if="!visible.length" class="pm-muted" role="status">无匹配选项</p><button v-if="!loading && !error && visible.length<total" type="button" class="pm-button pm-small" @click="loadOptions()">加载更多候选</button></div><footer><button type="button" class="pm-button pm-small" @click="emit('filter',null);close()">清除列筛选</button><button type="button" class="pm-button pm-primary pm-small" @click="emit('filter',selected);close()">应用筛选</button></footer></template>
 </section></Teleport>
</template>
