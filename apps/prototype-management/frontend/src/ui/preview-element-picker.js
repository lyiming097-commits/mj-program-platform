// Serialized before prototype scripts. No host objects or credentials enter here.
export function installElementPicker(config, captureScene) {
  if (window.__mjElementPicker) { window.__mjElementPicker.bind(); return window.__mjElementPicker; }
  const { channel, bootId, revision = () => 0, depth = 0,
    page = () => ({ pagePath: config.srcdoc ? '@srcdoc' : '', route: location.hash }) } = config;
  const navigateRoute=config.navigateRoute||(config.srcdoc?route=>{if(!route||route.startsWith('#'))location.hash=route;}:null);
  const token = [...crypto.getRandomValues(new Uint8Array(16))].map(n => n.toString(16).padStart(2, '0')).join('');
  let enabled = !!config.initialMode?.enabled, locked = !!config.initialMode?.locked, hovered = null, host = null, root = null, outline = null, labels = null, raf = 0, markers = [], located = null, timer, observer, sizeObserver, locateGeneration=0, embeddedRevision=0, disposed=false, documentRoot=document.documentElement;
  let locationRequest = null, locationPersistent = false, locationChild = null, locationChildGeometry = null, lastLocationGeometry = '';
  const children = new WeakMap(), inlineFrames = new Set(), pending = new Map(), activeLocations = new Map(), pins = new Map(), markerSize = 24;
  let embedded = new WeakMap();
  let externalMarkers = !!config.initialMode?.externalMarkers, modeRevision = config.initialMode?.modeRevision || 0, lastGeometry = '';
  const childGeometry = new Map();
  const sceneJobs=new Map();
  const documentRevision = () => config.srcdoc ? embeddedRevision : revision();
  const send = (action, value = {}) => { if (!disposed) parent.postMessage({ type: 'preview-selection', channel, bootId, documentRevision: documentRevision(), pageToken: token, frameKey: config.frameKey, action, ...page(), ...value }, '*'); };
  const nativeSrcdoc=Object.getOwnPropertyDescriptor(HTMLIFrameElement.prototype,'srcdoc'),nativeSet=Element.prototype.setAttribute,nativeRemove=Element.prototype.removeAttribute;
  const nativeInner=Object.getOwnPropertyDescriptor(Element.prototype,'innerHTML');

  function prepareMarkup(value) {
    if(typeof value!=='string'||!/<iframe\b/i.test(value))return value;
    // Preserve the original document, scripts and parser order. Only actual
    // iframe start tags are changed; raw-text elements and comments are skipped.
    const tags=/<!--[\s\S]*?(?:-->|$)|<(script|style|textarea|title|xmp|noscript)\b(?:[^"'<>]|"[^"]*"|'[^']*')*>[\s\S]*?<\/\1\s*>|<iframe\b(?:[^"'<>]|"[^"]*"|'[^']*')*>/gi;
    return value.replace(tags,tag=>{
      if(!/^<iframe\b/i.test(tag))return tag;
      const template=document.createElement('template');nativeInner.set.call(template,tag+'</iframe>');
      const child=template.content.firstElementChild;
      if(!child?.hasAttribute('srcdoc')||child.hasAttribute('data-preview-srcdoc'))return tag;
      const source=child.getAttribute('srcdoc').replaceAll('&','&amp;').replaceAll('"','&quot;').replaceAll('<','&lt;');
      const attributes=/([^\s"'<>/=]+)(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'=<>`]+))?/g;
      attributes.lastIndex=tag.match(/^<iframe\b/i)[0].length;
      let match;while((match=attributes.exec(tag)))if(match[1].toLowerCase()==='srcdoc')return tag.slice(0,match.index)+'srcdoc="" data-preview-srcdoc="'+source+'"'+tag.slice(match.index+match[0].length);
      return tag;
    });
  }

  function controlled(child) { return child.isConnected && (embedded.has(child) || !!config.isControlledFrame?.(child)); }
  function frameRevision(child) { return embedded.get(child)?.revision ?? config.frameRevision?.(child); }
  function invalidateChild(child, reason='内嵌页面已变化，请重新定位。') {
    if(locationChild===child&&locationRequest){send('location-position',{requestId:locationRequest,error:reason});locationChild=null;locationChildGeometry=null;}
    children.delete(child); embedded.delete(child);inlineFrames.delete(child);
    if(childGeometry.delete(child))redraw();
    const job=pending.get(child);pending.delete(child);
    if(job?.requestId)send('located',{requestId:job.requestId,error:reason});
    for(const [id,frame] of activeLocations)if(frame===child){activeLocations.delete(id);send('located',{requestId:id,error:reason});}
  }
  function prepareFrame(child, value) {
    const source=String(value);
    invalidateChild(child);
    nativeRemove.call(child,'data-preview-srcdoc');
    // Keep unsupported deeper content operational, without granting a channel.
    if(depth>=5){nativeSrcdoc.set.call(child,source);return;}
    const key=[...crypto.getRandomValues(new Uint8Array(16))].map(n=>n.toString(16).padStart(2,'0')).join('');
    const options={channel,bootId,srcdoc:true,frameKey:key,depth:depth+1,hostOrigin:'null',initialMode:{enabled,locked,externalMarkers,modeRevision}};
    const code='('+installElementPicker.toString()+')('+JSON.stringify(options)+','+(captureScene?.toString()||'null')+');document.currentScript?.remove();';
    const prefix='<script data-preview-srcdoc-runtime>'+code.replace(/<\/script/gi,'<\\/script')+'<'+'/script>';
    const doctype=source.match(/^\s*<!doctype[^>]*>/i),offset=doctype?.[0].length||0;
    const prepared=prepareMarkup(source),rendered=prepared.slice(0,offset)+prefix+prepared.slice(offset);
    embedded.set(child,{source,rendered,key,revision:0});if(child.isConnected)inlineFrames.add(child);
    nativeSrcdoc.set.call(child,rendered);
  }
  function prepareStatic(child) {
    if(!(child instanceof HTMLIFrameElement)||!child.hasAttribute('data-preview-srcdoc'))return;
    prepareFrame(child,child.getAttribute('data-preview-srcdoc'));
  }
  function reconcileFrames() {
    for(const child of inlineFrames)if(!child.isConnected)invalidateChild(child);
    for(const child of new Set([...pending.keys(),...activeLocations.values()]))if(!child.isConnected)invalidateChild(child);
    for(const child of document.querySelectorAll('iframe')){
      const state=embedded.get(child);if(!state)continue;
      if(nativeSrcdoc.get.call(child)!==state.rendered)invalidateChild(child);else inlineFrames.add(child);
    }
    for(const child of document.querySelectorAll('iframe[data-preview-srcdoc]'))prepareStatic(child);
  }
  Object.defineProperty(HTMLIFrameElement.prototype,'srcdoc',{...nativeSrcdoc,
    get(){return embedded.get(this)?.source ?? this.getAttribute('data-preview-srcdoc') ?? nativeSrcdoc.get.call(this);},
    set(value){prepareFrame(this,value);},
  });
  Element.prototype.setAttribute=function(name,value){if(this instanceof HTMLIFrameElement&&String(name).toLowerCase()==='srcdoc'){prepareFrame(this,value);return;}return nativeSet.call(this,name,value);};
  Element.prototype.removeAttribute=function(name){if(this instanceof HTMLIFrameElement&&String(name).toLowerCase()==='srcdoc'){invalidateChild(this);nativeRemove.call(this,'data-preview-srcdoc');}return nativeRemove.call(this,name);};
  for(const name of ['innerHTML','outerHTML']){
    const descriptor=Object.getOwnPropertyDescriptor(Element.prototype,name);
    Object.defineProperty(Element.prototype,name,{...descriptor,set(value){descriptor.set.call(this,prepareMarkup(value));}});
  }
  const insertHtml=Element.prototype.insertAdjacentHTML;
  Element.prototype.insertAdjacentHTML=function(position,value){return insertHtml.call(this,position,prepareMarkup(value));};

  function clearDocument() {
    childGeometry.clear();lastGeometry='';
    if(externalMarkers)send('marker-positions',{modeRevision,positions:[]});
    for(const job of sceneJobs.values())job.finish(new Error('原型文档已变化，请重新选择标记。'));
    locateGeneration++;locationRequest=null;cancelAnimationFrame(raf);raf=0;clearTimeout(timer);observer?.disconnect();observer=null;sizeObserver?.disconnect();sizeObserver=null;
    for(const child of [...inlineFrames])invalidateChild(child);embedded=new WeakMap();
    for(const [child,job] of pending){pending.delete(child);if(job.requestId)send('located',{requestId:job.requestId,error:'原型文档已重建，请重新定位。'});}
    activeLocations.clear();pins.clear();host?.remove();host=root=outline=labels=hovered=located=null;
  }
  for(const method of ['open','write','writeln','close']){
    const descriptor=Object.getOwnPropertyDescriptor(Document.prototype,method),native=descriptor.value;
    Object.defineProperty(Document.prototype,method,{...descriptor,value:function(...args){
      if(this!==document)return Reflect.apply(native,this,args);
      const previous=document.documentElement;let completed=false;
      try{const result=Reflect.apply(native,this,method==='write'||method==='writeln'?args.map(prepareMarkup):args);completed=true;return result;}
      finally{
        const reset=previous&&previous!==document.documentElement||completed&&method==='open'&&args.length<3&&!previous&&!document.documentElement;
        if(reset){clearDocument();if(config.srcdoc){embeddedRevision++;send('picker-rebuilding');}}
        documentRoot=document.documentElement;bind();
      }
    }});
  }

  function mapRect(child, rect) {
    const r=child.getBoundingClientRect(),sx=r.width/(child.offsetWidth||r.width||1),sy=r.height/(child.offsetHeight||r.height||1);
    return {x:r.x+(child.clientLeft+rect.x)*sx,y:r.y+(child.clientTop+rect.y)*sy,width:rect.width*sx,height:rect.height*sy};
  }
  const clean = text => String(text || '').replace(/\s+/g, ' ').trim().slice(0, 200);
  function label(element) {
    // Never read input values, password attributes, markup or event handlers.
    if (element.matches('input,textarea,select,[contenteditable]')) return clean(element.getAttribute('aria-label') || element.getAttribute('placeholder') || element.tagName);
    const named=element.getAttribute('aria-label')||element.getAttribute('alt');if(named)return clean(named);
    const walker=document.createTreeWalker(element,NodeFilter.SHOW_TEXT,{acceptNode:node=>node.parentElement?.closest('input,textarea,select,[contenteditable],script,style,[data-preview-picker-overlay]')?NodeFilter.FILTER_REJECT:NodeFilter.FILTER_ACCEPT});
    let text='',node;while((node=walker.nextNode())&&text.length<400)text+=' '+node.textContent;return clean(text);
  }
  function describe(element) {
    const parts = []; let node = element;
    while (node && node !== document.documentElement) {
      if (node.id && document.querySelectorAll('#' + CSS.escape(node.id)).length === 1) { parts.unshift('#' + CSS.escape(node.id)); break; }
      const siblings = [...(node.parentElement?.children || [])].filter(e => e.tagName === node.tagName);
      parts.unshift(node.localName + ':nth-of-type(' + (siblings.indexOf(node) + 1) + ')'); node = node.parentElement;
    }
    if (!parts.length) parts.push('html');
    const attrs = {};
    for (const key of ['id', 'data-testid', 'data-test', 'aria-label', 'role']) if (element.getAttribute(key)) attrs[key] = element.getAttribute(key).slice(0, 200);
    return { selector: parts.join(' > ').slice(0, 2048), tag: element.localName, text: label(element), attrs };
  }
  function stableMatches(target) {
    const attribute = ['id', 'data-testid', 'data-test'].find(key => target?.attrs?.[key]);
    if (!attribute) return null;
    const value = CSS.escape(target.attrs[attribute]);
    return [...document.querySelectorAll(attribute === 'id' ? '#' + value + '[id=' + value + ']' : '[' + attribute + '=' + value + ']')]
      .filter(element => element.getAttribute(attribute) === target.attrs[attribute]);
  }
  function resolve(target, exact = false) {
    if (!target || typeof target.selector !== 'string') return null;
    const stable = stableMatches(target);
    if (stable) return stable.length === 1 && stable[0] !== host && stable[0].localName === target.tag ? stable[0] : null;
    if (exact) {
      try {
        const matches = document.querySelectorAll(target.selector);
        const element = matches[0];
        return matches.length === 1 && element !== host && element.localName === target.tag
          && (!target.text || label(element) === target.text) ? element : null;
      } catch { return null; }
    }
    const matches = element => element !== host && element.localName === target.tag && (!target.text || label(element) === target.text);
    try { const all = [...document.querySelectorAll(target.selector)].filter(matches); if (all.length === 1) return all[0]; } catch {}
    if (target.attrs?.['aria-label']) {
      const candidates = [...document.querySelectorAll('[aria-label]')]
        .filter(element => element.getAttribute('aria-label') === target.attrs['aria-label'] && matches(element));
      if (candidates.length === 1) return candidates[0];
    }
    return null;
  }
  function ensure() {
    if (host?.isConnected) return;
    host = document.createElement('div'); host.setAttribute('data-preview-picker-overlay', '');
    host.style.cssText = 'position:fixed;inset:0;pointer-events:none;z-index:2147483647;contain:layout style;';
    root = host.attachShadow({ mode: 'closed' });
    root.innerHTML = `<style>:host{all:initial} .box{position:fixed;box-sizing:border-box;border:2px solid #2563eb;background:rgba(37,99,235,.08);pointer-events:none}.pin{position:fixed;box-sizing:border-box;display:flex;align-items:center;justify-content:center;width:${markerSize}px;height:${markerSize}px;transform:translateX(-100%);border:0;background:#2563eb;color:white;border-radius:50%;padding:0;font:600 12px/18px sans-serif;pointer-events:auto;cursor:pointer}.pin:hover{filter:brightness(.9)}.pin.submitted{background:var(--preview-marker-color,#cbd5e1);color:#0f172a}.pin:focus-visible{outline:2px solid currentColor;outline-offset:-3px}.pin[aria-disabled="true"]{cursor:default}</style><div class="box" hidden></div><div class="pins"></div>`;
    outline = root.querySelector('.box'); labels = root.querySelector('.pins'); pins.clear(); document.documentElement.append(host);
  }
  function box(element) { const r = element.getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height }; }
  function intersection(a,b) {
    if(!a||!b)return null;
    const x=Math.max(a.x,b.x),y=Math.max(a.y,b.y),right=Math.min(a.x+a.width,b.x+b.width),bottom=Math.min(a.y+a.height,b.y+b.height);
    return right>x&&bottom>y?{x,y,width:right-x,height:bottom-y}:null;
  }
  function childClip(child) {
    let clip=intersection(mapRect(child,{x:0,y:0,width:child.clientWidth,height:child.clientHeight}),{x:0,y:0,width:innerWidth,height:innerHeight});
    for(let node=child.parentElement;clip&&node;node=node.parentElement){
      const style=getComputedStyle(node),r=node.getBoundingClientRect();
      const cx=/(hidden|clip|auto|scroll)/.test(style.overflowX),cy=/(hidden|clip|auto|scroll)/.test(style.overflowY);
      if(cx||cy)clip=intersection(clip,{x:cx?r.x:clip.x,y:cy?r.y:clip.y,width:cx?r.width:clip.width,height:cy?r.height:clip.height});
    }
    return clip;
  }
  function reportGeometry(local) {
    if(!externalMarkers)return;
    const positions=[...local],currentIds=new Set(markers.filter(m=>m.pagePath===page().pagePath&&m.route===page().route).map(m=>m.id));
    for(const [child,items] of childGeometry){
      if(!controlled(child)){childGeometry.delete(child);continue;}
      const clip=childClip(child);if(!clip)continue;
      for(const item of items){
        if(!currentIds.has(item.id))continue;
        const visible=intersection(mapRect(child,item.clip),clip);
        if(visible&&intersection(mapRect(child,item.rect),visible))positions.push({id:item.id,rect:mapRect(child,item.rect),targetRect:mapRect(child,item.targetRect),clip:visible});
      }
    }
    const signature=JSON.stringify({modeRevision,positions});
    if(signature!==lastGeometry){lastGeometry=signature;send('marker-positions',{modeRevision,positions});}
  }
  function reportLocation(){
    if(!locationPersistent||!locationRequest)return;
    let geometry={hidden:true};
    if(locationChild){
      if(!controlled(locationChild))geometry={error:'原嵌套页面已变化，请重新定位。'};
      else if(locationChildGeometry?.error)geometry={error:locationChildGeometry.error};
      else if(locationChildGeometry?.rect){
        const clip=intersection(mapRect(locationChild,locationChildGeometry.clip),childClip(locationChild));
        if(clip)geometry={rect:mapRect(locationChild,locationChildGeometry.rect),clip};
      }
    }else if(located){
      if(!visible(located))geometry={error:'原标注元素已失效，请重新定位。'};
      else{
        let clip={x:0,y:0,width:innerWidth,height:innerHeight};
        for(let node=located.parentElement;node&&clip;node=node.parentElement){
          const style=getComputedStyle(node),r=box(node),x=/(auto|scroll|hidden|clip)/.test(style.overflowX),y=/(auto|scroll|hidden|clip)/.test(style.overflowY);
          if(x||y)clip=intersection(clip,{x:x?r.x:clip.x,y:y?r.y:clip.y,width:x?r.width:clip.width,height:y?r.height:clip.height});
        }
        if(clip)geometry={rect:box(located),clip};
      }
    }
    const signature=JSON.stringify(geometry);if(signature!==lastLocationGeometry){lastLocationGeometry=signature;send('location-position',{requestId:locationRequest,...geometry});}
  }
  function draw() {
    raf = 0; ensure();
    labels.hidden=externalMarkers;
    const current = locationPersistent ? null : located || (enabled ? hovered : null);
    outline.hidden = !current?.isConnected;
    if (current?.isConnected) { const r = box(current); Object.assign(outline.style, { left:r.x+'px',top:r.y+'px',width:r.width+'px',height:r.height+'px' }); }
    const visible = new Set(), placements = new Map(), positions=[];
    for (const marker of markers) {
      if (marker.pagePath !== page().pagePath || marker.route !== page().route || marker.framePath?.length) continue;
      const element = resolve(marker.target); if (!element) continue;
      const r = box(element); if(r.width<=0||r.height<=0||r.x+r.width<=0||r.x>=innerWidth||r.y+r.height<=0||r.y>=innerHeight)continue;
      const id = marker.id || String(marker.number); visible.add(id);
      let pin = pins.get(id);
      if(!pin){
        pin=document.createElement('button');pin.type='button';pin.className='pin';pin.dataset.markerId=id;pins.set(id,pin);labels.append(pin);
      }
      if(/^#[\da-f]{6}$/i.test(marker.color||''))pin.style.setProperty('--preview-marker-color',marker.color);else pin.style.removeProperty('--preview-marker-color');
      pin.textContent=String(marker.number);pin.classList.toggle('submitted',!!marker.submitted);const name=marker.label||`编辑注释 ${marker.number}`;pin.setAttribute('aria-label',name);pin.title=name;pin.setAttribute('aria-disabled',String(locked));pin.tabIndex=locked?-1:0;
      const offset=placements.get(element)||0;placements.set(element,offset+1);
      const columns=Math.max(1,Math.min(6,Math.floor(Math.min(innerWidth,r.x+r.width)/(markerSize+4))));
      pin.style.left=Math.max(markerSize,Math.min(innerWidth,r.x+r.width)-(offset%columns)*(markerSize+4))+'px';pin.style.top=Math.max(0,Math.min(innerHeight-markerSize,r.y+Math.floor(offset/columns)*(markerSize+4)))+'px';
      if(externalMarkers)positions.push({id,rect:{x:parseFloat(pin.style.left)-markerSize,y:parseFloat(pin.style.top),width:markerSize,height:markerSize},targetRect:r,clip:{x:0,y:0,width:innerWidth,height:innerHeight}});
    }
    for(const [id,pin] of pins)if(!visible.has(id)){pin.remove();pins.delete(id);}
    reportGeometry(positions);reportLocation();if(locationPersistent&&locationRequest)redraw();
  }
  function redraw() { if (!raf) raf = requestAnimationFrame(draw); }
  function contentChanged(){if(enabled||markers.length||located)redraw();}
  function eligible(element) { return element instanceof Element && element !== host && !element.closest('[data-preview-picker-overlay]') && !element.matches('html,head,script,style,link,meta'); }
  function move(event) { if (!enabled || locked || event.composedPath().includes(host)) return; let target = event.composedPath().find(eligible);while(target?.getRootNode()?.host)target=target.getRootNode().host;if (target && hovered !== target) { hovered = target; send('hovered');redraw(); } }
  function pick() {
    if (!hovered?.isConnected || locked) return;
    locked = true;
    send('selected', { target: describe(hovered), rect: box(hovered), framePath: [] }); redraw();
  }
  function intercept(event) {
    if(locationPersistent&&locationRequest&&event.type==='pointerdown'&&!event.composedPath().includes(host)){send('location-dismiss',{requestId:locationRequest});clearLocation();}
    if(event.composedPath().includes(host)){
      // Keep overlay clicks out of the prototype's capture and delegated handlers.
      event.stopImmediatePropagation();
      if(event.type==='click'){
        event.preventDefault();
        if(locked){if(enabled)send('comment-dismiss');return;}
        const pin=event.detail===0?root.activeElement:root.elementFromPoint(event.clientX,event.clientY)?.closest('.pin');
        const marker=markers.find(item=>(item.id||String(item.number))===pin?.dataset.markerId),target=marker&&resolve(marker.target);
        if(target){hovered=target;send('marker-edit',{id:marker.id,rect:box(target)});redraw();}
      }
      return;
    }
    if (!enabled) return;
    event.preventDefault(); event.stopImmediatePropagation();
    if (event.type === 'click') { if(locked)send('comment-dismiss');else { move(event); pick(); } }
  }
  function key(event) {
    if(locationPersistent&&locationRequest&&event.key==='Escape'&&!event.isComposing){event.preventDefault();event.stopImmediatePropagation();send('location-dismiss',{requestId:locationRequest,keyboard:true});clearLocation();return;}
    if(event.composedPath().includes(host)&&event.key!=='Escape'){event.stopImmediatePropagation();return;}
    if(config.srcdoc&&event.key==='Tab'){
      const items=[...document.querySelectorAll('button:not(:disabled),a[href],input:not(:disabled):not([type="hidden"]),select:not(:disabled),textarea:not(:disabled),[tabindex="0"],iframe')].filter(item=>item.getClientRects().length&&!item.closest('[inert]'));
      if(!items.length||(event.shiftKey?document.activeElement===items[0]:document.activeElement===items.at(-1))){event.preventDefault();event.stopImmediatePropagation();send('focus',{backwards:event.shiftKey});return;}
    }
    if(config.srcdoc&&!enabled&&event.key==='Escape'){event.preventDefault();event.stopImmediatePropagation();send('escape');return;}
    if (!enabled) return;
    if (event.key === 'Escape') { event.preventDefault(); event.stopImmediatePropagation(); send('escape'); return; }
    if (locked || !['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Enter'].includes(event.key)) return;
    event.preventDefault(); event.stopImmediatePropagation();
    if (event.key === 'Enter') { pick(); return; }
    if (!hovered?.isConnected) hovered = document.body?.firstElementChild || document.body;
    const candidate = event.key === 'ArrowUp' ? hovered.parentElement : event.key === 'ArrowDown' ? hovered.firstElementChild : event.key === 'ArrowLeft' ? hovered.previousElementSibling : hovered.nextElementSibling;
    if (eligible(candidate)) { hovered = candidate; hovered.scrollIntoView({ block:'nearest',inline:'nearest' }); redraw(); }
  }
  function forward(child, command) {
    const state = children.get(child); if (!state) return;
    if(command.action==='locate')activeLocations.set(command.requestId,child);
    child.contentWindow?.postMessage({ ...command, type:'preview-pick-command', channel, bootId, pageToken:state.token, documentRevision:state.revision }, '*');
  }
  function broadcast(command) { if(command.action==='mode')command={externalMarkers,modeRevision,...command};for (const child of document.querySelectorAll('iframe')) if (controlled(child)) {
    const childMarkers=(command.markers||[]).filter(marker=>marker.pagePath===page().pagePath&&marker.route===page().route&&marker.framePath?.length&&resolve(marker.framePath[0].target)===child).map(marker=>({...marker,pagePath:marker.framePath[0].pagePath,route:marker.framePath[0].route,framePath:marker.framePath.slice(1)}));
    forward(child, {...command,markers:childMarkers});
  } }
  function visible(element){if(!element?.isConnected)return false;const b=element.getBoundingClientRect();if(b.width<=0||b.height<=0)return false;for(let n=element;n;n=n.parentElement){const s=getComputedStyle(n);if(s.display==='none'||s.visibility==='hidden'||s.visibility==='collapse'||Number(s.opacity)===0||n.inert)return false;}return true;}
  function onScreen(element){
    let r=element.getBoundingClientRect(),left=Math.max(0,r.left),top=Math.max(0,r.top),right=Math.min(innerWidth,r.right),bottom=Math.min(innerHeight,r.bottom);
    for(let n=element.parentElement;n;n=n.parentElement){const s=getComputedStyle(n),b=n.getBoundingClientRect();if(/hidden|clip|scroll|auto/.test(s.overflowX)){left=Math.max(left,b.left);right=Math.min(right,b.right);}if(/hidden|clip|scroll|auto/.test(s.overflowY)){top=Math.max(top,b.top);bottom=Math.min(bottom,b.bottom);}}
    if(right<=left||bottom<=top)return false;
    const ignoresPointer=getComputedStyle(element).pointerEvents==='none';
    return [[.5,.5],[.1,.1],[.9,.1],[.1,.9],[.9,.9]].some(([x,y])=>{const hit=document.elementsFromPoint(left+(right-left)*x,top+(bottom-top)*y).find(n=>n!==host&&!host?.contains(n));return hit===element||element.contains(hit)||(ignoresPointer&&hit?.contains(element));});
  }
  async function waitTarget(target,current,exact=false){
    const until=Date.now()+10500;
    while(current===locateGeneration&&Date.now()<until){const element=resolve(target,exact);if(visible(element))return element;await new Promise(r=>setTimeout(r,80));}
    return null;
  }
  function clearLocation() {
    locateGeneration++;
    locationRequest = null;locationPersistent=false;locationChild=null;locationChildGeometry=null;lastLocationGeometry='';
    pending.clear();
    activeLocations.clear();
    clearTimeout(timer);
    located = hovered = null;
    if (outline) outline.hidden = true;
    broadcast({action:'clear-location'});
  }
  async function locate(anchor, requestId, context, currentOnly=false, persistent=false, exact=false) {
    clearLocation();
    const current = locateGeneration;
    locationRequest = requestId;locationPersistent=persistent;
    if(currentOnly&&((anchor.route||'')!==(page().route||'')||(anchor.pagePath||'')!==(page().pagePath||''))){send('located',{requestId,error:'需要在独立定位视图中恢复页面。'});return;}
    if((anchor.pagePath||'')!==(page().pagePath||'')){send('located',{requestId,error:'原型页面已变化，请重新打开原页面定位。'});return;}
    if((anchor.route||'') !== (page().route||'') && navigateRoute) {
      await navigateRoute(anchor.route);
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    }
    if(current!==locateGeneration)return;
    if((anchor.route||'')!==(page().route||'')){send('located',{requestId,error:'无法恢复原型路由，请先打开提议对应页面。'});return;}
    if(!currentOnly&&context?.adapter){
      const adapter=window.__mjPrototypeStateAdapter;
      if(String(adapter?.version)!==context.adapter.version||typeof adapter?.restore!=='function')throw new Error('原型状态适配器不可用。');
      await adapter.restore(context.adapter.state);
      if(current!==locateGeneration)return;
    }
    if(!currentOnly)for(const item of context?.containers||[]){const el=resolve(item.target);if(el)el.scrollTo({left:item.x,top:item.y,behavior:'instant'});}
    if(!currentOnly&&context?.scroll)scrollTo({left:context.scroll.x,top:context.scroll.y,behavior:'instant'});
    const chain = anchor.framePath || [];
    if (chain.length) {
      const child = currentOnly?resolve(chain[0].target,exact):await waitTarget(chain[0].target,current,exact);
      if(current!==locateGeneration)return;
      if (!visible(child) || !controlled(child)) {
        const error = stableMatches(chain[0].target)?.length > 1
          ? '同一页面有多个嵌套页面使用相同标识，无法唯一定位。' : '原嵌套页面已不存在、不可见或尚未就绪。';
        send('located', { requestId, error }); return;
      }
      const next = { ...anchor, pagePath:chain[0].pagePath, route:chain[0].route, framePath:chain.slice(1) };
      if(embedded.has(child)!==(next.pagePath==='@srcdoc')){send('located',{requestId,error:'内嵌页面类型已变化，请重新定位。'});return;}
      const state = children.get(child);
      locationChild=child;
      const command={action:'locate',anchor:next,requestId,context:context?.frameStates?.[0],currentOnly,persistent,exact};
      if(!state){if(currentOnly){send('located',{requestId,error:'嵌套页面尚未就绪。'});return;}pending.set(child,command);return;}
      if (!embedded.has(child) && state.pagePath !== next.pagePath && config.navigateFrame) {
        if(currentOnly){send('located',{requestId,error:'需要在独立定位视图中恢复嵌套页面。'});return;}
        pending.set(child, command);
        await config.navigateFrame(child, next.pagePath + (next.route || '')); return;
      }
      forward(child, command); return;
    }
    const target = currentOnly?resolve(anchor.target,exact):await waitTarget(anchor.target,current,exact);
    if(current!==locateGeneration)return;
    if (!visible(target)) {
      const matches = stableMatches(anchor.target);
      const error = matches?.length > 1 ? '同一页面有多个元素使用相同标识，无法唯一定位。'
        : resolve(anchor.target, exact) ? '原元素目前不可见。'
          : matches && matches.length === 0 ? '原元素已不存在。' : '无法唯一定位原元素。';
      send('located', { requestId, error }); return;
    }
    const positions=[];for(let n=target.parentElement;n;n=n.parentElement)positions.push([n,n.scrollLeft,n.scrollTop]);
    if(!onScreen(target))target.scrollIntoView({ block:'center',inline:'nearest' });await new Promise(r=>requestAnimationFrame(r));if(current!==locateGeneration)return;
    if(!onScreen(target)){if(currentOnly)for(const [n,x,y] of positions)n.scrollTo(x,y);send('located',{requestId,error:'原元素被遮挡或不可见，无法可靠定位。'});return;}
    located = target; if(!persistent)timer = setTimeout(() => { located = null; redraw(); }, 6000); redraw(); send('located', { requestId });
  }
  function captureChild(child,anchor){
    const state=children.get(child);if(!state||!controlled(child))return Promise.reject(new Error('嵌套画面尚未就绪，请补充截图。'));
    const requestId=crypto.randomUUID?.()||token+Math.random();
    return new Promise((resolve,reject)=>{
      const finish=(error,value)=>{const job=sceneJobs.get(requestId);if(!job)return;clearTimeout(job.timer);sceneJobs.delete(requestId);error?reject(error):resolve(value);};
      sceneJobs.set(requestId,{child,finish,timer:setTimeout(()=>finish(new Error('嵌套画面捕获超时。')),10000)});
      forward(child,{action:'capture-scene',requestId,anchor});
    });
  }
  async function frozenScene(anchor){
    if(!captureScene)throw new Error('画面捕获能力尚未就绪。');
    const before=JSON.stringify(page()),revisionBefore=documentRevision(),chain=anchor?.framePath||[];
    if(anchor&&((anchor.pagePath||'')!==(page().pagePath||'')||(anchor.route||'')!==(page().route||'')))throw new Error('页面已变化，请重新选择标记。');
    const target=anchor&&!chain.length?resolve(anchor.target):null,selectedFrame=chain.length?resolve(chain[0].target):null;
    if(anchor&&!visible(target||selectedFrame))throw new Error('标记不可见，请重新选择。');
    let nested;
    const result=await captureScene({exclude:host,target,frameCapture:async child=>{
      const next=child===selectedFrame?{...anchor,pagePath:chain[0].pagePath,route:chain[0].route,framePath:chain.slice(1)}:null;
      const value=await captureChild(child,next);if(child===selectedFrame)nested=value;
      return value;
    }});
    if(before!==JSON.stringify(page())||revisionBefore!==documentRevision())throw new Error('捕获期间页面已变化，请重新选择。');
    let rect=target?box(target):{x:0,y:0,width:innerWidth,height:innerHeight};
    if(selectedFrame){if(!nested?.context?.rect)throw new Error('嵌套标记未能保存。');const r=nested.context.rect;rect=mapRect(selectedFrame,{x:r.x*selectedFrame.clientWidth,y:r.y*selectedFrame.clientHeight,width:r.width*selectedFrame.clientWidth,height:r.height*selectedFrame.clientHeight});}
    const left=Math.max(0,rect.x),top=Math.max(0,rect.y),right=Math.min(innerWidth,rect.x+rect.width),bottom=Math.min(innerHeight,rect.y+rect.height);
    if(right<=left||bottom<=top)throw new Error('标记不在可见画面中，请重新选择。');
    let adapter=null;const stateAdapter=window.__mjPrototypeStateAdapter;
    if(stateAdapter&&typeof stateAdapter.capture==='function'){
      if(!['string','number'].includes(typeof stateAdapter.version)||!String(stateAdapter.version)||String(stateAdapter.version).length>64)throw new Error('原型状态适配器版本无效。');
      const state=await stateAdapter.capture(),json=JSON.stringify(state,(_,v)=>{if(['function','symbol','bigint'].includes(typeof v)||(typeof v==='number'&&!Number.isFinite(v)))throw new Error('状态必须为 JSON。');return v;});
      if(!json||new TextEncoder().encode(json).byteLength>65536)throw new Error('原型状态超过大小限制。');adapter={version:String(stateAdapter.version),state:JSON.parse(json)};
    }
    const containers=[];for(let n=(target||selectedFrame)?.parentElement;n&&containers.length<8;n=n.parentElement)if(n.scrollHeight>n.clientHeight||n.scrollWidth>n.clientWidth)containers.push({target:describe(n),x:n.scrollLeft,y:n.scrollTop});
    return {...result,context:{viewport:result.viewport,rect:{x:left/innerWidth,y:top/innerHeight,width:(right-left)/innerWidth,height:(bottom-top)/innerHeight},scroll:result.scroll,containers,adapter,...page(),frameStates:nested?[nested.context]:[]}};
  }
  function receive(event) {
    const data = event.data;
    if (data?.channel !== channel || data.bootId !== bootId) return;
    if (event.source !== parent) {
      const child = [...document.querySelectorAll('iframe')].find(f => f.contentWindow === event.source);
      if (!child || !controlled(child) || event.origin !== 'null' || data.type !== 'preview-selection') return;
      const inline=embedded.get(child);
      if(inline&&data.frameKey!==inline.key)return;
      if(inline&&data.action==='picker-rebuilding'){
        const previous=children.get(child);
        if(previous?.token!==data.pageToken||data.documentRevision!==inline.revision+1)return;
        if(locationPersistent&&locationChild===child&&locationRequest)locationChildGeometry={error:'原嵌套页面已重建，请重新定位。'};
        inline.revision=data.documentRevision;children.delete(child);childGeometry.delete(child);redraw();
        const job=pending.get(child);pending.delete(child);if(job?.requestId)send('located',{requestId:job.requestId,error:'内嵌页面已重建，请重新定位。'});
        for(const [id,frame]of activeLocations)if(frame===child){activeLocations.delete(id);send('located',{requestId:id,error:'内嵌页面已重建，请重新定位。'});}
        return;
      }
      if (data.action === 'page-context') { const state=children.get(child);if(state?.token===data.pageToken&&state.revision===data.documentRevision){if(locationPersistent&&locationChild===child&&locationRequest)send('location-position',{requestId:locationRequest,error:'原嵌套页面已变化，请重新定位。'});state.pagePath=data.pagePath;state.route=data.route;childGeometry.delete(child);redraw();}return;}
      if (data.action === 'picker-ready' && /^[a-f0-9]{32}$/.test(data.pageToken || '') && (frameRevision(child)==null||frameRevision(child)===data.documentRevision)) {
        const previous=children.get(child);if(previous&&previous.token!==data.pageToken)return;
        if(inline&&data.pagePath!=='@srcdoc')return;
        children.set(child,{token:data.pageToken,revision:data.documentRevision,pagePath:data.pagePath,route:data.route}); broadcast({action:'mode',enabled,locked,markers}); const job=pending.get(child);if(job){pending.delete(child);forward(child,job);}return;
      }
      const state=children.get(child);if(!state||state.token!==data.pageToken||state.revision!==data.documentRevision||(frameRevision(child)!=null&&frameRevision(child)!==data.documentRevision))return;
      if(data.action==='location-position'){
        if(!locationPersistent||locationChild!==child||data.requestId!==locationRequest)return;
        const valid=r=>r&&['x','y','width','height'].every(k=>Number.isFinite(r[k])&&Math.abs(r[k])<1e7)&&r.width>0&&r.height>0;
        if(data.error)locationChildGeometry={error:String(data.error).slice(0,300)};
        else if(data.hidden)locationChildGeometry=null;
        else if(valid(data.rect)&&valid(data.clip))locationChildGeometry={rect:data.rect,clip:data.clip};
        else return;
        redraw();return;
      }
      if(data.action==='location-dismiss'&&locationChild===child&&data.requestId===locationRequest){send('location-dismiss',{requestId:locationRequest,keyboard:!!data.keyboard});clearLocation();return;}
      if(data.action==='marker-positions'){
        if(!externalMarkers||data.modeRevision!==modeRevision||!Array.isArray(data.positions)||data.positions.length>markers.length)return;
        const allowed=new Set(markers.filter(m=>m.framePath?.length&&resolve(m.framePath[0].target)===child).map(m=>m.id));
        const seen=new Set();
        for(const item of data.positions){
          if(!item||!allowed.has(item.id)||seen.has(item.id)||!['rect','targetRect','clip'].every(key=>item[key]&&['x','y','width','height'].every(k=>Number.isFinite(item[key][k])&&Math.abs(item[key][k])<1e7)&&item[key].width>0&&item[key].height>0))return;
          seen.add(item.id);
        }
        childGeometry.set(child,data.positions);redraw();return;
      }
      if(data.action==='scene-captured'){
        const job=sceneJobs.get(data.requestId);if(job?.child===child&&JSON.stringify(data).length<=20*1024*1024)job.finish(data.error?new Error(data.error):null,data.scene);return;
      }
      if(data.action==='selected') {
        if(!enabled||locked||!data.rect||![data.rect.x,data.rect.y,data.rect.width,data.rect.height].every(Number.isFinite)||!data.target||!Array.isArray(data.framePath)||data.framePath.length>=5||JSON.stringify(data).length>16384)return;
        locked=true;hovered=null;redraw();broadcast({action:'mode',enabled,locked,markers});
        send('selected',{target:data.target,framePath:[{target:describe(child),pagePath:data.pagePath,route:data.route},...data.framePath],rect:mapRect(child,data.rect)});
      } else if(data.action==='marker-edit'&&!locked&&markers.some(marker=>marker.id===data.id&&marker.framePath?.length&&resolve(marker.framePath[0].target)===child)){
        const rect=data.rect;if(!rect||![rect.x,rect.y,rect.width,rect.height].every(Number.isFinite))return;
        send('marker-edit',{id:data.id,rect:mapRect(child,rect)});
      } else if(data.action==='hovered'&&!locked){hovered=null;redraw();send('hovered');}
      else if(data.action==='focus'){if(config.onFocus)config.onFocus(!!data.backwards);else send('focus',{backwards:!!data.backwards});}
      else if (['escape','located','comment-dismiss'].includes(data.action)) {
        if(data.action==='located'){
          if(activeLocations.get(data.requestId)!==child)return;activeLocations.delete(data.requestId);
          if(!data.error){
            const positions=[];for(let n=child.parentElement;n;n=n.parentElement)positions.push([n,n.scrollLeft,n.scrollTop]);
            child.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
            if(!visible(child)||!onScreen(child)){forward(child,{action:'cancel-locate',requestId:data.requestId});for(const [n,x,y]of positions)n.scrollTo(x,y);send('located',{requestId:data.requestId,error:'原嵌套页面被遮挡或不可见，请查看标注时画面。'});return;}
          }
        }
        if(data.action==='escape'&&!enabled&&config.onEscape){config.onEscape();return;}
        send(data.action,{requestId:data.requestId,error:data.error});
      }
      return;
    }
    if (data.type !== 'preview-pick-command' || data.pageToken !== token || data.documentRevision !== documentRevision()) return;
    if (config.hostOrigin && event.origin !== config.hostOrigin) return;
    if (data.action === 'mode') { enabled=!!data.enabled;locked=!!data.locked;markers=Array.isArray(data.markers)?data.markers:[];externalMarkers=!!data.externalMarkers;modeRevision=Number.isSafeInteger(data.modeRevision)?data.modeRevision:0;childGeometry.clear();lastGeometry='';if(!enabled)hovered=null;broadcast(data);redraw(); }
    else if(data.action==='focus-marker'&&!locked){const marker=markers.find(m=>m.id===data.id);if(marker?.framePath?.length){const child=resolve(marker.framePath[0].target);if(child&&controlled(child))forward(child,{action:'focus-marker',id:data.id});}else if(marker){draw();pins.get(data.id)?.focus({preventScroll:true});}}
    else if(data.action==='clear-location'||(data.action==='cancel-locate'&&data.requestId===locationRequest))clearLocation();
    else if(data.action==='capture-scene')void frozenScene(data.anchor).then(scene=>send('scene-captured',{requestId:data.requestId,scene}),error=>send('scene-captured',{requestId:data.requestId,error:error.message||'画面捕获失败，请补充截图。'}));
    else if(data.action==='locate')void locate(data.anchor,data.requestId,data.context,data.currentOnly,data.persistent,data.exact===true).catch(()=>send('located',{requestId:data.requestId,error:'原位置无法恢复，请查看标注时画面。'}));
  }
  function bind() {
    if(disposed)return;
    if(documentRoot&&documentRoot!==document.documentElement)clearDocument();
    documentRoot=document.documentElement;
    // Asynchronous prototype rendering may insert the marked element after the
    // initial frame. Ignore the closed overlay itself to avoid redraw loops.
    if(!observer&&document.documentElement){observer=new MutationObserver(records=>{reconcileFrames();if((enabled||markers.length||located)&&records.some(record=>record.target!==host&&!host?.contains(record.target)))redraw();});observer.observe(document.documentElement,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['id','class','style','hidden','srcdoc','data-preview-srcdoc']});}
    if(!sizeObserver&&document.documentElement){sizeObserver=new ResizeObserver(contentChanged);sizeObserver.observe(document.documentElement);}
    reconcileFrames();
    for(const [name,fn,capture] of listeners)window.addEventListener(name,fn,capture);
    send('picker-ready'); if(enabled||markers.length)redraw();
  }
  function pageChanged(){if(locationPersistent&&locationRequest)send('location-position',{requestId:locationRequest,error:'原型页面已变化，请重新定位。'});send('page-context');broadcast({action:'mode',enabled,locked,markers});redraw();}
  function dispose(){if(disposed)return;clearDocument();disposed=true;for(const [name,fn,capture]of listeners)window.removeEventListener(name,fn,capture);}
  const listeners=[['pointermove',move,true],['pointerdown',intercept,true],['pointerup',intercept,true],['click',intercept,true],['dblclick',intercept,true],['keydown',key,true],['message',receive,false],['scroll',redraw,true],['resize',redraw,false],['load',contentChanged,true],['hashchange',pageChanged,false],['popstate',pageChanged,false],['pagehide',dispose,false]];
  const api = { bind, pageChanged, prepareStatic, dispose, setManagedSrcdoc(child,value){invalidateChild(child);nativeSrcdoc.set.call(child,value);} }; window.__mjElementPicker=api;bind(); return api;
}
