// Drafts are scoped to validated identity. No other user's data is enumerated.
let database;
function openDatabase() {
  if (!database) database = new Promise((resolve, reject) => {
    const request = indexedDB.open("mj-task-text-maps", 1);
    request.onupgradeneeded = () => request.result.createObjectStore("drafts");
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  }).catch((reason) => { database = null; throw reason; });
  return database;
}
export async function textDraftStorage(identity, id, value) {
  const db = await openDatabase(), writing = arguments.length === 3;
  return new Promise((resolve, reject) => {
    const transaction = db.transaction("drafts", writing ? "readwrite" : "readonly");
    const store = transaction.objectStore("drafts"), key = `${identity}:${id}`;
    const request = !writing ? store.get(key) : value === null ? store.delete(key) : store.put(value, key);
    transaction.oncomplete = () => resolve(request.result);
    transaction.onerror = () => reject(transaction.error);
    transaction.onabort = () => reject(transaction.error || new Error("本地草稿未保存"));
  });
}

export function readTextMapPreference(identity, key, fallback) {
  try { return JSON.parse(localStorage.getItem(`mj:text-map:${identity}:${key}`)) ?? fallback; }
  catch { return fallback; }
}
export function writeTextMapPreference(identity, key, value) {
  try { localStorage.setItem(`mj:text-map:${identity}:${key}`, JSON.stringify(value)); } catch { /* View state only. */ }
}
