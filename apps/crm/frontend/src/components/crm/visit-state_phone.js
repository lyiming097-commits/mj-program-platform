import { reactive, ref } from 'vue';
import { saveVisit, deleteVisit as apiDeleteVisit, restoreVisit as apiRestoreVisit } from './crm-api_phone.js';

export const visitList = ref([]);
export const deletedVisitIds = reactive(new Set());

export function setVisits(visits = []) {
  visitList.value = [...visits];
  deletedVisitIds.clear();
  visits.forEach(visit => {
    if (visit.deletedAt) deletedVisitIds.add(visit.id);
  });
}

export async function addVisit(visit) {
  const saved = await saveVisit(visit);
  if (saved.deletedAt) deletedVisitIds.add(saved.id);
  else deletedVisitIds.delete(saved.id);
  visitList.value = [saved, ...visitList.value.filter(item => item.id !== saved.id)];
  return saved;
}

export function addVisitLocal(visit) {
  visitList.value = [visit, ...visitList.value];
}

export async function updateVisit(id, updates = {}) {
  const current = visitList.value.find(visit => visit.id === id);
  const saved = await saveVisit({ ...(current || { id }), ...updates });
  visitList.value = visitList.value.map(visit => (
    visit.id === id ? saved : visit
  ));
  if (saved.deletedAt) deletedVisitIds.add(saved.id);
  else deletedVisitIds.delete(saved.id);
  return saved;
}

export async function deleteVisit(id) {
  if (!id) return null;
  const saved = await apiDeleteVisit(id);
  deletedVisitIds.add(id);
  visitList.value = visitList.value.map(visit => (visit.id === id ? saved : visit));
  return saved;
}

export async function restoreVisit(id) {
  if (!id) return null;
  const saved = await apiRestoreVisit(id);
  deletedVisitIds.delete(id);
  visitList.value = visitList.value.map(visit => (visit.id === id ? saved : visit));
  return saved;
}
