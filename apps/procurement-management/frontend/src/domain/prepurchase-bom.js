export const sourceCheckLabel = check => ({pending:'待核验',verified:'核验通过',review:'来源待核对'}[check?.status] || '待核验');

export function preparationSourceUrl(row) {
  const query = new URLSearchParams({ledgerId:row.ledgerId,view:'workflow',task:row.taskId,
    node:`purchase:${row.taskProductId}`});
  return `/procurement-management/?${query}`;
}
