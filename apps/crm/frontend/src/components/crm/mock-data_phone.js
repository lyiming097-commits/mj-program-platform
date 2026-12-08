// Seeded PRNG — stable snapshot across reloads
let _seed = 0x9e3779b1;
function rand() {
  _seed |= 0; _seed = (_seed + 0x6d2b79f5) | 0;
  let t = Math.imul(_seed ^ (_seed >>> 15), 1 | _seed);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
}
function pick(arr) { return arr[Math.floor(rand() * arr.length)]; }
function randInt(min, max) { return Math.floor(rand() * (max - min + 1)) + min; }

const SNAPSHOT_NOW = new Date('2026-04-28T10:00:00Z');
function dateStr(daysAgo) {
  const d = new Date(SNAPSHOT_NOW); d.setDate(d.getDate() - daysAgo);
  return d.toISOString().slice(0, 16).replace('T', ' ');
}

// 区域只使用后台管理发布的快照。
import { provinces, cities } from './region-directory.js';
export { provinces, cities };

// ===== 静态配置 =====
export const departments = ['华东事业部', '华南事业部', '华北事业部', '西南事业部', '华中事业部'];
export const owners = ['张伟', '李娜', '王强', '赵敏', '刘洋', '陈晨'];
export const customerTypes = ['经销商', '终端用户', '教育局', '友商'];
export const customerLevels = ['A', 'B', 'C'];
export const opportunityStages = ['线索池', '在跟线索', '确认商机', '方案渗透', '标前准备', '挂网投标', '中标待签', '待审合同', '已签合同', '失败/放弃'];
export const visitPurposes = ['陌拜', '客户维护', '商机跟踪'];

// ===== 销售人员 =====
export const salespeople = [
  { id: '1', name: '江颂扬', group: '华东销售一组' },
  { id: '2', name: '张明远', group: '华东销售一组' },
  { id: '3', name: '李思琪', group: '华东销售一组' },
  { id: '4', name: '王鹏飞', group: '华东销售二组' },
  { id: '5', name: '赵薇薇', group: '华东销售二组' },
  { id: '6', name: '孙伟达', group: '华南销售一组' },
  { id: '7', name: '陈雨涵', group: '华南销售一组' },
  { id: '8', name: '刘佳怡', group: '华南销售二组' },
  { id: '9', name: '黄志豪', group: '华北销售组' },
  { id: '10', name: '吴小燕', group: '西南销售组' },
  { id: '11', name: '杨秀英', group: '西南销售组' },
  { id: '12', name: '罗敏慧', group: '西北销售组' },
];

export const allGroups = [...new Set(salespeople.map(s => s.group))];

// ===== 客户 =====
const custPrefixes = ['华源', '盛达', '新创', '智联', '鼎盛', '天宏', '中恒', '博远', '光明', '金信'];
const custSuffixes = ['科技', '实业', '集团', '贸易', '信息', '网络', '教育', '医疗'];
const industries = ['制造业', '教育', '金融', '医疗', '零售', '互联网', '物流'];
const contactNames = ['王建国', '李秀英', '张明辉', '陈小红', '刘志强', '赵丽华', '周文博', '吴晓峰', '孙雅琴', '马德华'];
const positions = ['总经理', '采购经理', '销售总监', '教务主任', '校长', '副校长', '财务总监', '运营经理'];

export const customers = Array.from({ length: 60 }, (_, i) => {
  const prov = pick(provinces) || "";
  const city = pick(cities[prov] || []) || "";
  const prefix = pick(custPrefixes);
  const suffix = pick(custSuffixes);
  const name = `${prefix}${suffix}有限公司`;
  return {
    id: `cust-${i + 1}`,
    name,
    type: pick(customerTypes),
    industry: pick(industries),
    province: prov,
    city,
    address: `${prov}${city}某路${randInt(1, 200)}号`,
    contact: pick(contactNames),
    phone: `1${randInt(30, 99)}${String(randInt(1000, 9999))}${String(randInt(1000, 9999))}`,
    level: pick(customerLevels),
    remark: i % 3 === 0 ? '重点客户，需优先跟进。' : '',
    followStatus: pick(['跟进中', '已成交', '已流失', '待跟进']),
    lastFollowTime: dateStr(randInt(0, 30)).slice(0, 10),
    lastVisitDate: dateStr(randInt(1, 60)).slice(0, 10),
    historicalRevenue: randInt(10, 200) * 10000,
    currentRevenue: randInt(5, 100) * 10000,
    thisYearRevenue: randInt(5, 80) * 10000,
    opportunityCount: randInt(1, 8),
    owner: owners[i % owners.length],
    department: departments[i % departments.length],
    location: { lat: 22 + rand() * 18, lng: 100 + rand() * 25 },
  };
});

// ===== 联系人 (per customer) =====
const phoneList = ['13812345678', '13956781234', '15012349876', '18698765432', '13712340987', '15887654321'];

export const customerContacts = new Map(
  customers.map((c, i) => {
    const count = i % 4 === 0 ? 3 : i % 3 === 0 ? 2 : 1;
    const contacts = Array.from({ length: count }, (_, j) => {
      const idx = (i * 3 + j) % contactNames.length;
      const phone = phoneList[(i * 2 + j) % phoneList.length];
      return {
        id: `${c.id}-ct-${j}`,
        name: j === 0 ? c.contact : contactNames[idx],
        phone: j === 0 ? c.phone : phone,
        wechat: (j === 0 ? c.phone : phone).replace(/^1(\d{2})\d{4}(\d{4})$/, 'wx_$1***$2'),
        position: positions[(i + j * 2) % positions.length],
      };
    });
    return [c.id, contacts];
  })
);

// ===== 商机 =====
export const opportunities = Array.from({ length: 80 }, (_, i) => {
  const cust = customers[i % customers.length];
  const stage = pick(opportunityStages);
  const probMap = { '待审合同': 90, '已签合同': 95, '中标待签': 80, '挂网投标': 70, '标前准备': 60, '方案渗透': 40, '确认商机': 30, '在跟线索': 20, '失败/放弃': 0, '线索池': 10 };
  return {
    id: `opp-${i + 1}`,
    name: `${cust.name}${pick(['项目', '采购', '合作', '业务'])}商机`,
    customerId: cust.id,
    customerName: cust.name,
    stage,
    owner: owners[i % owners.length],
    amount: randInt(5, 200) * 10000,
    probability: probMap[stage] || 10,
    source: pick(['展会', '转介绍', '官网', '电话营销', '合作伙伴']),
    competitor: pick(['竞品A', '竞品B', '竞品C', '无']),
    expectedCloseDate: dateStr(-randInt(10, 180)).slice(0, 10),
    createdAt: dateStr(randInt(30, 365)).slice(0, 10),
    starred: rand() < 0.2,
  };
});

// ===== 拜访记录 =====
function generateVisits() {
  const result = [];
  let id = 1;
  let vs = 42;
  function vrand() {
    vs = (vs * 16807 + 0) % 2147483647;
    return vs / 2147483647;
  }
  function vpick(arr) { return arr[Math.floor(vrand() * arr.length)]; }
  function vrandInt(min, max) { return Math.floor(vrand() * (max - min + 1)) + min; }

  const fmt = (dt) => {
    return `${dt.getFullYear()}-${String(dt.getMonth()+1).padStart(2,'0')}-${String(dt.getDate()).padStart(2,'0')} ${String(dt.getHours()).padStart(2,'0')}:${String(dt.getMinutes()).padStart(2,'0')}`;
  };

  const visitResults = ['达成意向', '继续跟进', '暂时搁置'];

  for (const sp of salespeople) {
    const count = 15 + vrandInt(0, 15);
    for (let i = 0; i < count; i++) {
      const daysAgo = vrandInt(0, 120);
      const d = new Date(SNAPSHOT_NOW);
      d.setDate(d.getDate() - daysAgo);
      d.setHours(8 + vrandInt(0, 8), vrandInt(0, 59), 0, 0);
      const cust = customers[Math.floor(vrand() * customers.length)];
      const endDate = new Date(d);
      endDate.setMinutes(endDate.getMinutes() + 30 + vrandInt(0, 90));
      result.push({
        id: `visit-${id++}`,
        visitor: sp.name,
        customerId: cust.id,
        customerName: cust.name,
        address: cust.address,
        startTime: fmt(d),
        endTime: fmt(endDate),
        status: '已完成',
        purpose: vpick(visitPurposes),
        summary: vrand() < 0.7 ? '客户对方案表示认可，后续推进合作。' : '',
        result: vpick(visitResults),
        feedback: '沟通顺利，需后续跟进报价。',
        images: [],
        location: { lat: 22 + vrand() * 18, lng: 100 + vrand() * 25 },
      });
    }
  }

  result.push({
    id: 'visit-wpf-1', visitor: '王鹏飞', customerId: customers[0].id, customerName: customers[0].name,
    address: customers[0].address, startTime: '2026-04-03 09:30', endTime: '2026-04-03 10:45',
    status: '已完成', purpose: '方案沟通', summary: '与技术团队讨论了新版方案细节，客户反馈积极。',
    result: '达成意向', feedback: '需尽快提供报价单。', images: [], location: { lat: 22.54, lng: 113.95 },
  });
  result.push({
    id: 'visit-wpf-2', visitor: '王鹏飞', customerId: customers[1].id, customerName: customers[1].name,
    address: customers[1].address, startTime: '2026-04-03 14:00', endTime: '2026-04-03 15:30',
    status: '已完成', purpose: '需求调研', summary: '了解新一季度采购需求，重点关注智能终端领域。',
    result: '继续跟进', feedback: '下周安排二次拜访。', images: [], location: { lat: 22.63, lng: 114.06 },
  });

  result.sort((a, b) => b.startTime.localeCompare(a.startTime));
  return result;
}

export const initialVisits = generateVisits();

// ===== 跟进记录 =====
export const followUps = Array.from({ length: 60 }, (_, i) => {
  const opp = opportunities[i % opportunities.length];
  return {
    id: `fu-${i + 1}`,
    relatedId: opp.id,
    type: pick(['电话', '邮件', '拜访', '会议']),
    content: pick(['跟进客户意向', '发送报价单', '确认需求细节', '安排演示', '回访客户']),
    operator: owners[i % owners.length],
    time: dateStr(randInt(0, 60)).slice(0, 10),
  };
});

// ===== 格式化 =====
export function formatMoney(amount) {
  if (amount >= 10000) return `¥${(amount / 10000).toFixed(1)}万`;
  return `¥${amount.toLocaleString()}`;
}

// ===== 统计工具 =====
export function getVisitRanking(visits, year, month) {
  return salespeople.map(sp => {
    const total = visits.filter(v => {
      const d = new Date(v.startTime.replace(' ', 'T'));
      return v.visitor === sp.name && d.getFullYear() === year && d.getMonth() === month;
    }).length;
    return { ...sp, total };
  }).sort((a, b) => b.total - a.total);
}

export function getMonthlyVisitsByGroup(visits, year) {
  return Array.from({ length: 12 }, (_, i) => {
    const prefix = `${year}-${String(i + 1).padStart(2, '0')}`;
    const monthVisits = visits.filter(v => v.startTime.startsWith(prefix));
    const row = { month: `${i + 1}月`, '全公司': monthVisits.length };
    for (const g of allGroups) {
      const members = salespeople.filter(s => s.group === g).map(s => s.name);
      row[g] = monthVisits.filter(v => members.includes(v.visitor)).length;
    }
    return row;
  });
}

// Runtime business records must come from CRM APIs. Keep only the static option
// dictionaries above; generated demo records must never leak into a real session.
departments.splice(0, departments.length);
owners.splice(0, owners.length);
salespeople.splice(0, salespeople.length);
allGroups.splice(0, allGroups.length);
customers.splice(0, customers.length);
customerContacts.clear();
opportunities.splice(0, opportunities.length);
initialVisits.splice(0, initialVisits.length);
followUps.splice(0, followUps.length);
