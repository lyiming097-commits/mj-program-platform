<script setup>
import { computed, ref } from 'vue';
import { ChevronDown, ChevronRight } from '@lucide/vue';
import { PlatformSearchSelect } from '@platform-ui';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';

const props = defineProps({
  categoryRules: { type: Array, default: () => [] },
  assignmentPurchaserPolicy: String,
  assignmentCategoryNodes: { type: Array, default: null },
  employees: { type: Array, default: () => [] },
  canEdit: Boolean,
  
  saving: Boolean,
});
const emit = defineEmits(['assign']);

const supported = computed(() => Array.isArray(props.assignmentCategoryNodes) && props.assignmentPurchaserPolicy === "category_only");
const editable = computed(() => props.canEdit && supported.value && !props.saving);
const categoryKey = category => `${category.level}:${category.categoryId}`;
const ruleKey = rule => `${rule.level}:${rule.categoryId}`;
const needsPurchaser = category => category.productDomain !== '配套工程'
  && !(category.categoryPath || []).some(part => Number(part.level) === 1 && part.name?.trim() === '配套工程');
const collapsedCategoryKeys = ref(new Set());
const categories = computed(() => {
  const nodes = (supported.value ? props.assignmentCategoryNodes : []).filter(needsPurchaser).map(category => {
    const key = categoryKey(category);
    const index = props.categoryRules.findIndex(rule => ruleKey(rule) === key);
    return {
      ...category,
      key,
      index,
      rule: index >= 0 ? props.categoryRules[index] : null,
      ancestorKeys: (category.categoryPath || [])
        .filter(part => Number(part.level) < Number(category.level))
        .map(part => categoryKey({ level: part.level, categoryId: part.id })),
      pathText: (category.categoryPath || []).map(part => part.name).join(' / ') || '上级分类待同步',
      levelLabel: ({ 1: '一级分类', 2: '二级分类', 3: '三级分类' })[category.level] || `第${category.level}级`,
    };
  });
  const parentKeys = new Set(nodes.flatMap(category => category.ancestorKeys));
  return nodes.map(category => ({ ...category, hasChildren: parentKeys.has(category.key) }));
});
const isCategoryVisible = category => !category.ancestorKeys.some(key => collapsedCategoryKeys.value.has(key));
const toggleCategory = category => {
  if (collapsedCategoryKeys.value.has(category.key)) collapsedCategoryKeys.value.delete(category.key);
  else collapsedCategoryKeys.value.add(category.key);
};
// Include hidden source nodes so old backend rules cannot reappear as history.
const categoryIds = computed(() => new Set([
  ...categories.value.map(category => category.key),
  ...(props.assignmentCategoryNodes || []).filter(category => !needsPurchaser(category)).map(categoryKey),
]));
const historicalCategories = computed(() => props.categoryRules.filter(rule => !categoryIds.value.has(ruleKey(rule))));
const employeeOptions = computed(() => props.employees.map(row => ({
  value: row.userId,
  label: row.name,
  description: row.userId,
  searchText: [row.userId, row.pinyin, row.pinyinInitials].filter(Boolean).join(' '),
})));
const personName = userId => props.employees.find(row => row.userId === userId)?.name || userId || '未设置';
const invalidPerson = userId => Boolean(userId && !props.employees.some(row => row.userId === userId));
const historicalCategoryName = rule => {
  const label = ({ 1: '一级分类', 2: '二级分类', 3: '三级分类' })[Number(rule.level)] || '历史分类';
  return `${label} ${rule.categoryId}`;
};
</script>

<template>
  <p v-if="!supported" class="procurement-settings-field-help" role="status">{{ Array.isArray(assignmentCategoryNodes) ? "后端待发布：分类负责人规则尚未更新，此区域暂不可编辑。" : "后端待发布：一级至三级分类资料尚未接通，此区域暂不可编辑。" }}</p>
  <template v-else>
    

    <table  class="settings-assignment-table settings-assignment-category-table" aria-label="一级至三级分类采购负责人">
      <thead><tr><th scope="col">分类名称</th><th scope="col">完整分类路径</th><th scope="col">采购负责人</th></tr></thead>
      <tbody>
        <tr v-for="category in categories" v-show="isCategoryVisible(category)" :key="category.key" :data-category-key="category.key" :data-category-level="category.level">
          <th scope="row">
            <div class="settings-assignment-tree-node">
              <button
                v-if="category.hasChildren"
                type="button"
                class="settings-assignment-tree-toggle"
                :aria-expanded="!collapsedCategoryKeys.has(category.key)"
                :aria-label="`${collapsedCategoryKeys.has(category.key) ? '展开' : '折叠'}${category.pathText}下级分类`"
                @click="toggleCategory(category)"
              >
                <ChevronRight v-if="collapsedCategoryKeys.has(category.key)" :size="16" aria-hidden="true" />
                <ChevronDown v-else :size="16" aria-hidden="true" />
              </button>
              <span v-else class="settings-assignment-tree-spacer" aria-hidden="true"></span>
              <div class="settings-assignment-category-copy"><strong>{{ category.name }}</strong><small>{{ category.productDomain || '产品域待同步' }}</small></div>
            </div>
          </th>
          <td class="settings-assignment-path">{{ category.pathText }}</td>
          <td>
            <div class="pm-field settings-assignment-field">
              <ProcurementDisabledHint :disabled="!editable" :reason="saving ? '正在保存采购设置，请稍候再修改。' : '当前账号没有修改采购设置的权限，需要应用管理员权限。'">
                <PlatformSearchSelect
                  v-validation-field="{ key: `productRules.categoryPurchasers.${category.index}.userId`, applicable: category.index >= 0, required: false, value: category.rule?.userId || '', identity: category.rule }"
                  size="field"
                  :model-value="category.rule?.userId || ''"
                  :options="employeeOptions"
                  :selected-label="category.rule?.userId ? personName(category.rule.userId) : ''"
                  :disabled="!editable"
                  menu-z-index="90"
                  :aria-label="`${category.pathText}采购负责人`"
                  placeholder="未设置"
                  :clear-button-label="`清空${category.pathText}采购负责人`"
                  @update:model-value="emit('assign', category.level, category.categoryId, $event)"
                />
              </ProcurementDisabledHint>
              <p v-if="invalidPerson(category.rule?.userId)" class="settings-assignment-warning" role="status">原负责人已失效或不具备采购岗位资格，请重新选择；原配置已保留。</p>
            </div>
          </td>
        </tr>
        <tr v-if="!categories.length"><td colspan="3" class="procurement-settings-empty">暂无已同步且启用的一级至三级分类。</td></tr>
      </tbody>
    </table>
  </template>

  <section v-if="historicalCategories.length" class="settings-assignment-history" aria-label="历史分类配置">
    <h4>历史分类配置</h4>
    <p class="procurement-settings-field-help">已停用或不再同步的分类只读保留，不会自动套用到新的分类。</p>
    <dl><div v-for="rule in historicalCategories" :key="`category-${ruleKey(rule)}`"><dt>{{ historicalCategoryName(rule) }}</dt><dd>{{ personName(rule.userId) }}<small v-if="invalidPerson(rule.userId)">负责人已失效或不具备采购岗位资格</small></dd></div></dl>
  </section>
</template>
