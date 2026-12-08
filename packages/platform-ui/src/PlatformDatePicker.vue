<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { CalendarDays, ChevronLeft, ChevronRight } from '@lucide/vue';
import { pickerContains } from './picker-dom.js';
import PlatformPickerFrame from './PlatformPickerFrame.vue';
const props = defineProps({
  modelValue: { type: String, default: '' }, disabled: Boolean, required: Boolean,
  placeholder: { type: String, default: '请选择日期' }, ariaLabel: { type: String, default: '选择日期' },
  ariaDescribedby: { type: String, default: '' }, controlHeight: { type: String, default: '36px' },
  size: { type: String, default: '' }, menuWidth: { type: String, default: '304px' },
  menuWidthClass: { type: String, default: '' }, invalid: Boolean,
  menuZIndex: { type: [String, Number], default: 180 }, alignRight: Boolean,
  min: { type: String, default: '' }, max: { type: String, default: '' },
});
const emit = defineEmits(['update:modelValue', 'change']);
const uid = useId(), triggerId = `${uid}-date-trigger`, menuId = `${uid}-date-menu`;
const root = ref(null), trigger = ref(null), menu = ref(null), open = ref(false), style = ref({});
const setTrigger = frame => { trigger.value = frame?.$el || null; };
const today = () => new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' }).format(new Date());
const iso = date => `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`;
const parse = value => { const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value); if (!match) return null; const date = new Date(+match[1], +match[2]-1, +match[3]); return iso(date) === value ? date : null; };
const cursor = ref(props.modelValue || today()), focused = ref(cursor.value);
const monthDate = computed(() => parse(cursor.value) || parse(today()));
const title = computed(() => `${monthDate.value.getFullYear()}年${monthDate.value.getMonth()+1}月`);
const formatChineseDate = value => { const date = parse(value); return date ? `${date.getFullYear()}年${date.getMonth()+1}月${date.getDate()}日` : ''; };
const allowed = value => Boolean(parse(value)) && (!props.min || value >= props.min) && (!props.max || value <= props.max);
const days = computed(() => {
  const start = new Date(monthDate.value.getFullYear(), monthDate.value.getMonth(), 1);
  start.setDate(1 - (start.getDay()+6)%7);
  return Array.from({ length: 42 }, (_, index) => { const date = new Date(start); date.setDate(start.getDate()+index); const value=iso(date); return { value, day: date.getDate(), outside: date.getMonth() !== monthDate.value.getMonth(), disabled: !allowed(value) }; });
});
function position() {
  if (!open.value || !trigger.value) return;
  const r = trigger.value.getBoundingClientRect(), view = window.visualViewport;
  const left=(view?.offsetLeft || 0)+8, top=(view?.offsetTop || 0)+8, right=left+(view?.width || innerWidth)-16, bottom=top+(view?.height || innerHeight)-16;
  const width=Math.min(parseFloat(props.menuWidth) || 304,right-left), above=r.top-top, below=bottom-r.bottom;
  const up=below<350 && above>below;
  style.value={ width:`${width}px`,maxHeight:`${Math.max(100,Math.min(380,(up?above:below)-5))}px`,left:`${Math.max(left,Math.min(props.alignRight?r.right-width:r.left,right-width))}px`,top:up?'auto':`${r.bottom+5}px`,bottom:up?`${innerHeight-r.top+5}px`:'auto',zIndex:props.menuZIndex };
}
async function focusDay() { await nextTick(); menu.value?.querySelector(`[data-date="${focused.value}"]`)?.focus(); }
async function openMenu() {
  if (props.disabled) return;
  let value=props.modelValue || today();
  if (props.min && value<props.min) value=props.min;
  if (props.max && value>props.max) value=props.max;
  cursor.value=value;focused.value=value;open.value=true;
  await nextTick();position();focusDay();
}
async function closeMenu({ restoreFocus=false }={}) { if (!open.value) return;open.value=false;if(restoreFocus){await nextTick();trigger.value?.focus({preventScroll:true});} }
function choose(value) { if(props.disabled || (value && !allowed(value))) return;emit('update:modelValue',value);emit('change',value);closeMenu({restoreFocus:true}); }
function moveMonth(offset) { const date=new Date(monthDate.value.getFullYear(),monthDate.value.getMonth()+offset,1);cursor.value=iso(date); }
function outside(event) { if(open.value && !pickerContains(root.value,event.target)) closeMenu(); }
function keydown(event) {
  if (!open.value || !pickerContains(root.value,event.target)) return;
  if(event.key==='Escape'){event.preventDefault();event.stopImmediatePropagation();closeMenu({restoreFocus:true});return;}
  if (!event.target.dataset.date) return;
  const step={ArrowLeft:-1,ArrowRight:1,ArrowUp:-7,ArrowDown:7}[event.key];
  if(step){event.preventDefault();const date=parse(focused.value);date.setDate(date.getDate()+step);const value=iso(date);if(allowed(value)){focused.value=value;cursor.value=value;focusDay();}}
}
watch(()=>props.disabled,value=>{if(value)closeMenu();});
onMounted(()=>{document.addEventListener('pointerdown',outside,true);document.addEventListener('focusin',outside,true);document.addEventListener('keydown',keydown,true);window.addEventListener('resize',position);window.addEventListener('scroll',position,true);window.visualViewport?.addEventListener('resize',position);window.visualViewport?.addEventListener('scroll',position);});
onBeforeUnmount(()=>{document.removeEventListener('pointerdown',outside,true);document.removeEventListener('focusin',outside,true);document.removeEventListener('keydown',keydown,true);window.removeEventListener('resize',position);window.removeEventListener('scroll',position,true);window.visualViewport?.removeEventListener('resize',position);window.visualViewport?.removeEventListener('scroll',position);});
defineExpose({ open, openMenu, closeMenu });
</script>
<template>
  <div ref="root" class="platform-date-picker">
    <PlatformPickerFrame :id="triggerId" :ref="setTrigger" as="button" type="button" class="platform-date-picker-control" :selected="Boolean(modelValue)" :invalid="invalid" :aria-invalid="invalid || undefined" :size="size || 'control'" :style="!size ? { '--picker-height': controlHeight } : undefined" :disabled="disabled" :aria-label="ariaLabel" :aria-expanded="open" :aria-controls="menuId" aria-haspopup="dialog" :aria-describedby="ariaDescribedby || undefined" :aria-required="required || undefined" @click="open ? closeMenu() : openMenu()">
      <span>{{ formatChineseDate(modelValue) || placeholder }}</span><CalendarDays :size="14" aria-hidden="true" />
    </PlatformPickerFrame>
    <Teleport to="body">
      <div v-if="open" :id="menuId" ref="menu" class="platform-date-picker-menu" :class="menuWidthClass" :style="style" role="dialog" :aria-label="ariaLabel" :data-platform-picker-trigger="triggerId">
        <header><button type="button" aria-label="上个月" @click="moveMonth(-1)"><ChevronLeft :size="16" /></button><strong aria-live="polite">{{ title }}</strong><button type="button" aria-label="下个月" @click="moveMonth(1)"><ChevronRight :size="16" /></button></header>
        <div class="platform-date-week" aria-hidden="true"><span v-for="day in ['一','二','三','四','五','六','日']" :key="day">{{ day }}</span></div>
        <div class="platform-date-grid" role="group" :aria-label="title">
          <button v-for="day in days" :key="day.value" type="button" :data-date="day.value" :aria-label="formatChineseDate(day.value)" :aria-pressed="modelValue===day.value" :tabindex="focused===day.value?0:-1" :disabled="day.disabled" :class="{ 'is-outside':day.outside, 'is-selected':modelValue===day.value }" @focus="focused=day.value" @click="choose(day.value)">{{ day.day }}</button>
        </div>
        <footer><button type="button" @click="choose('')">清空</button><button type="button" :disabled="!allowed(today())" @click="choose(today())">今天</button><button type="button" @click="closeMenu({restoreFocus:true})">关闭</button></footer>
      </div>
    </Teleport>
  </div>
</template>
<style scoped>
.platform-date-picker{min-width:0;width:100%}.platform-date-picker-control{justify-content:space-between;color:#64748b}.platform-date-picker-control.is-selected{color:#1d4ed8}
.platform-date-picker-menu{position:fixed;box-sizing:border-box;overflow:auto;padding:9px;border:1px solid #cbd5e1;border-radius:8px;background:white;box-shadow:0 12px 28px rgb(15 23 42 / 16%);font:13px/1.4 Inter,system-ui,sans-serif;color:#475569}.platform-date-picker-menu header{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px}.platform-date-picker-menu button{display:flex;align-items:center;justify-content:center;min-height:30px;border:0;border-radius:6px;background:transparent;color:inherit;font:inherit;cursor:pointer}.platform-date-picker-menu button:hover{background:#eff6ff}.platform-date-picker-menu button:disabled{opacity:.3;cursor:not-allowed}.platform-date-week,.platform-date-grid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:3px;text-align:center}.platform-date-week{padding-bottom:5px;color:#64748b;font-size:12px}.platform-date-grid button.is-outside{color:#94a3b8}.platform-date-grid button.is-selected{background:#2563eb;color:white}.platform-date-grid button:focus-visible{outline:2px solid #93c5fd;outline-offset:0}.platform-date-picker-menu footer{display:flex;justify-content:space-between;border-top:1px solid #e2e8f0;margin-top:8px;padding-top:5px;color:#2563eb}
</style>
