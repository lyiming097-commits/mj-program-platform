"""Exercise 0073 on an isolated PostgreSQL database at 0072; always roll back.

Run with DB_NAME=test_procurement_supplier_migration* and an empty/production
snapshot restored at 0072. It does not read credentials or connect to other Apps.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'mj_backend.settings')
import django
django.setup()
from django.db import connection, transaction, IntegrityError
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.recorder import MigrationRecorder

APP = 'procurement_management_api'
BEFORE = (APP, '0072_product_catalog_identity')
AFTER = (APP, '0073_shared_supplier_relations')
assert connection.vendor == 'postgresql'
assert connection.settings_dict['NAME'].startswith('test_procurement_supplier_migration')
assert BEFORE in MigrationRecorder(connection).applied_migrations()
assert AFTER not in MigrationRecorder(connection).applied_migrations()
old = MigrationExecutor(connection).loader.project_state([BEFORE]).apps
M = lambda name: old.get_model(APP, name)


class RehearsalRollback(Exception):
    pass


def prepare(conflict=False, duplicate_master=False):
    a = M('Ledger').objects.create(code='MIGRATION-A', name='来源A', subject_id='A', created_by_user_id='test')
    b = M('Ledger').objects.create(code='MIGRATION-B', name='来源B', subject_id='B', created_by_user_id='test')
    s = M('Supplier').objects.create(code='MIGRATION-S', name='迁移测试供应商', created_by_user_id='test')
    if duplicate_master:
        M('Supplier').objects.create(code='MIGRATION-DUP', name=s.name, created_by_user_id='test')
    profiles, orders, imports, records = [], [], [], []
    for index, ledger in enumerate((a, b)):
        profile = M('SupplierLedgerProfile').objects.create(ledger=ledger, supplier=s, settlement_snapshot={'terms': '30天'} if index else {}, created_by_user_id='test')
        profiles.append(profile)
        order = M('PurchaseOrder').objects.create(ledger=ledger, supplier_profile=profile, number='MIGRATION-ORDER', created_by_user_id='test')
        orders.append(order)
        M('SupplierSettlementDefault').objects.create(ledger=ledger, supplier=s, settlement_method='现结' if conflict and index else '月结', note='同一约定', created_by_user_id='test')
        profile = M('SupplierImportProfile').objects.create(ledger=ledger, supplier=s, name=s.name, name_key=s.name, contact='联系人' if index else '', created_by_user_id='test')
        imports.append(profile)
        batch = M('SupplierImportBatch').objects.create(ledger=ledger, file_name='migration.csv', file_digest='a'*64, statistics={}, created_by_user_id='test')
        record = M('SupplierImportRecord').objects.create(ledger=ledger, profile=profile, batch=batch, source_line=2, kind='采购订单', record_date='2026-01-01', number='SAME', number_key='same', content='历史', amount='0.00', created_by_user_id='test')
        records.append(record)
        M('SupplierImportProfileChange').objects.create(ledger=ledger, profile=profile, batch=batch, before=None, after={'contact': '联系人'}, created_by_user_id='test')
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
    return a, b, s, profiles, orders, imports, records


for label, conflict, duplicate in [('merge', False, False), ('conflict', True, False), ('duplicate-master', False, True)]:
    try:
        with transaction.atomic():
            a, b, supplier, profiles, orders, imports, records = prepare(conflict, duplicate)
            executor = MigrationExecutor(connection)
            executor.migrate([AFTER])
            assert not conflict and not duplicate, 'Migration must reject conflicting data'
            new = executor.loader.project_state([AFTER]).apps
            N = lambda name: new.get_model(APP, name)
            merged = N('SupplierLedgerProfile').objects.get(supplier_id=supplier.pk)
            assert merged.pk == profiles[0].pk
            assert merged.settlement_snapshot == {'terms': '30天'}
            assert merged.row_version == 2
            assert set(N('PurchaseOrder').objects.filter(pk__in=[o.pk for o in orders]).values_list('supplier_profile_id', flat=True)) == {merged.pk}
            assert set(N('PurchaseOrder').objects.filter(pk__in=[o.pk for o in orders]).values_list('ledger_id', flat=True)) == {a.pk, b.pk}
            imported = N('SupplierImportProfile').objects.get(supplier_id=supplier.pk)
            assert imported.pk == imports[0].pk and imported.contact == '联系人'
            assert set(N('SupplierImportRecord').objects.filter(pk__in=[r.pk for r in records]).values_list('profile_id', flat=True)) == {imported.pk}
            assert N('SupplierImportRecord').objects.filter(pk__in=[r.pk for r in records], amount=0).count() == 2
            assert N('SupplierImportProfileChange').objects.filter(profile=imported).count() == 2
            assert N('SupplierSettlementDefault').objects.filter(supplier_id=supplier.pk).count() == 1
            # Shared supplier references cross ledgers; business references cannot.
            N('PurchaseOrder').objects.create(ledger_id=b.pk, supplier_profile_id=merged.pk, number='CROSS-SHARED', created_by_user_id='test')
            try:
                with transaction.atomic():
                    N('PurchaseOrderLine').objects.create(ledger_id=b.pk, order_id=orders[0].pk, line_no=1, item_name='违规跨账套', quantity=1, unit_price=1, line_amount=1, created_by_user_id='test')
            except IntegrityError:
                pass
            else:
                raise AssertionError('Business ledger FK was removed')
            print(label + ': PASS (merged IDs, zero amounts, source ledgers and business FKs preserved)')
            raise RehearsalRollback()
    except RehearsalRollback:
        pass
    except RuntimeError as error:
        assert conflict or duplicate, str(error)
        print(label + ': PASS (' + str(error) + ')')
    assert AFTER not in MigrationRecorder(connection).applied_migrations()
    assert not M('Ledger').objects.filter(code='MIGRATION-A').exists()
print('Atomic rollback: PASS; isolated baseline unchanged')
