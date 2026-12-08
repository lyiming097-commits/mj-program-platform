import hashlib
import json
import tempfile
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from django.core.management import call_command, CommandError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase
from openpyxl import Workbook, load_workbook

from . import catalog, spreadsheets, permissions
from .models import Material, Bom, BomNode, CatalogSettings, CatalogHistory, InitialCatalogImport, AppPermissionRule


class CatalogTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.role = patch('material_management_api.catalog.get_request_app_permission', return_value='admin').start()
        self.addCleanup(patch.stopall)
        self.material = Material.objects.create(material_code='M1', material_name='测试物料', unit='件')

    def request(self, fn, method='get', data=None, *args, user='tester'):
        if method == 'get': req = self.factory.get('/', data or {})
        else: req = getattr(self.factory,method)('/',json.dumps(data or {}),content_type='application/json')
        req.auth_user_id=user;req.auth_user_name='测试人员';req.auth_actor_user_id='operator';req.auth_actor_name='实际操作人'
        return fn(req,*args)

    def payload(self,response): return json.loads(response.content)

    def node(self,key='a',parent=None,quantity='2',material=None):
        material=material or self.material
        return {'id':key,'parentId':parent,'materialId':str(material.pk),'materialRevision':str(material.revision),'quantity':quantity,'nodeType':'part','attributes':{'operation_name':'测试工序'}}

    def create_bom(self,nodes=None):
        response=self.request(catalog.boms,'post',{'code':'B1','name':'测试 BOM','nodes':nodes or []})
        self.assertEqual(response.status_code,201,response.content)
        return self.payload(response)['item']

    def test_no_permission_and_viewer_cannot_write(self):
        for role in ('','view'):
            self.role.return_value=role
            response=self.request(catalog.materials,'post',{'materialCode':'M2','materialName':'新增','unit':'件'})
            self.assertEqual(response.status_code,403)
        self.assertEqual(Material.objects.count(),1)
        self.assertEqual(self.request(catalog.materials).status_code,200)
        self.role.return_value='';self.assertEqual(self.request(catalog.materials).status_code,403)

    def test_anonymous_cannot_access_business_api(self):
        for path in ('materials/','boms/','settings/','capabilities/'):
            self.assertEqual(self.client.get('/api/material-management/'+path).status_code,401)

    def test_material_persists_conflict_and_audit_actor(self):
        result=self.request(catalog.material_item,'patch',{'revision':'1','materialName':'修改名称'},self.material.pk)
        self.assertEqual(result.status_code,200)
        self.material.refresh_from_db();self.assertEqual(self.material.material_name,'修改名称')
        conflict=self.request(catalog.material_item,'patch',{'revision':'1','materialName':'过期提交'},self.material.pk)
        self.assertEqual(conflict.status_code,409)
        self.assertEqual(CatalogHistory.objects.get().actor_id,'operator')
        self.assertEqual(CatalogHistory.objects.get().effective_user_id,'tester')
        self.assertEqual(self.payload(self.request(catalog.material_item,'get',None,self.material.pk))['item']['revision'],'2')

    def test_material_validation_duplicate_and_dictionary(self):
        for change in ({'netWeight':'NaN'},{'netWeight':'-1'},{'netWeight':'1.0000001'},{'materialCategory':'未知分类'},{'unit':''},{'productId':123}):
            response=self.request(catalog.material_item,'patch',{'revision':'1',**change},self.material.pk)
            self.assertEqual(response.status_code,400,response.content)
        response=self.request(catalog.materials,'post',{'materialCode':'M1','materialName':'重复','unit':'件'})
        self.assertEqual(response.status_code,409)
        self.assertEqual(CatalogHistory.objects.count(),0)

    def test_multilevel_decimal_rollup_and_attributes(self):
        result=self.create_bom([self.node('root',quantity='0.1'),self.node('child','root','0.2'),self.node('other',quantity='0.3')])
        self.assertEqual(result['nodeCount'],3)
        self.assertEqual(result['explodedRows'][0]['quantity'],'0.32')
        self.assertEqual(result['nodes'][0]['attributes']['operation_name'],'测试工序')
        self.assertNotIn('productId',result)
        self.assertTrue(all(isinstance(UUID(n['id']),UUID) for n in result['nodes']))

    def test_cycles_orphans_invalid_quantity_rollback(self):
        result=self.create_bom([self.node()]);bom=Bom.objects.get(pk=result['id'])
        for nodes in ([self.node('a','b'),self.node('b','a')],[self.node('a','missing')],[self.node(quantity='0')]):
            response=self.request(catalog.bom_item,'patch',{'revision':'1','name':'不应保存','nodes':nodes},bom.pk)
            self.assertEqual(response.status_code,400,response.content)
            bom.refresh_from_db();self.assertEqual(bom.name,'测试 BOM');self.assertEqual(bom.revision,1);self.assertEqual(bom.nodes.count(),1)

    def test_material_revision_conflict_does_not_replace_nodes(self):
        result=self.create_bom([self.node()]);bom=Bom.objects.get(pk=result['id'])
        self.material.revision=2;self.material.save()
        response=self.request(catalog.bom_item,'patch',{'revision':'1','nodes':[self.node()]},bom.pk)
        self.assertEqual(response.status_code,200) # Fresh material revision is accepted.
        node=self.node();node['materialRevision']='1'
        response=self.request(catalog.bom_item,'patch',{'revision':'2','nodes':[node]},bom.pk)
        self.assertEqual(response.status_code,409);self.assertEqual(bom.nodes.count(),1)

    def test_in_use_deletion_restore_and_confirmation(self):
        result=self.create_bom([self.node()]);bom=Bom.objects.get(pk=result['id'])
        self.assertEqual(self.request(catalog.material_item,'delete',{'revision':'1'},self.material.pk).status_code,409)
        self.assertEqual(self.request(catalog.bom_item,'delete',{'revision':'1'},bom.pk).status_code,200)
        self.assertEqual(self.request(catalog.material_item,'delete',{'revision':'1'},self.material.pk).status_code,200)
        self.assertEqual(self.request(catalog.bom_restore,'post',{'revision':'2'},bom.pk).status_code,409)
        self.assertEqual(self.request(catalog.material_restore,'post',{'revision':'2'},self.material.pk).status_code,200)
        self.assertEqual(self.request(catalog.bom_restore,'post',{'revision':'2'},bom.pk).status_code,200)
        response=self.request(catalog.material_confirmation,'post',{'revision':'3','kind':'drawing','confirmed':True},self.material.pk)
        self.assertTrue(self.payload(response)['item']['drawingConfirmed'])

    def test_disabled_material_cannot_be_new_bom_reference(self):
        self.material.material_status='停用';self.material.save()
        response=self.request(catalog.boms,'post',{'code':'B1','name':'测试','nodes':[self.node()]})
        self.assertEqual(response.status_code,400);self.assertFalse(Bom.objects.exists())

    def test_dictionary_admin_only_and_rejects_in_use_removal(self):
        settings=CatalogSettings.objects.get(pk=1);data=settings.dictionaries
        self.material.material_category='零件';self.material.save();data['materialCategory']=['组件']
        self.role.return_value='maintain'
        self.assertEqual(self.request(catalog.settings,'put',{'revision':str(settings.revision),'dictionaries':data}).status_code,403)
        self.role.return_value='admin'
        self.assertEqual(self.request(catalog.settings,'put',{'revision':str(settings.revision),'dictionaries':data}).status_code,409)

    def workbook(self,rows):
        book=Workbook();sheet=book.active
        for row in rows:sheet.append(row)
        result=BytesIO();book.save(result);return result.getvalue()

    def preview(self,raw):
        req=self.factory.post('/',{'file':SimpleUploadedFile('materials.xlsx',raw)});req.auth_user_id='tester'
        return spreadsheets.import_preview(req)

    def test_excel_create_only_atomic_and_token_binding(self):
        response=self.preview(self.workbook([['物料代码','物料名称','单位'],['N1','新增一','件'],['N2','新增二','件']]))
        self.assertEqual(response.status_code,200);token=self.payload(response)['token']
        self.assertEqual(self.request(spreadsheets.import_apply,'post',{'token':token},user='other').status_code,403)
        Material.objects.create(material_code='N2',material_name='并发新增',unit='件')
        self.assertEqual(self.request(spreadsheets.import_apply,'post',{'token':token}).status_code,409)
        self.assertFalse(Material.objects.filter(material_code='N1').exists())
        Material.objects.get(material_code='N2').delete()
        self.assertEqual(self.request(spreadsheets.import_apply,'post',{'token':token}).status_code,201)
        self.assertEqual(self.request(spreadsheets.import_apply,'post',{'token':token}).status_code,409)
        self.assertEqual(Material.objects.count(),3)

    def test_excel_rejects_formula_duplicates_and_bad_file(self):
        self.assertEqual(self.preview(b'bad').status_code,400)
        self.assertEqual(self.preview(self.workbook([['物料代码','物料名称','单位'],['=1+1','公式','件']])).status_code,400)
        response=self.preview(self.workbook([['物料代码','物料名称','单位'],['M1','重复','件']]))
        self.assertEqual(self.payload(response)['token'],'');self.assertTrue(self.payload(response)['errors'])

    def test_excel_export_escapes_formula_and_has_fields(self):
        self.material.material_name='=1+1';self.material.save()
        response=self.request(spreadsheets.material_export)
        book=load_workbook(BytesIO(response.content));rows=list(book.active.values)
        self.assertIn('物料代码',rows[0]);self.assertEqual(rows[1][1],"'=1+1")

    def test_initial_copy_fresh_ids_and_repeat_refused(self):
        Material.objects.all().delete()
        data={'schema':'material-management-snapshot-v1','materials':[{'id':5,'material_code':'COPY','material_name':'复制物料','unit':'件'}],
              'boms':[{'id':7,'code':'COPY-B','name':'复制 BOM','model':'型号'}],
              'nodes':[{'id':9,'bom_id':7,'material_id':5,'parent_id':None,'quantity':'2','operation_name':'测试工序'}]}
        with tempfile.TemporaryDirectory() as directory:
            file=Path(directory)/'fixture.json';raw=json.dumps(data).encode();file.write_bytes(raw);digest=hashlib.sha256(raw).hexdigest()
            call_command('import_initial_catalog',str(file),sha256=digest,stdout=StringIO())
            self.assertFalse(Material.objects.exists())
            call_command('import_initial_catalog',str(file),sha256=digest,apply=True,stdout=StringIO())
            self.assertEqual(Material.objects.count(),1);self.assertEqual(Bom.objects.count(),1);self.assertEqual(BomNode.objects.count(),1)
            self.assertEqual(BomNode.objects.get().material_id,Material.objects.get().pk)
            self.assertIsInstance(Material.objects.get().pk,UUID)
            self.assertNotIn('product', [f.name for f in Bom._meta.fields])
            with self.assertRaises(CommandError):call_command('import_initial_catalog',str(file),sha256=digest,apply=True,stdout=StringIO())
            self.assertEqual(InitialCatalogImport.objects.count(),1)


class IndependentPermissionTests(TestCase):
    def test_roles_resolve_with_per_role_exclusions(self):
        AppPermissionRule.objects.create(permission='admin',scope_type='departmentSub',target_id='1')
        AppPermissionRule.objects.create(permission='admin',scope_type='excludedEmployee',target_id='u')
        AppPermissionRule.objects.create(permission='maintain',scope_type='employee',target_id='u')
        with patch('material_management_api.permissions.get_auth_user_department_scope',return_value={'ancestorDepartmentIds':['1'],'directDepartmentIds':['2']}) as directory:
            self.assertEqual(permissions.get_user_app_permission('u'),'maintain');directory.assert_not_called()
            self.assertEqual(permissions.get_user_app_permission('other'),'admin')

    def test_no_rules_does_not_reuse_other_app_permissions(self):
        self.assertEqual(permissions.get_user_app_permission('product-archive-admin'),'')
