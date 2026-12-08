const cancelled = () => new DOMException('原型后台解析已关闭', 'AbortError');

// Batch only simultaneous messages. This is not an authorization lease/cache.
export function createFolderCallbacks(send) {
  let sequence = 0, scheduled = false, stopped = false, timer;
  const pending = new Map(), queued = [];
  function flush() {
    scheduled = false;
    if (stopped) return;
    const groups = new Map();
    for (const item of queued.splice(0)) {
      let group = groups.get(item.method);
      const size = item.args.reduce((total, value) => total + (value instanceof Blob ? value.size : 0), 0);
      if (!group || group.items.length >= 64 || group.bytes + size > 8 * 1048576) {
        group = { items: [], bytes: 0 }; groups.set(item.method, group);
        // Keep each batch object in the outbox even when a method spans groups.
        outbox.push(group);
      }
      group.items.push(item); group.bytes += size;
    }
    for (const group of outbox.splice(0)) send({ type: 'callback-batch', items: group.items });
  }
  const outbox = [];
  return {
    call(method, args) {
      if (stopped) return Promise.reject(cancelled());
      return new Promise((resolve, reject) => {
        const id = ++sequence; pending.set(id, { resolve, reject }); queued.push({ id, method, args });
        if (!scheduled) { scheduled = true; timer = setTimeout(flush, 1); }
      });
    },
    receive(items) {
      for (const item of items) {
        const task = pending.get(item.id); if (!task) continue;
        pending.delete(item.id);
        if (item.error) task.reject(Object.assign(new Error(item.error.message), item.error)); else task.resolve(item.value);
      }
    },
    dispose() { stopped = true; clearTimeout(timer); queued.length = 0; for (const task of pending.values()) task.reject(cancelled()); pending.clear(); },
  };
}
