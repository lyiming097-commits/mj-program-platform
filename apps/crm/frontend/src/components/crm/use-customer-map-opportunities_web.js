import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { apiGet } from '@/api';
import { customerCityCode, customerInProvince, MUNICIPALITY_CODES, UNMATCHED_CITY } from './customer-city-map_web.js';

const stages = ['在跟线索', '确认商机', '方案渗透', '标前准备', '挂网投标', '中标待签', '待审合同'];

export function useCustomerMapOpportunities({ active, customers, province, city, matches, expandPanels }) {
  const rows = ref([]);
  const stage = ref(stages[0]);
  const busy = ref(false);
  const error = ref('');
  const detail = ref(null);
  let sequence = 0;

  async function load() {
    const token = ++sequence;
    rows.value = [];
    error.value = '';
    busy.value = true;
    try {
      // Read under the existing opportunity scope without replacing the shared board store.
      const result = await apiGet('/api/crm/opportunities', { view: 'board' });
      if (!Array.isArray(result.items)) throw new Error('商机数据不可用');
      if (sequence === token) rows.value = result.items;
    } catch (reason) {
      if (sequence === token) error.value = reason?.message || '商机加载失败';
    } finally {
      if (sequence === token) busy.value = false;
    }
  }

  const availableRows = computed(() => {
    if (!active.value) return [];
    const visibleCustomers = new Map(customers.value.filter(row => !row.deleted && row.addressScope !== 'overseas').map(row => [String(row.id), row]));
    return rows.value.flatMap(row => {
      const customer = visibleCustomers.get(String(row.customerId));
      if (!customer || !stages.includes(row.stage) || row.deleted || row.status === '失败/放弃') return [];
      const amount = Number(row.ourAmount);
      return [{ ...row, province: customer.province, provinceCode: customer.provinceCode, city: customer.city,
        cityCode: customer.cityCode, district: customer.district, mapCustomer: customer,
        currentRevenue: Number.isFinite(amount) ? amount : 0 }];
    });
  });
  const visibleRows = computed(() => availableRows.value.filter(matches));
  const mapRows = computed(() => visibleRows.value.filter(row => row.stage === stage.value));
  const regionalRows = computed(() => {
    const region = province.value;
    const selected = city.value;
    if (!region) return visibleRows.value;
    const selectedCode = selected === '未匹配城市' ? UNMATCHED_CITY
      : MUNICIPALITY_CODES.has(String(region.code)) ? String(region.code)
        : String(region.cities?.find(row => row.name === selected)?.code || '');
    return visibleRows.value.filter(row => customerInProvince(row, region)
      && (!selected || selected === '全省' || customerCityCode(row, region) === selectedCode));
  });
  const stageTotals = computed(() => {
    const totals = new Map(stages.map(name => [name, { name, count: 0, cents: 0 }]));
    for (const row of regionalRows.value) {
      const total = totals.get(row.stage);
      total.count += 1;
      total.cents += Math.round(row.currentRevenue * 100);
    }
    return [...totals.values()];
  });
  const results = computed(() => regionalRows.value.filter(row => row.stage === stage.value));
  watch(active, enabled => {
    if (enabled) { expandPanels(); void load(); }
    else { sequence += 1; detail.value = null; busy.value = false; }
  });
  watch(stage, expandPanels);
  onBeforeUnmount(() => { sequence += 1; });
  return { stage, busy, error, detail, load, availableRows, mapRows, stageTotals, results };
}
