import { printFeedback } from './feedback.js';

export function openPrintWindow(title, style, features = 'width=1080,height=800') {
  // Open synchronously in the user's click, before waiting for fonts or APIs.
  const view = window.open('', '_blank', features);
  if (!view) return null;
  view.opener = null;
  const doc = view.document;
  doc.documentElement.lang = 'zh-CN'; doc.title = title;
  const append = (tag, value = '', parent = doc.body) => {
    const node = doc.createElement(tag); node.textContent = String(value ?? ''); parent.append(node); return node;
  };
  const charset = append('meta', '', doc.head); charset.setAttribute('charset', 'utf-8');
  append('style', style, doc.head);
  const controls = append('div'); controls.className = 'controls';
  const print = append('button', '打印', controls); print.type = 'button'; print.disabled = true;
  const message = append('p', '正在准备打印内容…', controls); message.setAttribute('role', 'status');
  const sheet = append('main'); sheet.className = 'sheet';
  const session = {view, doc, append, controls, print, message, sheet};
  session.disabledReason = printFeedback(session, print);
  return session;
}
export async function printReady(session) {
  if (session.doc.fonts) await session.doc.fonts.ready;
  await Promise.all([...session.doc.images].map(image => image.decode()));
  session.sheet.getBoundingClientRect();
  if (session.view.closed) return false;
  session.doc.documentElement.dataset.printReady = 'true'; return true;
}
export function bindPrint(session, register, {ready, initialCount = 0, label = false, readOnlyReason = '', beforeRegister = async () => true, onConfirmationDone = () => {}, onBusy = () => {}, onResult = () => {}}) {
  let busy = false, prepared = false, key = null, count = Number(initialCount || 0);
  const {view, print, message} = session;
  ready.then(valid => {
    prepared = valid;
    if (view.closed) return;
    if (!valid) { session.disabledReason(message.textContent || '打印内容准备失败，请重新打开预览'); return; }
    if (readOnlyReason) { message.textContent = readOnlyReason; session.disabledReason(readOnlyReason); return; }
    print.disabled = false;
    session.disabledReason('');
    message.textContent = label ? '标签内容已就绪。' : `已发起打印 ${count} 次。预览不计数；系统打印对话框取消也计为一次发起。`;
  }).catch(error => {message.textContent = error.message; message.setAttribute('role', 'alert');session.disabledReason(`打印内容准备失败：${error.message}。请关闭预览后重新打开`);});
  print.addEventListener('click', async () => {
    if (busy || !prepared || view.closed || !register || readOnlyReason) return;
    busy = true; print.disabled = true; onBusy(true);
    session.disabledReason('等待确认打印发起，请勿重复操作');
    let confirmed = false;
    try {
      confirmed = await beforeRegister();
      if (confirmed) {
        key ||= crypto.randomUUID();
        session.disabledReason('正在登记打印发起，请勿重复操作');
        message.setAttribute('role', 'status'); message.textContent='正在登记打印发起，请稍候…';
        const result = await register(key); onResult(result);
        if (!result.ok) {message.textContent = result.message; message.setAttribute('role', 'alert');}
        else {
          count = Number(result.record?.printCount ?? count + 1); key = null;
          message.setAttribute('role', 'status');
          message.textContent = `已登记 ${count} 次${label ? '标签' : ''}打印发起。${result.refreshRequired ? result.message : ''}`;
          if (!view.closed) {view.focus(); view.print();}
        }
      }
    } catch (error) {message.textContent = error.message || '登记失败，请重试'; message.setAttribute('role', 'alert');}
    finally {
      if (confirmed) onConfirmationDone();
      busy = false; print.disabled = false; session.disabledReason(''); onBusy(false);
    }
  });
  return ready;
}
