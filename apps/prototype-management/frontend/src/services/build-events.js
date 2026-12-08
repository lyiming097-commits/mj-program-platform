// A reconnect snapshot can include all 24 controls with JSON-escaped text.
const MAX_EVENT_LENGTH = 1024 * 1024;

export async function readBuildEvents(response, signal, receive) {
  if (response?.headers.get('content-type')?.split(';')[0].trim() !== 'text/event-stream' || !response.body) {
    void response?.body?.cancel().catch(() => {});
    throw new Error('实时订阅暂不可用。');
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const abort = () => { void reader.cancel().catch(() => {}); };
  signal.addEventListener('abort', abort, { once: true });
  let buffer = '';
  try {
    signal.throwIfAborted();
    while (true) {
      const part = await reader.read();
      signal.throwIfAborted();
      if (part.done) return;
      const frames = (buffer + decoder.decode(part.value, { stream: true })).split(/\r?\n\r?\n/);
      buffer = frames.pop();
      if (buffer.length > MAX_EVENT_LENGTH) throw new Error('实时进度格式无效。');
      for (const frame of frames) {
        signal.throwIfAborted();
        if (frame.length > MAX_EVENT_LENGTH) throw new Error('实时进度格式无效。');
        const lines = frame.split(/\r?\n/);
        const type = lines.find(line => line.startsWith('event:'))?.slice(6).trim();
        const data = lines.filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart()).join('\n');
        if (type && data && await receive(type, JSON.parse(data)) === false) return;
      }
    }
  } finally {
    signal.removeEventListener('abort', abort);
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

