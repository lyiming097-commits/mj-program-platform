<script setup>
import { computed, ref } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import { peopleOptions } from '../../data/server/options.js';
import { intakeGroups } from '../../domain/intake.js';
const props = defineProps({ state: Object, task: Object, draft: Object, errors: Object, readonly: Boolean, compactReview: Boolean });
const expanded = ref({});
const direct = computed(() => props.task.executionMode === 'direct_purchase');
const directGroup=group=>group.executionMode==='direct_purchase';
const groups = computed(() => intakeGroups(props.task, props.state));
const options = computed(() => peopleOptions(props.state,true));
function owner(group) {
  return props.draft.assignments.find(row => row.productId === group.products[0]?.id)?.purchaser || '';
}
function ownerName(group) {
  const userId = owner(group);
  if (!userId) return '请选择采购负责人';
  return props.state.server?.people.employees.find(p => p.userId === userId)?.name || props.task.server.assignments.find(a => a.taskProductId === group.products[0]?.id && a.purchaserUserId === userId)?.purchaserName || '人员已失效';
}
function assign(group, value) {
  if (props.readonly) return;
  for (const product of group.products) {
    const assignment = props.draft.assignments.find(row => row.productId === product.id);
    if (assignment) assignment.purchaser = value;
  }
}
</script>
<template>
  <section class="pm-intake-card pm-intake-assignment" :aria-label="direct?'辅料采购分工':'产品系列与采购负责人'">
    <div class="pm-intake-assignment-heading">
      <div v-if="compactReview" class="pm-intake-card-heading"><h3>采购分工</h3><span>{{ readonly ? '已确认的采购分工' : direct ? '按辅料明细指定采购负责人' : task.executionMode==='mixed'?'产品按系列分工，辅料逐行指定负责人':'按产品系列核对采购负责人' }}</span></div>
      <template v-else><h3>{{direct?'辅料采购分工':'产品系列与采购负责人'}}</h3><p class="pm-intake-help">{{ direct ? '按辅料明细指定采购负责人。' : readonly ? '已确认的产品采购分工。' : '默认采购负责人自动带入，可在本次审批中填写或更改；同一系列使用同一负责人。' }}</p></template>
    </div>
    <div v-if="groups.length" class="pm-intake-series-list">
      <div v-if="compactReview" class="pm-intake-assignment-columns" aria-hidden="true"><span>{{direct?'辅料':'系列'}}</span><span>{{direct?'需求明细':'涉及产品'}}</span><span>负责人</span><span>匹配状态</span></div>
      <div v-for="(group, index) in groups" :key="group.seriesId || index" class="pm-intake-series-row">
        <div class="pm-intake-series-details"><strong class="pm-intake-series-name">{{ group.seriesName }}</strong><small class="pm-intake-series-products">{{ group.products.map(p => directGroup(group) ? `${p.name} · ${p.code}` : p.name).join('、') }}</small><small v-for="issue in group.issues" :key="issue" class="pm-intake-missing">{{ issue }}</small><template v-if="!readonly && !owner(group)"><small v-for="warning in group.warnings" :key="warning" class="pm-muted">{{ warning }}</small></template></div>
        <div v-validation-field="{ key: `assignments.${draft.assignments.findIndex(row => row.productId === group.products[0]?.id)}.purchaser`, value: owner(group), identity: group.products[0]?.id, required: !readonly, applicable: !readonly, label: `${group.seriesName}采购负责人` }" @pm-validation-reveal="expanded[index] = true" class="pm-intake-owner">
          <div class="pm-intake-owner-result">
            <span class="pm-intake-auto">{{ readonly ? '已确认分工' : group.issues.length ? '资料待补齐' : !owner(group) ? '待指定' : !directGroup(group) && owner(group) === group.defaultPurchaserUserId ? '自动匹配' : '主管指定' }}</span>
            <div v-if="compactReview && !readonly" class="pm-intake-owner-name pm-intake-owner-inline">
              <PlatformSearchSelect :model-value="owner(group)" :options="options" :placeholder="ownerName(group)" :aria-label="`${group.seriesName}采购负责人`" :menu-z-index="180" @update:model-value="assign(group, $event)" />
              <span class="pm-required" aria-hidden="true">*</span>
            </div>
            <strong v-else class="pm-intake-owner-name">{{ ownerName(group) }}<span v-if="!readonly" class="pm-required" aria-hidden="true"> *</span></strong>
            <button v-if="!compactReview && !directGroup(group) && !readonly" type="button" class="pm-link pm-intake-adjust" :aria-expanded="Boolean(expanded[index])" :aria-label="`${group.seriesName}${expanded[index] ? '收起' : '调整'}`" @click="expanded[index] = !expanded[index]">{{ expanded[index] ? '收起' : '调整' }}</button>
          </div>
          <div v-if="!compactReview && (directGroup(group) || expanded[index]) && !readonly" class="pm-intake-owner-editor"><PlatformSearchSelect :model-value="owner(group)" :options="options" :aria-label="`${group.seriesName}采购负责人`" :menu-z-index="180" @update:model-value="assign(group, $event)" /></div>
        </div>
      </div>
    </div>
    <p v-else class="pm-intake-missing">暂无可分工的产品，请先补齐结构化产品明细。</p>
    <template v-for="product in task.server.products" :key="product.id">
      <label v-if="product.supply === 'pending' && !readonly" class="pm-field">
        <span>{{ product.itemName }} · 待确认办理方式</span>
        <PlatformSearchSelect :model-value="draft.assignments.find(a=>a.productId===product.id)?.supply || ''" :options="[{value:'make',label:'自制'},{value:'buy',label:'外购'},{value:'outsource',label:'委外'}]" :aria-label="`${product.itemName}办理方式`" @update:model-value="draft.assignments.find(a=>a.productId===product.id).supply=$event" />
      </label>
      <p v-else-if="product.sourceProductId && readonly" class="pm-muted">{{ product.itemName }} · {{ {make:'自制',buy:'外购',outsource:'委外',pending:'待确认办理方式'}[product.supply] }}</p>
    </template>
  </section>
</template>
