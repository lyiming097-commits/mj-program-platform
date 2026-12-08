from ..application.count_posting import create_count, start_count, save_counted_quantity, confirm_count
from ..application.transfer_posting import create_transfer, dispatch_transfer, receive_transfer, transition_transfer
from .catalog import MARKER, operation_key as base_key


def seed_operations(warehouses, locations, stocks, actor, day):
    company=next(iter(warehouses.values())).company
    operation_key=lambda label:base_key(f"{company.pk}:{label}")
    origin, target = warehouses["原材料一库"], warehouses["半成品库"]
    for index in range(3):
        doc = create_transfer({"companyId":str(company.pk),"fromWarehouseId": origin.pk, "toWarehouseId": target.pk, "date": day.isoformat(),
            "note": MARKER, "lines": [{"sourceBalanceId": stocks["ST-001"].pk, "quantity": "2",
            "toLocationId": locations[(target.name, "B-01-06")].pk}]}, actor=actor)
        if index:
            for step in ('approve','prepare'):
                doc=transition_transfer(doc.pk,step,actor=actor,key=operation_key(f'{step}:{index}'),version=doc.updated_at)
            doc=dispatch_transfer(doc.pk, actor=actor, key=operation_key(f"transfer-out:{index}"),version=doc.updated_at)
        if index == 2:
            doc=transition_transfer(doc.pk,'arrive',actor=actor,key=operation_key(f'arrive:{index}'),version=doc.updated_at)
            receive_transfer(doc.pk, actor=actor, key=operation_key(f"transfer-in:{index}"),version=doc.updated_at)
    # Each active count has a separate balance, so seeding cannot stale its baseline.
    for index, stock_id in enumerate(("ST-002", "ST-003", "ST-004")):
        balance = stocks[stock_id]
        doc = create_count({"companyId":str(company.pk),"warehouseId": balance.warehouse_id, "date": day.isoformat(), "note": MARKER,
            "scopeDescription": "A 区高频物料", "balanceIds": [balance.pk]}, actor=actor)
        if index:
            start_count(doc.pk, actor=actor, version=doc.updated_at.isoformat())
            doc.refresh_from_db()
            line = doc.lines.get()
            save_counted_quantity(doc.pk, {"lines": [{"id": line.pk, "countedQuantity": str(line.book_quantity + 1)}]}, actor=actor, version=doc.updated_at.isoformat())
        if index == 2:
            confirm_count(doc.pk, actor=actor, key=operation_key("count"))
