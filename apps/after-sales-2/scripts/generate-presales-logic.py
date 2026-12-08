"""Generate editable logic diagrams, without changing the historical JPEG."""
from pathlib import Path
from html import escape
from xml.etree.ElementTree import Element, SubElement, ElementTree

OUT = Path(__file__).resolve().parents[1] / 'docs' / 'diagrams'
OUT.mkdir(parents=True, exist_ok=True)
STEM = '售前业务逻辑-2026-11-19'
nodes = [
 ('A','前期立项',550,230),('B','前期方案',330,350),('C','预算匹配',770,350),
 ('D','项目申报',770,470),('E','前期结果',550,590),('F','后期立项',550,710),
 ('G','后期方案',330,830),('H','设备方案',770,830),('I','工程预算',330,950),
 ('J','设备预算',770,950),('K','工程成本管控',330,1070),('L','设备成本管控',770,1070),
 ('M','效果图',330,1190),('N','招标方案',770,1190),('O','平面设计',330,1310),
 ('P','投标准备',770,1310),('Q','结项结果',550,1430),('R','施工图',550,1550),('S','售前项目结束',550,1670),
]
edges=[('A','B'),('A','C'),('C','D'),('B','E'),('D','E'),('E','F'),('F','G'),('F','H'),('G','I'),('H','J'),('I','K'),('J','L'),('K','M'),('L','N'),('M','O'),('N','P'),('O','Q'),('P','Q'),('Q','R'),('R','S')]
tasks=[('T1','发布者创建任务',1140,270),('T2','负责人开始任务',1140,400),('T3','登记具名成果与多附件版本',1140,530),('T4','负责人提交审核',1140,660),('T5','指定审核人通过／打回',1140,790),('T6','通过或无需审核完成后生效',1140,920),('T7','按成果项取最新有效版本',1140,1050),('T8','项目／节点查看、售中交接',1140,1180)]
tedges=list(zip([t[0] for t in tasks],[t[0] for t in tasks][1:]))
allnodes=nodes+tasks
positions={key:(x,y) for key,_,x,y in allnodes}
mermaid=['flowchart TB','  subgraph project[十九节点与真实依赖]']
mermaid += [f'    {k}["{i+1}. {name}"]' for i,(k,name,_,_) in enumerate(nodes)]
mermaid += [f'    {a} --> {b}' for a,b in edges]+['  end','  subgraph tasks[任务与成果：和节点独立办理]']
mermaid += [f'    {k}["{name}"]' for k,name,_,_ in tasks]+[f'    {a} -->|审核通过| {b}' if a=='T5' else f'    {a} --> {b}' for a,b in tedges]
mermaid += ['    T5 -->|打回／提交人撤回| T3','    T3 -->|无需审核：负责人完成| T6','  end','  B -.真实节点ID关联任务；不自动通过节点.-> T1','  NOTE["CRM启动：首次进入方案渗透；非CRM：本地实际启动。缺失不兜底。"]','  RULE["上海自然日紧急建议：今天及逾期非常紧急、明天紧急、其余一般；人工确认保存。"]','  ROLE["负责人执行；发布者及系统/服务管理员维护；指定审核人审核。陈子耀保留个人例外。"]']
(OUT/(STEM+'.mmd')).write_text('\n'.join(mermaid)+'\n')
mxfile=Element('mxfile',host='app.diagrams.net');diagram=SubElement(mxfile,'diagram',name='售前业务逻辑（预览候选）',id='presales-logic');model=SubElement(diagram,'mxGraphModel',page='1',pageWidth='1640',pageHeight='1980');root=SubElement(model,'root');SubElement(root,'mxCell',id='0');SubElement(root,'mxCell',id='1',parent='0')
svg=['<svg xmlns="http://www.w3.org/2000/svg" width="1640" height="1980" viewBox="0 0 1640 1980">','<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10Z" fill="#6c8aaa"/></marker></defs>','<rect width="1640" height="1980" fill="#f4f6fb"/>','<style>text{font-family:"WenQuanYi Zen Hei",sans-serif;fill:#24354b} .title{font-size:28px;font-weight:700}.head{font-size:20px;font-weight:600}.body{font-size:17px}.note{font-size:16px;fill:#52677d}</style>']
def text(x,y,value,cls='body',anchor='start'):
 svg.append(f'<text x="{x}" y="{y}" class="{cls}" text-anchor="{anchor}">{escape(value)}</text>')
def panel(x,y,w,h,title,lines):
 svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="white" stroke="#dbe3ef"/>');text(x+20,y+35,title,'head')
 for i,line in enumerate(lines):text(x+20,y+68+i*29,line,'note')
 cell=SubElement(root,'mxCell',id=f'note-{x}-{y}',value=title+'<br>'+'<br>'.join(lines),vertex='1',parent='1',style='rounded=1;whiteSpace=wrap;html=1;fillColor=#ffffff;strokeColor=#dbe3ef;fontSize=16;align=left;spacing=15;');SubElement(cell,'mxGeometry',x=str(x),y=str(y),width=str(w),height=str(h),**{'as':'geometry'})
text(44,48,'迈杰服务 · 售前业务逻辑（2026-11-19 预览候选）','title')
text(44,82,'保留项目等级及个人自审例外；本轮未正式发布。原逻辑 JPG 保留作为历史参考。','note')
panel(30,110,1580,95,'数据来源与启动日期',['CRM：客户、销售、金额、类型；启动取首次“方案渗透”记录。非CRM取本地实际启动；缺失不使用创建日期。'])
panel(30,230,240,560,'三套人员分别保存',['项目五角色：','销售／设计／方案／','招投标／商务','','执行节点配置人员','审批、结果、结束节点','按真实办理规则处理','','任务负责人／审核人','随任务独立保存','','任务完成不自动通过节点'])
panel(30,820,240,330,'日期各有用途',['项目启动：统计与筛选','启动时间止：CRM年月','任务期限：计划截止日','','七岗绩效面积保留','项目总面积按项目去重','已知0与缺失分别统计','金额按确认日期统计'])
text(645,220,'项目流程（十九节点）','head','middle');text(1140,230,'任务与成果（独立闭环）','head')
for i,(a,b) in enumerate(edges+tedges):
 x1,y1=positions[a];x2,y2=positions[b];w1=360 if a.startswith('T') else 190;w2=360 if b.startswith('T') else 190
 start=(x1+w1/2,y1+72);end=(x2+w2/2,y2);middle=(start[1]+end[1])/2
 svg.append(f'<path d="M{start[0]} {start[1]} V{middle} H{end[0]} V{end[1]}" fill="none" stroke="#8da6bf" stroke-width="2" marker-end="url(#arrow)"/>')
 cell=SubElement(root,'mxCell',id='e'+str(i),edge='1',parent='1',source=a,target=b,value='审核通过' if a=='T5' and b=='T6' else '',style='edgeStyle=orthogonalEdgeStyle;endArrow=block;strokeColor=#8da6bf;');SubElement(cell,'mxGeometry',relative='1',**{'as':'geometry'})
for i,(k,name,x,y) in enumerate(allnodes):
 task=k.startswith('T');w=360 if task else 190
 fill='#eff6ff' if task else '#ffffff';border='#4b8fe8' if task else '#d4dfec'
 label=name if task else f'{i+1}. {name}'
 svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="72" rx="9" fill="{fill}" stroke="{border}" stroke-width="2"/>');text(x+w/2,y+42,label,'body','middle')
 cell=SubElement(root,'mxCell',id=k,value=label,vertex='1',parent='1',style=f'rounded=1;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={border};fontSize=17;');SubElement(cell,'mxGeometry',x=str(x),y=str(y),width=str(w),height='72',**{'as':'geometry'})
retry=SubElement(root,'mxCell',id='retry',edge='1',parent='1',source='T5',target='T3',value='打回／撤回后重提',style='edgeStyle=orthogonalEdgeStyle;endArrow=block;dashed=1;strokeColor=#c3863c;');SubElement(retry,'mxGeometry',relative='1',**{'as':'geometry'})
# Task retry line is explicit, never an automatic node pass.
svg.append('<path d="M1520 826 H1560 V566 H1510" fill="none" stroke="#c3863c" stroke-width="2" stroke-dasharray="6 5" marker-end="url(#arrow)"/>');text(1533,710,'退回','note');text(1533,740,'重提','note')
text(1360,900,'仅审核通过','note')
panel(1080,1320,500,220,'角色边界',['负责人：开始、草稿、提交；无需审核时完成','发布者／系统及服务管理员：维护、取消、重开','指定审核人：按当前快照通过／打回','撤回仅本次提交人；管理员不能代执行或代审','陈子耀个人例外仍须开始、提交和审核'])
panel(1080,1570,500,185,'紧急建议：按上海自然日',['今天截止或逾期 → 非常紧急；明天 → 紧急','后天及以后 → 一般；未设截止 → 无建议','手选或“采用建议”后保存；静默刷新不改值','成果版本按序号取最新；旧版晚审核不覆盖新版'])
panel(30,1790,1580,145,'成果十类与兼容边界',['需求文件、方案清单、布局CAD/PDF、效果图设计方案、施工图、强弱电图、家具清单、主材清单、灯具清单、线材清单。','稳定成果项ID；人工选择新增／更新；一版可有多附件；私有授权下载。旧文件无证据只归类，不制造生效记录。','统一前端预览连接生产API；未发布能力显示“未接入”。完整写入、并发和权限验证使用隔离环境，不写生产测试数据。'])
svg.append('</svg>');(OUT/(STEM+'.svg')).write_text('\n'.join(svg));ElementTree(mxfile).write(OUT/(STEM+'.drawio'),encoding='utf-8',xml_declaration=True)
