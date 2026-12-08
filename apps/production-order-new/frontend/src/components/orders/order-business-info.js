export const businessInfoFields = [
  { key: 'fullName', label: '全称', placeholder: '请输入工商全称' },
  { key: 'taxNumber', label: '税号', placeholder: '请输入税号' },
  { key: 'bankName', label: '开户行', placeholder: '请输入开户行' },
  { key: 'bankAccount', label: '账号', placeholder: '请输入账号' },
];

export const customerBusinessInfoFields = businessInfoFields.filter(({ key }) => ['fullName', 'taxNumber'].includes(key));
