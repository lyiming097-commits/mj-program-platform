/** Delivery filtering is evaluated by the workbench query, with global remote candidates. */
export function workflowDeliveryFilterDefinition() {
 return {type:'delivery',placeholder:'筛选交期状态或天数',options:['正常','逾期','已交付','已完成','交期待确认'].map(value=>({value,label:value}))};
}
