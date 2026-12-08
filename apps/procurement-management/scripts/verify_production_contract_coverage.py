#!/usr/bin/env python3
"""Repeatable real-source contract/arrival/picking bridge using disposable DBs.

Requires a dedicated local PostgreSQL test instance. Never uses business DB
configuration, running backend containers, or external API credentials.
"""
import argparse
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import time
from uuid import uuid4
from decimal import Decimal

ROOT = Path(__file__).resolve().parents[3]


class Driver:
    def __init__(self, app, label, args):
        backend = ROOT/'apps'/app/'backend'
        env = {key:value for key,value in os.environ.items() if not key.startswith(('DB_', 'DJANGO_'))}
        env.update(DB_ENGINE='postgres',DB_HOST='127.0.0.1',DB_PORT=str(args.db_port),DB_USER=args.db_user,
            DB_NAME='postgres',DB_PASSWORD='',DJANGO_SETTINGS_MODULE='mj_backend.test_settings',
            COVERAGE_CONTRACT_DRIVER='1',PYTHONPATH=str(ROOT/'apps/procurement-management/scripts/fixtures'))
        variable = 'PROCUREMENT_TEST_DB_NAME' if app=='procurement-management' else 'WAREHOUSE_TEST_DB_NAME'
        env[variable] = 'test_'+('procurement' if app=='procurement-management' else 'warehouse')+'_coverage_'+uuid4().hex[:8]
        self.process = subprocess.Popen([args.python,str(backend/'manage.py'),'test',label,'--noinput','--verbosity','0'],
            cwd=backend,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        self.buffer = b''
        try:
            self.initial = self.read(timeout=180)
        except BaseException:
            self.process.terminate()
            self.process.communicate(timeout=10)
            raise

    def read(self, timeout=55):
        trace = []
        deadline = time.monotonic()+timeout
        with selectors.DefaultSelector() as ready:
            ready.register(self.process.stdout,selectors.EVENT_READ)
            while time.monotonic()<deadline:
                while b'\n' in self.buffer:
                    line,self.buffer = self.buffer.split(b'\n',1)
                    text = line.decode(errors='replace')
                    if text.startswith('WORKSHOP_RPC '):
                        return json.loads(text[len('WORKSHOP_RPC '):])
                    trace.append(text)
                if ready.select(timeout=1):
                    chunk = os.read(self.process.stdout.fileno(),65536)
                    if not chunk:
                        break
                    self.buffer += chunk
        raise RuntimeError('Isolated driver failed: '+'\n'.join(trace)[-6000:])

    def call(self, action, **data):
        self.process.stdin.write((json.dumps({'action':action,**data})+'\n').encode())
        self.process.stdin.flush()
        return self.read()

    def close(self):
        if self.process.poll() is None:
            self.process.stdin.write(b'{"action":"close"}\n')
            self.process.stdin.flush()
            output = self.process.communicate(timeout=55)[0]
            if self.process.returncode:
                raise RuntimeError(output.decode()[-6000:])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db-port',type=int,required=True)
    parser.add_argument('--db-user',default='postgres')
    parser.add_argument('--python',default=str(ROOT/'.local/venvs/procurement-management/bin/python'))
    parser.add_argument('--report',type=Path)
    args = parser.parse_args()
    if args.db_port in (5432,5433):
        parser.error('Use a dedicated disposable PostgreSQL port')
    drivers, started = [], time.monotonic()
    try:
        procurement = Driver('procurement-management','procurement_management_api.business_tests.test_contract_coverage_bridge_driver',args)
        drivers.append(procurement)
        warehouse = Driver('warehouse-management','coverage_warehouse_driver',args)
        drivers.append(warehouse)
        company = warehouse.call('initialize',procurement=procurement.initial)
        issued = procurement.call('issue',**company)
        source = issued['source']
        assert source['active'] is False and source['feedingLines']==[],source
        blocked = warehouse.call('import',source=source)
        assert blocked['error'] and blocked['count']==0,blocked
        assert procurement.call('report',quantity='1',status=409)['code']=='MATERIAL_NOT_READY'
        assert Decimal(warehouse.call('arrive',purchase=issued['purchase'])['stock'])==8
        for message in warehouse.call('messages')['items']:
            procurement.call('feedback',message=message)
        procurement.call('inventory',snapshot=warehouse.call('summary'))
        held = warehouse.call('reserve')
        linked_result = procurement.call('facts',**held)
        linked = linked_result['source']
        assert linked['id']==source['id'] and linked['active'] and len(linked['feedingLines'])==1,linked_result
        first = warehouse.call('import',source=linked)
        assert first['count']==1 and first==warehouse.call('import',source=linked),first
        assert procurement.call('state')['materialIssueState']=='reserved'
        assert procurement.call('report',quantity='1',status=409)['code']=='MATERIAL_NOT_READY'
        for quantity,stock,produced in [('3',5,'3.75'),('5',0,'10')]:
            actual = warehouse.call('issue',quantity=quantity)
            assert Decimal(actual['stock'])==stock and Decimal(actual['held'])==stock,actual
            procurement.call('facts',payload=actual['payload'],facts=actual['facts'])
            reported = procurement.call('report')['item']
            assert Decimal(reported['task']['completedQuantity'])==Decimal(produced),reported
        state = procurement.call('state')
        assert Decimal(state['physical'])==Decimal(state['committed'])==8,state
        assert state['coverageRevision']==2,state
        result = {'ok':True,'seconds':round(time.monotonic()-started,2),
            'checks':['真实采购生成合同、提交、审批及确认下单','无预留下发且不发布虚构领料',
                '真实采购收货、质检及上架回执','同来源真实预留衔接原生产及投料身份',
                '实际领料3+5，重复请求不重复扣库','实领前禁止报工，按3/8限报3.75，全部实领后累计报10',
                '到货替换合同覆盖且不重算原下发快照'], 'state':state}
        if args.report:
            args.report.parent.mkdir(parents=True,exist_ok=True)
            args.report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
        print(json.dumps(result,ensure_ascii=False))
    finally:
        for driver in reversed(drivers):
            driver.close()


if __name__=='__main__':
    main()
