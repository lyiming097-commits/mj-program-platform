import { createValidationGate } from '../validation/validation-gate.js';
import { serverFieldErrors } from '../domain/form-validation.js';
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { materialPurchasersGateway } from '../data/material-purchasers-gateway.js';
import { cloneSettings } from '../domain/settings-scope.js';

export function useProcurementSettingsEditor(props, emit, business, feedback) {
  const validation = createValidationGate();
  const fieldErrors = ref({});
  const response = ref(null);
  const draft = ref(null);
  const original = ref('');
  const materialPreview = ref(null), materialReceivers = ref({});
  const loading = ref(false);
  const saving = ref(false);
  const loadError = ref('');
  const saveError = ref('');
  const retiredSectionsRemoved = computed(() => response.value?.metadata?.retiredSectionsRemoved === true);
  const baseline = computed(() => original.value ? JSON.parse(original.value) : null);
  let generation = 0;

  const dirty = computed(() => Boolean(draft.value && JSON.stringify(draft.value) !== original.value));
  const canEdit = computed(() => Boolean(response.value?.canEdit));
  const catalog = computed(() => response.value?.catalog || { productSeries: [], products: [], items: [] });
  const directories = computed(() => ({
    ...response.value?.directories,
    employees: (response.value?.directories?.employees || []).filter(row => row.roles?.some(role => ['admin', 'supervisor', 'purchaser'].includes(role))),
  }));

  function initialize(result) {
    materialPreview.value = null; materialReceivers.value = {};
    response.value = result;
    draft.value = cloneSettings(result.item.data);
    original.value = JSON.stringify(draft.value);
    loadError.value = '';
    saveError.value = '';
    fieldErrors.value = {};
    emit('dirty-change', false);
  }

  async function load() {
    if (saving.value) return;
    const request = ++generation;
    loading.value = true;
    loadError.value = '';
    draft.value = null;
    try {
      const result = await business.loadSettings('global');
      if (request === generation) initialize(result);
    } catch (error) {
      if (request === generation) {
        loadError.value = error.message || '采购设置加载失败，请重试。';
        original.value = '';
      }
    } finally {
      if (request === generation) loading.value = false;
    }
  }

  function touch() {
    emit('dirty-change', dirty.value);
  }

  function touchSeries() {
    touch();
  }

  function discard() {
    if (response.value) initialize(response.value);
  }

  async function save(confirmed = false) {
    confirmed = confirmed === true;
    if (!draft.value || !canEdit.value || saving.value) return;
    if (!validation.validate()) return;
    saving.value = true;
    fieldErrors.value = {};
    saveError.value = '';
    emit('busy-change', true);
    try {
      const item = response.value.item;
      const materialChanged = JSON.stringify(draft.value.productRules?.materialPurchasers || []) !== JSON.stringify(baseline.value.productRules?.materialPurchasers || []);
      if (materialChanged && !confirmed) {
        if (catalog.value.materialPurchasingPolicy !== 'fixed_material_v1') throw new Error('后端待发布：固定物料采购分工暂不能保存。');
        materialPreview.value = (await materialPurchasersGateway.preview({expectedVersion:item.rowVersion,data:cloneSettings(draft.value)})).item;
        const eligible = new Set(directories.value.employees.map(person => person.userId));
        materialReceivers.value = Object.fromEntries(materialPreview.value.items
          .filter(row => row.requiresReceiver && eligible.has(materialReceivers.value[row.itemId])
            && (!row.allowedUserIds.length || row.allowedUserIds.includes(materialReceivers.value[row.itemId])))
          .map(row => [row.itemId, materialReceivers.value[row.itemId]]));
        return;
      }
      initialize(await business.saveSettings('global', '', {
        expectedVersion: item.rowVersion,
        data: cloneSettings(draft.value),
        ...(materialChanged ? {materialReassignment:{previewToken:materialPreview.value?.token || '',receivers:materialReceivers.value}} : {}),
      }));
      feedback.success('采购设置已保存。');
    } catch (error) {
      fieldErrors.value = serverFieldErrors(error);
      saveError.value = error.message || '保存失败，草稿已保留。';
      feedback.error(saveError.value);
    } finally {
      saving.value = false;
      emit('busy-change', false);
    }
  }

  watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
  watch(() => props.page, (value, previous) => {
    if ((value === 'settings' || value === 'procurementSettings')
      && previous !== 'settings' && previous !== 'procurementSettings') load();
  }, { immediate: true });
  onBeforeUnmount(() => { generation += 1; emit('dirty-change', false); });

  return {
    materialPreview, materialReceivers, confirmMaterialSave:()=>save(true), refreshMaterialPreview:()=>save(false),
    validation, fieldErrors, draft, baseline, dirty, canEdit, catalog, directories, retiredSectionsRemoved,
    loading, saving, loadError, saveError, load, save, discard, touch, touchSeries,
  };
}
