<script setup>
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue';
import VChart from 'vue-echarts';
import { registerMap, use } from 'echarts/core';
import { MapChart } from 'echarts/charts';
import { TooltipComponent, VisualMapComponent } from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
import { ChevronLeft, Flag } from '@lucide/vue';
import { cityFeatureCollection, cityMapRows, customerCityCode, customerInProvince, geometryBounds, MUNICIPALITY_CODES, UNMATCHED_CITY } from './customer-city-map_web.js';
import { loadCityGeometry } from './customer-city-geometry_web.js';
import { MAP_FLIGHT_MOTION, provinceOutlinePath } from './customer-map-flight_web.js';
import { MAP_BASE_COLOR, MAP_BORDERS, MAP_CHART_INIT_OPTIONS, MAP_CITY_SELECTION } from './customer-map-style_web.js';
import { isMapPrimaryClick } from './customer-map-drag_web.js';
import { formatMapMetric } from './customer-map-metrics_web.js';
import { customerMapLocation, locationInGeometry } from './customer-map-location_web.js';

use([MapChart, TooltipComponent, VisualMapComponent, SVGRenderer]);
const props = defineProps({
  province: { type: Object, required: true },
  customers: { type: Array, default: () => [] },
  controlsBottom: { type: Number, default: 160 },
  phase: { type: String, default: 'cities' },
  reveal: { type: Number, default: 1 },
  focusStyle: { type: Object, default: () => ({}) },
  provinceColor: { type: String, default: MAP_BASE_COLOR },
  loading: Boolean,
  dragging: Boolean,
  listOpen: Boolean,
  allowLocationEdits: Boolean,
  selectedCity: { type: String, default: '' },
  metric: { type: String, default: '客户数量' },
});
const emit = defineEmits(['back', 'city', 'all', 'layout', 'customer', 'opportunity']);
const geometry = shallowRef(null);
const loading = ref(false);
const error = ref('');
const zoomKey = ref(0);
const cityChart = ref(null);
const mapFrame = ref(null);
const outlinePixels = shallowRef(null);
let layoutSignature = '';
let layoutWidth = 0;
let layoutHeight = 0;
let request = 0;
const rows = computed(() => cityMapRows(props.province, props.customers, props.metric));
const total = computed(() => rows.value.reduce((sum, row) => sum + row.customerCount, 0));
const opportunityMode = computed(() => props.metric === '现有商机');
const recordName = computed(() => opportunityMode.value ? '商机' : '客户');
const sortedRows = computed(() => [...rows.value].sort((a,b) => b.value - a.value));
const cityMapName = computed(() => `crm-cities-${props.province.code}`);
const outlineName = computed(() => `crm-province-outline-${props.province.code}`);
const representedCodes = computed(() => new Set(geometry.value?.features.map(f => String(f.properties.code)) || []));
const missingBoundaries = computed(() => rows.value.filter(row => row.code !== UNMATCHED_CITY && !representedCodes.value.has(row.code)));
const locationRows = computed(() => {
  const province = props.province;
  const cities = MUNICIPALITY_CODES.has(String(province.code)) ? [province] : province.cities ?? [];
  const selectedCode = props.selectedCity === '未匹配城市' ? UNMATCHED_CITY
    : cities.find(city => city.name === props.selectedCity)?.code;
  return props.customers.filter(customer => !customer.deleted && customer.addressScope !== 'overseas'
    && customerInProvince(customer, province) && (!selectedCode || customerCityCode(customer, province) === String(selectedCode)));
});
const cityBoundaries = computed(() => new Map(geometry.value?.features.map(feature => [String(feature.properties.code), feature.geometry])));
function locationError(customer, location) {
  if (!geometry.value) return '';
  const cityBoundary = cityBoundaries.value.get(customerCityCode(customer, props.province));
  if (locationInGeometry(location, cityBoundary || geometry.value.outline)) return '';
  return cityBoundary ? '坐标不在客户登记的城市范围内' : '坐标不在客户登记的省份范围内';
}
const locations = computed(() => {
  if (!geometry.value) return [];
  return locationRows.value.flatMap(customer => {
    const locationCustomer = customer.mapCustomer || customer;
    const location = customerMapLocation(locationCustomer);
    return location && !locationError(locationCustomer, location) ? [{ customer, location }] : [];
  });
});
const locationStatus = computed(() => {
  const locatedIds = new Set(locations.value.map(item => item.customer.id));
  const pending = locationRows.value.filter(customer => !locatedIds.has(customer.id));
  return { marked: locatedIds.size, pending: pending.length, canLocate: !opportunityMode.value && props.allowLocationEdits && pending.some(customer => customer.canEdit === true) };
});
const pins = computed(() => {
  const chart = cityChart.value;
  const frame = outlinePixels.value;
  if (!chart?.convertToPixel || !frame || props.phase !== 'cities') return [];
  return locations.value.flatMap(({ customer, location }) => {
    const pixel = chart.convertToPixel({ seriesIndex: 0 }, [location.lng, location.lat]);
    return Array.isArray(pixel) && pixel.every(Number.isFinite) ? [{ customer, location, x: pixel[0], y: pixel[1] }] : [];
  });
});

function countText(value) {
  return `${value || 0} 家`;
}
const escape = text => String(text ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
async function load() {
  const current = ++request;
  geometry.value = null;
  outlinePixels.value = null;
  layoutSignature = '';
  layoutWidth = layoutHeight = 0;
  loading.value = true;
  error.value = '';
  const province = props.province;
  try {
    const data = await loadCityGeometry(province.code);
    if (current !== request) return;
    registerMap(`crm-cities-${province.code}`, cityFeatureCollection(data, province));
    registerMap(`crm-province-outline-${province.code}`, {type:'FeatureCollection', features:[{
      type:'Feature', properties:{name:province.name}, geometry:data.outline,
    }]});
    geometry.value = data;
    zoomKey.value += 1;
  } catch {
    if (current === request) error.value = '市级地图暂时无法加载，仍可从城市列表查看客户。';
  } finally {
    if (current === request) loading.value = false;
  }
}
watch(() => props.province, load, { immediate: true });
onBeforeUnmount(() => { request += 1; });

const outlinePath = computed(() => geometry.value ? provinceOutlinePath(geometry.value.outline) : '');
const outlineBounds = computed(() => geometry.value ? geometryBounds(geometry.value.outline) : null);
const revealStyle = computed(() => ({
  transition: `opacity ${props.phase === 'returning' ? MAP_FLIGHT_MOTION.hide : MAP_FLIGHT_MOTION.reveal}ms ${MAP_FLIGHT_MOTION.easing}`,
}));
const outlineViewBox = computed(() => {
  if (!geometry.value) return '';
  const [[west,north],[east,south]] = outlineBounds.value;
  return `${west} ${-north} ${east-west} ${north-south}`;
});
function notifyLayout(force = false) {
  if (!geometry.value || !cityChart.value || !mapFrame.value) return;
  const width = mapFrame.value.clientWidth;
  const height = mapFrame.value.clientHeight;
  // Hover, tooltip and filtering redraws keep the same projection. Avoid a
  // deep getOption clone and forced geometry measurements on every render.
  if (!force && layoutSignature && width === layoutWidth && height === layoutHeight) return;
  // The parent chart can resize first; wait for this chart's own resize render.
  if (cityChart.value.getWidth && (cityChart.value.getWidth() !== width || cityChart.value.getHeight() !== height)) return;
  // ECharts emits an initial render while its coordinate system is still being created.
  if (!layoutSignature && cityChart.value.getOption && !cityChart.value.getOption()?.series?.length) return;
  const bounds = outlineBounds.value;
  const points = bounds.map(point => cityChart.value.convertToPixel?.({seriesIndex:0}, point));
  const valid = points.every(point => Array.isArray(point) && point.every(Number.isFinite));
  if (!valid && typeof cityChart.value.convertToPixel === 'function') return;
  const pixels = valid ? {x:Math.min(points[0][0],points[1][0]), y:Math.min(points[0][1],points[1][1]),
    width:Math.abs(points[1][0]-points[0][0]), height:Math.abs(points[1][1]-points[0][1])} : null;
  const rect = mapFrame.value.getBoundingClientRect();
  const payload = {code:String(props.province.code),bounds,pixels,frame:{x:rect.x,y:rect.y,width:rect.width,height:rect.height}};
  const signature = JSON.stringify(payload);
  layoutWidth = width;
  layoutHeight = height;
  if (!force && signature === layoutSignature) return;
  if (signature !== layoutSignature) outlinePixels.value = pixels;
  layoutSignature = signature;
  emit('layout', payload);
}
watch([geometry, cityChart], () => nextTick(notifyLayout), {flush:'post'});
function isBlankAt(clientX, clientY) {
  const chart = cityChart.value?.chart;
  if (props.phase !== 'cities' || loading.value || error.value || !chart) return false;
  const rect = chart.getDom().getBoundingClientRect();
  if (!rect.width || !rect.height) return false;
  // Undo the CSS camera transform before asking the renderer about shapes and labels.
  // topTarget also includes the silent province outline, not just clickable cities.
  const x = (clientX - rect.left) * chart.getWidth() / rect.width;
  const y = (clientY - rect.top) * chart.getHeight() / rect.height;
  return !chart.getZr().findHover(x, y).topTarget;
}
defineExpose({ refreshLayout: () => notifyLayout(true), isBlankAt, locationError });

const option = computed(() => {
  if (!geometry.value) return {};
  const max = Math.max(1, ...rows.value.map(row => row.value));
  const displayedRows = rows.value.filter(row => representedCodes.value.has(row.code));
  const layout = {type:'map', roam:false, selectedMode:false, boundingCoords:outlineBounds.value,
    layoutCenter:['50%','50%'], layoutSize:'90%'};
  return {
    animation:false,
    tooltip:{trigger:'item',appendTo:element=>element.closest('.crm-city-map'),className:'crm-city-map-tooltip',
      backgroundColor:'rgba(255,255,255,0.97)',borderColor:'#d1dfd7',textStyle:{color:'#374151'},
      formatter:({data}) => {
        if (!data) return '';
        const information = opportunityMode.value
          ? `商机数量：${data.customerCount} 条<br/>商机金额：${formatMapMetric(data.opportunityAmount, '现有商机')}`
          : `客户数量：${countText(data.customerCount)}<br/>商机金额：${formatMapMetric(data.opportunityAmount, '现有商机')}<br/>成交金额：${formatMapMetric(data.dealAmount, '历史成交')}`;
        return `<strong>${escape(data.name)}</strong><br/>${information}<br/><span style="color:#64748b;font-size:12px">点击查看${recordName.value}</span>`;
      }},
    visualMap:{show:false,seriesIndex:1,min:0,max,calculable:false,left:12,bottom:12,itemWidth:12,itemHeight:80,
      text:[formatMapMetric(max,props.metric),formatMapMetric(0,props.metric)],textStyle:{color:'#64748b',fontSize:11},inRange:{color:[MAP_BASE_COLOR,'#8ec9a7','#4ba574','#288753','#165733']}},
    series:[
      {...layout,name:'省份轮廓',map:outlineName.value,silent:true,itemStyle:{areaColor:MAP_BASE_COLOR,...MAP_BORDERS.province},emphasis:{disabled:true},data:[]},
      {...layout,name:'市级客户地图',map:cityMapName.value,itemStyle:{...MAP_BORDERS.city},
        label:{show:true,color:'#203d2e',fontSize:12,textBorderColor:'rgba(255,255,255,0.85)',textBorderWidth:3},
        labelLayout:({dataIndex})=>({hideOverlap:displayedRows[dataIndex]?.name !== props.selectedCity}),
        emphasis:{label:{show:true,fontWeight:600},itemStyle:{areaColor:null,color:null,...MAP_BORDERS.emphasis}},
        data:displayedRows.map(row=>{
          const selected = row.name === props.selectedCity;
          const label = {color:row.value > max * 0.6 ? '#fff' : '#203d2e',fontWeight:400,textBorderWidth:row.value > max * 0.6 ? 0 : 3,
            ...(selected ? {...MAP_CITY_SELECTION.label,formatter:`${row.name} · ${props.metric === '客户数量' ? row.customerCount + '家' : formatMapMetric(row.value,props.metric,true)}`} : {formatter:'{b}'})};
          return {...row,
            itemStyle:selected ? {...MAP_CITY_SELECTION.itemStyle} : {...MAP_BORDERS.city},
            label,
            emphasis:{label:{...label,fontWeight:selected ? MAP_CITY_SELECTION.label.fontWeight : 600},
              itemStyle:selected ? {...MAP_CITY_SELECTION.itemStyle,areaColor:'inherit',color:'inherit'} : undefined},
          };
        })},
      {...layout,name:'省界',map:outlineName.value,silent:true,itemStyle:{areaColor:'transparent',...MAP_BORDERS.province},emphasis:{disabled:true},data:[]},
    ],
  };
});
function clickCity(params) {
  if (props.dragging || !isMapPrimaryClick(params)) return;
  if (props.phase !== 'cities') return;
  if (params.seriesName !== '市级客户地图') return;
  const row = rows.value.find(row => row.name === params.name);
  if (row) emit('city', row);
}

function onWheel() {
  cityChart.value?.dispatchAction?.({ type: 'hideTip' });
}
</script>

<template>
  <section class="crm-city-map absolute inset-0 z-10" :data-flight-phase="phase" :aria-label="`${province.name}市级客户地图`"
    :style="{ overflow: phase === 'cities' ? 'hidden' : 'visible' }"
    @wheel="onWheel">
    <div ref="mapFrame" class="absolute bottom-3 left-0" :class="listOpen ? 'right-0 top-3' : 'right-[180px] top-[118px]'" :aria-busy="loading || props.loading || phase === 'zooming' || phase === 'splitting'">
      <div v-if="loading" role="status" class="flex h-full items-center justify-center text-sm text-gray-500">市级地图加载中…</div>
      <div v-else-if="error" role="alert" class="flex h-full flex-col items-center justify-center gap-3 text-sm text-gray-600">
        <p>{{ error }}</p>
        <button type="button" class="rounded-md border border-gray-200 bg-white px-3 py-1.5 text-blue-600" @click="load">重新加载市级地图</button>
      </div>
      <div v-else class="crm-city-flight-layer absolute inset-0" :style="focusStyle">
        <v-chart :key="`${province.code}-${zoomKey}`" ref="cityChart" :option="option" :init-options="MAP_CHART_INIT_OPTIONS" autoresize style="height:100%;width:100%" :style="{...revealStyle,opacity:reveal}" :inert="phase !== 'cities' ? true : undefined" @click="clickCity" @rendered="notifyLayout()" />
        <div v-if="pins.length" class="crm-customer-pin-layer">
          <button v-for="{ customer, location, x, y } in pins" :key="customer.id" type="button" class="crm-customer-pin"
            :style="{ left: `${x}px`, top: `${y}px` }" :title="[location.label || customer.name, location.precision].filter(Boolean).join(' · ')"
            :aria-label="`查看${customer.name}的${recordName}详情`" @click="emit(opportunityMode ? 'opportunity' : 'customer', customer)">
            <Flag :size="21" aria-hidden="true" />
            <span class="crm-customer-pin-label" aria-hidden="true">{{ customer.name }}</span>
          </button>
        </div>
        <svg v-if="outlinePixels" aria-hidden="true" class="crm-province-flight-outline pointer-events-none absolute" :viewBox="outlineViewBox" preserveAspectRatio="none"
          :style="{...revealStyle,left:`${outlinePixels.x}px`,top:`${outlinePixels.y}px`,width:`${outlinePixels.width}px`,height:`${outlinePixels.height}px`,opacity:1-reveal}">
          <path :d="outlinePath" :fill="provinceColor" fill-rule="evenodd" :stroke="MAP_BORDERS.province.borderColor" :stroke-width="MAP_BORDERS.province.borderWidth" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke" />
        </svg>
      </div>
    </div>
    <div v-if="phase === 'cities' && (locationStatus.marked || locationStatus.pending)" data-map-control class="crm-city-location-status" :aria-label="`${recordName}定位状态`">
      <span>{{ locationStatus.marked }} 已标注</span>
      <span v-if="locationStatus.pending">{{ locationStatus.pending }} {{ opportunityMode ? '条无位置' : '待定位' }}</span>
      <button v-if="locationStatus.canLocate" type="button" title="公开地点查询暂不可用" disabled>按地址定位</button>
    </div>
    <div v-if="!listOpen" data-map-control class="absolute bottom-4 right-4 flex w-[160px] flex-col overflow-hidden rounded-md border border-gray-200 bg-white/90 shadow-sm backdrop-blur" :style="{top: `${controlsBottom}px`}" @wheel.stop>
      <div class="flex shrink-0 items-center border-b border-gray-200">
        <button type="button" aria-label="返回全国地图" title="返回全国地图" class="ml-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-gray-500 hover:bg-gray-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-600" @click="emit('back')">
          <ChevronLeft class="h-5 w-5" aria-hidden="true" />
        </button>
        <button type="button" data-map-all class="min-w-0 flex-1 px-2 py-2.5 text-left text-xs font-semibold text-[#2d8459] hover:bg-[#edf5f1]" @click="emit('all')">查看本区域客户 · {{ props.loading ? '—' : total }}</button>
      </div>
      <nav aria-label="城市客户列表" class="min-h-0 flex-1 overflow-y-auto py-1">
        <button v-for="row in sortedRows" :key="row.code" type="button" class="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs text-gray-600 hover:bg-[#edf5f1] hover:text-[#2d8459]" :aria-label="`${row.name}，${props.loading ? '加载中' : row.customerCount + ' 家客户'}`" @click="emit('city',row)">
          <span class="min-w-0 leading-5">{{ row.name }}</span><span class="shrink-0 tabular-nums text-[#2d8459]">{{ props.loading ? '—' : formatMapMetric(row.value, props.metric, true) }}</span>
        </button>
      </nav>
      <p v-if="!loading && !error && missingBoundaries.length" class="border-t border-gray-100 px-3 py-2 text-[11px] leading-4 text-gray-400">部分城市无保留边界，可从列表查看。</p>
    </div>
  </section>
</template>

<style scoped>
.crm-customer-pin-layer { position:absolute; inset:0; z-index:3; pointer-events:none; }
.crm-customer-pin { position:absolute; display:grid; place-items:center; width:24px; height:24px; transform:translate(-4px,-20px); color:#b91c1c; pointer-events:auto; }
.crm-customer-pin svg { fill:#dc2626; filter:drop-shadow(0 0 1px white); }
.crm-customer-pin-label { position:absolute; bottom:100%; left:0; display:none; width:max-content; max-width:180px; overflow:hidden; padding:2px 5px; border:1px solid #fecaca; border-radius:4px; background:#fff; color:#7f1d1d; font-size:12px; line-height:14px; font-weight:600; text-overflow:ellipsis; white-space:nowrap; }
.crm-customer-pin:is(:hover,:focus-visible) { z-index:1; }
.crm-customer-pin:is(:hover,:focus-visible) .crm-customer-pin-label { display:block; }
.crm-city-location-status { position:absolute; bottom:10px; left:12px; z-index:12; display:flex; align-items:center; gap:8px; max-width:calc(100% - 24px); padding:4px 7px; overflow-x:auto; border:1px solid var(--mj-border,#dbe4df); border-radius:5px; background:var(--mj-surface,#fff); color:var(--mj-body,#475569); font-size:11px; white-space:nowrap; }
.crm-city-location-status button { flex:none; padding:1px 5px; border:1px solid var(--mj-border,#cbd5e1); border-radius:4px; background:#f8fafc; color:var(--mj-primary,#1d4ed8); font-weight:600; opacity:.45; }
@media (prefers-reduced-motion: reduce) {
  .crm-city-flight-layer > .echarts, .crm-province-flight-outline { transition: none !important; }
}
</style>
