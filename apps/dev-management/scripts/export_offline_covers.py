"""Read-only original product covers scoped to the pinned App catalog IDs on stdin."""
import json,sys,base64,hashlib,mimetypes
from datetime import datetime,timezone
from django.db import transaction,connection
from django.core.serializers.json import DjangoJSONEncoder
from product_archive.models import ProductArchiveProduct
from product_archive.image_cache import product_image_url,read_image_bytes,render_product_image_variant_bytes,product_image_variant_path,product_image_variant_spec
ids=json.loads(sys.stdin.read())
assets=[]
with transaction.atomic():
 with connection.cursor() as cursor:
  cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
  cursor.execute('SELECT txid_current_snapshot()::text')
  snapshot=cursor.fetchone()[0]
 for p in ProductArchiveProduct.objects.filter(pk__in=ids).order_by('pk'):
  url=product_image_url(p)
  if not url: raise RuntimeError('Catalog cover disappeared: '+str(p.pk))
  body=read_image_bytes(url)
  if len(body)>30*1024*1024: raise RuntimeError('Oversized cover: '+str(p.pk))
  for variant in ('thumbnail','preview'):
   cached=product_image_variant_path(p,'cover',variant)
   bound=product_image_variant_spec('cover',variant)['max_bytes']
   image=cached.read_bytes() if cached and cached.is_file() and cached.stat().st_size<=bound else render_product_image_variant_bytes(url,'cover',variant)
   assets.append({'id':'archive-cover-'+str(p.pk)+'-'+variant,'data':base64.b64encode(image).decode(),'contentType':'image/jpeg','size':len(image),'sha256':hashlib.sha256(image).hexdigest(),'sourceSha256':hashlib.sha256(body).hexdigest(),'variant':variant})
 if len(assets)!=len(ids)*2: raise RuntimeError('Incomplete catalog covers')
 print(json.dumps({'assets':assets,'snapshot':snapshot,'extractedAt':datetime.now(timezone.utc).isoformat()},cls=DjangoJSONEncoder))
