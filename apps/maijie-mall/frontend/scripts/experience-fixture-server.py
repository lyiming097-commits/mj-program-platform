"""Loopback-only review server; uses a dedicated fixture SQLite DB and no production credentials."""
import os, sys, json, io
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[4]
OUT=Path(os.environ['MALL_TEST_OUTPUT'])
OUT.mkdir(parents=True, exist_ok=True)
if (OUT/'fixtures.sqlite3').exists():
 raise RuntimeError('Use an empty test output directory')
sys.path.insert(0, str(ROOT/'packages/platform-backend'))
sys.path.insert(0,str(ROOT/'apps/maijie-mall/backend'))
os.environ.update(DJANGO_SETTINGS_MODULE='mj_backend.settings',DB_ENGINE='sqlite',SQLITE_NAME=str(OUT/'fixtures.sqlite3'),REDIS_URL='',DJANGO_DEBUG='0')
import django
django.setup()
from django.core.management import call_command
from django.urls import resolve
from django.test import RequestFactory
from django.db import close_old_connections
from maijie_mall_api.models import AppUser,Role,Category,Product,Opportunity,Solution,SolutionItem,CartItem
# Cross-App services are absent by design. Mall authorization and persistence are real.
patch('maijie_mall_api.views_sales.sync_crm_opportunities',return_value=[]).start()
patch('maijie_mall_api.views_catalog.sync_product_catalog',return_value=False).start()
patch('socket.create_connection',side_effect=OSError('External HTTP disabled in isolated review')).start()
call_command('migrate',verbosity=0,interactive=False)
users={}
for key,role in [('admin','admin'),('alice','salesperson'),('bob','salesperson'),('eve','salesperson'),('viewer',None)]:
 user=AppUser.objects.create(auth_user_id='review-'+key,name='隔离测试-'+key)
 if role:user.roles.add(Role.objects.get(code=role))
 users[key]=user
cat=Category.objects.create(name='测试设备')
products=[]
for name,guide,actual,cost in [('标准设备',100,100,60),('零价设备',0,0,0),('已下架设备',100,100,60)]:
 products.append(Product.objects.create(name=name,full_name=name,sku='REVIEW-'+str(len(products)+1),category=cat,status='inactive' if '下架' in name else 'active',guide_price=guide,market_reference_price=guide,dealer_price=guide,salesperson_price=actual,a1_price=cost,cost_price=cost,unit='台'))
opp=Opportunity.objects.create(name='仅甲乙可见的测试项目',customer_name='隔离客户',owner=users['alice'],created_by=users['alice'],order_type='产品销售',participants=[users['bob'].auth_user_id])
base=Solution.objects.create(opportunity=opp,name='测试方案',version_no=1,review_status='approved',is_current=True,created_by=users['alice'])
line=SolutionItem.objects.create(solution=base,product=products[0],quantity=1,unit_price=100,a1_unit_price=60,cost_price=60,dealer_unit_price=100,actual_factory_unit_price=100,bid_unit_price=100,discount=1,snapshot_json={'name':products[0].name,'unit':'台'},subtotal=100)
other_opp=Opportunity.objects.create(name='禁止跨项目创建的测试项目',customer_name='隐藏客户',owner=users['alice'],created_by=users['alice'],order_type='产品销售')
for key in users:
 CartItem.objects.create(user=users[key],product=products[0],quantity='0.5',unit_price=100,snapshot_json={'name':products[0].name,'a1_price':60,'salesperson_price':100,'dealer_price':100,'unit':'台'})
info={'users':{k:v.id for k,v in users.items()},'products':[p.id for p in products],'opportunity':opp.id,'hiddenOpportunity':other_opp.id,'solution':base.id,'item':line.id}
factory=RequestFactory()
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args): pass
 def do_GET(self):self.dispatch()
 def do_POST(self):self.dispatch()
 def do_PUT(self):self.dispatch()
 def do_DELETE(self):self.dispatch()
 def do_PATCH(self):self.dispatch()
 def dispatch(self):
  close_old_connections()
  key=self.headers.get('X-Review-User','alice')
  if key not in users:key='viewer'
  body=self.rfile.read(int(self.headers.get('Content-Length',0)))
  try:
   match=resolve(urlsplit(self.path).path)
   request=factory.generic(self.command,self.path,data=body,content_type=self.headers.get('Content-Type','application/json'))
   request.auth_user_id=users[key].auth_user_id
   request.auth_user_name=users[key].name
   request.auth_actor_user_id=''
   request.auth_actor_name=''
   request.auth_is_proxy=False
   request.auth_can_use_system_admin=False
   response=match.func(request,*match.args,**match.kwargs)
   content=b''.join(response.streaming_content) if getattr(response,'streaming',False) else response.content
   self.send_response(response.status_code)
   for h,v in response.items():
    if h.lower() not in {'content-length','connection'}:self.send_header(h,v)
   self.send_header('Content-Length',str(len(content)));self.end_headers();self.wfile.write(content)
   with (OUT/'api-access.jsonl').open('a') as f:f.write(json.dumps({'method':self.command,'path':self.path,'user':key,'status':response.status_code})+'\n')
  except Exception as exc:
   import traceback;traceback.print_exc()
   content=json.dumps({'reviewHarnessError':str(exc)}).encode();self.send_response(500);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(content)));self.end_headers();self.wfile.write(content)
  finally:close_old_connections()
server=HTTPServer(('127.0.0.1',0),Handler)
info['origin']='http://127.0.0.1:'+str(server.server_port)
(OUT/'server-info.json').write_text(json.dumps(info))
print(json.dumps(info),flush=True)
server.serve_forever()
