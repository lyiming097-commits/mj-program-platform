<script setup>
import { useListValueRangeSelection } from '../../composables/useListRangeSelection.js';
import ProcurementFilterControl from './ProcurementFilterControl.vue';
import { createValidationGate } from '../../validation/validation-gate.js';
import { tableSettingsRules, tableSettingsSection } from '../../validation/table-settings-rules.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import { computed, ref, watch } from "vue";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "@lucide/vue";
import { PlatformConfirmDialog } from "@platform-ui";
import BusinessDialog from "./BusinessDialog.vue";
import { OPERATORS, tableFields, validTableConfig } from "../../domain/progress-table.js";
const validation = createValidationGate();
const props = defineProps({
  open: Boolean,
  kind: String,
  view: Object,
  suspended: Boolean,
  canDelete: Boolean,
  table: Object,
  fetchOptions: Function,
  filterScope: String,
});
const emit = defineEmits(["close", "save", "remove", "dirty-change"]);
const draft = ref(null),
  snapshot = ref(""),
  fieldQuery = ref(""),
  error = ref(""),
  deleteConfirm = ref(false);
const labels = {
  fields: "字段管理",
  filters: "筛选条件",
  groups: "分组",
  sorts: "排序",
  new: "新增视图",
  manage: "管理当前视图",
  editField: "编辑字段",
};
const editingField=ref(''),fieldDraft=ref(null);
const visibleKind=ref(props.kind), groupIds=ref([]);
const rowIds=new WeakMap();
let nextRowId=0;
function rowKey(row){if(!rowIds.has(row))rowIds.set(row,++nextRowId);return rowIds.get(row);}
const validationRules=()=>tableSettingsRules(draft.value,definitions.value,fieldDraft.value);
function revealError(key){const section=tableSettingsSection(key);if(section)visibleKind.value=section;}
function addGroup(){draft.value.groups.push('customer');groupIds.value.push(crypto.randomUUID());}
function removeGroup(index){draft.value.groups.splice(index,1);groupIds.value.splice(index,1);}
const definitions=computed(()=>tableFields(draft.value?.metadata || props.table || {}));
const options=computed(()=>definitions.value.map(f=>({value:f.key,label:f.label,searchText:f.group})));
const fieldOptions=computed(()=>definitions.value.filter(f=>`${f.label}${f.group}`.includes(fieldQuery.value)));
const choicesFor=key=>definitions.value.find(f=>f.key===key)?.options || [];
const peopleFields = new Set(['business','sales','buyer','technical']);
const providers = new Map();
function personOptions(field) {
 if (!peopleFields.has(field) || !props.fetchOptions) return null;
 if (!providers.has(field)) providers.set(field, args => props.fetchOptions({...args, field, table:draft.value.metadata}));
 return providers.get(field);
}
function ruleOptions(rule) {
 return [...new Set([...choicesFor(rule.field), ...(rule.value ? [rule.value] : [])])].map(value=>({value,label:value}));
}
const ordered=computed(()=>draft.value?[...draft.value.columns.map(key=>definitions.value.find(f=>f.key===key)).filter(Boolean),...fieldOptions.value.filter(f=>!draft.value.columns.includes(f.key))].filter(f=>`${f.label}${f.group}`.includes(fieldQuery.value)):[]);
function editField(key){const field=definitions.value.find(f=>f.key===key);if(!field)return;editingField.value=key;fieldDraft.value={...field,optionsText:(field.options||[]).join('\n')};}
function newField(){editingField.value='new';fieldDraft.value={key:`custom_${Date.now()}`,label:'',type:'text',group:'其他信息',width:144,optionsText:''};}
function applyField(){
 if(!validation.validate({ action: 'field', only: key => key.startsWith('fieldDraft.') }))return;
 if(!fieldDraft.value?.label.trim()){error.value='请填写字段名称。';return;}
 const field={...fieldDraft.value,label:fieldDraft.value.label.trim(),options:fieldDraft.value.optionsText.split(/\r?\n/).map(v=>v.trim()).filter(Boolean)};delete field.optionsText;
 if(editingField.value==='new'){draft.value.metadata.customFields.push(field);draft.value.columns.push(field.key);}
 draft.value.metadata.labels[field.key]=field.label;draft.value.metadata.options[field.key]=field.options;
 fieldDraft.value=null;editingField.value='';error.value='';
}
watch(
  () => [props.open, props.kind, props.view?.id],
  () => {
    if (!props.open) {
      emit("dirty-change", false);
      return;
    }
    draft.value = JSON.parse(JSON.stringify(props.view));
    visibleKind.value=props.kind;
    groupIds.value=draft.value.groups.map(()=>crypto.randomUUID());
    const table=validTableConfig(props.table);
    draft.value.metadata={labels:structuredClone(table.labels),options:structuredClone(table.options),customFields:structuredClone(table.customFields)};
    fieldDraft.value=null;editingField.value='';
    if(props.kind==='editField')editField(props.view.editingField);
    if (props.kind === "new") {
      draft.value.id = `custom-${Date.now()}`;
      draft.value.label = "";
    }
    snapshot.value = JSON.stringify(draft.value);
    error.value = "";
    fieldQuery.value = "";
    deleteConfirm.value = false;
  },
  { immediate: true },
);
watch(
  [draft,fieldDraft],
  ([value,field]) =>
    emit(
      "dirty-change",
      props.open && (JSON.stringify(value) !== snapshot.value || Boolean(field)),
    ),
  { deep: true },
);
function move(key, step) {
  const array = draft.value.columns,
    index = array.indexOf(key),
    target = index + step;
  if (index < 0 || target < 0 || target >= array.length) return;
  [array[index], array[target]] = [array[target], array[index]];
}
function drop(event, key) {
  const source = event.dataTransfer.getData("text/plain"),
    keys = draft.value.columns;
  if (!keys.includes(source) || !keys.includes(key) || source === key) return;
  const next = keys.filter((k) => k !== source);
  next.splice(next.indexOf(key), 0, source);
  draft.value.columns = next;
}
function save() {
  if (!validation.validate()) return;
  if(fieldDraft.value) { applyField(); if(fieldDraft.value)return; }
  snapshot.value = JSON.stringify(draft.value);
  emit("dirty-change", false);
  const {metadata,editingField,...view}=JSON.parse(snapshot.value);
  emit("save", view, metadata);
}
const selection = useListValueRangeSelection(() => props.open ? ordered.value : [], {
  key: field => field.key,
  values: () => draft.value.columns,
  setValues: columns => {
    if (!columns.length) {
      error.value = '至少保留一个显示字段。';
      return false;
    }
    draft.value.columns = columns;
    error.value = '';
  },
  scope: () => [props.open, draft.value, fieldQuery.value],
});
</script>
<template>
  <BusinessDialog
    :open="open"
    :title="labels[visibleKind] || '视图设置'"
    subtitle=""
    :suspended="suspended || deleteConfirm"
    @close="emit('close')"
  >
    <form v-form-validation="{ gate: validation, rules: validationRules, reveal: revealError, only: (key,action) => action !== 'field' || key.startsWith('fieldDraft.') }" v-if="draft" class="pm-dialog-form" @submit.prevent="save">
      <div class="pm-dialog-body">
        <label v-if="['new', 'manage'].includes(visibleKind)" class="pm-field"
          ><span>视图名称 <span class="pm-required">*</span></span
          ><input v-validation-field="{ key: 'label', value: draft.label, required: true }"
            v-model="draft.label"
            aria-label="视图名称"
            placeholder="例如：我的采购跟进"
            maxlength="40"
        /></label>
        <fieldset v-if="fieldDraft" class="pm-field-editor">
          <legend>{{ editingField==='new'?'新增自定义字段':'编辑字段' }}</legend>
          <label class="pm-field"><span>字段名称 *</span><input v-validation-field="{ key: ['fieldDraft','label'].join('.'), value: fieldDraft.label, required: true }" v-model="fieldDraft.label" aria-label="字段名称" maxlength="60"/></label>
          <label v-if="editingField==='new'" class="pm-field"><span>字段类型</span><select v-validation-field="{ key: ['fieldDraft','type'].join('.'), value: fieldDraft.type }" v-model="fieldDraft.type" aria-label="字段类型"><option value="text">文本</option><option value="date">日期</option><option value="number">数字</option><option value="select">选项</option><option value="person">人员</option></select></label>
          <label v-if="['select','person'].includes(fieldDraft.type)" class="pm-field"><span>字段选项（每行一项）</span><textarea v-validation-field="{ key: ['fieldDraft','optionsText'].join('.'), value: fieldDraft.optionsText }" v-model="fieldDraft.optionsText" aria-label="字段选项" rows="5"/></label>
          <button type="button" class="pm-button" data-validation-submit="field" @click="applyField">保存字段</button>
        </fieldset>
        <template v-if="visibleKind === 'fields'">
          <div class="pm-toolbar">
            <ProcurementFilterControl inline v-validation-field="{ key: 'fieldQuery', value: fieldQuery }"
              v-model="fieldQuery"
              type="search"
              placeholder="搜索字段名称或分组"
              aria-label="搜索字段"
            /><span class="pm-muted"
              >显示 {{ draft.columns.length }} /
              {{ definitions.length }} 个字段</span
            >
          </div>
          <label class="pm-field pm-inline-field"
            ><span>冻结前几列</span
            ><select v-validation-field="{ key: 'freeze', value: draft.freeze }" v-model.number="draft.freeze" aria-label="冻结列数">
              <option :value="0">不冻结</option>
              <option v-for="n in draft.columns.length" :key="n" :value="n">
                前 {{ n }} 列
              </option>
            </select></label
          >
          <div class="pm-toolbar"><button type="button" class="pm-button pm-small" @click="draft.columns=definitions.map(f=>f.key)">显示全部</button><button type="button" class="pm-button pm-small" @click="draft.columns=[draft.columns[0]];draft.freeze=Math.min(draft.freeze,1)">隐藏其他字段</button><button type="button" class="pm-button pm-small" @click="newField">新增自定义字段</button></div>
          <ul class="pm-field-list">
            <li
              v-for="field in ordered"
              :key="field.key"
              :draggable="draft.columns.includes(field.key)"
              @dragstart="$event.dataTransfer.setData('text/plain', field.key)"
              @dragover.prevent
              @drop.prevent="drop($event, field.key)"
            >
              <label
                ><input
                  type="checkbox"
                  :checked="draft.columns.includes(field.key)"
                  v-bind="selection.bind(field)"
                /><span
                  >{{ field.label }}<small>{{ field.group }}</small></span
                ></label
              >
              <button type="button" class="pm-link" :aria-label="`编辑${field.label}字段`" @click="editField(field.key)">编辑字段</button>
              <template v-if="draft.columns.includes(field.key)"
                ><input v-validation-field="{ key: ['widths',field.key].join('.'), value: draft.widths[field.key] || field.width, identity: field.key }"
                  class="pm-width-input"
                  type="number"
                  min="80"
                  max="600"
                  step="10"
                  :aria-label="`${field.label}列宽`"
                  :value="draft.widths[field.key] || field.width"
                  @change="
                    draft.widths[field.key] = Math.max(
                      80,
                      Math.min(600, Number($event.target.value) || field.width),
                    )
                  " /><ProcurementDisabledHint :disabled="draft.columns.indexOf(field.key) === 0" reason="该字段已是第一列，不能继续前移。"><button
                  type="button"
                  class="pm-icon-button"
                  :aria-label="`上移${field.label}`"
                  :disabled="draft.columns.indexOf(field.key) === 0"
                  @click="move(field.key, -1)"
                >
                  <ArrowUp :size="14" /></button
                ></ProcurementDisabledHint><ProcurementDisabledHint :disabled="
                    draft.columns.indexOf(field.key) ===
                    draft.columns.length - 1
                  " reason="该字段已是最后一列，不能继续后移。"><button
                  type="button"
                  class="pm-icon-button"
                  :aria-label="`下移${field.label}`"
                  :disabled="
                    draft.columns.indexOf(field.key) ===
                    draft.columns.length - 1
                  "
                  @click="move(field.key, 1)"
                >
                  <ArrowDown :size="14" /></button
              ></ProcurementDisabledHint></template>
            </li>
          </ul>
        </template>
        <template v-else-if="visibleKind === 'filters'">
          <label class="pm-field pm-inline-field"
            ><span>匹配规则</span
            ><ProcurementFilterControl type="select" v-validation-field="{ key: 'match', value: draft.match }" v-model="draft.match" aria-label="条件匹配方式" :clearable="false" :options="[{value:'all',label:'符合全部条件'},{value:'any',label:'符合任一条件'}]" /></label
          >
          <div v-for="(rule, i) in draft.rules" :key="rowKey(rule)" class="pm-rule-row">
            <label class="pm-field"><span>字段</span><ProcurementFilterControl type="search-select" v-validation-field="{ key: ['rules',i,'field'].join('.'), value: rule.field, identity: rule, required: true }"
              v-model="rule.field"
              :options="options"
              :aria-label="`筛选字段${i + 1}`"
              :menu-z-index="180"
            /></label><label class="pm-field"><span>关系</span><ProcurementFilterControl type="select" v-validation-field="{ key: ['rules',i,'op'].join('.'), value: rule.op, identity: rule }" v-model="rule.op" :aria-label="`筛选关系${i + 1}`" :clearable="false" :options="OPERATORS.map(([value,label])=>({value,label}))" /></label><label v-if="!['empty','notEmpty'].includes(rule.op)" class="pm-field"><span>筛选值</span><ProcurementFilterControl type="select" v-validation-field="{ key: ['rules',i,'value'].join('.'), value: rule.value, identity: rule, required: !['empty','notEmpty'].includes(rule.op) }"
              v-if="!['empty', 'notEmpty'].includes(rule.op) && ['select','person'].includes(definitions.find((f) => f.key === rule.field)?.type)"
              v-model="rule.value"
              :aria-label="`筛选值${i + 1}`"
             placeholder="未填写" :options="ruleOptions(rule)" searchable :fetch-options="personOptions(rule.field)" :fetch-key="`${filterScope}:${rule.field}`" /><ProcurementFilterControl inline v-validation-field="{ key: ['rules',i,'value'].join('.'), value: rule.value, identity: rule, required: !['empty','notEmpty'].includes(rule.op) }"
              v-else-if="!['empty', 'notEmpty'].includes(rule.op)"
              v-model="rule.value"
              :type="definitions.find((f) => f.key === rule.field)?.type === 'date' ? 'date' : 'text'"
              :aria-label="`筛选值${i + 1}`"
              placeholder="条件值"
            /></label><button
              type="button"
              class="pm-icon-button"
              :aria-label="`移除筛选${i + 1}`"
              @click="draft.rules.splice(i, 1)"
            >
              <Trash2 :size="16" />
            </button>
          </div>
          <p v-if="!draft.rules.length" class="pm-muted">
            没有筛选条件，显示当前视图全部记录。
          </p>
          <button
            type="button"
            class="pm-button"
            @click="
              draft.rules.push({ field: 'customer', op: 'contains', value: '' })
            "
          >
            <Plus :size="15" />添加筛选条件
          </button>
        </template>
        <template v-else-if="visibleKind === 'groups'">
          <p class="pm-muted">按配置顺序组合分组，同一组记录可折叠。</p>
          <div v-for="(field, i) in draft.groups" :key="groupIds[i]" class="pm-rule-row">
            <ProcurementFilterControl type="search-select" v-validation-field="{ key: ['groups',i].join('.'), value: draft.groups[i], identity: groupIds[i] }"
              v-model="draft.groups[i]"
              :options="options"
              :aria-label="`分组字段${i + 1}`"
              :menu-z-index="180"
            /><button
              type="button"
              class="pm-icon-button"
              :aria-label="`移除分组${i + 1}`"
              @click="removeGroup(i)"
            >
              <Trash2 :size="16" />
            </button>
          </div>
          <ProcurementDisabledHint :disabled="draft.groups.length >= definitions.length" reason="所有可用字段均已添加分组。"><button
            type="button"
            class="pm-button"
            :disabled="draft.groups.length >= definitions.length"
            @click="addGroup"
          >
            <Plus :size="15" />添加分组
          </button></ProcurementDisabledHint>
        </template>
        <template v-else-if="visibleKind === 'sorts'">
          <p class="pm-muted">第一项优先排序；可移除全部排序。</p>
          <div v-for="(sort, i) in draft.sorts" :key="rowKey(sort)" class="pm-rule-row">
            <ProcurementFilterControl type="search-select" v-validation-field="{ key: ['sorts',i,'field'].join('.'), value: sort.field, identity: sort }"
              v-model="sort.field"
              :options="options"
              :aria-label="`排序字段${i + 1}`"
              :menu-z-index="180"
            /><ProcurementFilterControl type="select" v-validation-field="{ key: ['sorts',i,'direction'].join('.'), value: sort.direction, identity: sort }" v-model="sort.direction" :aria-label="`排序方向${i + 1}`" :clearable="false" :options="[{value:'asc',label:'升序'},{value:'desc',label:'降序'}]" /><button
              type="button"
              class="pm-icon-button"
              :aria-label="`移除排序${i + 1}`"
              @click="draft.sorts.splice(i, 1)"
            >
              <Trash2 :size="16" />
            </button>
          </div>
          <button
            type="button"
            class="pm-button"
            @click="draft.sorts.push({ field: 'due', direction: 'asc' })"
          >
            <Plus :size="15" />添加排序
          </button>
        </template>
        <p v-else-if="visibleKind!=='editField'" class="pm-muted">
          {{
            visibleKind === "new"
              ? "复制当前视图的字段、筛选和排序配置，建立独立视图。"
              : "修改视图名称，配置在当前标签页保留。"
          }}
        </p>
        <button v-if="visibleKind==='manage'" type="button" class="pm-button" @click="draft.id=`custom-${Date.now()}`; draft.label+=' 副本'; save()">复制当前视图</button>
        <button
          v-if="visibleKind === 'manage' && canDelete"
          type="button"
          class="pm-link pm-text-danger"
          @click="deleteConfirm = true"
        >
          删除当前视图
        </button>
      </div>
      <div v-if="error" class="pm-form-error" role="alert">{{ error }}</div>
      <footer class="pm-dialog-footer">
        <button type="button" class="pm-button" @click="emit('close')">
          取消</button
        ><button type="submit" class="pm-button pm-primary">
          {{ visibleKind === "new" ? "创建视图" : "应用配置" }}
        </button>
      </footer>
    </form>
  </BusinessDialog>
  <PlatformConfirmDialog
    :open="deleteConfirm"
    title="删除视图"
    message="该视图的布局和筛选配置将被移除，采购记录保留。"
    :suspended="suspended"
    @cancel="deleteConfirm = false"
    @confirm="
      deleteConfirm = false;
      emit('dirty-change', false);
      emit('remove', draft.id);
    "
  />
</template>
