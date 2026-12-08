// Also serialized into opaque prototype frames. Keep dependencies local.
export async function captureVisibleScene(options = {}) {
  const scope = options.root || document.body;
  const bounds = options.root ? scope.getBoundingClientRect() : { x:0, y:0, width:innerWidth, height:innerHeight };
  const viewport = { width:Math.max(1,Math.round(bounds.width)), height:Math.max(1,Math.round(bounds.height)) };
  if(viewport.width*viewport.height>16*1024*1024)throw new Error('当前画面过大，请补充截图。');
  const initialScroll={x:scrollX,y:scrollY},initialTarget=options.target?.getBoundingClientRect();
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),10000);
  const signal=controller.signal;let count=0,bytes=0,markupBytes=0;
  const assets=new Map(),fonts=[];
  const transparentPixel='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR4nGNgAAIAAAUAAXpeqz8AAAAASUVORK5CYII=';
  const fail=()=>{throw new Error('当前画面包含无法冻结的内容，请补充截图后发送。');};
  const imageData=async value=>{
    if(assets.has(value))return assets.get(value);
    const task=(async()=>{
      const url=new URL(value,document.baseURI);
      if(!['blob:','data:'].includes(url.protocol))fail();
      const response=await fetch(url,{signal,credentials:'omit'});if(!response.ok)fail();
      const blob=await response.blob();bytes+=blob.size;if(bytes>12*1024*1024)fail();
      return await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(blob);});
    })();assets.set(value,task);return task;
  };
  const raster=async element=>{
    const box=element.getBoundingClientRect();
    const canvas=document.createElement('canvas');canvas.width=Math.max(1,Math.ceil(box.width));canvas.height=Math.max(1,Math.ceil(box.height));
    if(canvas.width*canvas.height>16*1024*1024)fail();
    const ctx=canvas.getContext('2d');if(!ctx)fail();
    if(element instanceof SVGElement){
      const svg=element.cloneNode(true);svg.setAttribute('xmlns','http://www.w3.org/2000/svg');
      for(const node of [svg,...svg.querySelectorAll('*')]){
        if(['script','foreignObject','image','use','animate','set'].includes(node.localName)||[...node.attributes].some(a=>/^on/i.test(a.name)||/href/i.test(a.name)))fail();
      }
      const image=new Image();image.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(new XMLSerializer().serializeToString(svg));await image.decode();ctx.drawImage(image,0,0,canvas.width,canvas.height);
    }else{
      if(element instanceof HTMLVideoElement&&(element.mediaKeys||element.readyState<2))fail();
      ctx.drawImage(element,0,0,canvas.width,canvas.height);
    }
    try{return canvas.toDataURL('image/png');}catch{fail();}
  };
  async function styles(element,pseudo,includeImageResources=true){
    const computed=getComputedStyle(element,pseudo),out=document.createElement('div').style;
    for(const key of computed){
      if(key.startsWith('--')||['animation','transition','cursor','content','background-image','mask-image','-webkit-mask-image'].includes(key)||/^(animation|transition)-/.test(key))continue;
      const value=computed.getPropertyValue(key);if(!/url\s*\(|[<>\\@]/i.test(value))out.setProperty(key,value);
    }
    if(includeImageResources){
      const background=computed.backgroundImage;
      if(background&&background!=='none'){
        if(!/^url\(["']?.*?["']?\)$/.test(background)){
          if(/url\s*\(/i.test(background))fail();out.backgroundImage=background;
        }else{const url=background.slice(4,-1).replace(/^["']|["']$/g,'');out.backgroundImage=`url("${await imageData(url)}")`;}
      }
      if(computed.maskImage&&computed.maskImage!=='none')fail();
    }
    out.animation='none';out.transition='none';out.caretColor='transparent';
    return out.cssText;
  }
  async function clone(node){
    signal.throwIfAborted();if(++count>12000)fail();
    if(node.nodeType===3){const text=node.textContent;if(text.length>4*1024*1024)fail();markupBytes+=new TextEncoder().encode(text).length;if(markupBytes>16*1024*1024)fail();return document.createTextNode(text);}
    if(!(node instanceof Element)||node===options.exclude)return null;
    const tag=node.localName,computed=getComputedStyle(node),box=node.getBoundingClientRect();
    if(['script','style','link','meta','noscript','template','head','audio','source'].includes(tag)||computed.display==='none'||computed.visibility==='hidden')return null;
    const outside=box.width&&box.height&&(box.bottom<bounds.y||box.top>bounds.y+bounds.height||box.right<bounds.x||box.left>bounds.x+bounds.width);
    if((scrollX||scrollY)&&(computed.position==='fixed'||computed.position==='sticky'))fail();
    if(node.shadowRoot)fail(); // Closed/custom renderers require an explicit screenshot.
    const image=['img','canvas','video','svg'].includes(tag);
    const table=['table','tbody','thead','tfoot','tr','td','th','colgroup','col'].includes(tag);
    const semantic=['h1','h2','h3','h4','h5','h6','p','pre','code','label','button','output','small','sub','sup','input','textarea','select','ul','ol','li','dl','dt','dd','section','article','header','footer','main','nav','aside','blockquote','br'].includes(tag);
    const copy=document.createElement(image?'img':table||semantic?tag:computed.display==='inline'?'span':'div');
    const css=await styles(node,undefined,!outside);markupBytes+=css.length;if(markupBytes>16*1024*1024)fail();
    copy.setAttribute('style',css);
    if(table)for(const name of ['colspan','rowspan'])if(node.hasAttribute(name))copy.setAttribute(name,node.getAttribute(name));
    if(outside){
      copy.style.visibility='hidden';
      copy.style.backgroundImage='none';
      // Keep the image box without reading the original offscreen resource.
      if(image)copy.src=transparentPixel;
      return copy;
    }
    if(node===options.target)copy.setAttribute('data-scene-target','true');
    if(image){copy.src=await raster(node);return copy;}
    if(tag==='iframe'){
      if(!options.frameCapture)fail();const child=await options.frameCapture(node);
      if(!child?.document)fail();
      copy.style.overflow='hidden';copy.style.display='inline-block';
      const holder=document.createElement('div');holder.innerHTML=child.document;
      copy.append(...holder.childNodes);fonts.push(...(child.fonts||[]));return copy;
    }
    if(['input','textarea','select'].includes(tag)||node.isContentEditable){copy.textContent='';return copy;}
    for(const pseudo of ['::before','::after']){
      const c=getComputedStyle(node,pseudo).content;if(c&&c!=='none'&&c!=='normal'&&!/^(["'])\1$/.test(c)){
        if(!/^["'][\s\S]*["']$/.test(c))fail();const p=document.createElement('span');p.textContent=c.slice(1,-1);p.setAttribute('style',await styles(node,pseudo));
        if(pseudo==='::before')copy.append(p);else copy.__after=p;
      }
    }
    const children=document.createElement('div');
    for(const child of node.childNodes){const value=await clone(child);if(value)children.append(value);}
    if((node.scrollTop||node.scrollLeft)&&['flex','grid','inline-flex','inline-grid'].includes(computed.display))fail();
    if(node.scrollTop||node.scrollLeft){children.style.cssText=`position:relative;left:${-node.scrollLeft}px;top:${-node.scrollTop}px;`;copy.append(children);}
    else copy.append(...children.childNodes);
    if(copy.__after)copy.append(copy.__after);
    return copy;
  }
  try{
    await document.fonts?.ready;
    for(const sheet of document.styleSheets){
      let rules;try{rules=sheet.cssRules;}catch{fail();}
      const visit=async rules=>{for(const rule of rules){if(rule.type===5){
        const src=rule.style.getPropertyValue('src'),url=src.match(/url\(["']?([^"')]+)["']?\)/)?.[1];if(!url)fail();
        fonts.push({family:rule.style.fontFamily,weight:rule.style.fontWeight||'normal',style:rule.style.fontStyle||'normal',data:await imageData(url)});
      }else if(rule.cssRules)await visit(rule.cssRules);}};await visit(rules);
    }
    const body=await clone(scope);if(!body)fail();
    const wrapper=document.createElement('div');wrapper.style.cssText=`position:relative;width:${viewport.width}px;height:${viewport.height}px;overflow:hidden;background:white;`;
    const offset=document.createElement('div');offset.style.cssText=`position:absolute;left:${options.root?0:-scrollX}px;top:${options.root?0:-scrollY}px;width:${options.root?bounds.width:document.documentElement.clientWidth}px;`;
    offset.append(body);wrapper.append(offset);
    if(initialScroll.x!==scrollX||initialScroll.y!==scrollY)fail();
    if(initialTarget){const after=options.target.getBoundingClientRect();if(['x','y','width','height'].some(k=>Math.abs(after[k]-initialTarget[k])>.5))fail();}
    if(wrapper.outerHTML.length>16*1024*1024)fail();
    return {document:wrapper.outerHTML,fonts,viewport,scroll:{x:scrollX,y:scrollY}};
  }finally{clearTimeout(timer);}
}
