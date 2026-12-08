import forms from './migrated/forms.json' with {type:'json'};

/** A DOM boundary: original selectors can only reach this workspace and its layers. */
export function createModuleDom(root,family,bridge,onLayer,{onInput=()=>{},onClose=()=>{}}={}) {
  const realDocument=root.ownerDocument,roots=[root],listeners=[],dialogs=new Set();
  const handledInputs=new WeakSet();
  const support=realDocument.createElement('div');support.hidden=true;support.className='module-support';root.append(support);
  const observed=new WeakSet();
  function bindRoot(node){
    if(observed.has(node))return;observed.add(node);
    const input=event=>{if(handledInputs.has(event))return;handledInputs.add(event);onInput(event);};
    node.addEventListener('input',input);
    node.addEventListener('change',input);
    node.addEventListener('keydown',event=>{
      const area=event.target;
      if(!area.matches?.('[data-module-table-scroll]')||!['ArrowLeft','ArrowRight'].includes(event.key))return;
      event.preventDefault();area.scrollBy({left:(event.key==='ArrowLeft'?-1:1)*Math.max(80,area.clientWidth*.6)});
    });
    for(const listener of listeners)attachListener(node,listener);
    node.addEventListener('click',event=>{
      const button=event.target.closest('button');
      if(!button||!node.dataset.moduleLayer)return;
      const label=button.textContent.trim(),name=button.getAttribute('aria-label')||'';
      if(button.type!=='submit'&&(/^(×|✕|取消|关闭|返回)$/.test(label)||/关闭/.test(name))){
        event.preventDefault();event.stopImmediatePropagation();onClose(node);
      }
    },true);
  }
  // Source delegates must continue to work after a form is moved into the
  // platform drawer. A single event can bubble through several owned roots.
  function attachListener(node,listener){
    if(listener.nodes.has(node))return;
    listener.nodes.add(node);node.addEventListener(listener.type,listener.wrapped,listener.options);
  }
  function addListener(type,fn,options){
    const seen=new WeakSet();
    const listener={type,fn,options,nodes:new Set(),wrapped(event){
      if(seen.has(event))return;seen.add(event);
      if(typeof fn==='function')fn.call(scopedDocument,event);else fn.handleEvent(event);
    }};
    listeners.push(listener);for(const node of roots)attachListener(node,listener);
  }
  function removeListener(type,fn){
    for(const listener of listeners.filter(item=>item.type===type&&item.fn===fn)){
      for(const node of listener.nodes)node.removeEventListener(type,listener.wrapped,listener.options);
      listeners.splice(listeners.indexOf(listener),1);
    }
  }
  bindRoot(root);
  const templates=forms[family]||{};
  const find=selector=>roots.flatMap(node=>[...(node.matches?.(selector)?[node]:[]),...node.querySelectorAll(selector)]);
  const decorateDialog=node=>{
    if(dialogs.has(node))return node;dialogs.add(node);roots.push(node);bindRoot(node);
    node.showModal=()=>{node.setAttribute('open','');node.classList.add('module-dialog-open');onLayer(node);};
    node.close=()=>{node.removeAttribute('open');node.classList.remove('module-dialog-open','show');node.dispatchEvent(new Event('close'));onLayer(null,node);};
    return node;
  };
  const byId=id=>{
    if(id==='integratedModuleFrame')return {contentWindow:bridge};
    let node=find('#'+CSS.escape(id))[0];if(node)return node;
    const entry=Object.entries(templates).find(([,html])=>html.includes(`id="${id}"`));
    if(entry){const box=realDocument.createElement('div');box.innerHTML=entry[1];const layer=box.firstElementChild;roots.push(layer);bindRoot(layer);support.append(layer);return layer.id===id?layer:layer.querySelector('#'+CSS.escape(id));}
    if(!(forms.ids?.[family]||[]).includes(id))return null;
    node=realDocument.createElement(/(Select|Filter)$/.test(id)?'select':/(Input|Search)$/.test(id)?'input':'div');node.id=id;support.append(node);return node;
  };
  const scopedDocument=new Proxy(realDocument,{get(target,key){
    if(key==='getElementById')return byId;
    if(key==='querySelector')return selector=>find(selector)[0]||null;
    if(key==='querySelectorAll')return selector=>[...new Set(find(selector))];
    if(key==='body'||key==='documentElement')return root;
    if(key==='createElement')return(tag,...args)=>{const node=target.createElement(tag,...args);return tag.toLowerCase()==='dialog'?decorateDialog(node):node;};
    if(key==='addEventListener')return addListener;
    if(key==='removeEventListener')return removeListener;
    const value=Reflect.get(target,key,target);return typeof value==='function'?value.bind(target):value;
  }});
  const observer=new MutationObserver(()=>{
    for(const table of find('table')){
      const area=table.parentElement;
      if(!area||!/auto|scroll/.test(realDocument.defaultView.getComputedStyle(area).overflowX))continue;
      area.dataset.moduleTableScroll='true';if(!area.hasAttribute('tabindex'))area.tabIndex=0;
      if(!area.hasAttribute('aria-label'))area.setAttribute('aria-label','表格，可使用左右方向键滚动');
    }
    for(const node of find('.modal-backdrop.show,dialog[open],[class*="backdrop"][data-workshop-finish-explain-backdrop],[data-sheet-axis-completion-backdrop],[data-workshop-completion-backdrop]')) {
      if(!node.isConnected)continue;
      if(!roots.includes(node))roots.push(node);bindRoot(node);onLayer(node);
    }
    for(const node of roots.slice(1))if(node.dataset.moduleLayer==='true'&&!node.matches('.show,[open],.module-dialog-open')&&node.classList.contains('modal-backdrop'))onLayer(null,node);
  });
  observer.observe(root,{subtree:true,childList:true,attributes:true,attributeFilter:['class','open']});
  function observeLayer(node){bindRoot(node);observer.observe(node,{subtree:true,childList:true,attributes:true,attributeFilter:['class','open']});}
  return {document:scopedDocument,byId,roots,observeLayer,dispose(){observer.disconnect();for(const listener of listeners)for(const node of listener.nodes)node.removeEventListener(listener.type,listener.wrapped,listener.options);for(const node of roots.slice(1))node.remove();}};
}
