#!/usr/bin/env python3
"""Verify public feeding JSON between two independent disposable PostgreSQL DBs."""
import json
from decimal import Decimal
from verify_workshop_bridge import Driver


def main():
    drivers = []
    try:
        procurement = Driver('procurement','procurement_management_api.business_tests.test_feeding_bridge_driver')
        drivers.append(procurement)
        warehouse = Driver('warehouse','warehouse_management_api.tests.test_feeding_bridge_driver')
        drivers.append(warehouse)
        reserved = warehouse.call('reserve', procurement=procurement.initial)
        procurement.call('facts', **reserved)
        issued = procurement.call('issue')
        source = issued['source']
        assert Decimal(source['feedingLines'][0]['quantity']) == 8
        assert procurement.call('report', quantity='1', status=409)['code'] == 'MATERIAL_NOT_READY'
        first = warehouse.call('import', source=source)
        assert first == warehouse.call('import', source=source)
        assert first['count'] == 1
        assert 'blocked' in warehouse.call('receipt')
        assert procurement.call('report', quantity='1', status=409)['code'] == 'MATERIAL_NOT_READY'
        for amount, stock, held, produced in [('3',7,5,'3.75'),('5',2,0,'10')]:
            state = warehouse.call('issue', quantity=amount)
            assert Decimal(state['stock']) == stock and Decimal(state['held']) == held, state
            procurement.call('facts', payload=reserved['payload'], facts=state['facts'])
            actual = state['facts']['owners'][0]['productionConsumptions']
            assert len(actual) == 1 and actual[0]['taskId'] == source['id']
            assert actual[0]['feedingLineId'] == source['feedingLines'][0]['id']
            report = procurement.call('report')['item']
            assert Decimal(report['task']['completedQuantity']) == Decimal(produced), report
            if produced != '10':
                assert procurement.call('report', quantity='0.000001', status=409)['code'] == 'MATERIAL_NOT_READY'
        for message in warehouse.call('messages')['items']:
            procurement.call('feedback', message=message)
            procurement.call('feedback', message=message)
        final = procurement.call('state')
        fact = final['warehouseReservations'][0]
        assert Decimal(fact['consumedQuantity']) == 8 and final['syncStatus'] == 'ready', final
        assert Decimal(final['completedQuantity']) == 10
        assert any(doc['kind']=='requisition' for doc in fact['documents'])
        assert any(doc['kind']=='outbound' for doc in fact['documents'])
        print(json.dumps({'ok':True, 'checks':['预留无其他出库','真实车间任务与投料身份',
            '重复同步只生成一张领料单','领料来源不开放完工入库','实领3+5且重试不重复扣库',
            '预留或生成领料单后尚未实领禁止报工','按本任务实领3/8限制先报工3.75/10',
            '补领5后累计可报工10','采购显示领料单、出库单和实际已领8'], 'entries':state['entries']}, ensure_ascii=False))
    finally:
        for driver in reversed(drivers):
            driver.close()


if __name__ == '__main__':
    main()
