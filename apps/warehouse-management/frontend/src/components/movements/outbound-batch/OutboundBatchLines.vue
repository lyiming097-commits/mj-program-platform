<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import {computed} from 'vue';
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
import WarehouseDisabledHint from '@/components/common/WarehouseDisabledHint.vue';
import WarehouseTableScroll from '@/components/common/WarehouseTableScroll.vue';
import {useWarehouseStore} from '@/data/warehouseStore.js';
import {newBatchLine} from '@/data/batchOutbound/drafts.js';
import {availableUnits} from '@/data/batchEditing.js';
import { requisitionReasonRequired, requisitionStockRequired } from '@/data/requisitionRequirements.js';
import {quantityText,quantityUnits} from '@/utils/quantities.js';
import FinanceDescriptionFields from '../FinanceDescriptionFields.vue';
const props=defineProps({group:{type:Object,required:true},type:String,stage:String,errors:{type:Array,default:()=>[]}});
const {state}=useWarehouseStore();
const manual=computed(()=>props.stage==='create'&&['other','transfer'].includes(props.type));
const feeding=computed(()=>props.type==='production'&&['create','save'].includes(props.stage));
const pickStock=computed(()=>manual.value||feeding.value||props.type==='sales'&&props.stage==='prepare');
const warehouse=computed(()=>props.type==='transfer'?props.group.fromWarehouseId:props.type==='sales'?'':props.group.warehouseId);
const crossCompany=computed(()=>props.type==='transfer'&&props.group.toCompanyId!==state.meta.companyId);
const columns=computed(()=>[220,130,300,...(feeding.value?[130]:[]),...(props.type==='production'?[110]:[]),
  ...(props.type==='production'&&props.stage==='post'?[130]:[]),...(manual.value?[130]:[]),
  ...(props.type==='transfer'?[260,240]:[]),...(props.type==='production'&&['create','save','post'].includes(props.stage)?[220]:[]),
  ...(manual.value||feeding.value?[170]:[])]);
const invalid=(line,field)=>props.errors.some(error=>error.clientKey===props.group.clientKey&&error.lineKey===line.clientKey&&error.field===field);
const stockDisplay=row=>`${row.code} · ${row.name} / ${row.warehouse} / ${row.location} / ${row.batch} / 可用 ${row.available??row.quantity}`;
function reasonRequired(line) {
  if(props.type!=='production'||props.stage!=='post')return false;
  const remaining=line.remainingQuantity??quantityText(quantityUnits(line.quantity)-quantityUnits(line.actualIssuedQuantity));
  return requisitionReasonRequired(props.group.lines,line,remaining);
}
function sync(line) {
  const stock=state.stock.find(row=>row.id===line.balanceId);
  if(stock)Object.assign(line,{materialId:stock.materialId,code:stock.code,name:stock.name,unit:stock.unit,specification:stock.spec,batchNo:stock.batch,locationId:stock.locationId,toMaterialId:'',toMaterialRecord:null});
  props.group.confirmed=false;
}
function remove(line,index) {if(props.group.lines.length>1&&quantityUnits(line.actualIssuedQuantity||'0')===0n){props.group.lines.splice(index,1);props.group.confirmed=false;}}
function split(line) {props.group.lines.push({...line,clientKey:crypto.randomUUID(),id:'',balanceId:'',preparedQuantity:'0',actualIssuedQuantity:'0',actualQuantity:'0'});props.group.confirmed=false;}
function applyBalance(line) {for(const other of props.group.lines)if(other.materialId===line.materialId)other.balanceId=line.balanceId;props.group.confirmed=false;}
</script>
<template>
  <div class="wm-outbound-batch-lines">
    <WarehouseTableScroll :label="`${group.number} 批量办理明细`" :min-width="`${columns.reduce((sum,width)=>sum+width,0)}px`">
      <table class="wm-data-table wm-product-style-table"><colgroup><col v-for="(width,index) in columns" :key="index" :style="{width:`${width}px`}" /></colgroup><thead><tr>
        <th>物料／单位</th><th>需求／单据数量</th><th><WarehouseFieldLabel :required="pickStock&&!feeding">库存批次／位置</WarehouseFieldLabel></th>
        <th v-if="feeding"><WarehouseFieldLabel required>累计备货</WarehouseFieldLabel></th><th v-if="type==='production'">累计实领</th><th v-if="type==='production'&&stage==='post'"><WarehouseFieldLabel required>本次实领</WarehouseFieldLabel></th>
        <th v-if="manual"><WarehouseFieldLabel required>本次数量</WarehouseFieldLabel></th><th v-if="type==='transfer'">调入物料／批次</th><th v-if="type==='transfer'"><WarehouseFieldLabel :required="stage==='create'">调入库位</WarehouseFieldLabel></th>
        <th v-if="type==='production'&&['create','save','post'].includes(stage)">未领原因</th><th v-if="manual||feeding">明细操作</th>
      </tr></thead><tbody>
        <tr v-for="(line,index) in group.lines" :key="line.clientKey">
          <td><strong>{{ line.code||'待选物料' }} · {{ line.name }}</strong><small>{{ line.specification||'—' }} / {{ line.unit||'未标注单位' }}</small></td>
          <td>{{ line.quantity }}</td>
          <td><WarehouseFieldLabel v-if="feeding && requisitionStockRequired(line)" required>备货库存</WarehouseFieldLabel><WarehouseEntitySelect :required="!feeding || requisitionStockRequired(line)" v-if="pickStock" v-model="line.balanceId" resource="inventory/balances" :label="`${group.number} 第${index+1}行库存批次`" :filters="{...(warehouse?{warehouseId:warehouse}:{}),...(!manual&&line.materialId?{materialId:line.materialId}:{})}" :display="stockDisplay" :unavailable="row=>availableUnits(row)<=0n||!['正常'].includes(row.status)" :aria-invalid="invalid(line,'balanceId')" :aria-describedby="invalid(line,'balanceId')?'wm-outbound-batch-errors':undefined" @change="sync(line)" /><span v-else>{{ line.batchNo||'—' }} / {{ state.locations.find(row=>row.id===line.locationId)?.code||'—' }}</span></td>
          <td v-if="feeding"><input aria-required="true" v-model="line.preparedQuantity" inputmode="decimal" :aria-label="`${group.number} 第${index+1}行累计备货`" :aria-invalid="invalid(line,'preparedQuantity')" :aria-describedby="invalid(line,'preparedQuantity')?'wm-outbound-batch-errors':undefined" @input="group.confirmed=false" /></td>
          <td v-if="type==='production'">{{ line.actualIssuedQuantity }}</td>
          <td v-if="type==='production'&&stage==='post'"><input aria-required="true" v-model="line.actualQuantity" inputmode="decimal" :aria-label="`${group.number} 第${index+1}行本次实领`" :aria-invalid="invalid(line,'actualQuantity')" :aria-describedby="invalid(line,'actualQuantity')?'wm-outbound-batch-errors':undefined" @input="group.confirmed=false" /></td>
          <td v-if="manual"><input aria-required="true" v-model="line.quantity" inputmode="decimal" :aria-label="`${group.number} 第${index+1}行出库数量`" :aria-invalid="invalid(line,'quantity')" :aria-describedby="invalid(line,'quantity')?'wm-outbound-batch-errors':undefined" @input="group.confirmed=false" /></td>
          <td v-if="type==='transfer'">
            <span>{{ stage==='create'?(crossCompany?'沿用全局物料，接收时生成公司批次':'沿用原物料和批次'):`${line.toMaterialCode||line.code} · ${line.toMaterialName||line.name} / ${line.toBatchNo||'接收时生成批次'}` }}</span>
          </td>
          <td v-if="type==='transfer'"><WarehouseEntitySelect required v-if="stage==='create'" v-model="line.toLocationId" :company-id="group.toCompanyId" resource="master-data/locations" :filters="{warehouseId:group.toWarehouseId}" :label="`${group.number} 第${index+1}行调入库位`" :disabled="!group.toWarehouseId" disabled-reason="请先选择调入仓库" :display="row=>row.code" :unavailable="row=>!(['在用','预警'].includes(row.status)||row.status==='锁定'&&['封存库','隔离库'].includes(group.toWarehouseRecord?.type))" :aria-invalid="invalid(line,'toLocationId')" @selected="line.toLocationRecord=$event;group.confirmed=false" /><span v-else>{{ line.toLocationCode||state.locations.find(row=>row.id===line.toLocationId)?.code||'—' }}</span></td>
          <td v-if="type==='production'&&['create','save','post'].includes(stage)"><WarehouseFieldLabel v-if="reasonRequired(line)" required>未领原因</WarehouseFieldLabel><input :aria-required="reasonRequired(line)" v-model="line.unissuedReason" :aria-label="`${group.number} 第${index+1}行未领原因`" :aria-invalid="invalid(line,'unissuedReason')" :aria-describedby="invalid(line,'unissuedReason')?'wm-outbound-batch-errors':undefined" @input="group.confirmed=false" /></td>
          <td v-if="manual||feeding"><div class="wm-outbound-batch-line-actions">
            <button v-if="feeding" type="button" class="wm-link-button" @click="split(line)">拆分批次</button>
            <WarehouseDisabledHint v-if="!manual" :disabled="!line.balanceId" reason="请先选择库存批次"><button type="button" class="wm-link-button" :disabled="!line.balanceId" @click="applyBalance(line)">应用同物料</button></WarehouseDisabledHint>
            <WarehouseDisabledHint :disabled="group.lines.length<=1||quantityUnits(line.actualIssuedQuantity||'0')>0n" reason="至少保留一行，已有实领记录的明细不能删除"><button type="button" class="wm-link-button" :disabled="group.lines.length<=1||quantityUnits(line.actualIssuedQuantity||'0')>0n" @click="remove(line,index)">删除明细</button></WarehouseDisabledHint>
          </div></td>
        </tr>
      </tbody></table>
    </WarehouseTableScroll>
    <div v-if="manual" class="wm-other-line-advanced-list">
      <FinanceDescriptionFields v-for="line in group.lines" :key="line.clientKey" :draft="line" :profile="type==='transfer'?'transfer':'other-outbound'" line :label="line.code ? `${line.code} · 明细业务字段` : '明细业务字段'" @input="group.confirmed=false" />
    </div>
    <WarehouseDisabledHint v-if="manual" :disabled="group.lines.length>=2000" reason="每批明细最多 2000 行"><button type="button" class="wm-secondary-button" :disabled="group.lines.length>=2000" @click="group.lines.push(newBatchLine());group.confirmed=false">添加明细</button></WarehouseDisabledHint>
  </div>
</template>
