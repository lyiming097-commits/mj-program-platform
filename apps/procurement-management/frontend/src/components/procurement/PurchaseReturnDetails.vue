<script setup>
import { formatMoney } from '../../domain/money.js';
import { formatDecimal } from '../../domain/stock-quantity.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import StatusBadge from './StatusBadge.vue';
import { RETURN_LABELS } from '../../domain/constants.js';
import { readOnlyReason } from '../../domain/disabled-reasons.js';
const props = defineProps({ purchase: Object, state: Object, writable: Boolean, editable: Boolean });
const emit = defineEmits(['action']);
function action(kind, extra = {}) { emit('action', kind, { purchaseId: props.purchase.id, ...extra }); }
</script>
<template>
        <section  class="pm-info-section pm-purchase-returns">
          <h3>退货跟进</h3>
          <p v-if="!purchase.returns.length" class="pm-muted">暂无退货申请</p>
          <article
            v-for="item in purchase.returns"
            :key="item.id"
            class="pm-return-card"
          >
            <div class="pm-section-heading">
              <strong>{{ item.id }}</strong
              ><StatusBadge :value="RETURN_LABELS[item.status]" />
            </div>
            <p>{{ formatDecimal(item.quantity) }} {{ purchase.unit }} · {{ item.reason }}</p>
            <p v-if="item.warehouseReturnLineId" class="pm-muted">仓储依据：{{item.warehouseReturnSnapshot.returnNumber||item.warehouseReturnSnapshot.returnId}} · {{item.warehouseReturnSnapshot.returnType}} · {{item.warehouseReturnSnapshot.status}}；原收货ID {{item.warehouseReturnSnapshot.inboundId}}。供应商处理：{{RETURN_LABELS[item.status]||item.status}}；财务实际退款：未提供事实。</p>
            <p class="pm-muted">申请人：{{item.by||item.requestedBy||item.history?.[0]?.by||'未记录'}} · 申请时间：{{item.createdAt||item.time||item.history?.[0]?.time||'未记录'}}</p><p v-if="item.problem">问题说明：{{item.problem}}</p>
            <p v-if="item.cancelReason">撤销原因：{{item.cancelReason}}</p><p v-if="item.resolution">{{item.resolution.method}}：{{item.resolution.note}}<span v-if="item.status === 'completed' || item.resolution.closedAt">（已关闭）</span><span v-else>（处理中）</span></p>
            <p v-if="item.logistics || item.tracking" class="pm-muted">
              {{item.logistics?.transportMode || item.transportMode}} · {{item.logistics?.carrier || item.carrier}} · 运单 / 凭证：{{ item.logistics?.trackingNumber || item.tracking }} · {{item.logistics?.shippedAt || item.shippedAt}}
            </p>
            <p v-if="item.logistics">收货：{{item.logistics.receiver}} · {{item.logistics.phone}} · {{item.logistics.returnAddress}}；运费：{{item.logistics.freight == null || item.logistics.freight === '' ? '待确认' : formatMoney(item.logistics.freight)}}元（{{item.logistics.freightPayer}}）<span v-if="item.logistics.logisticsNote">；{{item.logistics.logisticsNote}}</span></p>
            <ol v-if="item.history?.length" class="pm-activity">
              <li v-for="(entry, i) in item.history" :key="i">
                <strong>{{ entry.note }}</strong
                ><small>{{ entry.time }} · {{ entry.by }}</small>
              </li>
            </ol>
            <div class="pm-toolbar">
              <template v-if="item.status === 'pending' && !item.warehouseReturnLineId"
                ><ProcurementDisabledHint :disabled="!editable" :reason="!writable ? readOnlyReason(state) : '当前账号没有采购办理权限，需要采购人或主管岗位。'"><button
                  type="button"
                  class="pm-button pm-small"
                  :disabled="!editable"
                  @click="
                    action('returnUpdate', {
                      returnId: item.id,
                      action: 'cancel',
                    })
                  "
                >
                  撤销申请</button
                ></ProcurementDisabledHint></template
              ><ProcurementDisabledHint v-if="['pending', 'shipped', 'processing'].includes(item.status)" :disabled="!editable" :reason="!writable ? readOnlyReason(state) : '当前账号没有采购办理权限，需要采购人或主管岗位。'"><button
                
                type="button"
                class="pm-button pm-small"
                :disabled="!editable"
                @click="action('returnUpdate', { returnId: item.id, action: 'ship' })"
              >
                {{ item.logistics || item.tracking ? '编辑退回物流' : '登记退回物流' }}
              </button></ProcurementDisabledHint><ProcurementDisabledHint v-if="['pending', 'shipped', 'processing'].includes(item.status)" :disabled="!editable" :reason="!writable ? readOnlyReason(state) : '当前账号没有采购办理权限，需要采购人或主管岗位。'"><button
                
                type="button"
                class="pm-button pm-small"
                :disabled="!editable"
                @click="
                  action('returnUpdate', {
                    returnId: item.id,
                    action: 'complete',
                  })
                "
              >
                登记处理结果
              </button></ProcurementDisabledHint>
            </div>
          </article>
        </section>
</template>
