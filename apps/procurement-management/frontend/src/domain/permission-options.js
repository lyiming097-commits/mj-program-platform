export const PROCUREMENT_PERMISSION_OPTIONS = [
  { id: 'admin', label: '应用管理员', note: '具有采购订单管理的采购业务和设置权限；财务办理需独立财务岗位。排除人员优先于部门和直接授权。' },
  { id: 'supervisor', label: '采购主管', note: '具有采购业务和主管审批权限；财务办理需独立财务岗位；无设置权限。排除人员优先于部门和直接授权。' },
  { id: 'purchaser', label: '采购人员', note: '可办理普通采购业务及提交审批、查看审批历史；无审批和设置权限。排除人员优先于部门和直接授权。' },
  { id: 'finance', label: '财务人员', note: '可读取结算及必要来源和附件，办理发票核验、付款、调整及退款；不获得采购任务编辑权。' },
];
