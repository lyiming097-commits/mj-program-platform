<script setup>
import { onBeforeUnmount, shallowRef, useTemplateRef } from "vue";
import { LocateFixed, MapPin, Navigation, Search, X } from "lucide-vue-next";
import { useAmapPicker } from "@/composables/useAmapPicker";
import AppDrawer from "@/shared/AppDrawer.vue";

const props = defineProps({ open: Boolean, initial: { type: Object, default: () => ({}) } });
const emit = defineEmits(["close", "select"]);
const mapElement = useTemplateRef("mobileMap");
const { places, centerAddress, loading, locating, notice, error, locate, searchPlaces, chooseCenter, choosePlace } = useAmapPicker(mapElement, props.initial);
const placeQuery = shallowRef("");
let searchTimer;
function select(value) { if (value) emit("select", value); }
function runSearch() { window.clearTimeout(searchTimer); searchPlaces(placeQuery.value); }
function scheduleSearch() { window.clearTimeout(searchTimer); searchTimer = window.setTimeout(runSearch, 260); }
function clearSearch() { placeQuery.value = ""; runSearch(); }
onBeforeUnmount(() => window.clearTimeout(searchTimer));
</script>

<template>
  <AppDrawer :open="open" title="选择采集地点" mobile nested @close="emit('close')"><div class="mobile-picker"><form class="place-search" role="search" @submit.prevent="runSearch"><Search :size="16" aria-hidden="true" /><label class="sr-only" for="mobile-place-search">搜索采集地点</label><input id="mobile-place-search" v-model="placeQuery" type="search" placeholder="搜索地点名称或地址" autocomplete="off" @input="scheduleSearch" /><button v-if="placeQuery" type="button" aria-label="清除地点搜索" @click="clearSearch"><X :size="15" /></button></form><section class="map-wrap"><div ref="mobileMap" class="map"></div><MapPin class="pin" :size="38" fill="#2563eb" /><button type="button" :disabled="locating" aria-label="回到当前位置" @click="locate"><LocateFixed :size="18" /></button></section><p v-if="notice" class="notice">{{ notice }}</p><section class="places"><header><Navigation :size="14" /><strong>{{ placeQuery.trim() ? '搜索结果' : '附近地点' }}</strong><span aria-live="polite">{{ loading ? '加载中' : `${places.length + 1} 个` }}</span></header><button type="button" :disabled="!centerAddress" @click="select(chooseCenter())"><LocateFixed :size="16" /><div><strong>地图中心位置</strong><span>{{ centerAddress || '正在解析地址' }}</span></div></button><button v-for="place in places" :key="place.id" type="button" @click="select(choosePlace(place))"><MapPin :size="16" /><div><strong>{{ place.name }}</strong><span>{{ place.detail }}</span></div></button><div v-if="!loading && error" class="empty-state">{{ error }}</div></section></div></AppDrawer>
</template>

<style scoped>
.mobile-picker { display: flex; height: calc(100dvh - 80px); flex-direction: column; margin: -14px; }.place-search{position:relative;display:flex;min-height:56px;flex:0 0 auto;align-items:center;border-bottom:1px solid #dfe6ee;background:#f8fafc;padding:7px 12px}.place-search>svg{position:absolute;left:24px;color:#94a3b8;pointer-events:none}.place-search input{width:100%;height:42px;border:1px solid #cbd5e1;border-radius:7px;outline:0;background:#fff;padding:0 40px;color:#1e293b;font-size:14px}.place-search input:focus{border-color:#2563eb;box-shadow:0 0 0 2px #dbeafe}.place-search input::-webkit-search-cancel-button{display:none}.place-search button{position:absolute;right:16px;display:grid;width:34px;height:34px;place-items:center;border:0;border-radius:6px;background:transparent;color:#64748b}.sr-only{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;clip-path:inset(50%)}.map-wrap { position: relative; height: 42%; min-height: 230px; border-bottom: 1px solid #dfe6ee; }.map { position: absolute; inset: 0; }.pin { position: absolute; top: 50%; left: 50%; transform: translate(-50%, -100%); color: #fff; filter: drop-shadow(0 4px 5px rgba(15,23,42,.25)); }.map-wrap > button { position: absolute; right: 13px; bottom: 13px; display: grid; width: 42px; height: 42px; place-items: center; border: 1px solid #d5dfeb; border-radius: 6px; background: #fff; color: #2563eb; }.notice { margin: 0; border-bottom: 1px solid #fde68a; background: #fffbeb; padding: 7px 12px; color: #92400e; font-size: 10px; }.places { min-height: 0; flex: 1; overflow-y: auto; }.places > header { display: flex; height: 40px; align-items: center; gap: 6px; border-bottom: 1px solid #dfe6ee; padding: 0 12px; color: #2563eb; }.places header strong { color: #0f172a; font-size: 11px; }.places header span { margin-left: auto; color: #94a3b8; font-size: 9px; }.places > button { display: grid; width: 100%; min-height: 64px; grid-template-columns: 30px minmax(0, 1fr); align-items: center; gap: 7px; border: 0; border-bottom: 1px solid #edf1f5; background: #fff; padding: 9px 12px; text-align: left; }.places button div { min-width: 0; }.places button strong, .places button span { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.places button strong { font-size: 12px; }.places button span { margin-top: 4px; color: #64748b; font-size: 10px; }
</style>
