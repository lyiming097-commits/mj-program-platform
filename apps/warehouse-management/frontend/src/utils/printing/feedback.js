import { watch } from 'vue';
import { createWarehouseToast } from '../../composables/useWarehouseToast.js';
import { notifyDisabled } from '../../composables/useDisabledToast.js';

// A print preview owns a separate document; keep its feedback in that window.
export function printFeedback({ view, doc, append }, print) {
  const feedback = createWarehouseToast();
  const host = append('div'); host.className = 'wm-print-feedback';
  const style = append('style', '.wm-print-feedback{position:fixed;right:16px;top:16px;z-index:240;max-width:min(420px,90vw)}.wm-print-feedback p{background:#fffbeb;border:1px solid #fcd34d;color:#92400e;padding:12px;border-radius:8px}.wm-print-hint:focus-visible{outline:2px solid #2563eb;outline-offset:2px}@media print{.wm-print-feedback{display:none}}', doc.head);
  const stop = watch(feedback.notices, notices => {
    host.replaceChildren();
    notices.forEach(notice => { const row=append('p',notice.message,host); row.setAttribute('role','status'); });
  });
  const guard = doc.createElement('span'); guard.className='wm-print-hint'; guard.style.display='inline-flex';
  print.replaceWith(guard); guard.append(print);
  let reason = '正在准备打印内容，请稍候';
  function sync() {
    guard.tabIndex=print.disabled?0:-1;
    guard.title=print.disabled?reason:'';
    guard.setAttribute('aria-label',`打印：${print.disabled?reason:'内容已就绪'}`);
    guard.setAttribute('role',print.disabled?'button':'none');
    print.style.pointerEvents=print.disabled?'none':'';
  }
  function activate(event) {
    if(!print.disabled)return;
    if(event.type==='keydown'&&(event.target!==guard||event.repeat||!['Enter',' '].includes(event.key)))return;
    event.preventDefault();event.stopPropagation();notifyDisabled(feedback,reason);
  }
  guard.addEventListener('click',activate,true);guard.addEventListener('keydown',activate,true);
  view.addEventListener('pagehide',()=>{stop();feedback.clear();style.remove();},{once:true});
  sync();
  return text => {reason=text;sync();};
}
