import {defineAsyncComponent, h} from 'vue';
import WarehouseLoadingState from './WarehouseLoadingState.vue';

export function lazyView(loader) {
  let pending;
  const load = () => pending ||= Promise.resolve().then(loader).catch(error => {
    pending = undefined;
    throw error;
  });
  const component = defineAsyncComponent({
    loader:load, delay:0, timeout:30000,
    loadingComponent:{render:()=>h(WarehouseLoadingState,{label:'正在加载…'})},
    errorComponent:{render:()=>h('div',{class:'app-state-card app-state-card-error',role:'alert'},[
      h('span','页面组件加载失败，请重新加载。'),
      // Reload also clears the browser's failed module cache. Existing App
      // beforeunload protection still covers any underlying unsaved draft.
      h('button',{type:'button',class:'app-retry-button',onClick:()=>window.location.reload()},'重新加载'),
    ])},
  });
  // Download only the requested route while its data loads; mounting still
  // waits for the existing App loading and navigation guards.
  component.preload = load;
  return component;
}
