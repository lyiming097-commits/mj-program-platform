<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import WarehouseSearchSelect from '@/components/common/WarehouseSearchSelect.vue';
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
import WarehouseEmployeeSelect from '@/components/common/WarehouseEmployeeSelect.vue';
defineProps({
  type: { type: String, required: true },
  draft: { type: Object, required: true },
  state: { type: Object, required: true },
  editing: { type: Boolean, default: false },
});
</script>

<template>
  <div v-if="type === 'warehouse'" class="wm-form-grid">
    <label><WarehouseFieldLabel :required="!editing">仓库编码</WarehouseFieldLabel><input v-model="draft.code" required :readonly="editing" /></label>
    <label><WarehouseFieldLabel required>仓库名称</WarehouseFieldLabel><input v-model="draft.name" required /></label>
    <label><span>仓库类型</span><WarehouseSearchSelect v-model="draft.type" :options="['原材料库','半成品库','成品库','隔离库','待处理库','封存库']" aria-label="仓库类型" /></label>
    <div class="wm-form-field"><WarehouseFieldLabel required>负责人</WarehouseFieldLabel><WarehouseEmployeeSelect v-model="draft.managerUserId" :name="draft.manager" required @selected="draft.manager = $event?.name || ''" /></div>
    <label class="wm-form-full"><WarehouseFieldLabel required>位置</WarehouseFieldLabel><input v-model="draft.location" required /></label>
    <label><WarehouseFieldLabel required>库容使用率</WarehouseFieldLabel><input v-model.number="draft.capacity" type="number" min="0" max="100" required /></label>
  </div>

  <div v-else class="wm-form-grid">
    <label><WarehouseFieldLabel :required="!editing">库位编码</WarehouseFieldLabel><input v-model="draft.code" required :readonly="editing" /></label>
    <label><WarehouseFieldLabel required>所属仓库</WarehouseFieldLabel><WarehouseEntitySelect v-model="draft.warehouse" resource="master-data/warehouses" label="所属仓库" :unavailable="row=>row.status!=='在用'" required /></label>
    <label><WarehouseFieldLabel required>库区</WarehouseFieldLabel><input v-model="draft.zone" required /></label>
    <label><WarehouseFieldLabel required>库位分类</WarehouseFieldLabel><input v-model="draft.category" required /></label>
    <label><span>载具类型</span><WarehouseSearchSelect v-model="draft.carrier" :options="['托盘位','料架位','周转箱位','地堆位','封闭料架']" aria-label="载具类型" /></label>
    <label><span>周转策略</span><WarehouseSearchSelect v-model="draft.strategy" :options="['先进先出','后进先出','指定批次','就近上架']" aria-label="周转策略" /></label>
    <label><span>智能能力</span><WarehouseSearchSelect v-model="draft.smart" :options="['条码','电子标签','RFID','无']" aria-label="智能能力" /></label>
    <label><WarehouseFieldLabel required>路径标签</WarehouseFieldLabel><input v-model="draft.route" required /></label>
    <label><WarehouseFieldLabel required>设计容量</WarehouseFieldLabel><input v-model.number="draft.capacity" type="number" min="1" max="999" required /></label>
    <label><WarehouseFieldLabel required>当前占用率</WarehouseFieldLabel><input v-model.number="draft.occupied" type="number" min="0" max="100" required /></label>
  </div>
</template>
