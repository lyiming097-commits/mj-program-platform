// Per mounted consumer/identity. Share only pending reads, never cached ACLs.
export function createTaskReadCoordinator() {
  const pending = new Map();
  let generation = 0;
  function run(key, read, { fresh = false } = {}) {
    const previous = pending.get(key);
    if (previous && (!fresh || !previous.started)) return previous.promise;
    const context = generation;
    const entry = { started: false, promise: null };
    const start = () => {
      if (context !== generation) throw Object.assign(new Error('读取上下文已变化'), { name: 'AbortError' });
      entry.started = true;
      return read();
    };
    entry.promise = (previous ? previous.promise.catch(() => {}).then(start) : Promise.resolve().then(start))
      .finally(() => { if (pending.get(key) === entry) pending.delete(key); });
    pending.set(key, entry);
    return entry.promise;
  }
  return { run, clear() { generation++; pending.clear(); } };
}
