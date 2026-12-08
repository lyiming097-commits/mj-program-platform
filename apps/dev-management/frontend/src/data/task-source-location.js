// A location request names a record, never a URL or executable action.
export function installTaskSourceLocation({ win = window, ready, locate }) {
  const requests = new Map();
  let disposed = false;
  let active = null;
  const reply = (record) => {
    if (disposed || !record.result) return;
    try { win.parent.postMessage(record.result, win.location.origin); } catch { /* parent detached */ }
  };
  const cancel = (record) => {
    if (!record || record.result) return;
    record.controller.abort();
    record.result = { type: "mj.task.locate.result", requestId: record.id, ok: false, message: "定位已取消" };
  };
  const handle = async (event) => {
    if (disposed || win.parent === win || event.source !== win.parent || event.origin !== win.location.origin) return;
    const data = event.data;
    if (!data || typeof data.requestId !== "string" || !data.requestId || data.requestId.length > 128) return;
    if (data.type === "mj.task.locate.cancel") {
      cancel(requests.get(data.requestId));
      return;
    }
    if (data.type !== "mj.task.locate" || data.appId !== "dev-management") return;
    const existing = requests.get(data.requestId);
    if (existing) { reply(existing); return; }
    if (!ready()) return; // The host retries while the real application boots.
    cancel(active);
    const record = { id: data.requestId, controller: new AbortController(), result: null };
    requests.set(record.id, record);
    active = record;
    // Keep the in-flight request and a bounded deduplication window.
    if (requests.size > 64) requests.delete(requests.keys().next().value);
    try {
      const match = typeof data.locateId === "string" && /^project-task:([1-9]\d{0,15})$/.exec(data.locateId);
      if (!match || !Number.isSafeInteger(Number(match[1]))) throw new Error("任务定位标识无效");
      const opened = await locate(match[1], record.controller.signal);
      if (!opened) throw new Error("任务未能打开，请核对权限或当前编辑内容");
      if (!record.controller.signal.aborted) record.result = { type: "mj.task.locate.result", requestId: record.id, ok: true };
    } catch (error) {
      if (!record.controller.signal.aborted) record.result = {
        type: "mj.task.locate.result", requestId: record.id, ok: false,
        message: String(error?.message || "任务定位失败，请重试").slice(0, 240),
      };
    }
    reply(record);
  };
  win.addEventListener("message", handle);
  return () => {
    disposed = true;
    requests.forEach(cancel);
    requests.clear();
    win.removeEventListener("message", handle);
  };
}
