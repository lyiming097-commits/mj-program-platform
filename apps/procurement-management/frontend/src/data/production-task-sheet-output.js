import { apiFetchRaw } from '../api.js';

export async function downloadProductionTaskSheet(sheet) {
  const response = await apiFetchRaw(`/api/procurement-management/workshops/production-sheets/${sheet.id}/export`);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = `生产任务单-${sheet.workshopName}-${sheet.number}.xlsx`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
