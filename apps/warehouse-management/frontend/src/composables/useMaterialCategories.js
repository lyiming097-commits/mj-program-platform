import {computed, ref, watch} from 'vue';
import {useWarehouseStore} from '@/data/warehouseStore.js';

export function useMaterialCategories() {
  const {state, load} = useWarehouseStore();
  const localError = ref('');
  let request = 0;
  async function reload() {
    const ticket = ++request;
    localError.value = '';
    try { await load(undefined, null, ['materialCategoryNodes'], {force:true}); }
    catch (failure) { if(ticket === request) localError.value = failure.message || '分类加载失败'; }
  }
  watch(() => state.meta.companyId, () => {
    request++; localError.value='';
    if(!['loaded','loading'].includes(state.collectionStatus.materialCategoryNodes)) void reload();
  }, {immediate:true});
  return {nodes:computed(() => state.materialCategoryNodes), loading:computed(() => state.collectionStatus.materialCategoryNodes === 'loading'),
    error:computed(() => state.collectionErrors.materialCategoryNodes || localError.value), reload};
}
