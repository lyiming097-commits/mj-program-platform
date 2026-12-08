import json
from decimal import Decimal
from unittest.mock import patch
from django.core.management.base import CommandError
from django.test import TestCase,RequestFactory
from .bom import api,domain,support,transfer,internal
from .models import AppConfigurationRevision
from .bom.models import (BomMigrationState,ProductArchiveProduct,ProductArchiveBaseBomMaterial,
    ProductArchiveStandardBom,ProductArchiveStandardBomNode,ProductArchiveBomPermission,
    ProductArchiveBomGroup,ProductArchiveProductBomCombination,ProductArchiveProductBomCombinationItem)


class MigratedBomTests(TestCase):
    def setUp(self):
        self.factory=RequestFactory()
        self.product=ProductArchiveProduct.objects.create(pk=101,name='原产品',model='P1',product_domain='自制设备',payload={'id':101,'name':'原产品'})
        self.material=ProductArchiveBaseBomMaterial.objects.create(pk=201,material_code='M1',material_name='原物料',material_category='零件',unit='件')
        AppConfigurationRevision.objects.create(key='bom:write-owner', revision=2)
        BomMigrationState.objects.create(pk=1,digest='a'*64,manifest={'counts':{}})
        self.access=patch('material_management_api.bom.support.fetch_product_references',return_value={101:{'id':101,'name':'原产品','model':'P1','productDomain':'自制设备'}}).start()
        patch('material_management_api.bom.support.get_auth_user_department_scope',side_effect=lambda user_id: {'directDepartmentIds':set(),'ancestorDepartmentIds':set()} if user_id == 'viewer' else {'directDepartmentIds':{'2'},'ancestorDepartmentIds':{'1','2'}}).start()
        self.addCleanup(patch.stopall)
    def request(self,fn,method='get',data=None,*args,admin=True,user='user'):
        req=getattr(self.factory,method)('/',data or {}) if method=='get' else getattr(self.factory,method)('/',json.dumps(data or {}),content_type='application/json')
        req.auth_user_id=user;req.auth_user_name='有效用户';req.auth_actor_user_id='actor';req.auth_actor_name='实际操作人';req.auth_can_use_system_admin=admin
        return fn(req,*args)
    def node(self,key='a',parent='',quantity='2'):
        return {'clientId':key,'parentClientId':parent,'materialId':201,'materialRevision':domain.item_revision(self.material),'quantity':quantity,'sourceFields':{'备注1':'原备注','工序名称':'装配'}}
    def create_bom(self,nodes=None):
        result=self.request(api.endpoint(domain.standard_bom),'post',{'productId':101,'productRevision':domain.item_revision(self.product),'nodes':nodes or [self.node()]})
        self.assertEqual(result.status_code,201,result.content);self.product.refresh_from_db()
        return json.loads(result.content)['item']
    def test_anonymous_new_routes_are_protected(self):
        for path in ['bom-module/capabilities/','base-bom/','standard-bom/','products/','bom-permissions/']:
            self.assertEqual(self.client.get('/api/material-management/'+path).status_code,401)
    def test_create_tree_persists_exact_decimal_and_original_extended_fields(self):
        bom=self.create_bom([self.node('a',quantity='0.1'),self.node('b','a','0.2')])
        self.assertEqual(bom['explodedRows'][0]['quantity'],'0.02')
        self.assertEqual(ProductArchiveStandardBomNode.objects.get(parent__isnull=False).remark_1,'原备注')
        self.assertEqual(ProductArchiveStandardBom.objects.get().product_id,101)
    def test_conflict_and_invalid_tree_leave_database_unchanged(self):
        bom=self.create_bom()
        result=self.request(api.endpoint(domain.standard_bom),'patch',{'productId':101,'productRevision':'stale','revision':bom['revision'],'nodes':[self.node(quantity='9')]})
        self.assertEqual(result.status_code,409)
        for nodes in [[self.node('a','missing')],[self.node('a','b'),self.node('b','a')],[self.node(quantity='0')]]:
            result=self.request(api.endpoint(domain.standard_bom),'patch',{'productId':101,'productRevision':domain.item_revision(self.product),'revision':bom['revision'],'nodes':nodes})
            self.assertEqual(result.status_code,400,result.content)
        self.assertEqual(ProductArchiveStandardBomNode.objects.get().quantity,Decimal('2'))
    def test_product_authorization_does_not_fall_back_to_local_snapshot(self):
        self.access.return_value={}
        result=self.request(api.endpoint(domain.standard_bom),'get',{'productId':101})
        self.assertEqual(result.status_code,403)
        result=self.request(api.products,'get',{},101)
        self.assertEqual(result.status_code,404)
    def test_directory_failure_is_reported_not_silently_empty(self):
        self.access.side_effect=support.ProductDirectoryUnavailable('源产品目录不可用')
        result=self.request(api.products)
        self.assertEqual(result.status_code,503)
    def test_material_update_and_conflict(self):
        before=domain.item_revision(self.material)
        result=self.request(api.endpoint(domain.base_bom_material_detail),'patch',{'revision':before,'materialName':'新名称'},201)
        self.assertEqual(result.status_code,200,result.content)
        self.material.refresh_from_db();self.assertEqual(self.material.material_name,'新名称')
        result=self.request(api.endpoint(domain.base_bom_material_detail),'patch',{'revision':before,'materialName':'不应覆盖'},201)
        self.assertEqual(result.status_code,409)
    def test_migrated_permissions_exclusions_and_proxy_identity(self):
        ProductArchiveBomPermission.objects.create(key='default',administrator_scopes={'departments':[{'id':'1','includeSubDepartments':True}],'employees':[],'excludedEmployees':[{'id':'excluded'}]},viewer_scopes={'employees':[{'id':'viewer'}]})
        self.assertEqual(self.request(api.endpoint(domain.base_bom_materials),admin=False,user='user').status_code,200)
        self.assertEqual(self.request(api.endpoint(domain.base_bom_materials),admin=False,user='excluded').status_code,403)
        response=self.request(api.endpoint(domain.base_bom_materials),'post',{'materialCode':'M2','materialName':'不应新增'},admin=False,user='viewer')
        self.assertEqual(response.status_code,403)
        response=self.request(api.capabilities,admin=False,user='viewer')
        self.assertFalse(json.loads(response.content)['canMaintain'])
    def test_combo_group_is_preserved_when_group_configuration_saved(self):
        self.create_bom();group=ProductArchiveBomGroup.objects.create(name='装配组')
        combo=ProductArchiveProductBomCombination.objects.create(product=self.product,bom_group=group,name='组合')
        revision=support.configuration_revision_value(domain.PRODUCT_BOM_GROUP_CONFIGURATION_KEY)
        result=self.request(api.endpoint(domain.bom_groups),'put',{'revision':revision,'groups':[{'id':str(group.pk),'name':'装配新组','sortOrder':0,'scopes':{}}]})
        self.assertEqual(result.status_code,200,result.content)
        combo.refresh_from_db();self.assertEqual(combo.bom_group_id,group.pk)
    def test_combo_creation_uses_migrated_structure_and_new_database(self):
        self.create_bom();group=ProductArchiveBomGroup.objects.create(name='装配组')
        result=self.request(api.endpoint(domain.product_bom_combinations),'post',{'productId':101,'productRevision':domain.item_revision(self.product),'bomGroupId':str(group.pk),'name':'组合','items':[{'materialId':201,'quantity':'1'}]})
        self.assertEqual(result.status_code,201,result.content)
        self.assertEqual(ProductArchiveProductBomCombinationItem.objects.get().material_id,201)
    def test_export_keeps_original_spreadsheet_contract(self):
        self.create_bom()
        result=self.request(api.endpoint(domain.standard_bom_export),'get',{'productId':101})
        self.assertEqual(result.status_code,200,result.content[:200]);self.assertTrue(result.content.startswith(b'PK'))
    def test_internal_routes_require_service_credentials(self):
        for path in ['boms/','materials/','status/']:
            result=self.client.get('/api/internal/material-catalog/'+path)
            self.assertEqual(result.status_code,403,result.content)
    def test_legacy_edits_stop_transfer(self):
        from .models import Material,InitialCatalogImport
        Material.objects.create(material_code='NEW',material_name='现有新增',revision=2)
        InitialCatalogImport.objects.create(pk=1,digest='b'*64,counts={'materials':1,'boms':0,'nodes':0})
        with self.assertRaises(CommandError):transfer.legacy_guard()

    def test_imported_node_fields_survive_edit_when_source_json_is_empty(self):
        bom=self.create_bom()
        node=ProductArchiveStandardBomNode.objects.get()
        node.source_payload={};node.remark_1='旧字段';node.base_unit_quantity=Decimal('0.123456');node.save()
        fields=domain.standard_bom_node_base_payload(node)['sourceFields']
        request_node=self.node();request_node['sourceFields']=fields
        result=self.request(api.endpoint(domain.standard_bom),'patch',{'productId':101,'productRevision':domain.item_revision(self.product),'revision':bom['revision'],'nodes':[request_node]})
        self.assertEqual(result.status_code,200,result.content)
        saved=ProductArchiveStandardBomNode.objects.get()
        self.assertEqual(saved.remark_1,'旧字段');self.assertEqual(saved.base_unit_quantity,Decimal('0.123456'))

    def test_ready_target_blocks_writes_and_legacy_endpoints_are_retired(self):
        AppConfigurationRevision.objects.filter(key='bom:write-owner').update(revision=1)
        result=self.request(api.endpoint(domain.base_bom_material_detail),'patch',{'revision':domain.item_revision(self.material),'materialName':'不能修改'},201)
        self.assertEqual(result.status_code,503)
        with patch('material_management_api.catalog.materials',side_effect=AssertionError('不能访问旧表')):
            result=self.request(api.legacy_endpoint(lambda request:self.fail('不能访问旧表')),'post',{})
        self.assertEqual(result.status_code,410)

    def test_internal_bom_is_readonly_and_keeps_ids(self):
        self.create_bom()
        with patch('material_management_api.bom.internal.validate_internal_service_request',return_value={'serviceName':'product-archive-backend'}):
            response=internal.boms(self.factory.get('/',{'productIds':'101'}))
        row=json.loads(response.content)['items'][0]
        self.assertEqual(row['productId'],101);self.assertFalse(row['bom']['canEdit'])
        self.assertEqual(row['bom']['treeRows'][0]['materialId'],201)

    def test_import_preview_confirm_writes_original_excel_contract(self):
        from io import BytesIO
        from openpyxl import Workbook
        from django.core.files.uploadedfile import SimpleUploadedFile
        book=Workbook();sheet=book.active
        sheet.append(list(domain.STANDARD_BOM_IMPORT_LABELS))
        sheet.append(['.1','M1','原物料','','零件','自制','件','3','',''])
        output=BytesIO();book.save(output)
        def submit(extra):
            req=self.factory.post('/',{'productId':'101','files':SimpleUploadedFile('bom.xlsx',output.getvalue()),**extra})
            req.auth_user_id='user';req.auth_can_use_system_admin=True
            return api.endpoint(domain.standard_bom_import)(req)
        response=submit({'action':'preview'})
        self.assertEqual(response.status_code,200,response.content)
        data=json.loads(response.content)
        self.assertFalse(ProductArchiveStandardBom.objects.exists())
        response=submit({'action':'confirm','productRevision':data['productRevision'],'bomRevision':data['bomRevision'],'previewFingerprint':data['preview']['fingerprint']})
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(ProductArchiveStandardBomNode.objects.get().quantity,Decimal('3'))

    def test_ready_database_is_unchanged_by_live_directory_and_expiry_reads(self):
        from datetime import timedelta
        from django.utils import timezone
        AppConfigurationRevision.objects.filter(key='bom:write-owner').update(revision=1)
        self.material.drawing_confirmed=True;self.material.drawing_confirmed_at=timezone.now()-timedelta(days=400);self.material.save()
        before=self.product.updated_at
        self.access.return_value[101]['revision']='new-master-revision'
        self.request(api.products)
        display=domain.base_bom_material_to_dict(self.material)
        self.assertFalse(display['drawingConfirmed'])
        self.product.refresh_from_db();self.material.refresh_from_db()
        self.assertEqual(self.product.updated_at,before);self.assertTrue(self.material.drawing_confirmed)


class BomTransferTests(TestCase):
    def setUp(self):
        from django.utils import timezone
        self.now=timezone.now().replace(microsecond=123456)
        product=ProductArchiveProduct.objects.create(id=101,name='原产品')
        material=ProductArchiveBaseBomMaterial.objects.create(id=201,material_code='OLD-201',material_name='原物料',net_weight=Decimal('1.234567'))
        bom=ProductArchiveStandardBom.objects.create(id=301,product=product)
        parent=ProductArchiveStandardBomNode.objects.create(id=401,bom=bom,material=material,quantity=Decimal('2'),remark_1='旧备注')
        ProductArchiveStandardBomNode.objects.create(id=402,bom=bom,material=material,parent=parent,quantity=Decimal('0.123456'))
        self.payload={'schema':'bom-module-transfer-v1','sourceFrozenAt':self.now.isoformat(),'configurationRevisions':[{'key':'bom-groups','revision':5}]}
        for key,model in transfer.COLLECTIONS.items():
            model.objects.all().update(created_at=self.now,updated_at=self.now)
            self.payload[key]=list(model.objects.order_by('pk').values())
        for model in reversed(list(transfer.COLLECTIONS.values())):model.objects.all().delete()

    def test_full_transfer_field_equality_idempotency_and_sequence(self):
        result=transfer.transfer(self.payload,'a'*64,apply=True)
        self.assertTrue(result['imported'])
        self.assertEqual(transfer.verify_rows(transfer.validate(self.payload))['nodes'],2)
        self.assertEqual(ProductArchiveStandardBomNode.objects.get(pk=402).parent_id,401)
        self.assertEqual(ProductArchiveBaseBomMaterial.objects.get(pk=201).updated_at,self.now)
        self.assertTrue(transfer.transfer(self.payload,'a'*64,apply=True)['alreadyImported'])
        self.assertGreater(ProductArchiveBaseBomMaterial.objects.create(material_code='NEW',material_name='新物料').pk,201)
        with self.assertRaises(CommandError):transfer.transfer(self.payload,'b'*64,apply=True)

    def test_verification_failure_rolls_back_entire_transfer(self):
        with patch('material_management_api.bom.transfer.verify_rows',side_effect=CommandError('模拟核验失败')):
            with self.assertRaises(CommandError):transfer.transfer(self.payload,'a'*64,apply=True)
        self.assertFalse(BomMigrationState.objects.exists())
        for model in transfer.COLLECTIONS.values():self.assertFalse(model.objects.exists())

    def test_invalid_relations_rejected_before_writing(self):
        self.payload['nodes'][1]['parent_id']=999
        with self.assertRaises(CommandError):transfer.transfer(self.payload,'a'*64,apply=True)
        self.assertFalse(ProductArchiveBaseBomMaterial.objects.exists())
