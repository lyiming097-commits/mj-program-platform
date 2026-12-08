export const CRM_OPPORTUNITY_STATUS_FAILED = '失败/放弃'

export function isHistoricalOpportunity(opportunity) {
  if (!opportunity) return false
  return Boolean(opportunity.is_history)
    || Boolean(opportunity.presales_completed)
    || opportunity.crm_status === CRM_OPPORTUNITY_STATUS_FAILED
}
