/* Additional presentation protection around the pinned release. Server and DB enforce read-only. */
(() => {
  document.documentElement.classList.add('history-readonly-mode');
  const note = '旧版历史对比仅供查看，不能保存或执行业务操作';
  const mutation = /^(设置 \/ 权限|本软件优化建议|新增|新建|添加|编辑|管理员编辑|修改|删除|移除|上传|提交|保存|确认通过|通过|驳回|审核|审批|催办|发布|撤回|撤销|派单|分派|更换|开始节点|推进|回退|结束项目|结束售前|启用|停用|暂停|恢复|发放|确认结算|标记已读|发送|确认完成|添加一轮|新增一轮)/;
  function protect(root = document) {
    for (const el of root.querySelectorAll('button,[role="button"],input[type="file"]')) {
      const label = (el.getAttribute('aria-label') || el.getAttribute('title') || el.textContent || '').trim();
      if (el.type === 'file' || mutation.test(label)) {
        el.dataset.historyReadonly = 'true';
        if ('disabled' in el) el.disabled = true;
        el.setAttribute('aria-disabled', 'true');
        if (el.title !== note) el.title = note;
      }
    }
    // Fields in business forms are read-only; list filters and search remain available.
    for (const el of root.querySelectorAll('.as-form-grid input,.as-form-grid textarea,.as-form-grid select,[contenteditable="true"]')) {
      if (el.getAttribute('contenteditable') === 'true') el.setAttribute('contenteditable', 'false');
      else if (el.tagName === 'SELECT' || ['checkbox','radio','file','date','datetime-local'].includes(el.type)) el.disabled = true;
      else el.readOnly = true;
    }
  }
  document.addEventListener('click', event => {
    const el = event.target.closest?.('[data-history-readonly="true"]');
    if (el) { event.preventDefault(); event.stopImmediatePropagation(); }
  }, true);
  // Fail closed for write requests from remaining auto-save paths or cross-app widgets.
  const fetchOriginal = window.fetch.bind(window);
  window.fetch = (input, init = {}) => {
    const url = new URL(typeof input === 'string' || input instanceof URL ? input : input.url, location.href);
    const method = String(init.method || (input instanceof Request ? input.method : 'GET')).toUpperCase();
    if (!['GET','HEAD','OPTIONS'].includes(method) && !url.pathname.startsWith('/api/auth/')) {
      return Promise.resolve(new Response(JSON.stringify({ok:false,code:'HISTORICAL_READ_ONLY',error:note}), {status:403,headers:{'Content-Type':'application/json'}}));
    }
    if (url.pathname.startsWith('/api/') && !url.pathname.startsWith('/api/auth/')) {
      return Promise.resolve(new Response(JSON.stringify({ok:false,code:'HISTORY_SOURCE_UNAVAILABLE',error:'历史对比不读取其他系统的当前业务数据'}), {status:503,headers:{'Content-Type':'application/json'}}));
    }
    return fetchOriginal(input, init);
  };
  document.addEventListener('DOMContentLoaded', () => {
    const banner = document.createElement('aside');
    banner.className = 'history-readonly-banner';
    banner.setAttribute('aria-label', '历史版本说明');
    const text = document.createElement('span');
    text.textContent = '旧版历史对比 · 数据截至 2026-11-09 合并前 · 只读';
    const link = document.createElement('a');
    link.href = '/after-sales-2/'; link.target = '_blank'; link.rel = 'noopener'; link.textContent = '打开当前新版';
    banner.append(text, link); document.body.prepend(banner);
    protect();
    new MutationObserver(() => protect()).observe(document.body, {subtree:true, childList:true});
  });
})();
