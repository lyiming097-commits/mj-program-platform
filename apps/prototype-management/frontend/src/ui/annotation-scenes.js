import { createPreviewChannel } from '../prototypePreview.js';

export function sceneValue(value){
  return value&&{...value,sourceSignature:value.sourceSignature??value.source_signature,sourceAttachmentId:value.sourceAttachmentId??value.source_attachment_id};
}
export function annotationScenePreparer({api,file,preview}){
  return {
    abandon:id=>api.remove(id).catch(()=>{}),
    async prepare(anchor,{signal,image,rect}={}){
      const meta=await api.metadata(file().id,signal);signal.throwIfAborted();
      const capability=meta.annotationScenes??meta.annotation_scenes,signature=meta.sourceSignature??meta.source_signature;
      if(!capability?.enabled||!signature)throw new Error('标注画面保存能力尚未部署，当前文字已保留。');
      if(preview.value?.sourceSignature()!==signature)throw new Error('原型内容或入口已变化，请重新加载原型后标注。');
      const captured=image?{context:{viewport:{width:1,height:1},rect}}:await preview.value.captureScene(anchor,{signal});
      signal.throwIfAborted();
      image ||= captured.image;
      if(!image&&!capability.renderer)throw new Error('自动画面生成服务尚未启用，请补充截图后发送。');
      let scene=sceneValue(await api.create(file().id,{request_id:createPreviewChannel(),anchor,source_signature:signature,context:captured.context,...(!image?{document:captured.document,fonts:captured.fonts||[]}: {})},image,signal));
      const id=scene.id;
      try{
        const until=Date.now()+65000;
        while(['queued','rendering'].includes(scene.status)){
          if(Date.now()>until)throw new Error('标注画面生成超时，请补充截图后发送。');
          await new Promise((resolve,reject)=>{const done=()=>{signal.removeEventListener('abort',abort);resolve();},timer=setTimeout(done,600),abort=()=>{clearTimeout(timer);reject(signal.reason);};signal.addEventListener('abort',abort,{once:true});});
          signal.throwIfAborted();scene=sceneValue(await api.status(id,signal));
        }
        if(scene.status!=='ready')throw new Error(scene.error||'标注画面生成失败，请补充截图后发送。');
        signal.throwIfAborted();return scene;
      }catch(error){void api.remove(id).catch(()=>{});throw error;}
    },
  };
}
