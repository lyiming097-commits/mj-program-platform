<script setup>
import { sumMoney } from '../../domain/money.js';
import { useRemoteProcurementItems } from '../../composables/useRemoteProcurementItems.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import { ref, computed, watchEffect } from "vue";
import { Plus, Trash2 } from "@lucide/vue";
import { PlatformSearchSelect } from "@platform-ui";
import FormField from "./FormField.vue";
import StockDemandOptions from './StockDemandOptions.vue';
import InternalDemandLines from './InternalDemandLines.vue';

import { money } from "../../domain/constants.js";
import { contractAmount } from '../../domain/contracts.js';
const props = defineProps({ draft: Object, errors: Object, state:Object });
const choice = ref('');
const pendingKind=ref(null);
watchEffect(()=>{props.draft.unifiedLines=(props.draft.kind==='internal');});
function changeKind(kind){
 if(props.draft.kind===kind)return;
 if((props.draft.products.length)){pendingKind.value=kind;return;}
 props.draft.kind=kind;
}
function confirmKind(){props.draft.products=[];props.draft.kind=pendingKind.value;props.draft.executionMode='product_flow';pendingKind.value=null;choice.value='';}
import { peopleOptions } from '../../data/server/options.js';
const catalog=useRemoteProcurementItems(()=>[choice.value,...props.draft.products.map(product=>product.itemId)].filter(Boolean));
const options=catalog.options;
const demandTypes=computed(()=>props.state?.modules?.procurement?.data?.appSettings?.demandTypes||['研发采购','车间辅材采购','临时采购']);
const departments=computed(()=>props.state?.modules?.procurement?.data?.appSettings?.departments||[]);
function add() {
  const item=catalog.cache.value.get(choice.value);
  const product=item?{...item,itemId:item.id,price:'',category:({buy:'外购',make:'自制',outsource:'外协'})[item.defaultSupply],supply:item.defaultSupply}:null;
  if (!product) return;
  props.draft.products.push({
    ...product,
    id: `new-${Date.now()}-${props.draft.products.length}`,
    quantity: 1,
    price: product.price || 0,
    due: props.draft.due,
    stockCategory:props.state?.server?({finished:'成品',semi_finished:'半成品',material:'物料'})[product.kind]:'成品',
    supply:props.state?.server?product.defaultSupply:'buy',
  });
  choice.value = "";
}
</script>
<template>
  <div class="pm-dialog-body">
    <div v-if="!draft.id" class="pm-segment" role="group" aria-label="需求类别">
      <button
        v-for="[id, label] in [
          ['internal', '新增内部订单'],
          ['stock', '备库订单'],
        ]"
        :key="id"
        type="button"
        :class="{ active: draft.kind === id }"
        @click="changeKind(id)"
      >
        {{ label }}
      </button>
    </div>
    <div v-if="pendingKind" class="pm-form-section" role="alert"><p>切换订单类别将清空当前明细，公共表头信息会保留。</p><div class="pm-toolbar"><button type="button" class="pm-button" @click="pendingKind=null">取消切换</button><button type="button" class="pm-button pm-primary" @click="confirmKind">清空明细并切换</button></div></div>
    <section v-if="draft.id" class="pm-form-section">
      <h3>修改后重新提交</h3><FormField label="修改说明" :error="errors.correctionNote" required v-slot="a"><textarea v-validation-field="{ key: 'correctionNote', value: draft.correctionNote }" v-model="draft.correctionNote" rows="3" :aria-invalid="a.invalid" :aria-describedby="a.describedby"/></FormField>
    </section>
    <section class="pm-form-section">
      <h3>
        第一阶段：{{
          draft.kind === "purchase" ? "采购需求" : "内部订单"
        }}基础信息
      </h3>
      <div class="pm-form-grid">
        <FormField
          label="需求名称"
          :error="errors.name"
          required
          wide
          v-slot="a"
          ><input v-validation-field="{ key: 'name', value: draft.name }"
            v-model="draft.name"
            placeholder="例如：展厅样品补充需求"
            :aria-invalid="a.invalid"
            :aria-describedby="a.describedby"
        /></FormField>
        <FormField v-if="draft.kind !== 'stock'" :label="draft.kind === 'purchase' ? '需求类型' : '需求属性'" :error="errors.demandType"
          ><select v-validation-field="{ key: 'demandType', value: draft.demandType }" v-model="draft.demandType">
            <option
              v-for="value in draft.kind === 'purchase' ? demandTypes : [
                '库存补充',
                '内部研发',
                '售后补件',
                '样品备货',
                '展厅备样',
              ]"
              :key="value"
            >
              {{ value }}
            </option>
          </select></FormField
        >
        <FormField
          label="归属/申请人"
          :error="errors.requester"
          required
          v-slot="a"
          ><PlatformSearchSelect v-validation-field="{ key: 'requester', value: draft.requester }" v-if="state?.server" v-model="draft.requester" :options="peopleOptions(state)" aria-label="需求申请人" :menu-z-index="180" :invalid="Boolean(errors.requester)"/><input v-validation-field="{ key: 'requester', value: draft.requester }" v-else
            v-model="draft.requester"
            placeholder="填写归属/申请人"
            :aria-invalid="a.invalid"
            :aria-describedby="a.describedby"
        /></FormField>
        <FormField label="需求部门" :required="draft.kind === 'purchase'" :error="errors.department"
          ><PlatformSearchSelect v-validation-field="{ key: 'department', value: draft.department }" v-if="state?.server" v-model="draft.department" :options="state.server.people.departments" aria-label="需求部门" :menu-z-index="180"/><input v-validation-field="{ key: 'department', value: draft.department }" v-else v-model="draft.department" placeholder="填写需求部门" list="procurement-demand-departments"/><datalist id="procurement-demand-departments"><option v-for="department in departments" :key="department">{{ department }}</option></datalist></FormField>
        <FormField label="要求交期" :error="errors.due" required v-slot="a"
          ><input v-validation-field="{ key: 'due', value: draft.due }"
            v-model="draft.due"
            type="date"
            :aria-invalid="a.invalid"
            :aria-describedby="a.describedby"
        /></FormField>
        <FormField v-if="draft.sourceType === '销售任务单'" label="客户"
          ><input v-validation-field="{ key: 'customer', value: draft.customer }" v-model="draft.customer"
        /></FormField>
        <FormField :label="draft.kind === 'stock' ? '备库原因 / 生产要求' : '内部说明'" :required="draft.kind === 'stock'" :error="errors.note" wide v-slot="a">
          <textarea v-validation-field="{ key: 'note', value: draft.note }"
            v-model="draft.note"
            rows="3"
            :aria-invalid="a.invalid"
            :aria-describedby="a.describedby"
            placeholder="填写用途、数量依据或后续注意事项"
          ></textarea>
        </FormField>
      </div>
    </section>
    <StockDemandOptions v-if="draft.kind === 'stock'" :state="state" :draft="draft" :errors="errors"/>
    <InternalDemandLines v-if="(draft.kind==='internal')" :draft="draft" :errors="errors"/>
    <section v-else v-validation-field="{ key: 'products', value: draft.products, required: true, label: '至少一条产品明细' }" class="pm-form-section">
      <h3>第二阶段：产品明细信息</h3>
      <div class="pm-toolbar">
        <PlatformSearchSelect v-validation-field="{ key: 'choice', value: choice }"
          v-model="choice"
          :options="options"
          :fetch-options="catalog.search" :fetch-key="catalog.fetchKey.value"
          placeholder="搜索产品名称或编码"
          aria-label="选择需求产品"
          :menu-z-index="180"
        /><ProcurementDisabledHint :disabled="!choice" reason="请先选择要加入的物料。"><button
          type="button"
          class="pm-button"
          :disabled="!choice"
          @click="add"
        >
          <Plus :size="15" />增加产品
        </button></ProcurementDisabledHint>
      </div>
      <p v-if="catalog.error.value" class="pm-field-error" role="alert">{{catalog.error.value}} <button type="button" class="pm-button pm-small" @click="catalog.refill().catch(()=>{})">重试物料</button></p>
      <p v-if="errors.products" class="pm-field-error" role="alert">
        {{ errors.products }}
      </p>
      <div class="pm-form-table-scroll">
        <table class="pm-table pm-edit-table" aria-label="需求产品明细">
          <thead>
            <tr>
              <th>产品名称 / 编码</th>
              <th>规格型号</th>
              <th>来源</th>
              <th>单位</th>
              <th>出厂价</th>
              <th>{{draft.kind === 'stock' ? '本次新增备库' : '数量'}}</th>
              <th>内部成本金额</th>
              <th>{{draft.kind === 'stock' ? '要求入库日' : '要求交货日'}}</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(line, i) in draft.products" :key="line.id">
              <td>
                <template v-if="draft.id"><ProcurementDisabledHint :disabled="Boolean(state?.server&&Boolean(line.itemId))" reason="产品基础信息来自已关联的采购物料档案，不能在来源单中直接修改。"><input v-validation-field="{ key: ['products',i,'name'].join('.'), value: line.name, identity: line }" v-model="line.name" :readonly="state?.server&&Boolean(line.itemId)" :aria-label="`第${i+1}项产品名称`" :tabindex="(state?.server&&Boolean(line.itemId)) ? -1 : undefined"/></ProcurementDisabledHint><ProcurementDisabledHint :disabled="Boolean(state?.server&&Boolean(line.itemId))" reason="产品基础信息来自已关联的采购物料档案，不能在来源单中直接修改。"><input v-validation-field="{ key: ['products',i,'code'].join('.'), value: line.code, identity: line }" v-model="line.code" :readonly="state?.server&&Boolean(line.itemId)" :aria-label="`第${i+1}项产品编码`" :tabindex="(state?.server&&Boolean(line.itemId)) ? -1 : undefined"/></ProcurementDisabledHint></template>
                <template v-else><strong>{{ line.name }}</strong><small>{{ line.code }}</small></template>
              </td>
              <td><template v-if="draft.id"><ProcurementDisabledHint :disabled="Boolean(state?.server&&Boolean(line.itemId))" reason="产品基础信息来自已关联的采购物料档案，不能在来源单中直接修改。"><input v-validation-field="{ key: ['products',i,'model'].join('.'), value: line.model, identity: line }" v-model="line.model" :readonly="state?.server&&Boolean(line.itemId)" :aria-label="`第${i+1}项规格型号`" :tabindex="(state?.server&&Boolean(line.itemId)) ? -1 : undefined"/></ProcurementDisabledHint><textarea v-validation-field="{ key: ['products',i,'requirement'].join('.'), value: line.requirement, identity: line }" v-model="line.requirement" :aria-label="`第${i+1}项产品要求`" rows="2"/></template><span v-else>{{line.model || '—'}}</span></td>
              <td>{{draft.kind === 'stock' ? line.supply === 'make' ? '自制生产' : '外购' : line.source || line.category || '产品库'}}</td>
              <td>
                <ProcurementDisabledHint :disabled="Boolean(state?.server&&Boolean(line.itemId))" reason="产品基础信息来自已关联的采购物料档案，不能在来源单中直接修改。"><input v-validation-field="{ key: ['products',i,'unit'].join('.'), value: line.unit, identity: line }" v-model="line.unit" :readonly="state?.server&&Boolean(line.itemId)" :aria-label="`第${i + 1}项单位`" :tabindex="(state?.server&&Boolean(line.itemId)) ? -1 : undefined" /></ProcurementDisabledHint>
              </td>
              <td>
                <input data-money="true" v-validation-field="{ key: ['products',i,'price'].join('.'), value: line.price, identity: line }"
                  v-model="line.price"
                  type="text" inputmode="decimal"
                  min="0"
                  step="0.000001"
                  :aria-label="`第${i + 1}项出厂价`"
                  :aria-invalid="Boolean(errors[`products.${i}.price`])"
                  :aria-describedby="
                    errors[`products.${i}.price`]
                      ? `product-price-${i}-error`
                      : undefined
                  "
                /><small
                  v-if="errors[`products.${i}.price`]"
                  :id="`product-price-${i}-error`"
                  class="pm-field-error"
                  >{{ errors[`products.${i}.price`] }}</small
                >
              </td>
              <td>
                <input v-validation-field="{ key: ['products',i,'quantity'].join('.'), value: line.quantity, identity: line }"
                  v-model="line.quantity"
                  type="number"
                  min="0.0001"
                  step="0.0001"
                  :aria-label="`第${i + 1}项数量`"
                  :aria-invalid="Boolean(errors[`products.${i}.quantity`])"
                  :aria-describedby="
                    errors[`products.${i}.quantity`]
                      ? `product-qty-${i}-error`
                      : undefined
                  "
                /><small
                  v-if="errors[`products.${i}.quantity`]"
                  :id="`product-qty-${i}-error`"
                  class="pm-field-error"
                  >{{ errors[`products.${i}.quantity`] }}</small
                >
              </td>
              <td>{{ money(contractAmount(line.quantity,line.price)) }}</td>
              <td>
                <input v-validation-field="{ key: ['products',i,'due'].join('.'), value: line.due, identity: line }"
                  v-model="line.due"
                  type="date"
                  :aria-label="`第${i + 1}项交货日期`"
                  :aria-invalid="Boolean(errors[`products.${i}.due`])"
                /><small
                  v-if="errors[`products.${i}.due`]"
                  class="pm-field-error"
                  >{{ errors[`products.${i}.due`] }}</small
                >
              </td>
              <td>
                <button
                  type="button"
                  class="pm-icon-button"
                  :aria-label="`移除${line.name}`"
                  @click="draft.products.splice(i, 1)"
                >
                  <Trash2 :size="16" />
                </button>
              </td>
            </tr>
            <tr v-if="!draft.products.length">
              <td colspan="9" class="pm-muted">
                选择产品并点击“增加产品”后，明细显示在这里。
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="pm-form-total">
        内部成本合计
        <strong>{{
          money(
            sumMoney(draft.products.map(p => contractAmount(p.quantity,p.price))),
          )
        }}</strong>
      </div>
    </section>
  </div>
</template>
