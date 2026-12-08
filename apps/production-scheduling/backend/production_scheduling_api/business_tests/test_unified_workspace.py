from importlib import import_module
from django.apps import apps
from django.db import connection
from django.test import TestCase
from ..catalogs.models import Ledger
from ..tasks.models import ProductionSource
from ..models import UserPreferences

unify = import_module('production_scheduling_api.migrations.0004_unified_workspace').unify


class WorkspaceMigrationTests(TestCase):
    def setUp(self):
        from ..workshops.models import Workshop
        Workshop.objects.all().delete()
        Ledger.objects.all().delete()

    def run_migration(self):
        # The data operation uses historical-compatible ORM fields only.
        class Editor:
            pass
        editor = Editor()
        editor.connection = connection
        unify(apps, editor)

    def source(self, ledger, number):
        return ProductionSource.objects.create(ledger=ledger, number=number, title='保留的来源', created_by_user_id='test')

    def test_single_existing_scope_keeps_document_ids_and_clears_preference(self):
        ledger = Ledger.objects.create(code='OLD', name='旧配置', subject_id='', created_by_user_id='test')
        source = self.source(ledger, 'OLD-1')
        preference = UserPreferences.objects.create(user_id='test', value={'defaultLedgerId':str(ledger.pk),'unrelated':'keep'})
        self.run_migration()
        source.refresh_from_db(); ledger.refresh_from_db(); preference.refresh_from_db()
        self.assertEqual(source.ledger_id, ledger.pk)
        self.assertEqual(source.number, 'OLD-1')
        self.assertEqual(ledger.code, '__production_workspace__')
        self.assertEqual(ledger.subject_snapshot['beforeUnifiedWorkspace']['name'], '旧配置')
        self.assertEqual(preference.value, {'unrelated':'keep'})

    def test_multiple_populated_scopes_fail_before_mutating_anything(self):
        for code in ['ONE','TWO']:
            ledger = Ledger.objects.create(code=code, name=code, subject_id='', created_by_user_id='test')
            self.source(ledger, code)
        before = list(Ledger.objects.values())
        with self.assertRaisesMessage(RuntimeError, '不会自动合并或删除记录'):
            self.run_migration()
        self.assertEqual(list(Ledger.objects.values()), before)
        self.assertEqual(ProductionSource.objects.count(), 2)

    def test_fresh_install_creates_only_internal_scope(self):
        self.run_migration()
        self.assertEqual(Ledger.objects.count(), 1)
        self.assertTrue(Ledger.objects.get().enabled)
        self.assertFalse(ProductionSource.objects.exists())
