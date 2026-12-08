import { PRICE_CHANGE_FIELDS } from './priceChangeFlow.js';

const editableField = key => ({ ...PRICE_CHANGE_FIELDS.find(field => field.key === key), readOnly: false });
const calculatedField = (key, label) => ({ key, label, type: 'number', readOnly: true, automatic: true });

export const PRICE_CHANGE_PRICE_GROUPS = [
  { key: 'bom', label: 'BOM', fields: [editableField('bomPrice')] },
  { key: 'a0', label: 'A0', fields: [editableField('a0Factor'), calculatedField('a0Auto', 'A0计算价')] },
  { key: 'a1', label: 'A1', fields: [editableField('a1Factor'), calculatedField('a1Auto', 'A1计算价'), editableField('a1Approved'),
    { key: 'grossMarginRate', label: '毛利率', type: 'percent', readOnly: true, permissionKeys: ['bomPrice', 'a1Approved'] }] },
  { key: 'salesperson', label: '业务员', fields: [editableField('salespersonFactor'), calculatedField('salespersonAuto', '业务员计算价')] },
  { key: 'dealer', label: '经销商', fields: [editableField('dealerFactor'), calculatedField('dealerAuto', '经销商计算价')] },
  { key: 'budget', label: '预算', fields: [editableField('budgetFactor'), calculatedField('budgetAuto', '预算计算价')] },
  { key: 'market', label: '市场', fields: [editableField('marketFactor'), calculatedField('marketAuto', '市场计算价')] },
  { key: 'documents', label: '关联资料', fields: [editableField('bomLink'), editableField('costDescription')] },
];

export const PRICE_CHANGE_DISPLAY_FIELDS = PRICE_CHANGE_PRICE_GROUPS.flatMap(group => group.fields);
