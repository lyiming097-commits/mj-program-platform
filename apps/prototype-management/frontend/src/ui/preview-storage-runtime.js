import 'fake-indexeddb/auto';

// Sandboxed documents cannot use origin storage. Each frame gets its own
// disposable stores; no application credentials or other attachment data enter.
function createStorage() {
  const values = new Map();
  const storage = {
    get length() { return values.size; },
    key(index) { return [...values.keys()][Number(index) >>> 0] ?? null; },
    getItem(key) { return values.get(String(key)) ?? null; },
    setItem(key, value) { values.set(String(key), String(value)); },
    removeItem(key) { values.delete(String(key)); },
    clear() { values.clear(); },
  };
  return new Proxy(storage, {
    get(target, key) {
      if (key in target || typeof key === 'symbol') return Reflect.get(target, key);
      return values.get(String(key));
    },
    set(_target, key, value) { values.set(String(key), String(value)); return true; },
    deleteProperty(_target, key) { values.delete(String(key)); return true; },
    has(target, key) { return key in target || values.has(String(key)); },
    ownKeys() { return [...values.keys()]; },
    getOwnPropertyDescriptor(_target, key) {
      if (values.has(key)) return { value: values.get(key), writable: true, enumerable: true, configurable: true };
    },
  });
}

for (const name of ['localStorage', 'sessionStorage']) {
  Object.defineProperty(window, name, { value: createStorage(), configurable: true });
}

// A preview has no origin-backed Web Locks. Coordinate its own async writes in
// this frame only; never share a lock or persisted data with the application.
const locks = new Map();
function pump(name) {
  const group = locks.get(name);
  if (!group) return;
  while (group.queue.length) {
    const next = group.queue[0];
    if (group.held.size && (next.mode === 'exclusive' || [...group.held].some(item => item.mode === 'exclusive'))) break;
    group.queue.shift();
    next.signal?.removeEventListener('abort', next.abort);
    group.held.add(next);
    Promise.resolve().then(() => next.callback({ name, mode: next.mode })).then(next.resolve, next.reject).finally(() => {
      group.held.delete(next);
      pump(name);
    });
    if (next.mode === 'exclusive') break;
  }
  if (!group.queue.length && !group.held.size) locks.delete(name);
}
Object.defineProperty(navigator, 'locks', { configurable: true, value: {
  async request(name, options, callback) {
    if (typeof options === 'function') { callback = options; options = {}; }
    options ||= {};
    name = String(name);
    const mode = options.mode || 'exclusive';
    if (typeof callback !== 'function') throw new TypeError('Lock callback is required');
    if (!['exclusive', 'shared'].includes(mode)) throw new TypeError('Invalid lock mode');
    if (name.startsWith('-')) throw new DOMException('Reserved lock name', 'NotSupportedError');
    if (options.steal) throw new DOMException('Stealing preview locks is unsupported', 'NotSupportedError');
    if (options.signal?.aborted) throw options.signal.reason;
    const group = locks.get(name) || { held: new Set(), queue: [] };
    const busy = group.queue.length || (group.held.size && (mode === 'exclusive' || [...group.held].some(item => item.mode === 'exclusive')));
    if (options.ifAvailable && busy) return callback(null);
    locks.set(name, group);
    return new Promise((resolve, reject) => {
      const item = { mode, callback, resolve, reject, signal: options.signal };
      item.abort = () => {
        const index = group.queue.indexOf(item);
        if (index >= 0) { group.queue.splice(index, 1); reject(item.signal.reason); pump(name); }
      };
      group.queue.push(item);
      item.signal?.addEventListener('abort', item.abort, { once: true });
      pump(name);
    });
  },
  async query() {
    const held = [], pending = [];
    for (const [name, group] of locks) {
      for (const item of group.held) held.push({ name, mode: item.mode, clientId: '' });
      for (const item of group.queue) pending.push({ name, mode: item.mode, clientId: '' });
    }
    return { held, pending };
  },
} });
