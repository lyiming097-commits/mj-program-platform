#!/usr/bin/env python3
"""Exchange public source/feedback JSON between two isolated PostgreSQL test runs.

Uses the running development containers, never their development databases. Each
driver owns only its App's Django models. Auth introspection is replaced in tests;
business APIs, quantities, inbox/outbox and inventory posting use real code.
"""
import json
import argparse
import subprocess
import uuid
from decimal import Decimal


class Driver:
    def __init__(self, app, label):
        suffix = uuid.uuid4().hex[:10]
        variable = 'PROCUREMENT_TEST_DB_NAME' if app == 'procurement' else 'WAREHOUSE_TEST_DB_NAME'
        container = f'mj_{app}_management_backend'
        source = ('import os; from pathlib import Path; '
                  'os.environ["DB_PASSWORD"]=Path(os.environ["DB_PASSWORD_FILE"]).read_text().strip(); '
                  'os.environ["DJANGO_SETTINGS_MODULE"]="mj_backend.test_settings"; '
                  'import django; django.setup(); from django.core.management import call_command; '
                  f'call_command("test", "{label}", interactive=False, verbosity=0)')
        self.process = subprocess.Popen(['docker','exec','-i','-e','WORKSHOP_CONTRACT_DRIVER=1','-e',f'{variable}=test_{app}_bridge_{suffix}',container,'python','-c',source], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        self.initial = self.read()

    def read(self):
        output = []
        for line in self.process.stdout:
            if line.startswith('WORKSHOP_RPC '):
                return json.loads(line.removeprefix('WORKSHOP_RPC '))
            output.append(line)
        raise RuntimeError('Contract driver exited: '+''.join(output)[-6000:])

    def call(self, action, **data):
        self.process.stdin.write(json.dumps({'action':action, **data})+'\n')
        self.process.stdin.flush()
        return self.read()

    def close(self):
        if self.process.poll() is None:
            self.process.stdin.write('{"action":"close"}\n')
            self.process.stdin.flush()
            output = self.process.communicate(timeout=60)[0]
            if self.process.returncode:
                raise RuntimeError(output)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--assembly', action='store_true', help='Verify issued assembly receipts without workshop execution')
    direct = parser.parse_args().assembly
    drivers = []
    try:
        procurement = Driver('procurement', 'procurement_management_api.business_tests.' +
            ('test_assembly_bridge_driver' if direct else 'test_workshop_bridge_driver'))
        drivers.append(procurement)
        warehouse = Driver('warehouse','warehouse_management_api.tests.test_workshop_bridge_driver')
        drivers.append(warehouse)
        company = warehouse.call('initialize',procurement=procurement.initial)
        page = procurement.call('publish', **company)
        source = page['items'][0]
        assert Decimal(source['qualifiedQuantity']) == 0
        first = warehouse.call('import',source=source)
        assert first == warehouse.call('import',source=source)
        if direct:
            assert source['receiptBasis'] == 'assembly_issued' and Decimal(source['receivableQuantity']) == 10
        else:
            assert 'blocked' in warehouse.call('receive',quantity='1',key=str(uuid.uuid4()))
            source = procurement.call('finish')['item']
            assert Decimal(source['qualifiedQuantity']) == 10
            assert warehouse.call('import',source=source)['productionId'] == first['productionId']
        posted = Decimal(0)
        def deliver():
            for message in warehouse.call('messages')['items']:
                procurement.call('feedback', message=message)
                procurement.call('feedback', message=message)
        for amount in ('4','6'):
            token = str(uuid.uuid4())
            receipt = warehouse.call('receive',quantity=amount,key=token)
            assert receipt == warehouse.call('receive',quantity=amount,key=token)
            if direct:
                deliver()
                state = procurement.call('state')
                assert Decimal(state['assembled']) == posted and Decimal(state['posted']) == posted, state
            warehouse.call('post',id=receipt['id'],key=str(uuid.uuid4()))
            posted += Decimal(amount)
            if direct:
                deliver()
                state = procurement.call('state')
                assert Decimal(state['assembled']) == posted and Decimal(state['posted']) == posted, state
        assert 'blocked' in warehouse.call('receive',quantity='1',key=str(uuid.uuid4()))
        messages = warehouse.call('messages')['items']
        for message in messages:
            procurement.call('feedback',message=message)
            procurement.call('feedback',message=message)
        state = procurement.call('state')
        if direct:
            assert Decimal(state['assembled']) == Decimal(state['posted']) == 10 and Decimal(state['assemblyRatio']) == 1, state
            assert state['reports'] == state['handoffs'] == 0 and Decimal(state['rawCompleted']) == Decimal(state['rawHanded']) == 0, state
        else:
            assert Decimal(state['qualified']) == 10, state
        assert state['requests'] == 1 and state['status'] == 'received', state
        print(json.dumps({'ok':True,'mode':'assembly_issued' if direct else 'workshop_handoff',
            'checks':['来源唯一','分批4+6入库','响应丢失重试不重复','累计回执重放不重复','实际入库10']+
                (['无报工交接即可收货','登记未过账不增加装配进度','按来源实际入库推进装配'] if direct else ['零交接量禁止入库']),
            'state':state}, ensure_ascii=False))
    finally:
        for driver in reversed(drivers):
            driver.close()


if __name__ == '__main__':
    main()
