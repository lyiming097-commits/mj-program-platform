import { computed, ref, watch } from 'vue';
import { createWorkshopGateway } from '../data/workshop-gateway.js';
import { useProcurementToast } from './useProcurementToast.js';

export function useWorkshopBoard(ledger, params) {
  const gateway=createWorkshopGateway();
  const feedback=useProcurementToast();
  const board=ref({items:[],page:1,totalPages:1,total:0}),configurations=ref([]),detail=ref(null),people=ref([]);
  const loading=ref(false),busy=ref(false),error=ref('');let generation=0,detailGeneration=0,loadedLedger='';
  const workshop=computed(()=>['sheet','wood','assembly','electronics'].includes(params.value.get('workshop'))?params.value.get('workshop'):'sheet');
  const configuration=computed(()=>configurations.value.find(x=>x.code===workshop.value&&x.ledgerId===ledger.value));
  async function loadDetail() {
    const id=params.value.get('record'),current=++detailGeneration;
    detail.value=null;
    if(!id||!ledger.value)return;
    try {const data=(await gateway.read(`workshops/tasks/${id}`)).item;if(current===detailGeneration&&(ledger.value==='all'||data.ledgerId===ledger.value))detail.value=data;}
    catch(e){if(current===detailGeneration)feedback.error(e.message || '车间任务详情加载失败');}
  }
  async function reload() {
    const current=++generation;error.value='';
    if(loadedLedger!==ledger.value){loadedLedger=ledger.value;board.value={items:[],page:1,totalPages:1,total:0};configurations.value=[];detail.value=null;people.value=[];}
    if(!ledger.value){board.value={items:[],page:1,totalPages:1,total:0};configurations.value=[];detail.value=null;people.value=[];loading.value=false;return;}
    loading.value=true;
    try {
      const [rows,configs,directory]=await Promise.all([
        gateway.read('workshops/orders',{workshop:workshop.value,scope:params.value.get('scope')||'current_pending',view:params.value.get('view')||'date',q:params.value.get('q')||'',page:params.value.get('page')||1,pageSize:20,date:params.value.get('date')||'',person:params.value.get('person')||'',resourceId:params.value.get('resourceId')||'',completedFrom:params.value.get('completedFrom')||'',completedTo:params.value.get('completedTo')||''}),
        gateway.all('workshops/configurations'),
        gateway.read('access/people'),
      ]);
      if(current!==generation)return;
      if(!Array.isArray(directory.employees))throw new Error('车间人员目录读取不完整，请重试。');
      board.value=rows;configurations.value=configs;people.value=directory.employees;
      await loadDetail();
    }catch(e){if(current===generation){error.value=e.message;board.value={items:[],page:1,totalPages:1,total:0};}}
    finally{if(current===generation)loading.value=false;}
  }
  async function send(path,payload) {
    if(busy.value)throw new Error('正在提交，请稍候。');
    busy.value=true;error.value='';
    try {
      const result=await gateway.send(path,payload);
      await reload();
      const message=error.value?'已保存，列表刷新失败，请重新加载。':'已保存至服务器';
      (error.value?feedback.warning:feedback.success)(message);
      return result;
    }catch(e){error.value='';feedback.error(e.message || '车间操作失败');throw e;}
    finally{busy.value=false;}
  }
  watch([ledger,()=>[...params.value].filter(([key])=>!['record','plan','sheet','assemblyOrder','axisOrder','axisTask','node','drawings','productionOrder','productionSheet'].includes(key)).map(x=>x.join('=')).join('&')],()=>void reload(),{immediate:true});
  watch(()=>params.value.get('record'),()=>void loadDetail());
  return {gateway,board,configurations,configuration,workshop,detail,people,loading,busy,error,reload,send};
}
