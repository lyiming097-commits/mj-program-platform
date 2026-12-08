// Covers are deliberately separate from the attachment task panel.
let active = 0;
const queue = [];
export function thumbnailRequest(action, signal) {
  return new Promise((resolve, reject) => {
    const entry = { action, signal, resolve, reject };
    queue.push(entry); drain();
  });
}
function drain() {
  while (active < 4 && queue.length) {
    const entry = queue.shift();
    if (entry.signal.aborted) { entry.reject(entry.signal.reason); continue; }
    active++;
    Promise.resolve().then(() => { entry.signal.throwIfAborted(); return entry.action(); })
      .then(entry.resolve, entry.reject).finally(() => { active--; drain(); });
  }
}
