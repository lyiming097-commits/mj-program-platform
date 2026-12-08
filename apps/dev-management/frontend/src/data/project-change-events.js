const listeners = new Set();
export function publishProjectChange(project) {
  for (const listener of listeners) listener(project);
}
export function subscribeProjectChange(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
